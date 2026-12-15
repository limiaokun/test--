"""Agent B independent QA: DEF-B31A-02 audit + OBS-B31A-03 locked bypass.

Does not modify product code. Audit evidence from real Store/SQLite only.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import sqlite3
from pathlib import Path

import pytest

from issue_fix_bot.platform.artifacts import artifacts_root
from issue_fix_bot.platform.b3.claim import claim_attempt
from issue_fix_bot.platform.b3.permit import mark_attempt_running, mark_attempt_terminal
from issue_fix_bot.platform.b3.repository import B3Repository
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.integration_manager import (
    _apply_integration_patches_locked,
    _enforce_apply_gates,
    apply_integration_patches,
    integration_workspace_root,
)
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from tests._b3_delivery_fixtures import bind_succeeded_delivery_attempt

_MIN_PATCH = """diff --git a/feat.txt b/feat.txt
new file mode 100644
index 0000000..1111111
--- /dev/null
+++ b/feat.txt
@@ -0,0 +1 @@
+feature-line-A
"""

_SENSITIVE_NEEDLES = (
    "client_secret",
    "oauth",
    "session_secret",
    "ISSUE_FIX_BOT_SESSION",
    "feature-line-A",
    "diff --git",
)


def _boot(tmp: Path):
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / ".github").mkdir(parents=True, exist_ok=True)
    (tmp / ".github" / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\nqueue_enabled: true\n"
        "queue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "c",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "super-secret-oauth-s",
        "ISSUE_FIX_BOT_SESSION_SECRET": "reverify-def02-session-secret",
    }
    settings = load_platform_settings(repo_root=tmp, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 5202, "login": "ind02", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    return {"Cookie": cookie.split(";", 1)[0]}, user, tenant


def _bind(store, tenant_id: int) -> None:
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=5202,
        account_login="ind02",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=5202,
        full_name="ind02/demo",
        private=False,
        default_branch="main",
        enabled=True,
    )


def _seed_artifact(store, tmp: Path, task_id: str, raw: bytes) -> None:
    if store.get_task_by_id(task_id) is None:
        store.upsert_task(
            id=task_id,
            tenant_id=1,
            repository="ind02/demo",
            issue_number=1,
            issue_title="t",
            mode="fix",
            status="succeeded",
            queue_job_id=task_id,
            delivery_id=None,
            attempts=1,
            max_attempts=3,
            last_error=None,
            reason="fixture",
        )
    attempt = store.create_task_attempt(
        task_id=task_id, attempt_no=1, status="succeeded", finished=True
    )
    rel = f"{task_id}/changes.patch"
    path = artifacts_root(tmp) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    store.upsert_task_artifact(
        task_id=task_id,
        attempt_id=attempt.id,
        kind="patch",
        path=rel,
        content_type="text/x-diff; charset=utf-8",
        bytes_count=len(raw),
    )


def _tree_fp(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = str(p.relative_to(root)).replace("\\", "/")
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _approved_run(tmp: Path):
    settings, store, env = _boot(tmp)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind(store, tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    plan, _, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth change",
        goal="authentication",
        tasks=[
            {
                "title": "t",
                "affected_paths": ["feat.txt"],
                "suggested_role": "coder",
            }
        ],
        created_by=user.id,
    )
    assert decision is not None
    store.resolve_decision(
        tenant_id=tenant.id,
        decision_id=decision.id,
        outcome="APPROVED",
        decided_by=user.id,
    )
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="ind02",
        plan_id=plan.id,
        project_id=project.id,
        created_by=user.id,
    )
    exe = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp,
    )
    assert exe is not None and exe.status == 200
    task_id = json.loads(exe.body)["task"]["id"]
    ex = store.list_agent_executions(tenant.id, limit=5)[0]
    orch, _, _ = store.create_orchestration_run(
        tenant_id=tenant.id, plan_id=plan.id, created_by=user.id
    )
    run = store.create_integration_run(
        tenant_id=tenant.id,
        project_id=project.id,
        orchestration_run_id=orch.id,
        plan_id=plan.id,
        repository="ind02/demo",
        created_by=user.id,
    )
    return settings, store, env, headers, user, tenant, plan, run, ex, task_id


def _deny_audits_store(store, tenant_id: int, run_id: str):
    return [
        a
        for a in store.list_audit_logs(
            tenant_id=tenant_id, action="integration.apply.denied", limit=200
        )
        if a.resource_id == run_id
    ]


def _deny_audits_sqlite(db_path: Path, tenant_id: int, run_id: str) -> list[dict]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, action, resource_id, user_id, detail_json FROM audit_logs "
        "WHERE tenant_id=? AND action=? AND resource_id=? ORDER BY id",
        (tenant_id, "integration.apply.denied", run_id),
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        detail = json.loads(r["detail_json"] or "{}")
        out.append(
            {
                "id": r["id"],
                "action": r["action"],
                "resource_id": r["resource_id"],
                "user_id": r["user_id"],
                "detail": detail,
            }
        )
    return out


def _add_pending(
    store,
    *,
    tenant,
    run,
    ex,
    task_id,
    attempt_id=None,
    attempt_generation=None,
    execution_id=None,
):
    return store.add_integration_patch(
        tenant_id=tenant.id,
        integration_run_id=run.id,
        agent_execution_id=execution_id if execution_id is not None else ex.id,
        platform_task_id=task_id,
        role="coder",
        patch_ref=task_id,
        status="PENDING",
        attempt_id=attempt_id,
        attempt_generation=attempt_generation,
    )


def _assert_reject_invariants(
    store,
    tmp: Path,
    tenant,
    run,
    *,
    user_id: int | None,
    expected_attempt_status: str | None = None,
    expected_execution_id: str | None = None,
):
    ws = integration_workspace_root(tmp, run.id)
    assert "feat.txt" not in _tree_fp(ws)
    assert not (ws / "feat.txt").exists()

    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert patches
    assert all(p.status == "PENDING" for p in patches)
    assert all(p.status != "APPLIED" for p in patches)

    # Delivery: no successful published delivery from this reject
    # (draft may not exist; ensure no APPLIED-linked success path)
    # Attempt / execution unchanged toward apply
    if expected_execution_id:
        ex = store.get_agent_execution(
            tenant_id=tenant.id, execution_id=expected_execution_id
        )
        assert ex is not None

    denies_store = _deny_audits_store(store, tenant.id, run.id)
    denies_sql = _deny_audits_sqlite(store.db.path, tenant.id, run.id)
    assert len(denies_store) == 1
    assert len(denies_sql) == 1
    detail = denies_store[0].detail or {}
    assert detail.get("error_code") == "artifact_gate_rejected"
    assert detail.get("rejection_reason")
    assert detail.get("tenant_id") == tenant.id
    assert detail.get("integration_run_id") == run.id
    if user_id is not None:
        assert detail.get("actor_user_id") == user_id
        assert denies_store[0].user_id == user_id
    blob = json.dumps(detail, default=str)
    for needle in _SENSITIVE_NEEDLES:
        assert needle not in blob
    # success apply audit must not exist for this run
    success = [
        a
        for a in store.list_audit_logs(
            tenant_id=tenant.id, action="integration.apply", limit=50
        )
        if a.resource_id == run.id
    ]
    assert success == []


# ---------- DEF-B31A-02 ----------


def test_ind_def02_http_and_public_deny_audit(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path / "http")
    )
    _add_pending(store, tenant=tenant, run=run, ex=ex, task_id=task_id)
    _seed_artifact(store, tmp_path / "http", task_id, _MIN_PATCH.encode())
    ws = integration_workspace_root(tmp_path / "http", run.id)
    before = _tree_fp(ws)

    resp = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path / "http",
    )
    assert resp is not None and resp.status == 400
    body = json.loads(resp.body)
    assert body["error"] == "artifact_gate_rejected"
    assert body.get("applied") is False
    assert _tree_fp(ws) == before
    _assert_reject_invariants(
        store, tmp_path / "http", tenant, run, user_id=user.id, expected_execution_id=ex.id
    )

    # Public function path (separate run)
    settings2, store2, env2, headers2, user2, tenant2, plan2, run2, ex2, task2 = (
        _approved_run(tmp_path / "public")
    )
    _add_pending(store2, tenant=tenant2, run=run2, ex=ex2, task_id=task2)
    _seed_artifact(store2, tmp_path / "public", task2, _MIN_PATCH.encode())
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store2,
            tenant_id=tenant2.id,
            integration_run_id=run2.id,
            repo_root=tmp_path / "public",
            actor_user_id=user2.id,
        )
    _assert_reject_invariants(
        store2,
        tmp_path / "public",
        tenant2,
        run2,
        user_id=user2.id,
        expected_execution_id=ex2.id,
    )


def test_ind_def02_single_audit_no_duplicate(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    _add_pending(store, tenant=tenant, run=run, ex=ex, task_id=task_id)
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )
    assert len(_deny_audits_store(store, tenant.id, run.id)) == 1
    assert len(_deny_audits_sqlite(store.db.path, tenant.id, run.id)) == 1


def test_ind_def02_audit_failure_cannot_fake_success(tmp_path: Path, monkeypatch) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    _add_pending(store, tenant=tenant, run=run, ex=ex, task_id=task_id)
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())

    def boom(*args, **kwargs):
        raise RuntimeError("audit_db_down")

    monkeypatch.setattr(store, "insert_audit_log", boom)
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert all(p.status != "APPLIED" for p in patches)
    assert not (integration_workspace_root(tmp_path, run.id) / "feat.txt").exists()


# ---------- OBS-B31A-03 ----------


def test_ind_obs03_locked_path_runtime_reject(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    _add_pending(store, tenant=tenant, run=run, ex=ex, task_id=task_id)
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    # Static supplement
    locked_src = inspect.getsource(_apply_integration_patches_locked)
    assert "_enforce_apply_gates" in locked_src
    assert "_enforce_apply_gates" in inspect.getsource(
        apply_integration_patches.__wrapped__
        if hasattr(apply_integration_patches, "__wrapped__")
        else apply_integration_patches
    ) or "_apply_integration_patches_locked" in inspect.getsource(
        apply_integration_patches
    )

    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        _apply_integration_patches_locked(
            store,
            tenant_id=tenant.id,
            run=run,
            repo_root=tmp_path,
            actor_user_id=user.id,
            preview=False,
        )
    _assert_reject_invariants(
        store, tmp_path, tenant, run, user_id=user.id, expected_execution_id=ex.id
    )


def test_ind_obs03_locked_still_requires_b2_policy(tmp_path: Path) -> None:
    """Valid triple but cancelled decision → policy deny on locked path; no APPLIED."""
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    aid, gen = bind_succeeded_delivery_attempt(
        store, tenant_id=tenant.id, execution_id=ex.id
    )
    _add_pending(
        store,
        tenant=tenant,
        run=run,
        ex=ex,
        task_id=task_id,
        attempt_id=aid,
        attempt_generation=gen,
    )
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    decisions = store.list_decisions(tenant_id=tenant.id, plan_id=plan.id, limit=10)
    assert decisions
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decisions[0].id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='CANCELLED' WHERE id=?", (plan.id,)
        )
        conn.commit()

    with pytest.raises(ValueError) as ei:
        _apply_integration_patches_locked(
            store,
            tenant_id=tenant.id,
            run=run,
            repo_root=tmp_path,
            actor_user_id=user.id,
            preview=False,
        )
    code = str(ei.value)
    assert code != "artifact_gate_rejected"
    assert code in {
        "decision_revoked",
        "policy_denied",
        "approval_required",
        "plan_not_executable",
        "decision_stale_plan_version",
    }
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert all(p.status != "APPLIED" for p in patches)
    assert not (integration_workspace_root(tmp_path, run.id) / "feat.txt").exists()


# ---------- Reverse matrix ----------


@pytest.mark.parametrize(
    "scenario",
    [
        "missing_execution_id",
        "missing_attempt_id",
        "missing_generation",
        "execution_mismatch",
        "wrong_generation",
        "stale_generation",
        "running",
        "failed",
        "cancelled",
        "timed_out",
        "stop_failed",
        "reclaiming",
    ],
)
def test_ind_matrix_reject_scenarios(tmp_path: Path, scenario: str) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    ws = integration_workspace_root(tmp_path, run.id)
    before = _tree_fp(ws)

    if scenario == "missing_execution_id":
        # Patch row always has agent_execution_id in API; simulate empty via raw SQL after insert
        patch = _add_pending(store, tenant=tenant, run=run, ex=ex, task_id=task_id)
        with store.db.connect() as conn:
            conn.execute(
                "UPDATE integration_patches SET agent_execution_id='' WHERE id=?",
                (patch.id,),
            )
            conn.commit()
    elif scenario == "missing_attempt_id":
        _add_pending(
            store, tenant=tenant, run=run, ex=ex, task_id=task_id, attempt_generation=1
        )
    elif scenario == "missing_generation":
        aid, _ = bind_succeeded_delivery_attempt(
            store, tenant_id=tenant.id, execution_id=ex.id
        )
        _add_pending(
            store, tenant=tenant, run=run, ex=ex, task_id=task_id, attempt_id=aid
        )
    elif scenario == "execution_mismatch":
        other = store.create_agent_execution(
            tenant_id=tenant.id,
            agent_instance_id=store.list_agent_instances(tenant.id, limit=5)[0].id,
            repository="ind02/demo",
            mode="fix",
            status="SUCCEEDED",
            created_by=user.id,
        )
        aid, gen = bind_succeeded_delivery_attempt(
            store, tenant_id=tenant.id, execution_id=other.id
        )
        _add_pending(
            store,
            tenant=tenant,
            run=run,
            ex=ex,
            task_id=task_id,
            attempt_id=aid,
            attempt_generation=gen,
        )
    elif scenario == "wrong_generation":
        aid, gen = bind_succeeded_delivery_attempt(
            store, tenant_id=tenant.id, execution_id=ex.id
        )
        _add_pending(
            store,
            tenant=tenant,
            run=run,
            ex=ex,
            task_id=task_id,
            attempt_id=aid,
            attempt_generation=gen + 77,
        )
    elif scenario == "stale_generation":
        old_id, old_gen = bind_succeeded_delivery_attempt(
            store, tenant_id=tenant.id, execution_id=ex.id, generation=1
        )
        bind_succeeded_delivery_attempt(
            store, tenant_id=tenant.id, execution_id=ex.id, generation=2
        )
        _add_pending(
            store,
            tenant=tenant,
            run=run,
            ex=ex,
            task_id=task_id,
            attempt_id=old_id,
            attempt_generation=old_gen,
        )
    else:
        status_map = {
            "running": None,
            "failed": "FAILED",
            "cancelled": "CANCELLED",
            "timed_out": "TIMED_OUT",
            "stop_failed": "STOP_FAILED",
            "reclaiming": "RECLAIMING",
        }
        repo = B3Repository(store.db)
        ws_key = f"ws/ind02/{ex.id}/{scenario}"
        repo.upsert_workspace(workspace_key=ws_key, tenant_id=tenant.id)
        att = repo.create_execution_attempt(
            tenant_id=tenant.id,
            execution_id=ex.id,
            attempt_generation=1,
            workspace_key=ws_key,
        )
        claim_attempt(
            store.db, attempt_id=att.id, expected_generation=1, worker_id="w"
        )
        mark_attempt_running(store.db, attempt_id=att.id, expected_generation=1)
        terminal = status_map[scenario]
        if terminal in {"FAILED", "CANCELLED", "TIMED_OUT", "STOP_FAILED"}:
            mark_attempt_terminal(
                store.db,
                attempt_id=att.id,
                expected_generation=1,
                status=terminal,
            )
        elif terminal == "RECLAIMING":
            with store.db.connect() as conn:
                conn.execute(
                    "UPDATE execution_attempts SET status='RECLAIMING', tools_armed=0 "
                    "WHERE id=?",
                    (att.id,),
                )
                conn.commit()
        _add_pending(
            store,
            tenant=tenant,
            run=run,
            ex=ex,
            task_id=task_id,
            attempt_id=att.id,
            attempt_generation=1,
        )

    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )
    assert _tree_fp(ws) == before or "feat.txt" not in _tree_fp(ws)
    _assert_reject_invariants(
        store, tmp_path, tenant, run, user_id=user.id, expected_execution_id=ex.id
    )


def test_ind_matrix_valid_succeeded_applies(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    aid, gen = bind_succeeded_delivery_attempt(
        store, tenant_id=tenant.id, execution_id=ex.id
    )
    _add_pending(
        store,
        tenant=tenant,
        run=run,
        ex=ex,
        task_id=task_id,
        attempt_id=aid,
        attempt_generation=gen,
    )
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    result = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    assert result.applied
    feat = integration_workspace_root(tmp_path, run.id) / "feat.txt"
    assert feat.is_file()
    assert feat.read_text(encoding="utf-8").startswith("feature-line-A")
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert any(p.status == "APPLIED" for p in patches)
    assert _deny_audits_store(store, tenant.id, run.id) == []
    att = B3Repository(store.db).get_execution_attempt(aid)
    assert att is not None and att.status == "SUCCEEDED"


# ---------- DEF-B31A-01 regression ----------


def test_ind_def01_still_no_bypass_param() -> None:
    sig = inspect.signature(apply_integration_patches)
    assert "enforce_b3_artifact_gate" not in sig.parameters
    src = inspect.getsource(apply_integration_patches) + inspect.getsource(
        _apply_integration_patches_locked
    ) + inspect.getsource(_enforce_apply_gates)
    assert "enforce_b3_artifact_gate" not in src
    assert "assert_artifacts_deliverable" in inspect.getsource(_enforce_apply_gates)
    assert "assert_patch_apply_allowed" in inspect.getsource(_enforce_apply_gates)
