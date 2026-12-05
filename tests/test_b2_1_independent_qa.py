"""Agent B independent re-verify of B2.1 isolation (not Agent A suite).

No product code changes. Requires deny + unchanged workspace + audit evidence.
"""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.artifacts import artifacts_root
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.integration_manager import (
    apply_integration_patches,
    create_draft_delivery,
    integration_workspace_root,
)
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore

_PATCH = """diff --git a/feat.txt b/feat.txt
new file mode 100644
index 0000000..1111111
--- /dev/null
+++ b/feat.txt
@@ -0,0 +1 @@
+b21-ind-qa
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
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8799",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "b21b",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "b21b",
        "ISSUE_FIX_BOT_SESSION_SECRET": "b21-independent-qa-secret",
    }
    settings = load_platform_settings(repo_root=tmp, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store, *, login: str, uid: int):
    user = store.upsert_user_from_github(
        {"id": uid, "login": login, "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    return {"Cookie": cookie.split(";", 1)[0]}, user, tenant


def _bind(store, tenant_id: int, full_name: str, *, iid: int, project_id: int):
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=iid,
        account_login=full_name.split("/")[0],
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=iid,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
        project_id=project_id,
    )


def _seed(store, tmp: Path, task_id: str) -> None:
    attempt = store.create_task_attempt(
        task_id=task_id, attempt_no=1, status="succeeded", finished=True
    )
    rel = f"{task_id}/changes.patch"
    path = artifacts_root(tmp) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_PATCH.encode())
    store.upsert_task_artifact(
        task_id=task_id,
        attempt_id=attempt.id,
        kind="patch",
        path=rel,
        content_type="text/x-diff; charset=utf-8",
        bytes_count=len(_PATCH.encode()),
    )


def _chain(tmp: Path):
    settings, store, env = _boot(tmp)
    headers, user, tenant = _auth(settings, store, login="b21ind", uid=901)
    project = store.ensure_default_project(tenant.id)
    _bind(store, tenant.id, "b21ind/demo", iid=901, project_id=project.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    plan, _, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth change",
        goal="authentication",
        tasks=[
            {"title": "t", "affected_paths": ["feat.txt"], "suggested_role": "coder"}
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
        name="b21ind",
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
    orch, _, _ = store.create_orchestration_run(
        tenant_id=tenant.id, plan_id=plan.id, created_by=user.id
    )
    run = store.create_integration_run(
        tenant_id=tenant.id,
        project_id=project.id,
        orchestration_run_id=orch.id,
        plan_id=plan.id,
        repository="b21ind/demo",
        created_by=user.id,
    )
    ex = store.list_agent_executions(tenant.id, limit=5)[0]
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
    _seed(store, tmp, task_id)
    return settings, store, env, headers, user, tenant, plan, run, project


def _feat(tmp: Path, run_id: str) -> bool:
    return (integration_workspace_root(tmp, run_id) / "feat.txt").is_file()


def _no_applied(store, tenant_id: int, run_id: str) -> None:
    assert all(
        p.status != "APPLIED"
        for p in store.list_integration_patches(
            tenant_id=tenant_id, integration_run_id=run_id
        )
    )


def test_b21_pauth005_foreign_actor_denied(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, project = _chain(tmp_path)
    _, foreign, foreign_tenant = _auth(settings, store, login="outsider", uid=902)
    assert foreign_tenant.id != tenant.id
    try:
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=foreign.id,
        )
        raise AssertionError("foreign actor must be denied")
    except ValueError as exc:
        assert str(exc) == "actor_not_member"
    _no_applied(store, tenant.id, run.id)
    assert not _feat(tmp_path, run.id)
    assert any(
        a.action == "patch.apply.denied"
        and (a.detail or {}).get("error_code") == "actor_not_member"
        for a in store.list_audit_logs(tenant_id=tenant.id, limit=100)
    )


def test_b21_pauth006_pv006_project_mismatch(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, project = _chain(tmp_path)
    other = store.create_project(tenant_id=tenant.id, slug="xproj", name="X")
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE integration_runs SET project_id=? WHERE id=?", (other.id, run.id)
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
    assert resp is not None and resp.status == 403
    assert json.loads(resp.body)["error"] == "project_mismatch"
    _no_applied(store, tenant.id, run.id)
    assert not _feat(tmp_path, run.id)
    assert any(
        a.action == "patch.apply.denied"
        and (a.detail or {}).get("error_code") == "project_mismatch"
        for a in store.list_audit_logs(tenant_id=tenant.id, limit=100)
    )


def test_b21_pauth007_pv005_repository_mismatch(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, project = _chain(tmp_path)
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE integration_runs SET repository=? WHERE id=?",
            ("evil/unbound", run.id),
        )
        conn.commit()
    try:
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )
        raise AssertionError("unbound repo must be denied")
    except ValueError as exc:
        assert str(exc) == "repository_mismatch"
    _no_applied(store, tenant.id, run.id)
    assert not _feat(tmp_path, run.id)


def test_b21_dpr007_wrong_repo_after_apply(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, project = _chain(tmp_path)
    ok = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    assert ok.applied and _feat(tmp_path, run.id)
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE integration_runs SET repository=? WHERE id=?",
            ("evil/unbound", run.id),
        )
        conn.commit()
    try:
        create_draft_delivery(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            created_by=user.id,
        )
        raise AssertionError("deliver wrong repo must fail")
    except ValueError as exc:
        assert str(exc) == "repository_mismatch"
    assert any(
        a.action == "delivery.publish.denied"
        and (a.detail or {}).get("error_code") == "repository_mismatch"
        for a in store.list_audit_logs(tenant_id=tenant.id, limit=200)
    )


def test_b21_dpr008_wrong_project_after_apply(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, run, project = _chain(tmp_path)
    ok = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    assert ok.applied
    other = store.create_project(tenant_id=tenant.id, slug="drift", name="Drift")
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE integration_runs SET project_id=? WHERE id=?", (other.id, run.id)
        )
        conn.commit()
    try:
        create_draft_delivery(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            created_by=user.id,
        )
        raise AssertionError("deliver wrong project must fail")
    except ValueError as exc:
        assert str(exc) == "project_mismatch"


def test_b21_service_bypass_still_gated(tmp_path: Path) -> None:
    """Internal service call (no HTTP) still enforces isolation."""
    settings, store, env, headers, user, tenant, plan, run, project = _chain(tmp_path)
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE integration_runs SET repository=? WHERE id=?",
            ("evil/unbound", run.id),
        )
        conn.commit()
    try:
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )
        raise AssertionError("service path must not bypass gate")
    except ValueError as exc:
        assert str(exc) == "repository_mismatch"
    _no_applied(store, tenant.id, run.id)
