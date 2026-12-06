"""Agent B independent re-verify of DEF-B31A-01 Artifact Gate fix.

Does not modify product code. Does not treat Agent A tests as pass evidence.
"""

from __future__ import annotations

import hashlib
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
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "s",
        "ISSUE_FIX_BOT_SESSION_SECRET": "reverify-def-b31a-01",
    }
    settings = load_platform_settings(repo_root=tmp, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 4101, "login": "reverify01", "name": None, "avatar_url": None}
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
        installation_id=4101,
        account_login="reverify01",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=4101,
        full_name="reverify01/demo",
        private=False,
        default_branch="main",
        enabled=True,
    )


def _seed_artifact(store, tmp: Path, task_id: str, raw: bytes) -> None:
    if store.get_task_by_id(task_id) is None:
        store.upsert_task(
            id=task_id,
            tenant_id=1,
            repository="reverify01/demo",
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


def _tree_fingerprint(root: Path) -> dict[str, str]:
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
        name="reverify",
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
        repository="reverify01/demo",
        created_by=user.id,
    )
    return settings, store, env, headers, user, tenant, plan, run, ex, task_id


# --- 1. No disable / always on ---


def test_rv01_formal_entry_no_bypass_parameter() -> None:
    import issue_fix_bot.platform.integration_manager as im

    sig = inspect.signature(apply_integration_patches)
    assert "enforce_b3_artifact_gate" not in sig.parameters
    # Write path enforces gate unconditionally (OBS-B31A-03).
    assert "_enforce_apply_gates" in inspect.getsource(im._apply_integration_patches_locked)
    assert "assert_artifacts_deliverable" in inspect.getsource(im._enforce_apply_gates)
    assert "if enforce_b3_artifact_gate" not in inspect.getsource(im._enforce_apply_gates)


def test_rv01_http_and_manager_are_only_formal_entries() -> None:
    """Formal Apply: HTTP → public entry; locked path also enforces gate."""
    import issue_fix_bot.platform.integration_manager as im
    import issue_fix_bot.platform.http_api as http_api

    # HTTP calls public entry (not locked helper directly)
    http_src = inspect.getsource(http_api._handle_platform_request_body)
    assert "apply_integration_patches(" in http_src
    assert "_apply_integration_patches_locked(" not in http_src
    # Locked write path enforces Artifact Gate + Policy (cannot bypass via private call)
    locked_src = inspect.getsource(im._apply_integration_patches_locked)
    assert "_enforce_apply_gates" in locked_src
    assert "assert_artifacts_deliverable" in inspect.getsource(im._enforce_apply_gates)


# --- 2-6 reject / accept ---


def test_rv02_missing_triple_rejected_no_file_change(tmp_path: Path) -> None:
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
    ws = integration_workspace_root(tmp_path, run.id)
    before = _tree_fingerprint(ws)
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )
    assert _tree_fingerprint(ws) == before
    assert not (ws / "feat.txt").exists()
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert all(p.status == "PENDING" for p in patches)


def test_rv03_execution_mismatch_rejected(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    other = store.create_agent_execution(
        tenant_id=tenant.id,
        agent_instance_id=store.list_agent_instances(tenant.id, limit=5)[0].id,
        platform_task_id=None,
        repository="reverify01/demo",
        mode="fix",
        status="SUCCEEDED",
        created_by=user.id,
    )
    aid, gen = bind_succeeded_delivery_attempt(
        store, tenant_id=tenant.id, execution_id=other.id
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
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )


def test_rv04_wrong_and_stale_generation_rejected(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    aid, gen = bind_succeeded_delivery_attempt(
        store, tenant_id=tenant.id, execution_id=ex.id, generation=1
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
        attempt_generation=gen + 50,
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

    # stale: gen1 succeeded then gen2 succeeded; patch still cites gen1
    settings2, store2, env2, headers2, user2, tenant2, plan2, run2, ex2, task2 = (
        _approved_run(tmp_path / "stale")
    )
    old_id, old_gen = bind_succeeded_delivery_attempt(
        store2, tenant_id=tenant2.id, execution_id=ex2.id, generation=1
    )
    bind_succeeded_delivery_attempt(
        store2, tenant_id=tenant2.id, execution_id=ex2.id, generation=2
    )
    store2.add_integration_patch(
        tenant_id=tenant2.id,
        integration_run_id=run2.id,
        agent_execution_id=ex2.id,
        platform_task_id=task2,
        role="coder",
        patch_ref=task2,
        status="PENDING",
        attempt_id=old_id,
        attempt_generation=old_gen,
    )
    _seed_artifact(store2, tmp_path / "stale", task2, _MIN_PATCH.encode())
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store2,
            tenant_id=tenant2.id,
            integration_run_id=run2.id,
            repo_root=tmp_path / "stale",
            actor_user_id=user2.id,
        )


def test_rv05_non_succeeded_attempt_rejected(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, ex, task_id = (
        _approved_run(tmp_path)
    )
    repo = B3Repository(store.db)
    ws_key = f"ws/rv/{ex.id}"
    repo.upsert_workspace(workspace_key=ws_key, tenant_id=tenant.id)
    att = repo.create_execution_attempt(
        tenant_id=tenant.id,
        execution_id=ex.id,
        attempt_generation=1,
        workspace_key=ws_key,
    )
    claim_attempt(store.db, attempt_id=att.id, expected_generation=1, worker_id="w")
    mark_attempt_running(store.db, attempt_id=att.id, expected_generation=1)
    # still RUNNING — not SUCCEEDED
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
    mark_attempt_terminal(
        store.db, attempt_id=att.id, expected_generation=1, status="FAILED"
    )
    with pytest.raises(ValueError, match="artifact_gate_rejected"):
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )


def test_rv06_valid_triple_allows_apply(tmp_path: Path) -> None:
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
    ws = integration_workspace_root(tmp_path, run.id)
    assert (ws / "feat.txt").read_text(encoding="utf-8").startswith("feature-line-A")
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert any(p.status == "APPLIED" for p in patches)


# --- 7-9 HTTP bypass + audit ---


def test_rv07_http_apply_rejects_missing_triple_no_files(tmp_path: Path) -> None:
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
    ws = integration_workspace_root(tmp_path, run.id)
    before = _tree_fingerprint(ws)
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
    assert _tree_fingerprint(ws) == before


def test_rv09_reject_audit_evidence(tmp_path: Path) -> None:
    """Item 9: rejection should leave corresponding audit evidence."""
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
    before = store.list_audit_logs(tenant_id=tenant.id, limit=200)
    before_ids = {a.id for a in before}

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

    after = store.list_audit_logs(tenant_id=tenant.id, limit=200)
    new_logs = [a for a in after if a.id not in before_ids]
    gate_related = [
        a
        for a in new_logs
        if "artifact" in (a.action or "").lower()
        or "artifact_gate" in json.dumps(a.detail or {}, default=str)
        or (a.action == "integration.apply" and a.detail)
    ]
    # Expect at least one audit row documenting the reject; fail if none.
    assert gate_related, (
        "NO_AUDIT_ON_GATE_REJECT: HTTP apply reject wrote no artifact-gate audit; "
        f"new_actions={[a.action for a in new_logs]}"
    )
