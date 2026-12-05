"""B2.1 Agent A: cross user / project / repository isolation for Apply & Deliver.

Does not replace Agent B independent QA. Verifies workspace unchanged + audit on deny.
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

_MIN_PATCH = """diff --git a/feat.txt b/feat.txt
new file mode 100644
index 0000000..1111111
--- /dev/null
+++ b/feat.txt
@@ -0,0 +1 @@
+feature line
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
        "ISSUE_FIX_BOT_SESSION_SECRET": "b21-isolation-secret",
    }
    settings = load_platform_settings(repo_root=tmp, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store, *, login="b21a", uid=501):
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


def _bind(store, tenant_id: int, full_name: str, *, installation_id: int, project_id: int):
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=installation_id,
        account_login=full_name.split("/")[0],
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=installation_id,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
        project_id=project_id,
    )


def _seed_artifact(store, tmp: Path, task_id: str, raw: bytes) -> None:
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


def _fixture(tmp: Path, *, repo="b21a/demo", project_slug="default"):
    settings, store, env = _boot(tmp)
    headers, user, tenant = _auth(settings, store)
    if project_slug == "default":
        project = store.ensure_default_project(tenant.id)
    else:
        project = store.create_project(
            tenant_id=tenant.id, slug=project_slug, name=project_slug
        )
    _bind(store, tenant.id, repo, installation_id=501, project_id=project.id)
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
        name="b21",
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
        repository=repo,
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
    _seed_artifact(store, tmp, task_id, _MIN_PATCH.encode())
    return settings, store, env, headers, user, tenant, plan, decision, run, project


def _workspace_feat_exists(tmp: Path, run_id: str) -> bool:
    return (integration_workspace_root(tmp, run_id) / "feat.txt").is_file()


# ---------- PAUTH-005 wrong user ----------


def test_pauth005_wrong_user_approval_denied(tmp_path: Path) -> None:
    settings, store, env, headers, user_a, tenant_a, plan, decision, run, project = (
        _fixture(tmp_path)
    )
    # User B in a different tenant — not a member of tenant_a
    _headers_b, user_b, tenant_b = _auth(settings, store, login="b21b", uid=502)
    assert tenant_b.id != tenant_a.id

    try:
        apply_integration_patches(
            store,
            tenant_id=tenant_a.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user_b.id,
        )
        raise AssertionError("wrong-user apply must be denied")
    except ValueError as exc:
        assert str(exc) == "actor_not_member"

    patches = store.list_integration_patches(
        tenant_id=tenant_a.id, integration_run_id=run.id
    )
    assert all(p.status != "APPLIED" for p in patches)
    assert not _workspace_feat_exists(tmp_path, run.id)

    audits = store.list_audit_logs(tenant_id=tenant_a.id, limit=100)
    assert any(
        a.action == "patch.apply.denied"
        and (a.detail or {}).get("error_code") == "actor_not_member"
        for a in audits
    )


# ---------- PAUTH-006 / PV-006 wrong project ----------


def test_pauth006_pv006_wrong_project_denied(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, project = (
        _fixture(tmp_path)
    )
    other = store.create_project(
        tenant_id=tenant.id, slug="other-proj", name="Other"
    )
    # Retarget integration run to another project while keeping original Plan approval
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE integration_runs SET project_id=? WHERE id=?",
            (other.id, run.id),
        )
        conn.commit()

    resp = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"repository": "b21a/demo"}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 403
    body = json.loads(resp.body)
    assert body["error"] == "project_mismatch"
    assert all(
        p.status != "APPLIED"
        for p in store.list_integration_patches(
            tenant_id=tenant.id, integration_run_id=run.id
        )
    )
    assert not _workspace_feat_exists(tmp_path, run.id)
    audits = store.list_audit_logs(tenant_id=tenant.id, limit=100)
    assert any(
        a.action == "patch.apply.denied"
        and (a.detail or {}).get("error_code") == "project_mismatch"
        for a in audits
    )


# ---------- PAUTH-007 / PV-005 wrong repository ----------


def test_pauth007_pv005_wrong_repository_denied(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, project = (
        _fixture(tmp_path)
    )
    # Bind a second repo under the same project, then retarget the run to an unbound name
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE integration_runs SET repository=? WHERE id=?",
            ("evil/other", run.id),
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
        raise AssertionError("unbound repository apply must be denied")
    except ValueError as exc:
        assert str(exc) == "repository_mismatch"

    assert all(
        p.status != "APPLIED"
        for p in store.list_integration_patches(
            tenant_id=tenant.id, integration_run_id=run.id
        )
    )
    assert not _workspace_feat_exists(tmp_path, run.id)
    audits = store.list_audit_logs(tenant_id=tenant.id, limit=100)
    assert any(
        a.action == "patch.apply.denied"
        and (a.detail or {}).get("error_code") == "repository_mismatch"
        for a in audits
    )


def test_pauth007b_repository_bound_to_other_project(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, project = (
        _fixture(tmp_path)
    )
    other = store.create_project(
        tenant_id=tenant.id, slug="repo-home", name="Repo Home"
    )
    _bind(
        store,
        tenant.id,
        "b21a/side",
        installation_id=501,
        project_id=other.id,
    )
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE integration_runs SET repository=? WHERE id=?",
            ("b21a/side", run.id),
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
        raise AssertionError("cross-project repo binding must be denied")
    except ValueError as exc:
        assert str(exc) == "repository_project_mismatch"

    assert all(
        p.status != "APPLIED"
        for p in store.list_integration_patches(
            tenant_id=tenant.id, integration_run_id=run.id
        )
    )


# ---------- DPR-007 / DPR-008 ----------


def test_dpr007_deliver_wrong_repository(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, project = (
        _fixture(tmp_path)
    )
    applied = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    assert applied.applied
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE integration_runs SET repository=? WHERE id=?",
            ("evil/other", run.id),
        )
        conn.commit()
    try:
        create_draft_delivery(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            created_by=user.id,
        )
        raise AssertionError("deliver with wrong repo must fail")
    except ValueError as exc:
        assert str(exc) == "repository_mismatch"
    audits = store.list_audit_logs(tenant_id=tenant.id, limit=200)
    assert any(
        a.action == "delivery.publish.denied"
        and (a.detail or {}).get("error_code") == "repository_mismatch"
        for a in audits
    )


def test_dpr008_deliver_wrong_project(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, project = (
        _fixture(tmp_path)
    )
    applied = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    assert applied.applied
    other = store.create_project(tenant_id=tenant.id, slug="drift", name="Drift")
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE integration_runs SET project_id=? WHERE id=?",
            (other.id, run.id),
        )
        conn.commit()
    try:
        create_draft_delivery(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            created_by=user.id,
        )
        raise AssertionError("deliver with wrong project must fail")
    except ValueError as exc:
        assert str(exc) == "project_mismatch"
    audits = store.list_audit_logs(tenant_id=tenant.id, limit=200)
    assert any(
        a.action == "delivery.publish.denied"
        and (a.detail or {}).get("error_code") == "project_mismatch"
        for a in audits
    )


def test_http_body_cannot_retarget_repository(tmp_path: Path) -> None:
    """Request body repository must not change Apply target (run row is source of truth)."""
    settings, store, env, headers, user, tenant, plan, decision, run, project = (
        _fixture(tmp_path)
    )
    resp = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"repository": "evil/other", "preview": False}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    # Still applies against run.repository (b21a/demo), not evil/other
    assert resp is not None and resp.status == 200
    body = json.loads(resp.body)
    assert len(body["applied"]) == 1
    assert _workspace_feat_exists(tmp_path, run.id)
