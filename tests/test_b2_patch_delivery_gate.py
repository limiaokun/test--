"""B2 Patch Apply / Draft PR independent authorization gates."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from issue_fix_bot.platform.artifacts import artifacts_root
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.integration_manager import apply_integration_patches
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore

_MIN_PATCH = """diff --git a/feat.txt b/feat.txt
new file mode 100644
index 0000000..1111111
--- /dev/null
+++ b/feat.txt
@@ -0,0 +1 @@
+feature line
"""


def _boot(tmp_path: Path):
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\nqueue_enabled: true\n"
        "queue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp_path)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "b2-gate-secret",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 42, "login": "b2", "name": None, "avatar_url": None}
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
        installation_id=42,
        account_login="b2",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=42,
        full_name="b2/demo",
        private=False,
        default_branch="main",
        enabled=True,
    )


def _seed_artifact(store, tmp_path: Path, task_id: str, raw: bytes) -> None:
    task = store.get_task_by_id(task_id)
    assert task is not None
    attempt = store.create_task_attempt(
        task_id=task_id, attempt_no=1, status="succeeded", finished=True
    )
    rel = f"{task_id}/changes.patch"
    path = artifacts_root(tmp_path) / rel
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


def _high_plan_integration(tmp_path: Path):
    settings, store, env = _boot(tmp_path)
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
        tasks=[{"title": "t", "affected_paths": ["auth/x.py"], "suggested_role": "coder"}],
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
        name="b2",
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
        repo_root=tmp_path,
    )
    assert exe is not None and exe.status == 200
    task_id = json.loads(exe.body)["task"]["id"]
    orch, _assignments, _instances = store.create_orchestration_run(
        tenant_id=tenant.id,
        plan_id=plan.id,
        created_by=user.id,
    )
    run = store.create_integration_run(
        tenant_id=tenant.id,
        project_id=project.id,
        orchestration_run_id=orch.id,
        plan_id=plan.id,
        repository="b2/demo",
        created_by=user.id,
    )
    ex_rows = store.list_agent_executions(tenant.id, limit=10)
    assert ex_rows
    ex = ex_rows[0]
    from tests._b3_delivery_fixtures import bind_succeeded_delivery_attempt

    attempt_id, attempt_generation = bind_succeeded_delivery_attempt(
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
        attempt_id=attempt_id,
        attempt_generation=attempt_generation,
    )
    _seed_artifact(store, tmp_path, task_id, _MIN_PATCH.encode())
    return settings, store, env, headers, user, tenant, plan, decision, run


def test_apply_denied_after_decision_revoked(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run = (
        _high_plan_integration(tmp_path)
    )
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decision.id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='CANCELLED' WHERE id=?", (plan.id,)
        )
        conn.commit()

    resp = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status in {403, 409}
    body = json.loads(resp.body)
    assert body.get("error") in {
        "plan_not_executable",
        "approval_required",
        "decision_revoked",
        "policy_denied",
    }
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert all(p.status != "APPLIED" for p in patches)


def test_empty_patch_rejected(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run = (
        _high_plan_integration(tmp_path)
    )
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    task_id = patches[0].platform_task_id
    assert task_id
    # overwrite with empty content
    _seed_artifact(store, tmp_path, task_id, b"")

    result = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    assert result.applied == []
    refreshed = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    # Empty bytes are treated as missing artifact or INVALID — never APPLIED.
    assert any(
        p.status in {"INVALID", "SKIPPED_NO_ARTIFACT"} for p in refreshed
    )
    assert all(p.status != "APPLIED" for p in refreshed)


def test_concurrent_apply_single_success(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run = (
        _high_plan_integration(tmp_path)
    )

    def _once() -> list[str]:
        result = apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )
        return list(result.applied)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_once) for _ in range(4)]
        results = [fut.result() for fut in as_completed(futs)]
    # Exactly one worker should report the patch as newly/idempotently applied set
    applied_ids = {pid for batch in results for pid in batch}
    assert len(applied_ids) == 1
    rows = [
        p
        for p in store.list_integration_patches(
            tenant_id=tenant.id, integration_run_id=run.id
        )
        if p.status == "APPLIED"
    ]
    assert len(rows) == 1
