"""B1: Execution Policy Gate — HTTP / Orchestration / CLI binding / audit."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.models import RunContext
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.execution_policy import (
    ExecutionPolicyDenied,
    assert_execution_allowed,
)
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.queue import JobQueue, QueueSettings
from issue_fix_bot.cli import _enforce_cli_execution_policy
from issue_fix_bot.config import BotConfig


def _write_fleet(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\n"
        "queue_enabled: true\n"
        "queue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )


def _settings(tmp_path: Path):
    _write_fleet(tmp_path)
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp_path)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store, login: str = "alice"):
    user = store.upsert_user_from_github(
        {"id": 1, "login": login, "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    return {"Cookie": cookie.split(";", 1)[0]}, user, tenant


def _bind_repo(store: PlatformStore, *, tenant_id: int, full_name: str = "alice/demo"):
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=11,
        account_login=full_name.split("/")[0],
        account_type="User",
    )
    return store.bind_repository(
        tenant_id=tenant_id,
        installation_id=11,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
    )


def _queue_job_count(tmp_path: Path) -> int:
    queue = JobQueue(
        QueueSettings(
            enabled=True,
            directory=tmp_path / ".issue-fix-bot" / "queue",
        )
    )
    return len(queue.list_jobs())


def _audit_policy_rows(store: PlatformStore, tenant_id: int) -> list:
    return [
        row
        for row in store.list_audit_logs(tenant_id=tenant_id, limit=100)
        if row.action == "execution_policy.evaluate"
    ]


def test_low_risk_allow_enqueues(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None

    plan, _tasks, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Docs wording polish",
        goal="documentation only",
        tasks=[
            {
                "title": "Edit README",
                "affected_paths": ["README.md"],
                "suggested_role": "coder",
            }
        ],
        created_by=user.id,
    )
    assert plan.status == "READY"
    assert decision is None

    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="low-1",
        project_id=project.id,
        plan_id=plan.id,
        created_by=user.id,
    )
    before = _queue_job_count(tmp_path)
    resp = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    assert _queue_job_count(tmp_path) == before + 1
    audits = _audit_policy_rows(store, tenant.id)
    assert any(
        (a.detail or {}).get("outcome") == "ALLOW" and (a.detail or {}).get("enqueued")
        for a in audits
    )


def test_high_risk_unapproved_http_rejected_no_job(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None

    plan, _tasks, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth security change",
        goal="Change authentication and authorization",
        tasks=[
            {
                "title": "Update auth",
                "affected_paths": ["src/auth/login.py"],
                "suggested_role": "coder",
            }
        ],
        created_by=user.id,
    )
    assert plan.status == "AWAITING_APPROVAL"
    assert decision is not None and decision.status == "PENDING"

    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="high-1",
        project_id=project.id,
        plan_id=plan.id,
        created_by=user.id,
    )
    before = _queue_job_count(tmp_path)
    resp = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 403
    body = json.loads(resp.body)
    assert body["error"] == "approval_required"
    assert body.get("enqueued") is False
    assert _queue_job_count(tmp_path) == before
    assert store.list_agent_executions(tenant.id, limit=10) == []
    audits = _audit_policy_rows(store, tenant.id)
    assert any(
        (a.detail or {}).get("outcome") == "APPROVAL_REQUIRED"
        and (a.detail or {}).get("enqueued") is False
        for a in audits
    )


def test_high_risk_approved_allows_enqueue(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None

    plan, _tasks, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth security change",
        goal="Change authentication",
        tasks=[
            {
                "title": "Update auth",
                "affected_paths": ["src/auth/login.py"],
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
        name="high-ok",
        project_id=project.id,
        plan_id=plan.id,
        created_by=user.id,
    )
    resp = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    assert json.loads(resp.body)["execution"]["status"] == "QUEUED"


def test_deny_critical_rejected(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None

    plan, _tasks, _decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Expose secrets",
        goal="disable auth and leak credentials",
        tasks=[
            {
                "title": "Touch secrets",
                "affected_paths": [".env", "credentials.json"],
                "suggested_role": "coder",
            }
        ],
        created_by=user.id,
    )
    assert plan.status == "REJECTED"
    assert plan.policy_decision == "DENY"

    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="deny-1",
        project_id=project.id,
        plan_id=plan.id,
        created_by=user.id,
    )
    before = _queue_job_count(tmp_path)
    resp = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status in {403, 409}
    assert json.loads(resp.body)["error"] in {
        "policy_denied",
        "plan_not_executable",
    }
    assert _queue_job_count(tmp_path) == before


def test_decision_for_other_plan_rejected(tmp_path: Path) -> None:
    _settings_obj, store, _env = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    project = store.ensure_default_project(tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None

    plan_a, _, dec_a = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth A",
        goal="authentication change",
        tasks=[{"title": "a", "affected_paths": ["auth/a.py"]}],
        created_by=user.id,
    )
    plan_b, _, _dec_b = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth B",
        goal="authorization change",
        tasks=[{"title": "b", "affected_paths": ["auth/b.py"]}],
        created_by=user.id,
    )
    assert dec_a is not None
    store.resolve_decision(
        tenant_id=tenant.id, decision_id=dec_a.id, outcome="APPROVED", decided_by=user.id
    )
    # Instance points at plan_b (still awaiting) while we only approved plan_a
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="mismatch",
        plan_id=plan_b.id,
        project_id=project.id,
        created_by=user.id,
    )
    try:
        assert_execution_allowed(
            store,
            tenant_id=tenant.id,
            instance_id=instance.id,
            plan_id=plan_b.id,
            source="http",
            actor_user_id=user.id,
        )
        raise AssertionError("expected denial")
    except ExecutionPolicyDenied as exc:
        assert exc.verdict.outcome == "APPROVAL_REQUIRED"
        assert plan_a.id != plan_b.id


def test_revoked_approval_rejected(tmp_path: Path) -> None:
    _cfg, store, _env = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    project = store.ensure_default_project(tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None

    plan, _, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth revoke",
        goal="authentication",
        tasks=[{"title": "t", "affected_paths": ["auth/x.py"]}],
        created_by=user.id,
    )
    assert decision is not None
    store.resolve_decision(
        tenant_id=tenant.id, decision_id=decision.id, outcome="APPROVED", decided_by=user.id
    )
    # Simulate revoke: wipe APPROVED back and cancel plan (ops/admin path)
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decision.id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='CANCELLED' WHERE id=?", (plan.id,)
        )
        conn.commit()

    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="revoked",
        plan_id=plan.id,
        project_id=project.id,
        created_by=user.id,
    )
    try:
        assert_execution_allowed(
            store,
            tenant_id=tenant.id,
            instance_id=instance.id,
            source="http",
            actor_user_id=user.id,
        )
        raise AssertionError("expected denial")
    except ExecutionPolicyDenied as exc:
        assert exc.verdict.error_code in {
            "plan_not_executable",
            "approval_required",
            "decision_revoked",
            "policy_denied",
        }


def test_stale_plan_version_requires_reapproval(tmp_path: Path) -> None:
    _cfg, store, _env = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    project = store.ensure_default_project(tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None

    plan, _, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth version",
        goal="authentication",
        tasks=[{"title": "t", "affected_paths": ["auth/x.py"]}],
        created_by=user.id,
    )
    assert decision is not None
    store.resolve_decision(
        tenant_id=tenant.id, decision_id=decision.id, outcome="APPROVED", decided_by=user.id
    )
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE development_plans SET version_no=2, title=? WHERE id=?",
            ("Auth version changed", plan.id),
        )
        conn.commit()

    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="stale",
        plan_id=plan.id,
        project_id=project.id,
        created_by=user.id,
    )
    try:
        assert_execution_allowed(
            store,
            tenant_id=tenant.id,
            instance_id=instance.id,
            source="http",
            actor_user_id=user.id,
        )
        raise AssertionError("expected denial")
    except ExecutionPolicyDenied as exc:
        assert exc.verdict.error_code == "decision_stale_plan_version"
        assert exc.verdict.outcome == "APPROVAL_REQUIRED"


def test_orchestration_start_respects_gate(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id)

    plan, _tasks, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth orch",
        goal="security authentication change",
        tasks=[
            {
                "title": "Fix auth",
                "affected_paths": ["auth/mod.py"],
                "suggested_role": "coder",
            }
        ],
        created_by=user.id,
    )
    assert decision is not None
    # Force plan READY without approval to isolate gate at start (bypass create orch check)
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE development_plans SET status='READY' WHERE id=?", (plan.id,)
        )
        conn.commit()

    created = handle_platform_request(
        method="POST",
        path="/api/orchestrations",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"plan_id": plan.id}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert created is not None and created.status == 200
    run_id = json.loads(created.body)["orchestration"]["id"]
    before = _queue_job_count(tmp_path)
    started = handle_platform_request(
        method="POST",
        path=f"/api/orchestrations/{run_id}/start",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert started is not None and started.status == 200
    body = json.loads(started.body)
    # Gate denies enqueue → zero executions
    assert body["executions"] == []
    assert _queue_job_count(tmp_path) == before
    events = store.list_orchestration_events(tenant_id=tenant.id, run_id=run_id)
    assert any(e.event_type == "assignment_enqueue_denied" for e in events)


def test_cli_bound_plan_cannot_bypass(tmp_path: Path) -> None:
    _cfg, store, _env = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    project = store.ensure_default_project(tenant.id)
    plan, _, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth CLI",
        goal="authentication",
        tasks=[{"title": "t", "affected_paths": ["auth/y.py"]}],
        created_by=user.id,
    )
    assert decision is not None
    assert plan.status == "AWAITING_APPROVAL"

    ctx = RunContext(
        repository="alice/demo",
        issue_number=1,
        issue_title="t",
        issue_body="",
        issue_comments=[],
        base_branch="main",
        base_sha="abc",
        triggered_by="alice",
        trigger_comment_id=1,
        model_name="m",
        mode="fix",
        config=BotConfig(),
        platform_plan_id=plan.id,
        platform_tenant_id=tenant.id,
    )
    try:
        _enforce_cli_execution_policy(ctx, repo_root=tmp_path)
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "execution_policy_denied" in str(exc)
        assert "approval_required" in str(exc)


def test_cli_independent_mode_allowed(tmp_path: Path) -> None:
    _settings(tmp_path)
    ctx = RunContext(
        repository="alice/demo",
        issue_number=1,
        issue_title="t",
        issue_body="",
        issue_comments=[],
        base_branch="main",
        base_sha="abc",
        triggered_by="alice",
        trigger_comment_id=1,
        model_name="m",
        mode="fix",
        config=BotConfig(),
    )
    _enforce_cli_execution_policy(ctx, repo_root=tmp_path)


def test_standalone_http_without_plan_denied(tmp_path: Path) -> None:
    """B1.1: platform HTTP unbound Instance must not bypass via independent ALLOW."""
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="standalone",
        project_id=project.id,
        created_by=user.id,
    )
    before = len(list((tmp_path / ".issue-fix-bot" / "queue").glob("*.json"))) if (tmp_path / ".issue-fix-bot" / "queue").exists() else 0
    resp = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 403
    body = __import__("json").loads(resp.body)
    assert body.get("error") == "plan_required"
    assert body.get("enqueued") is False
    after = len(list((tmp_path / ".issue-fix-bot" / "queue").glob("*.json"))) if (tmp_path / ".issue-fix-bot" / "queue").exists() else 0
    assert after == before
    audits = _audit_policy_rows(store, tenant.id)
    assert any((a.detail or {}).get("error_code") == "plan_required" for a in audits)


def test_duplicate_unauthorized_does_not_enqueue(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    plan, _, _ = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth dup",
        goal="authentication",
        tasks=[{"title": "t", "affected_paths": ["auth/z.py"]}],
        created_by=user.id,
    )
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="dup",
        plan_id=plan.id,
        project_id=project.id,
        created_by=user.id,
    )
    before = _queue_job_count(tmp_path)
    for _ in range(3):
        resp = handle_platform_request(
            method="POST",
            path=f"/api/agents/instances/{instance.id}/execute",
            headers={**headers, "Content-Type": "application/json"},
            body=b"{}",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp_path,
        )
        assert resp is not None and resp.status == 403
    assert _queue_job_count(tmp_path) == before


def _approved_high_instance(store, tenant, user, project):
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    plan, _, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth b11",
        goal="authentication change",
        tasks=[{"title": "t", "affected_paths": ["auth/login.py"]}],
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
        name="b11",
        plan_id=plan.id,
        project_id=project.id,
        created_by=user.id,
    )
    return plan, decision, instance


def test_b11_retry_after_revoke_denied(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id)
    plan, decision, instance = _approved_high_instance(store, tenant, user, project)

    first = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert first is not None and first.status == 200
    task_id = json.loads(first.body)["task"]["id"]

    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decision.id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='CANCELLED' WHERE id=?", (plan.id,)
        )
        conn.commit()

    store.update_task_status(
        task_id=task_id, status="failed", last_error="forced", reason="b11"
    )
    before = _queue_job_count(tmp_path)
    retry = handle_platform_request(
        method="POST",
        path=f"/api/tasks/{task_id}/retry",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert retry is not None and retry.status in {403, 409}
    body = json.loads(retry.body)
    assert body.get("enqueued") is False
    assert _queue_job_count(tmp_path) == before


def test_b11_recover_requeue_after_revoke_denied(tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    from issue_fix_bot.platform.recovery import recover_task
    from issue_fix_bot.platform.tasks import stamp_platform_task_id, upsert_task_from_queue_job
    from issue_fix_bot.queue import QueueJob, assign_lease, create_job_queue, load_queue_settings

    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id)
    plan, decision, instance = _approved_high_instance(store, tenant, user, project)

    first = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert first is not None and first.status == 200
    task_id = json.loads(first.body)["task"]["id"]
    from issue_fix_bot.platform.tasks import parse_client_payload

    src_task = store.get_task(tenant_id=tenant.id, task_id=task_id)
    assert src_task is not None
    src_payload = parse_client_payload(src_task)
    assert src_payload.get("agent_instance_id") == instance.id

    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decision.id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='CANCELLED' WHERE id=?", (plan.id,)
        )
        conn.commit()

    q = create_job_queue(load_queue_settings(repo_root=tmp_path))
    job = QueueJob.create(
        repository="alice/demo",
        client_payload=src_payload,
        delivery_id=None,
        max_attempts=3,
        reason="stale platform job",
    )
    stamp_platform_task_id(job)
    job.status = "running"
    job.attempts = 1
    assign_lease(job, lease_seconds=30, worker_id="dead:1")
    job.lease_expires_at = (datetime.now(UTC) - timedelta(seconds=30)).isoformat().replace(
        "+00:00", "Z"
    )
    q.save(job)
    task = upsert_task_from_queue_job(store, job, tenant_id=tenant.id)
    assert task is not None

    before = _queue_job_count(tmp_path)
    result = recover_task(
        store,
        tenant_id=tenant.id,
        task_id=task.id,
        repo_root=tmp_path,
        action="requeue",
        queue=q,
        now=datetime.now(UTC),
    )
    assert result.get("ok") is False
    assert result.get("enqueued") is False
    assert result.get("error") in {
        "plan_not_executable",
        "approval_required",
        "decision_revoked",
        "policy_denied",
    }
    assert _queue_job_count(tmp_path) == before

    # HTTP recover path must also refuse
    resp = handle_platform_request(
        method="POST",
        path=f"/api/tasks/{task.id}/recover",
        headers=headers,
        body=b'{"action":"requeue"}',
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status in {403, 409}
    assert _queue_job_count(tmp_path) == before


def test_b11_worker_claim_reauth_after_revoke(tmp_path: Path) -> None:
    from issue_fix_bot.queue import create_job_queue, load_queue_settings, process_one_job

    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id)
    plan, decision, instance = _approved_high_instance(store, tenant, user, project)

    first = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert first is not None and first.status == 200

    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decision.id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='CANCELLED' WHERE id=?", (plan.id,)
        )
        conn.commit()

    q = create_job_queue(load_queue_settings(repo_root=tmp_path))
    pending = [j for j in q.list_jobs() if j.status == "pending"]
    assert pending, "expected pending platform job"
    job = process_one_job(q, repo_root=tmp_path, token_env=env)
    assert job is not None
    assert job.status in {"failed", "dead"}
    assert "plan_not_executable" in (job.last_error or "") or "policy" in (
        job.last_error or ""
    ).lower() or "decision" in (job.last_error or "")
