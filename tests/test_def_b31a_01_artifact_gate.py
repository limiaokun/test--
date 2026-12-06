"""DEF-B31A-01: formal Apply must unconditionally enforce Artifact triple gate.

Covers apply_integration_patches (product entry) — not gate-only unit probes.
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest

from issue_fix_bot.platform.artifacts import artifacts_root
from issue_fix_bot.platform.b3.claim import claim_attempt
from issue_fix_bot.platform.b3.permit import mark_attempt_running, mark_attempt_terminal
from issue_fix_bot.platform.b3.repository import B3Repository
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.integration_manager import apply_integration_patches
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


def _boot(tmp: Path):
    (tmp / ".github").mkdir(exist_ok=True)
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
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "s",
        "ISSUE_FIX_BOT_SESSION_SECRET": "def-b31a-01-secret",
    }
    settings = load_platform_settings(repo_root=tmp, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 3101, "login": "defb31a", "name": None, "avatar_url": None}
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
        installation_id=3101,
        account_login="defb31a",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=3101,
        full_name="defb31a/demo",
        private=False,
        default_branch="main",
        enabled=True,
    )


def _seed_artifact(store, tmp: Path, task_id: str, raw: bytes) -> None:
    if store.get_task_by_id(task_id) is None:
        store.upsert_task(
            id=task_id,
            tenant_id=1,
            repository="defb31a/demo",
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


def _approved_run(tmp: Path):
    """Plan + approved decision + integration run + execution (no patch yet)."""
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
        name="defb31a",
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
        repository="defb31a/demo",
        created_by=user.id,
    )
    return settings, store, env, headers, user, tenant, plan, run, ex, task_id


def test_formal_apply_has_no_gate_disable_parameter() -> None:
    from issue_fix_bot.platform import integration_manager as im

    sig = inspect.signature(apply_integration_patches)
    assert "enforce_b3_artifact_gate" not in sig.parameters
    # Gate lives on the write path (locked + _enforce_apply_gates), not a disable flag.
    assert "_enforce_apply_gates" in inspect.getsource(im._apply_integration_patches_locked)
    assert "assert_artifacts_deliverable" in inspect.getsource(im._enforce_apply_gates)
    assert "if enforce_b3_artifact_gate" not in inspect.getsource(im._enforce_apply_gates)


def test_formal_apply_rejects_missing_triple(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    store.add_integration_patch(
        tenant_id=tenant.id,
        integration_run_id=run.id,
        agent_execution_id=ex.id,
        platform_task_id=task_id,
        role="coder",
        patch_ref=task_id,
        status="PENDING",
        # intentionally omit attempt_id / attempt_generation
    )
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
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
    assert all(p.status == "PENDING" for p in patches)


def test_formal_apply_rejects_non_succeeded_attempt(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    repo = B3Repository(store.db)
    ws = f"ws/def/{ex.id}"
    repo.upsert_workspace(workspace_key=ws, tenant_id=tenant.id)
    att = repo.create_execution_attempt(
        tenant_id=tenant.id,
        execution_id=ex.id,
        attempt_generation=1,
        workspace_key=ws,
    )
    claim_attempt(
        store.db, attempt_id=att.id, expected_generation=1, worker_id="w"
    )
    mark_attempt_running(store.db, attempt_id=att.id, expected_generation=1)
    mark_attempt_terminal(
        store.db,
        attempt_id=att.id,
        expected_generation=1,
        status="FAILED",
    )
    store.add_integration_patch(
        tenant_id=tenant.id,
        integration_run_id=run.id,
        agent_execution_id=ex.id,
        platform_task_id=task_id,
        role="coder",
        patch_ref=task_id,
        status="PENDING",
        attempt_id=att.id,
        attempt_generation=1,
    )
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )


def test_formal_apply_rejects_execution_mismatch(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    other = store.create_agent_execution(
        tenant_id=tenant.id,
        agent_instance_id=store.list_agent_instances(tenant.id, limit=5)[0].id,
        platform_task_id=None,
        repository="defb31a/demo",
        mode="fix",
        status="SUCCEEDED",
        created_by=user.id,
    )
    aid, gen = bind_succeeded_delivery_attempt(
        store, tenant_id=tenant.id, execution_id=other.id
    )
    # Patch claims ex.id but triple points at other's attempt
    store.add_integration_patch(
        tenant_id=tenant.id,
        integration_run_id=run.id,
        agent_execution_id=ex.id,
        platform_task_id=task_id,
        role="coder",
        patch_ref=task_id,
        status="PENDING",
        attempt_id=aid,
        attempt_generation=gen,
    )
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )


def test_formal_apply_rejects_stale_generation(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    old_id, old_gen = bind_succeeded_delivery_attempt(
        store, tenant_id=tenant.id, execution_id=ex.id, generation=1
    )
    bind_succeeded_delivery_attempt(
        store, tenant_id=tenant.id, execution_id=ex.id, generation=2
    )
    store.add_integration_patch(
        tenant_id=tenant.id,
        integration_run_id=run.id,
        agent_execution_id=ex.id,
        platform_task_id=task_id,
        role="coder",
        patch_ref=task_id,
        status="PENDING",
        attempt_id=old_id,
        attempt_generation=old_gen,
    )
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )


def test_formal_apply_rejects_wrong_generation_on_patch(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    aid, gen = bind_succeeded_delivery_attempt(
        store, tenant_id=tenant.id, execution_id=ex.id
    )
    store.add_integration_patch(
        tenant_id=tenant.id,
        integration_run_id=run.id,
        agent_execution_id=ex.id,
        platform_task_id=task_id,
        role="coder",
        patch_ref=task_id,
        status="PENDING",
        attempt_id=aid,
        attempt_generation=gen + 99,
    )
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )


def test_formal_apply_accepts_valid_triple(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    aid, gen = bind_succeeded_delivery_attempt(
        store, tenant_id=tenant.id, execution_id=ex.id
    )
    store.add_integration_patch(
        tenant_id=tenant.id,
        integration_run_id=run.id,
        agent_execution_id=ex.id,
        platform_task_id=task_id,
        role="coder",
        patch_ref=task_id,
        status="PENDING",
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
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert any(p.status == "APPLIED" for p in patches)


def test_http_apply_rejects_missing_triple(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    store.add_integration_patch(
        tenant_id=tenant.id,
        integration_run_id=run.id,
        agent_execution_id=ex.id,
        platform_task_id=task_id,
        role="coder",
        patch_ref=task_id,
        status="PENDING",
    )
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    resp = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None
    assert resp.status == 400
    body = json.loads(resp.body)
    assert body["error"] == "artifact_gate_rejected"
    assert body["applied"] is False
