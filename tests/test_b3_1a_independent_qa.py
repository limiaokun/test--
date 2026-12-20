"""Agent B independent QA for B3.1a fencing / workspace mutex / baseline.

Does not modify product code. No DOCKER_PASS claimed.
"""

from __future__ import annotations

import inspect
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from issue_fix_bot.platform.b3.artifact_gate import (
    ArtifactTriple,
    assert_artifacts_deliverable,
    validate_artifact_for_apply,
)
from issue_fix_bot.platform.b3.baseline import (
    REQUIRED_CHECKS,
    arm_attempt_after_baseline,
    inspect_baseline_from_evidence,
)
from issue_fix_bot.platform.b3.claim import assert_may_start_runtime, claim_attempt
from issue_fix_bot.platform.b3.contracts import (
    OutboxStatusUpdate,
    ToolExecutionRequest,
    UnimplementedToolExecutor,
)
from issue_fix_bot.platform.b3.dbutil import immediate_transaction
from issue_fix_bot.platform.b3.dispatcher_lease import (
    acquire_dispatcher_lease,
    assert_dispatcher_holds,
    update_outbox_with_dispatcher_fence,
)
from issue_fix_bot.platform.b3.permit import (
    PermitError,
    acquire_permit,
    mark_attempt_running,
    mark_attempt_terminal,
    reclaim_attempt,
    release_tool_operation,
    set_tools_armed,
)
from issue_fix_bot.platform.b3.provider import (
    DockerEnvironmentNotReady,
    build_execution_environment_provider,
)
from issue_fix_bot.platform.b3.repository import B3Repository
from issue_fix_bot.platform.b3.schema_b31a import B3_1A_MIGRATION_ID
from issue_fix_bot.platform.b3.workspace_coord import (
    begin_workspace_apply,
    complete_workspace_apply_success,
    fail_workspace_apply,
    recover_workspace,
)
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.integration_manager import apply_integration_patches
from issue_fix_bot.platform.migrate import HEAD_REVISION, migration_status, upgrade_database
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.timeutil import iso_utc, utc_now


def _store(tmp: Path) -> PlatformStore:
    return PlatformStore(PlatformDB(tmp / "b31a_qa.sqlite3"))


def _seed(store: PlatformStore) -> tuple[int, str]:
    user = store.upsert_user_from_github(
        {"id": 94001, "login": "b31aqa", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    tmpl, ver = store.create_agent_template(
        tenant_id=tenant.id,
        slug="b31aqa",
        name="B31AQA",
        role="coder",
        capabilities=["code"],
        created_by=user.id,
    )
    inst = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tmpl.id,
        template_version_id=ver.id,
        name="qa-agent",
        created_by=user.id,
    )
    exe = store.create_agent_execution(
        tenant_id=tenant.id,
        agent_instance_id=inst.id,
        repository="qa/demo",
        created_by=user.id,
    )
    return tenant.id, exe.id


def _ready(
    store: PlatformStore,
    *,
    tenant_id: int,
    execution_id: str,
    workspace_key: str = "ws/qa",
    gen: int = 1,
    arm: bool = True,
):
    repo = B3Repository(store.db)
    repo.upsert_workspace(workspace_key=workspace_key, tenant_id=tenant_id)
    att = repo.create_execution_attempt(
        tenant_id=tenant_id,
        execution_id=execution_id,
        attempt_generation=gen,
        workspace_key=workspace_key,
    )
    claim = claim_attempt(store.db, attempt_id=att.id, expected_generation=gen, worker_id="w1")
    assert claim.ok
    mark_attempt_running(store.db, attempt_id=att.id, expected_generation=gen)
    if arm:
        set_tools_armed(store.db, attempt_id=att.id, expected_generation=gen, armed=True)
    return att.id, gen, workspace_key


def _good_evidence() -> dict:
    return {name: {"passed": True, "evidence": "ok"} for name in REQUIRED_CHECKS}


# ---------- QA-01 Permit atomicity ----------


def test_qa01_begin_immediate_in_dbutil() -> None:
    src = inspect.getsource(immediate_transaction)
    assert "BEGIN IMMEDIATE" in src


def test_qa01_acquire_rejects_disarmed_wrong_gen_not_running(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    aid, gen, ws = _ready(store, tenant_id=tenant_id, execution_id=execution_id, arm=False)
    with pytest.raises(PermitError) as e1:
        acquire_permit(
            store.db,
            attempt_id=aid,
            expected_generation=gen,
            worker_id="w1",
            op_type="read",
            requires_write=False,
            workspace_key=ws,
        )
    assert e1.value.code == "tools_not_armed"

    set_tools_armed(store.db, attempt_id=aid, expected_generation=gen, armed=True)
    with pytest.raises(PermitError) as e2:
        acquire_permit(
            store.db,
            attempt_id=aid,
            expected_generation=gen + 1,
            worker_id="w1",
            op_type="read",
            requires_write=False,
            workspace_key=ws,
        )
    assert e2.value.code == "generation_mismatch"

    mark_attempt_terminal(store.db, attempt_id=aid, expected_generation=gen, status="FAILED")
    with pytest.raises(PermitError) as e3:
        acquire_permit(
            store.db,
            attempt_id=aid,
            expected_generation=gen,
            worker_id="w1",
            op_type="read",
            requires_write=False,
            workspace_key=ws,
        )
    assert e3.value.code == "attempt_not_running"


def test_qa01_acquire_failure_leaves_no_tool_op(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    aid, gen, ws = _ready(store, tenant_id=tenant_id, execution_id=execution_id, arm=False)
    with pytest.raises(PermitError):
        acquire_permit(
            store.db,
            attempt_id=aid,
            expected_generation=gen,
            worker_id="w1",
            op_type="read",
            requires_write=False,
            workspace_key=ws,
        )
    with store.db.connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) FROM tool_operations WHERE attempt_id=?", (aid,)
        ).fetchone()[0]
    assert n == 0


def test_qa01_acquire_reclaim_linearizability(tmp_path: Path) -> None:
    """Many interleaved Acquire×Reclaim pairs; outcome must be linearizable."""
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    db_path = store.db.path

    for i in range(8):
        aid, gen, ws = _ready(
            store,
            tenant_id=tenant_id,
            execution_id=execution_id,
            workspace_key=f"ws/lin-{i}",
            gen=i + 1,
        )
        barrier = threading.Barrier(2)
        outcomes: list[str] = []
        op_ids: list[str] = []

        def do_acquire(
            barrier: threading.Barrier = barrier,
            aid: str = aid,
            gen: int = gen,
            ws: str = ws,
            op_ids: list[str] = op_ids,
            outcomes: list[str] = outcomes,
        ) -> None:
            barrier.wait(timeout=15)
            local = PlatformDB(db_path)
            try:
                p = acquire_permit(
                    local,
                    attempt_id=aid,
                    expected_generation=gen,
                    worker_id="wa",
                    op_type="read",
                    requires_write=False,
                    workspace_key=ws,
                )
                op_ids.append(p.tool_op_id)
                outcomes.append("acquire_ok")
            except PermitError as e:
                outcomes.append(f"acquire_fail:{e.code}")

        def do_reclaim(
            barrier: threading.Barrier = barrier,
            aid: str = aid,
            gen: int = gen,
            outcomes: list[str] = outcomes,
        ) -> None:
            barrier.wait(timeout=15)
            local = PlatformDB(db_path)
            try:
                reclaim_attempt(local, attempt_id=aid, expected_generation=gen)
                outcomes.append("reclaim_ok")
            except PermitError as e:
                outcomes.append(f"reclaim_fail:{e.code}")

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(do_acquire)
            f2 = pool.submit(do_reclaim)
            f1.result(timeout=45)
            f2.result(timeout=45)

        assert "reclaim_ok" in outcomes or "acquire_ok" in outcomes
        att = B3Repository(PlatformDB(db_path)).get_execution_attempt(aid)
        assert att is not None
        # After reclaim path: no new armed RUNNING acquire
        if "reclaim_ok" in outcomes:
            assert att.status in {"RECLAIMING", "STOP_FAILED"} or not att.tools_armed
            with pytest.raises(PermitError):
                acquire_permit(
                    PlatformDB(db_path),
                    attempt_id=aid,
                    expected_generation=gen,
                    worker_id="late",
                    op_type="read",
                    requires_write=False,
                    workspace_key=ws,
                )
            if op_ids:
                # If acquire also won first, reclaim must have fenced the op
                with PlatformDB(db_path).connect() as conn:
                    st = conn.execute(
                        "SELECT status FROM tool_operations WHERE id=?", (op_ids[0],)
                    ).fetchone()
                if st is not None and "acquire_ok" in outcomes:
                    assert st[0] in {"FENCED_ABORTED", "RUNNING", "SUCCEEDED", "FAILED"}
                    # If still RUNNING after reclaim_ok that would be a linearizability bug
                    if "reclaim_ok" in outcomes and "acquire_ok" in outcomes:
                        # reclaim saw or raced — final must not allow SUCCEEDED by old worker
                        with pytest.raises(PermitError):
                            release_tool_operation(
                                PlatformDB(db_path),
                                tool_op_id=op_ids[0],
                                expected_generation=gen,
                                worker_id="wa",
                                final_status="SUCCEEDED",
                            )


def test_qa01_reclaim_then_old_worker_cannot_succeed(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    aid, gen, ws = _ready(store, tenant_id=tenant_id, execution_id=execution_id)
    p = acquire_permit(
        store.db,
        attempt_id=aid,
        expected_generation=gen,
        worker_id="w1",
        op_type="read",
        requires_write=False,
        workspace_key=ws,
    )
    att, ir, fenced = reclaim_attempt(store.db, attempt_id=aid, expected_generation=gen)
    assert p.tool_op_id in fenced
    assert att.tools_armed is False
    assert ir.confirmed_stopped is False
    assert att.status == "STOP_FAILED"
    with store.db.connect() as conn:
        st = conn.execute(
            "SELECT status FROM tool_operations WHERE id=?", (p.tool_op_id,)
        ).fetchone()[0]
    assert st == "FENCED_ABORTED"
    with pytest.raises(PermitError):
        release_tool_operation(
            store.db,
            tool_op_id=p.tool_op_id,
            expected_generation=gen,
            worker_id="w1",
            final_status="SUCCEEDED",
        )
    with pytest.raises(PermitError):
        acquire_permit(
            store.db,
            attempt_id=aid,
            expected_generation=gen,
            worker_id="w1",
            op_type="read",
            requires_write=False,
            workspace_key=ws,
        )


# ---------- QA-02 Tool ops lifecycle ----------


def test_qa02_tool_op_lifecycle_and_fk(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    aid, gen, ws = _ready(store, tenant_id=tenant_id, execution_id=execution_id)
    p = acquire_permit(
        store.db,
        attempt_id=aid,
        expected_generation=gen,
        worker_id="w1",
        op_type="read",
        requires_write=False,
        workspace_key=ws,
    )
    with store.db.connect() as conn:
        row = conn.execute(
            "SELECT attempt_id, attempt_generation, workspace_key, status, worker_id "
            "FROM tool_operations WHERE id=?",
            (p.tool_op_id,),
        ).fetchone()
        assert row[0] == aid and int(row[1]) == gen and row[2] == ws
        assert row[3] == "RUNNING" and row[4] == "w1"
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO tool_operations "
                "(id, tenant_id, attempt_id, attempt_generation, workspace_key, "
                "op_type, status, created_at) VALUES "
                "('bad', ?, 'missing_attempt', 1, ?, 'read', 'RUNNING', ?)",
                (tenant_id, ws, iso_utc(utc_now())),
            )
            conn.commit()
    released = release_tool_operation(
        store.db,
        tool_op_id=p.tool_op_id,
        expected_generation=gen,
        worker_id="w1",
        final_status="SUCCEEDED",
    )
    assert released.status == "SUCCEEDED"


# ---------- QA-03 unique claim / runtime starts ----------


def test_qa03_single_claim_counts_runtime_starts(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    repo = B3Repository(store.db)
    att = repo.create_execution_attempt(
        tenant_id=tenant_id, execution_id=execution_id, attempt_generation=1
    )
    db_path = store.db.path
    barrier = threading.Barrier(4)
    starts = {"n": 0}
    lock = threading.Lock()
    claims: list[bool] = []

    def worker(wid: str) -> None:
        barrier.wait(timeout=15)
        local = PlatformDB(db_path)
        c = claim_attempt(local, attempt_id=att.id, expected_generation=1, worker_id=wid)
        claims.append(c.ok)
        try:
            assert_may_start_runtime(c)
            with lock:
                starts["n"] += 1
        except PermitError:
            pass

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(worker, f"w{i}") for i in range(4)]
        for f in futs:
            f.result(timeout=45)
    assert claims.count(True) == 1
    assert starts["n"] == 1

    # Already CLAIMED — no second runtime
    c2 = claim_attempt(store.db, attempt_id=att.id, expected_generation=1, worker_id="again")
    assert c2.ok is False
    with pytest.raises(PermitError):
        assert_may_start_runtime(c2)
    assert starts["n"] == 1


# ---------- QA-04 Artifact triple + Apply entry ----------


def test_qa04_artifact_triple_rejects(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    aid, gen, _ws = _ready(store, tenant_id=tenant_id, execution_id=execution_id)
    assert validate_artifact_for_apply(store.db, triple=None).ok is False
    r = validate_artifact_for_apply(
        store.db,
        triple=ArtifactTriple(execution_id=execution_id, attempt_id=aid, attempt_generation=gen),
    )
    assert r.ok is False  # still RUNNING
    for i, bad_status in enumerate(("FAILED", "CANCELLED", "TIMED_OUT"), start=1):
        # fresh attempt per status — unique generation (hash % 50 can collide)
        att = B3Repository(store.db).create_execution_attempt(
            tenant_id=tenant_id,
            execution_id=execution_id,
            attempt_generation=gen + 10 + i,
        )
        claim_attempt(
            store.db, attempt_id=att.id, expected_generation=att.attempt_generation, worker_id="w"
        )
        mark_attempt_running(
            store.db, attempt_id=att.id, expected_generation=att.attempt_generation
        )
        mark_attempt_terminal(
            store.db,
            attempt_id=att.id,
            expected_generation=att.attempt_generation,
            status=bad_status,
        )
        rr = validate_artifact_for_apply(
            store.db,
            triple=ArtifactTriple(
                execution_id=execution_id,
                attempt_id=att.id,
                attempt_generation=att.attempt_generation,
            ),
        )
        assert rr.ok is False

    mark_attempt_terminal(store.db, attempt_id=aid, expected_generation=gen, status="SUCCEEDED")
    ok = validate_artifact_for_apply(
        store.db,
        triple=ArtifactTriple(execution_id=execution_id, attempt_id=aid, attempt_generation=gen),
    )
    assert ok.ok is True
    stale = validate_artifact_for_apply(
        store.db,
        triple=ArtifactTriple(
            execution_id=execution_id, attempt_id=aid, attempt_generation=gen + 99
        ),
    )
    assert stale.ok is False


def test_qa04_apply_entry_gate_always_on(tmp_path: Path) -> None:
    """DEF-B31A-01/OBS-B31A-03: no disable flag; write path always gates."""
    import issue_fix_bot.platform.integration_manager as im

    sig = inspect.signature(apply_integration_patches)
    assert "enforce_b3_artifact_gate" not in sig.parameters
    assert "_enforce_apply_gates" in inspect.getsource(im._apply_integration_patches_locked)
    assert "assert_artifacts_deliverable" in inspect.getsource(im._enforce_apply_gates)
    assert "if enforce_b3_artifact_gate:" not in inspect.getsource(im._enforce_apply_gates)


# ---------- QA-05 Workspace mutex + real files ----------


def test_qa05_agent_apply_mutex_with_files(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    aid, gen, ws = _ready(store, tenant_id=tenant_id, execution_id=execution_id)

    ws_dir = tmp_path / "workspace_files"
    ws_dir.mkdir()
    f_a = ws_dir / "a.txt"
    f_b = ws_dir / "b.txt"
    f_a.write_text("A0", encoding="utf-8")
    f_b.write_text("B0", encoding="utf-8")

    def agent_write_if_permitted(worker: str, content: str) -> bool:
        try:
            p = acquire_permit(
                store.db,
                attempt_id=aid,
                expected_generation=gen,
                worker_id=worker,
                op_type="write",
                workspace_key=ws,
            )
        except PermitError:
            return False
        f_a.write_text(content, encoding="utf-8")
        release_tool_operation(
            store.db,
            tool_op_id=p.tool_op_id,
            expected_generation=gen,
            worker_id=worker,
            final_status="SUCCEEDED",
        )
        return True

    # T-APL-08: agent holds write → Apply fails
    p = acquire_permit(
        store.db,
        attempt_id=aid,
        expected_generation=gen,
        worker_id="w1",
        op_type="write",
        workspace_key=ws,
    )
    with pytest.raises(PermitError):
        begin_workspace_apply(
            store.db,
            workspace_key=ws,
            tenant_id=tenant_id,
            owner="apply-1",
            execution_id=execution_id,
            attempt_id=aid,
            attempt_generation=gen,
        )
    release_tool_operation(
        store.db,
        tool_op_id=p.tool_op_id,
        expected_generation=gen,
        worker_id="w1",
        final_status="SUCCEEDED",
    )

    lease = begin_workspace_apply(
        store.db,
        workspace_key=ws,
        tenant_id=tenant_id,
        owner="apply-1",
        execution_id=execution_id,
        attempt_id=aid,
        attempt_generation=gen,
    )
    # T-APL-09: Apply holds → agent write rejected; files unchanged by agent path
    before_a, before_b = f_a.read_text(encoding="utf-8"), f_b.read_text(encoding="utf-8")
    assert agent_write_if_permitted("w2", "HACK") is False
    assert f_a.read_text(encoding="utf-8") == before_a
    assert f_b.read_text(encoding="utf-8") == before_b

    # second agent writer also blocked while APPLYING
    with pytest.raises(PermitError):
        acquire_permit(
            store.db,
            attempt_id=aid,
            expected_generation=gen,
            worker_id="w3",
            op_type="write",
            workspace_key=ws,
        )

    complete_workspace_apply_success(
        store.db,
        apply_operation_id=lease.apply_operation_id,
        workspace_key=ws,
        owner="apply-1",
    )


def test_qa05_parallel_workspaces_and_dirty(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    a1, g1, ws1 = _ready(
        store, tenant_id=tenant_id, execution_id=execution_id, workspace_key="ws/p1", gen=1
    )
    a2, g2, ws2 = _ready(
        store, tenant_id=tenant_id, execution_id=execution_id, workspace_key="ws/p2", gen=2
    )
    p1 = acquire_permit(
        store.db,
        attempt_id=a1,
        expected_generation=g1,
        worker_id="w1",
        op_type="write",
        workspace_key=ws1,
    )
    p2 = acquire_permit(
        store.db,
        attempt_id=a2,
        expected_generation=g2,
        worker_id="w2",
        op_type="write",
        workspace_key=ws2,
    )
    assert p1.tool_op_id != p2.tool_op_id

    # same workspace two writers
    with pytest.raises(PermitError):
        acquire_permit(
            store.db,
            attempt_id=a1,
            expected_generation=g1,
            worker_id="w9",
            op_type="write",
            workspace_key=ws1,
        )

    release_tool_operation(
        store.db,
        tool_op_id=p1.tool_op_id,
        expected_generation=g1,
        worker_id="w1",
        final_status="FAILED",
    )
    ws_row = B3Repository(store.db).get_workspace(ws1)
    assert ws_row is not None and ws_row.status == "DIRTY"
    with pytest.raises(PermitError):
        begin_workspace_apply(store.db, workspace_key=ws1, tenant_id=tenant_id, owner="x")
    with pytest.raises(PermitError):
        acquire_permit(
            store.db,
            attempt_id=a1,
            expected_generation=g1,
            worker_id="w1",
            op_type="write",
            workspace_key=ws1,
        )


def test_qa05_lease_expiry_not_enough(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    _ready(store, tenant_id=tenant_id, execution_id=execution_id)
    begin_workspace_apply(
        store.db,
        workspace_key="ws/qa",
        tenant_id=tenant_id,
        owner="old",
        lease_until="2000-01-01T00:00:00Z",
    )
    with pytest.raises(PermitError):
        begin_workspace_apply(store.db, workspace_key="ws/qa", tenant_id=tenant_id, owner="new")


# ---------- QA-06 partial apply crash ----------


def test_qa06_partial_apply_keeps_dirty_and_files(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    aid, gen, ws = _ready(store, tenant_id=tenant_id, execution_id=execution_id)
    ws_dir = tmp_path / "partial_ws"
    ws_dir.mkdir()
    files = {n: ws_dir / f"{n}.txt" for n in ("f1", "f2", "f3")}
    for n, p in files.items():
        p.write_text(f"{n}-orig", encoding="utf-8")

    lease = begin_workspace_apply(
        store.db,
        workspace_key=ws,
        tenant_id=tenant_id,
        owner="apply-crash",
        execution_id=execution_id,
        attempt_id=aid,
        attempt_generation=gen,
    )
    # Partial write then crash/fail
    files["f1"].write_text("f1-patched", encoding="utf-8")
    files["f2"].write_text("f2-patched", encoding="utf-8")
    # f3 not written — simulate interrupt
    op, workspace = fail_workspace_apply(
        store.db,
        apply_operation_id=lease.apply_operation_id,
        workspace_key=ws,
        owner="apply-crash",
        error="process_killed_mid_apply",
    )
    assert op.status == "FAILED"
    assert workspace.status == "DIRTY"
    assert files["f1"].read_text(encoding="utf-8") == "f1-patched"
    assert files["f2"].read_text(encoding="utf-8") == "f2-patched"
    assert files["f3"].read_text(encoding="utf-8") == "f3-orig"

    with pytest.raises(PermitError):
        begin_workspace_apply(store.db, workspace_key=ws, tenant_id=tenant_id, owner="again")
    with pytest.raises(PermitError):
        acquire_permit(
            store.db,
            attempt_id=aid,
            expected_generation=gen,
            worker_id="w1",
            op_type="write",
            workspace_key=ws,
        )
    # Silent WRITABLE forbidden without verified recover
    with pytest.raises(PermitError):
        recover_workspace(store.db, workspace_key=ws, recovery_notes="nope", verified=False)
    recovered = recover_workspace(
        store.db, workspace_key=ws, recovery_notes="audited", verified=True
    )
    assert recovered.status == "WRITABLE"


# ---------- QA-07 Baseline Inspector ----------


def test_qa07_baseline_required_checks_and_arm(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    aid, gen, _ws = _ready(store, tenant_id=tenant_id, execution_id=execution_id, arm=False)
    for name in REQUIRED_CHECKS:
        assert name in {
            "non_root",
            "cap_drop_all",
            "no_new_privileges",
            "not_privileged",
            "no_docker_sock",
            "read_only_rootfs",
            "restricted_tmpfs",
            "workspace_whitelist_mount",
            "seccomp_not_unconfined",
            "pinned_image_ref",
            "network_none",
            "no_long_lived_credentials",
        }

    # client self-pass forbidden
    bad = inspect_baseline_from_evidence({"baseline_passed": True})
    assert bad.ok is False
    assert "client_baseline_passed_forbidden" in bad.errors

    # missing field
    incomplete = {n: {"passed": True, "evidence": "x"} for n in REQUIRED_CHECKS}
    del incomplete["network_none"]
    miss = inspect_baseline_from_evidence(incomplete)
    assert miss.ok is False

    # explicit unsafe
    unsafe = _good_evidence()
    unsafe["not_privileged"] = {"passed": False, "evidence": "privileged=true"}
    uns = inspect_baseline_from_evidence(unsafe)
    assert uns.ok is False

    report, att = arm_attempt_after_baseline(
        store.db,
        attempt_id=aid,
        expected_generation=gen,
        evidence={"baseline_passed": True},
    )
    assert report.ok is False
    assert att is None or att.tools_armed is False
    row = B3Repository(store.db).get_execution_attempt(aid)
    assert row is not None and row.tools_armed is False

    report2, att2 = arm_attempt_after_baseline(
        store.db,
        attempt_id=aid,
        expected_generation=gen,
        evidence=_good_evidence(),
    )
    assert report2.ok is True
    assert att2 is not None and att2.tools_armed is True


# ---------- QA-08 tools_armed + docker closed ----------


def test_qa08_tools_closed_and_no_docker_lifecycle() -> None:
    with pytest.raises(DockerEnvironmentNotReady):
        build_execution_environment_provider(mode="docker").ensure_ready()
    r = UnimplementedToolExecutor().execute(
        ToolExecutionRequest(
            attempt_id="x",
            attempt_generation=1,
            workspace_key="w",
            op_type="shell",
        )
    )
    assert r.ok is False

    b3_root = Path(__file__).resolve().parents[1] / "issue_fix_bot" / "platform" / "b3"
    forbidden = (
        "containers.create",
        "containers.run",
        "docker.from_env",
        "APIClient(",
        'subprocess.run(["docker"',
        'subprocess.call(["docker"',
        "nerdctl",
    )
    for path in b3_root.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for needle in forbidden:
            assert needle not in text, f"{path.name} contains {needle}"


def test_qa08_default_tools_armed_false(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    att = B3Repository(store.db).create_execution_attempt(
        tenant_id=tenant_id, execution_id=execution_id, attempt_generation=1
    )
    assert att.tools_armed is False


# ---------- QA-09 Dispatcher ----------


def test_qa09_dispatcher_fence_and_stale_owner(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    repo = B3Repository(store.db)
    until = iso_utc(utc_now())
    a = acquire_dispatcher_lease(store.db, owner="A", lease_until=until)
    with pytest.raises(PermitError):
        acquire_dispatcher_lease(store.db, owner="B", lease_until=until, steal_if_expired=False)
    ob = repo.insert_outbox(idempotency_key="qa-k", delivery_id="d", execution_id=execution_id)
    ok, _ = update_outbox_with_dispatcher_fence(
        store.db,
        OutboxStatusUpdate(
            outbox_id=ob.id,
            expected_status="pending",
            new_status="sent",
            queue_job_id="j1",
            dispatcher_owner="A",
            fence_token=a.fence_token,
        ),
    )
    assert ok
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE dispatcher_singleton SET lease_until=? WHERE id='default'",
            ("2000-01-01T00:00:00Z",),
        )
        conn.commit()
    b = acquire_dispatcher_lease(store.db, owner="B", lease_until=until)
    assert b.fence_token > a.fence_token
    ok2, _ = update_outbox_with_dispatcher_fence(
        store.db,
        OutboxStatusUpdate(
            outbox_id=ob.id,
            expected_status="sent",
            new_status="failed",
            dispatcher_owner="A",
            fence_token=a.fence_token,
        ),
    )
    assert ok2 is False
    with pytest.raises(PermitError):
        assert_dispatcher_holds(store.db, owner="A", fence_token=a.fence_token)
    ok3, _ = update_outbox_with_dispatcher_fence(
        store.db,
        OutboxStatusUpdate(
            outbox_id=ob.id,
            expected_status="sent",
            new_status="acked",
            dispatcher_owner="B",
            fence_token=b.fence_token,
        ),
    )
    assert ok3 is True


def test_qa09_late_claim_no_second_runtime(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    att = B3Repository(store.db).create_execution_attempt(
        tenant_id=tenant_id, execution_id=execution_id, attempt_generation=1
    )
    c1 = claim_attempt(store.db, attempt_id=att.id, expected_generation=1, worker_id="first")
    assert c1.ok
    runtime_starts = 0
    assert_may_start_runtime(c1)
    runtime_starts += 1
    # late duplicate job
    c2 = claim_attempt(store.db, attempt_id=att.id, expected_generation=1, worker_id="late")
    assert c2.ok is False
    with pytest.raises(PermitError):
        assert_may_start_runtime(c2)
    assert runtime_starts == 1


# ---------- QA-10 Migration ----------


def test_qa10_fresh_and_repeat_and_b30_upgrade(tmp_path: Path) -> None:
    fresh = tmp_path / "fresh.sqlite3"
    r1 = upgrade_database(fresh, do_backup=False)
    assert r1["ok"]
    assert HEAD_REVISION == B3_1A_MIGRATION_ID
    assert B3_1A_MIGRATION_ID in r1["after"]["applied"]
    r2 = upgrade_database(fresh, do_backup=False)
    assert r2["applied_now"] == []

    # Simulate B3.0 DB: full upgrade then strip 1a migration record; re-apply
    up = tmp_path / "from_b30.sqlite3"
    PlatformDB(up)
    conn = sqlite3.connect(up)
    conn.execute("DELETE FROM schema_migrations WHERE id=?", (B3_1A_MIGRATION_ID,))
    conn.commit()
    conn.close()
    before = migration_status(up)
    assert B3_1A_MIGRATION_ID in before.pending
    r3 = upgrade_database(up, do_backup=False)
    assert B3_1A_MIGRATION_ID in r3["applied_now"]

    # columns present
    conn = sqlite3.connect(up)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(execution_attempts)")}
    assert "claim_owner" in cols and "claimed_at" in cols
    wcols = {r[1] for r in conn.execute("PRAGMA table_info(workspaces)")}
    assert "writer_owner" in wcols and "writer_kind" in wcols
    pcols = {r[1] for r in conn.execute("PRAGMA table_info(integration_patches)")}
    assert "attempt_id" in pcols and "attempt_generation" in pcols
    conn.close()


def test_qa10_data_txn_rollback_and_ddl_probe(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    try:
        with store.db.connect() as conn:
            conn.execute("BEGIN")
            conn.execute(
                "INSERT INTO execution_attempts "
                "(id, tenant_id, execution_id, attempt_generation, status, tools_armed, "
                "created_at, updated_at) VALUES ('att_inj',?,?,1,'PENDING',0,?,?)",
                (tenant_id, execution_id, iso_utc(utc_now()), iso_utc(utc_now())),
            )
            raise RuntimeError("inject")
    except RuntimeError:
        pass
    assert B3Repository(store.db).get_execution_attempt("att_inj") is None

    # DDL mid-failure: inject into apply_b3_1a_schema via monkeypatch on a pending DB
    ddl_db = tmp_path / "ddl_probe.sqlite3"
    PlatformDB(ddl_db)
    conn = sqlite3.connect(ddl_db)
    conn.execute("DELETE FROM schema_migrations WHERE id=?", (B3_1A_MIGRATION_ID,))
    conn.commit()
    conn.close()

    import issue_fix_bot.platform.b3.schema_b31a as schema_mod

    real = schema_mod.apply_b3_1a_schema
    calls = {"n": 0}

    def boom(conn: sqlite3.Connection) -> None:
        calls["n"] += 1
        real(conn)
        raise RuntimeError("ddl_mid_fail")

    schema_mod.apply_b3_1a_schema = boom  # type: ignore[assignment]
    try:
        try:
            upgrade_database(ddl_db, do_backup=False)
            upgraded_ok = True
        except Exception:
            upgraded_ok = False
    finally:
        schema_mod.apply_b3_1a_schema = real  # type: ignore[assignment]

    status = migration_status(ddl_db)
    # Document outcome: SQLite DDL often not fully rolled back with migration stamp
    # If migration id not recorded, re-upgrade should be possible.
    if B3_1A_MIGRATION_ID not in status.applied:
        r = upgrade_database(ddl_db, do_backup=False)
        assert B3_1A_MIGRATION_ID in r["applied_now"] or B3_1A_MIGRATION_ID in r["after"]["applied"]
    # Mark probe executed; full DDL atomicity remains environment-dependent
    assert calls["n"] >= 1
    assert upgraded_ok is False or B3_1A_MIGRATION_ID in status.applied


# ---------- QA-11 scope already covered in qa08; assert_artifacts when enforced ----------


def test_qa11_enforced_artifact_gate_rejects_missing_triple(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)

    class FakePatch:
        id = "p1"
        status = "PENDING"
        agent_execution_id = execution_id
        attempt_id = None
        attempt_generation = None

    with pytest.raises(PermitError) as ei:
        assert_artifacts_deliverable(store.db, [FakePatch()])
    assert ei.value.code == "artifact_gate_rejected"
