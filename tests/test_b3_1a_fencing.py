"""B3.1a batch1–3: Permit, claim, workspace mutex, baseline, dispatcher (no Docker tools)."""

from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from issue_fix_bot.platform.b3.artifact_gate import (
    ArtifactTriple,
    validate_artifact_for_apply,
)
from issue_fix_bot.platform.b3.baseline import (
    arm_attempt_after_baseline,
    inspect_baseline_from_evidence,
)
from issue_fix_bot.platform.b3.claim import assert_may_start_runtime, claim_attempt
from issue_fix_bot.platform.b3.contracts import OutboxStatusUpdate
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
from issue_fix_bot.platform.b3.repository import B3Repository
from issue_fix_bot.platform.b3.schema_b31a import B3_1A_MIGRATION_ID
from issue_fix_bot.platform.b3.workspace_coord import (
    begin_workspace_apply,
    complete_workspace_apply_success,
    fail_workspace_apply,
    recover_workspace,
)
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.migrate import HEAD_REVISION, migration_status, upgrade_database
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.timeutil import iso_utc, utc_now


def _store(tmp_path: Path) -> PlatformStore:
    return PlatformStore(PlatformDB(tmp_path / "platform.sqlite3"))


def _seed(store: PlatformStore) -> tuple[int, str, B3Repository]:
    user = store.upsert_user_from_github(
        {"id": 92001, "login": "b31a", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    tmpl, ver = store.create_agent_template(
        tenant_id=tenant.id,
        slug="b31a",
        name="B31A",
        role="coder",
        capabilities=["code"],
        created_by=user.id,
    )
    inst = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tmpl.id,
        template_version_id=ver.id,
        name="a",
        created_by=user.id,
    )
    exe = store.create_agent_execution(
        tenant_id=tenant.id,
        agent_instance_id=inst.id,
        repository="acme/demo",
        created_by=user.id,
    )
    return tenant.id, exe.id, B3Repository(store.db)


def _ready_attempt(
    store: PlatformStore,
    *,
    tenant_id: int,
    execution_id: str,
    workspace_key: str = "ws/demo",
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
    claim = claim_attempt(
        store.db, attempt_id=att.id, expected_generation=gen, worker_id="w1"
    )
    assert claim.ok
    mark_attempt_running(store.db, attempt_id=att.id, expected_generation=gen)
    if arm:
        set_tools_armed(
            store.db, attempt_id=att.id, expected_generation=gen, armed=True
        )
    return att.id, gen, workspace_key


def _good_baseline_evidence() -> dict:
    return {name: {"passed": True, "evidence": "ok"} for name in (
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
    )}


# --- Migration ---


def test_b31a_migration_head(tmp_path: Path) -> None:
    db_path = tmp_path / "platform.sqlite3"
    result = upgrade_database(db_path, do_backup=False)
    assert result["ok"]
    assert HEAD_REVISION == B3_1A_MIGRATION_ID
    assert B3_1A_MIGRATION_ID in result["after"]["applied"]
    again = upgrade_database(db_path, do_backup=False)
    assert again["applied_now"] == []


def test_b31a_upgrade_from_b30(tmp_path: Path) -> None:
    db_path = tmp_path / "up.sqlite3"
    PlatformDB(db_path)
    conn = sqlite3.connect(db_path)
    # Strip 1a columns / ledger to simulate B3.0-only
    for col_sql in ():
        pass
    conn.execute("DELETE FROM schema_migrations WHERE id=?", (B3_1A_MIGRATION_ID,))
    # Drop added columns is hard in SQLite — just re-run migration idempotently after delete
    conn.commit()
    conn.close()
    before = migration_status(db_path)
    assert B3_1A_MIGRATION_ID in before.pending
    result = upgrade_database(db_path, do_backup=False)
    assert B3_1A_MIGRATION_ID in result["applied_now"]


def test_migration_mid_failure_rollback_data_txn(tmp_path: Path) -> None:
    """Data-txn rollback PASSED; DDL mid-failure rollback remains NOT_RUN on SQLite."""
    store = _store(tmp_path)
    tenant_id, execution_id, repo = _seed(store)
    try:
        with store.db.connect() as conn:
            conn.execute("BEGIN")
            conn.execute(
                "INSERT INTO execution_attempts "
                "(id, tenant_id, execution_id, attempt_generation, status, tools_armed, "
                "created_at, updated_at) VALUES ('att_x',?,?,1,'PENDING',0,?,?)",
                (tenant_id, execution_id, iso_utc(utc_now()), iso_utc(utc_now())),
            )
            raise RuntimeError("inject")
    except RuntimeError:
        pass
    assert repo.get_execution_attempt("att_x") is None
    # Document: full DDL migration mid-failure rollback = NOT_RUN


# --- Permit / Claim ---


def test_t_per_01_acquire_same_transaction(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, _ = _seed(store)
    aid, gen, ws = _ready_attempt(store, tenant_id=tenant_id, execution_id=execution_id)
    permit = acquire_permit(
        store.db,
        attempt_id=aid,
        expected_generation=gen,
        worker_id="w1",
        op_type="write",
        workspace_key=ws,
    )
    assert permit.tool_op_id
    ws_row = B3Repository(store.db).get_workspace(ws)
    assert ws_row is not None and ws_row.status == "AGENT_WRITING"


def test_tools_armed_false_rejects(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, _ = _seed(store)
    aid, gen, ws = _ready_attempt(
        store, tenant_id=tenant_id, execution_id=execution_id, arm=False
    )
    with pytest.raises(PermitError) as ei:
        acquire_permit(
            store.db,
            attempt_id=aid,
            expected_generation=gen,
            worker_id="w1",
            op_type="read",
            workspace_key=ws,
            requires_write=False,
        )
    assert ei.value.code == "tools_not_armed"


def test_wrong_generation_rejects(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, _ = _seed(store)
    aid, gen, ws = _ready_attempt(store, tenant_id=tenant_id, execution_id=execution_id)
    with pytest.raises(PermitError) as ei:
        acquire_permit(
            store.db,
            attempt_id=aid,
            expected_generation=gen + 1,
            worker_id="w1",
            op_type="read",
            requires_write=False,
            workspace_key=ws,
        )
    assert ei.value.code == "generation_mismatch"


def test_t_per_03_acquire_reclaim_concurrency(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, _ = _seed(store)
    aid, gen, ws = _ready_attempt(store, tenant_id=tenant_id, execution_id=execution_id)
    db_path = store.db.path
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def do_acquire() -> None:
        barrier.wait(timeout=10)
        local = PlatformDB(db_path)
        try:
            acquire_permit(
                local,
                attempt_id=aid,
                expected_generation=gen,
                worker_id="wa",
                op_type="read",
                requires_write=False,
                workspace_key=ws,
            )
            outcomes.append("acquire_ok")
        except PermitError as e:
            outcomes.append(f"acquire_fail:{e.code}")

    def do_reclaim() -> None:
        barrier.wait(timeout=10)
        local = PlatformDB(db_path)
        try:
            reclaim_attempt(local, attempt_id=aid, expected_generation=gen)
            outcomes.append("reclaim_ok")
        except PermitError as e:
            outcomes.append(f"reclaim_fail:{e.code}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(do_acquire)
        f2 = pool.submit(do_reclaim)
        f1.result(timeout=30)
        f2.result(timeout=30)

    # At most one full success path that leaves tools armed; reclaim wins or acquire then reclaim
    assert any(x.startswith("reclaim_ok") or x.startswith("acquire_ok") for x in outcomes)
    # After both finish, tools must not stay freely acquirable as RUNNING+armed
    att = B3Repository(PlatformDB(db_path)).get_execution_attempt(aid)
    assert att is not None
    assert att.status in {"RECLAIMING", "STOP_FAILED"} or not att.tools_armed


def test_t_per_02_reclaim_fences_ops(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, repo = _seed(store)
    aid, gen, ws = _ready_attempt(store, tenant_id=tenant_id, execution_id=execution_id)
    p = acquire_permit(
        store.db,
        attempt_id=aid,
        expected_generation=gen,
        worker_id="w1",
        op_type="read",
        requires_write=False,
        workspace_key=ws,
    )
    att, ir, fenced = reclaim_attempt(
        store.db, attempt_id=aid, expected_generation=gen
    )
    assert p.tool_op_id in fenced
    assert att.tools_armed is False
    assert att.status == "STOP_FAILED"  # unimplemented interrupt → not confirmed
    assert ir.confirmed_stopped is False
    with pytest.raises(PermitError):
        release_tool_operation(
            store.db,
            tool_op_id=p.tool_op_id,
            expected_generation=gen,
            worker_id="w1",
            final_status="SUCCEEDED",
        )


def test_t_que_04_duplicate_claim(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, repo = _seed(store)
    att = repo.create_execution_attempt(
        tenant_id=tenant_id, execution_id=execution_id, attempt_generation=1
    )
    c1 = claim_attempt(
        store.db, attempt_id=att.id, expected_generation=1, worker_id="w1"
    )
    c2 = claim_attempt(
        store.db, attempt_id=att.id, expected_generation=1, worker_id="w2"
    )
    assert c1.ok is True
    assert c2.ok is False
    with pytest.raises(PermitError):
        assert_may_start_runtime(c2)


# --- Workspace / Apply ---


def test_t_apl_08_09_agent_apply_mutex(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, _ = _seed(store)
    aid, gen, ws = _ready_attempt(store, tenant_id=tenant_id, execution_id=execution_id)
    acquire_permit(
        store.db,
        attempt_id=aid,
        expected_generation=gen,
        worker_id="w1",
        op_type="write",
        workspace_key=ws,
    )
    # T-APL-08 Apply while agent writing
    with pytest.raises(PermitError) as ei:
        begin_workspace_apply(
            store.db,
            workspace_key=ws,
            tenant_id=tenant_id,
            owner="apply-1",
            execution_id=execution_id,
            attempt_id=aid,
            attempt_generation=gen,
        )
    assert ei.value.code in {"workspace_not_writable", "workspace_busy", "apply_cas_failed"}

    # Finish agent write success → WRITABLE
    # Need to release the op
    ops = []
    with store.db.connect() as conn:
        rows = conn.execute(
            "SELECT id FROM tool_operations WHERE attempt_id=?", (aid,)
        ).fetchall()
        ops = [r[0] for r in rows]
    release_tool_operation(
        store.db,
        tool_op_id=ops[0],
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
    # T-APL-09 Agent write while APPLYING
    with pytest.raises(PermitError):
        acquire_permit(
            store.db,
            attempt_id=aid,
            expected_generation=gen,
            worker_id="w2",
            op_type="write",
            workspace_key=ws,
        )
    complete_workspace_apply_success(
        store.db,
        apply_operation_id=lease.apply_operation_id,
        workspace_key=ws,
        owner="apply-1",
    )


def test_t_apl_02_fail_keeps_dirty(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, repo = _seed(store)
    aid, gen, ws = _ready_attempt(store, tenant_id=tenant_id, execution_id=execution_id)
    lease = begin_workspace_apply(
        store.db,
        workspace_key=ws,
        tenant_id=tenant_id,
        owner="apply-1",
        execution_id=execution_id,
        attempt_id=aid,
        attempt_generation=gen,
    )
    op, workspace = fail_workspace_apply(
        store.db,
        apply_operation_id=lease.apply_operation_id,
        workspace_key=ws,
        owner="apply-1",
        error="partial",
    )
    assert op.status == "FAILED"
    assert workspace.status == "DIRTY"
    with pytest.raises(PermitError):
        begin_workspace_apply(
            store.db,
            workspace_key=ws,
            tenant_id=tenant_id,
            owner="apply-2",
        )
    recovered = recover_workspace(
        store.db, workspace_key=ws, recovery_notes="manual", verified=True
    )
    assert recovered.status == "WRITABLE"


def test_t_apl_04_two_apply_race(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, _ = _seed(store)
    _ready_attempt(store, tenant_id=tenant_id, execution_id=execution_id)
    db_path = store.db.path
    results: list[str] = []
    barrier = threading.Barrier(2)

    def race(owner: str) -> None:
        barrier.wait(timeout=10)
        local = PlatformDB(db_path)
        try:
            begin_workspace_apply(
                local,
                workspace_key="ws/demo",
                tenant_id=tenant_id,
                owner=owner,
            )
            results.append("ok")
        except PermitError:
            results.append("fail")

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(race, "a")
        f2 = pool.submit(race, "b")
        f1.result(timeout=30)
        f2.result(timeout=30)
    assert results.count("ok") == 1
    assert results.count("fail") == 1


def test_t_apl_05_lease_expiry_not_enough(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, repo = _seed(store)
    aid, gen, ws = _ready_attempt(store, tenant_id=tenant_id, execution_id=execution_id)
    lease = begin_workspace_apply(
        store.db,
        workspace_key=ws,
        tenant_id=tenant_id,
        owner="old",
        lease_until="2000-01-01T00:00:00Z",
    )
    # Expired lease_until must not allow steal
    with pytest.raises(PermitError):
        begin_workspace_apply(
            store.db,
            workspace_key=ws,
            tenant_id=tenant_id,
            owner="new",
        )
    assert lease.apply_operation_id


def test_t_apl_06_partial_crash_isolation(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, _ = _seed(store)
    aid, gen, ws = _ready_attempt(store, tenant_id=tenant_id, execution_id=execution_id)
    p = acquire_permit(
        store.db,
        attempt_id=aid,
        expected_generation=gen,
        worker_id="w1",
        op_type="write",
        workspace_key=ws,
    )
    # Simulate crash: release as FAILED → DIRTY
    release_tool_operation(
        store.db,
        tool_op_id=p.tool_op_id,
        expected_generation=gen,
        worker_id="w1",
        final_status="FAILED",
    )
    ws_row = B3Repository(store.db).get_workspace(ws)
    assert ws_row is not None and ws_row.status == "DIRTY"


# --- Artifact ---


def test_t_art_01_02_artifact_gate(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, _ = _seed(store)
    aid, gen, _ws = _ready_attempt(store, tenant_id=tenant_id, execution_id=execution_id)
    # Missing triple
    r = validate_artifact_for_apply(store.db, triple=None)
    assert r.ok is False and r.error == "missing_artifact_triple"
    # Wrong gen / not succeeded
    r2 = validate_artifact_for_apply(
        store.db,
        triple=ArtifactTriple(
            execution_id=execution_id, attempt_id=aid, attempt_generation=gen
        ),
    )
    assert r2.ok is False
    mark_attempt_terminal(
        store.db, attempt_id=aid, expected_generation=gen, status="SUCCEEDED"
    )
    r3 = validate_artifact_for_apply(
        store.db,
        triple=ArtifactTriple(
            execution_id=execution_id, attempt_id=aid, attempt_generation=gen
        ),
    )
    assert r3.ok is True
    r4 = validate_artifact_for_apply(
        store.db,
        triple=ArtifactTriple(
            execution_id=execution_id, attempt_id=aid, attempt_generation=gen + 9
        ),
    )
    assert r4.ok is False


# --- Baseline ---


def test_t_base_01_02_baseline_gate(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, _ = _seed(store)
    aid, gen, _ws = _ready_attempt(
        store, tenant_id=tenant_id, execution_id=execution_id, arm=False
    )
    audits: list[dict] = []

    def auditor(**kwargs):
        audits.append(kwargs)

    bad = inspect_baseline_from_evidence({"baseline_passed": True})
    assert bad.ok is False
    report, _ = arm_attempt_after_baseline(
        store.db,
        attempt_id=aid,
        expected_generation=gen,
        evidence={"baseline_passed": True},
        auditor=auditor,
    )
    assert report.ok is False
    with pytest.raises(PermitError):
        acquire_permit(
            store.db,
            attempt_id=aid,
            expected_generation=gen,
            worker_id="w1",
            op_type="read",
            requires_write=False,
        )
    report2, att = arm_attempt_after_baseline(
        store.db,
        attempt_id=aid,
        expected_generation=gen,
        evidence=_good_baseline_evidence(),
        auditor=auditor,
    )
    assert report2.ok is True
    assert att is not None and att.tools_armed is True
    assert any(a.get("tools_armed") is True for a in audits)


# --- Dispatcher ---


def test_t_dsp_01_02_03_dispatcher(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id, repo = _seed(store)
    until = iso_utc(utc_now())
    a = acquire_dispatcher_lease(store.db, owner="A", lease_until=until)
    with pytest.raises(PermitError):
        acquire_dispatcher_lease(store.db, owner="B", lease_until=until, steal_if_expired=False)
    assert_dispatcher_holds(store.db, owner="A", fence_token=a.fence_token)
    ob = repo.insert_outbox(
        idempotency_key="k",
        delivery_id="d",
        execution_id=execution_id,
    )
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
    # B gets new token after steal with expired lease
    past = "2000-01-01T00:00:00Z"
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE dispatcher_singleton SET lease_until=? WHERE id='default'", (past,)
        )
        conn.commit()
    b = acquire_dispatcher_lease(store.db, owner="B", lease_until=until)
    assert b.fence_token > a.fence_token
    # T-DSP-02/03 stale A cannot update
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


def test_no_real_docker_tools_still_closed() -> None:
    from issue_fix_bot.platform.b3.provider import build_execution_environment_provider
    from issue_fix_bot.platform.b3.provider import DockerEnvironmentNotReady
    from issue_fix_bot.platform.b3.contracts import (
        ToolExecutionRequest,
        UnimplementedToolExecutor,
    )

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
