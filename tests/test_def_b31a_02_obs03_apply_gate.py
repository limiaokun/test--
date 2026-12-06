"""DEF-B31A-02 deny audit + OBS-B31A-03 locked-path gate (Agent A fix suite)."""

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
from issue_fix_bot.platform.integration_manager import (
    _apply_integration_patches_locked,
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
        "ISSUE_FIX_BOT_SESSION_SECRET": "def-b31a-02-secret",
    }
    settings = load_platform_settings(repo_root=tmp, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 3202, "login": "defb31a02", "name": None, "avatar_url": None}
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
        installation_id=3202,
        account_login="defb31a02",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=3202,
        full_name="defb31a02/demo",
        private=False,
        default_branch="main",
        enabled=True,
    )


def _seed_artifact(store, tmp: Path, task_id: str, raw: bytes) -> None:
    if store.get_task_by_id(task_id) is None:
        store.upsert_task(
            id=task_id,
            tenant_id=1,
            repository="defb31a02/demo",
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
        name="defb31a02",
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
        repository="defb31a02/demo",
        created_by=user.id,
    )
    return settings, store, env, headers, user, tenant, plan, run, ex, task_id


def _feat(tmp: Path, run_id: str) -> Path:
    return integration_workspace_root(tmp, run_id) / "feat.txt"


def _deny_audits(store, tenant_id: int, run_id: str):
    return [
        a
        for a in store.list_audit_logs(
            tenant_id=tenant_id, action="integration.apply.denied", limit=100
        )
        if a.resource_id == run_id
    ]


def _assert_reject_side_effects(store, tmp, tenant, run, user_id=None):
    assert not _feat(tmp, run.id).exists()
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert all(p.status != "APPLIED" for p in patches)
    denies = _deny_audits(store, tenant.id, run.id)
    assert len(denies) == 1
    detail = denies[0].detail or {}
    assert detail.get("error_code") == "artifact_gate_rejected"
    assert detail.get("rejection_reason")
    assert detail.get("tenant_id") == tenant.id
    assert detail.get("integration_run_id") == run.id
    if user_id is not None:
        assert detail.get("actor_user_id") == user_id
    # No success apply audit for this reject
    success = [
        a
        for a in store.list_audit_logs(
            tenant_id=tenant.id, action="integration.apply", limit=50
        )
        if a.resource_id == run.id
    ]
    assert success == []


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
    store.add_integration_patch(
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


def test_no_gate_disable_parameter() -> None:
    assert "enforce_b3_artifact_gate" not in inspect.signature(
        apply_integration_patches
    ).parameters
    src = inspect.getsource(_apply_integration_patches_locked)
    assert "_enforce_apply_gates" in src


@pytest.mark.parametrize(
    "scenario",
    [
        "missing_all",
        "missing_attempt_id",
        "missing_generation",
        "execution_mismatch",
        "wrong_generation",
        "stale_generation",
        "running",
        "failed",
        "cancelled",
        "timed_out",
    ],
)
def test_public_apply_rejects_with_single_deny_audit(
    tmp_path: Path, scenario: str
) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())

    if scenario == "missing_all":
        _add_pending(store, tenant=tenant, run=run, ex=ex, task_id=task_id)
    elif scenario == "missing_attempt_id":
        _add_pending(
            store,
            tenant=tenant,
            run=run,
            ex=ex,
            task_id=task_id,
            attempt_generation=1,
        )
    elif scenario == "missing_generation":
        aid, _ = bind_succeeded_delivery_attempt(
            store, tenant_id=tenant.id, execution_id=ex.id
        )
        _add_pending(
            store,
            tenant=tenant,
            run=run,
            ex=ex,
            task_id=task_id,
            attempt_id=aid,
        )
    elif scenario == "execution_mismatch":
        other = store.create_agent_execution(
            tenant_id=tenant.id,
            agent_instance_id=store.list_agent_instances(tenant.id, limit=5)[0].id,
            repository="defb31a02/demo",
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
            attempt_generation=gen + 99,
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
        }
        repo = B3Repository(store.db)
        ws = f"ws/def02/{ex.id}/{scenario}"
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
        terminal = status_map[scenario]
        if terminal:
            mark_attempt_terminal(
                store.db,
                attempt_id=att.id,
                expected_generation=1,
                status=terminal,
            )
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
    _assert_reject_side_effects(store, tmp_path, tenant, run, user_id=user.id)


def test_http_apply_deny_writes_single_audit(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    _add_pending(store, tenant=tenant, run=run, ex=ex, task_id=task_id)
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
    assert resp is not None and resp.status == 400
    assert json.loads(resp.body)["error"] == "artifact_gate_rejected"
    _assert_reject_side_effects(store, tmp_path, tenant, run, user_id=user.id)


def test_locked_path_cannot_bypass_gate(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    _add_pending(store, tenant=tenant, run=run, ex=ex, task_id=task_id)
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        _apply_integration_patches_locked(
            store,
            tenant_id=tenant.id,
            run=run,
            repo_root=tmp_path,
            actor_user_id=user.id,
            preview=False,
        )
    _assert_reject_side_effects(store, tmp_path, tenant, run, user_id=user.id)


def test_valid_triple_applies_once_no_deny_audit(tmp_path: Path) -> None:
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
    assert _feat(tmp_path, run.id).is_file()
    assert _deny_audits(store, tenant.id, run.id) == []
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert any(p.status == "APPLIED" for p in patches)
