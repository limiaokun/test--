"""Agent B: B4 Policy Gate + cross-tenant isolation for Assignment dispatch/cancel."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.assignment_scheduler import (
    cancel_assignment,
    dispatch_assignment,
)
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore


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
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8803",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "c",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "s",
        "ISSUE_FIX_BOT_SESSION_SECRET": "b4-pol-secret",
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


def _high_risk_orch(tmp: Path):
    """Auth-sensitive plan → REQUIRE_APPROVAL; revoke/expire must block dispatch."""
    settings, store, env = _boot(tmp)
    headers, user, tenant = _auth(settings, store, login="b4pol", uid=821)
    store.upsert_installation(
        tenant_id=tenant.id,
        installation_id=821,
        account_login="b4pol",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant.id,
        installation_id=821,
        full_name="b4pol/demo",
        private=False,
        default_branch="main",
        enabled=True,
    )
    store.ensure_builtin_agent_templates(tenant.id)
    project = store.ensure_default_project(tenant.id)
    plan, _, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth change",
        goal="authentication",
        tasks=[
            {
                "title": "auth",
                "affected_paths": ["auth/login.py"],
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
    orch, assignments, instances = store.create_orchestration_run(
        tenant_id=tenant.id,
        plan_id=plan.id,
        created_by=user.id,
        max_concurrency=2,
    )
    store.transition_orchestration_run(
        tenant_id=tenant.id, run_id=orch.id, action="start", actor_id=user.id
    )
    asg = assignments[0]
    if asg.status != "READY":
        store.update_orchestration_assignment_status(
            tenant_id=tenant.id,
            assignment_id=asg.id,
            status="READY",
            expected_status=asg.status,
        )
        asg = store.get_orchestration_assignment(
            tenant_id=tenant.id, assignment_id=asg.id
        )
        assert asg is not None
    return settings, store, env, headers, user, tenant, plan, decision, orch, asg


def test_pol03_revoked_decision_blocks_dispatch(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, orch, asg = (
        _high_risk_orch(tmp_path)
    )
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decision.id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='CANCELLED' WHERE id=?", (plan.id,)
        )
        conn.commit()
    result = dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    )
    assert not result.ok
    assert result.error in {
        "plan_not_executable",
        "approval_required",
        "decision_revoked",
        "policy_denied",
    }
    cur = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg.id)
    assert cur is not None and cur.status != "QUEUED"
    assert any(
        a.action == "assignment.dispatch.denied"
        for a in store.list_audit_logs(tenant_id=tenant.id, limit=100)
    )


def test_pol04_expired_decision_blocks_dispatch(tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    settings, store, env, headers, user, tenant, plan, decision, orch, asg = (
        _high_risk_orch(tmp_path)
    )
    expired = (datetime.now(UTC) - timedelta(hours=3)).isoformat().replace(
        "+00:00", "Z"
    )
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET expires_at=? WHERE id=?", (expired, decision.id)
        )
        conn.commit()
    result = dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    )
    assert not result.ok
    assert result.error in {
        "decision_expired",
        "approval_required",
        "policy_denied",
    }
    cur = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg.id)
    assert cur is not None and cur.status != "QUEUED"


def test_pol01_no_plan_instance_execute_still_gated(tmp_path: Path) -> None:
    settings, store, env = _boot(tmp_path)
    headers, user, tenant = _auth(settings, store, login="b4np", uid=822)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    inst = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="orphan",
        created_by=user.id,
    )
    resp = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{inst.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status in {403, 409}
    # Platform unbound instance must not enqueue freely (plan and/or repo gate).
    assert json.loads(resp.body).get("error") in {
        "plan_required",
        "repository_required",
        "policy_denied",
    }


def test_iso_foreign_user_cannot_cancel(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, orch, asg = (
        _high_risk_orch(tmp_path)
    )
    headers_b, user_b, tenant_b = _auth(settings, store, login="evil", uid=823)
    assert tenant_b.id != tenant.id
    resp = handle_platform_request(
        method="POST",
        path=f"/api/assignments/{asg.id}/cancel",
        headers=headers_b,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 404
    cur = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg.id)
    assert cur is not None and cur.status != "CANCELLED"


def test_iso_service_cancel_wrong_tenant_noop(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, orch, asg = (
        _high_risk_orch(tmp_path)
    )
    _, user_b, tenant_b = _auth(settings, store, login="evil2", uid=824)
    updated = cancel_assignment(
        store,
        tenant_id=tenant_b.id,
        assignment_id=asg.id,
        actor_user_id=user_b.id,
    )
    assert updated is None or updated.status != "CANCELLED"
    cur = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg.id)
    assert cur is not None and cur.status != "CANCELLED"
