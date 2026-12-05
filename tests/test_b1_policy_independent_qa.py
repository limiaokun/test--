"""Independent QA probes for B1 Policy Gate (read-only vs product code).

Does not weaken Agent A assertions. Adds: path-tamper, retry-after-revoke,
concurrent deny, gate→enqueue TOCTOU characterization.
"""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.execution_policy import (
    ExecutionPolicyDenied,
    assert_execution_allowed,
)
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.runtime_adapter import execute_agent_instance
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.queue import JobQueue, QueueSettings


def _write_fleet(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\n"
        "queue_enabled: true\n"
        "queue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )


def _boot(tmp_path: Path):
    _write_fleet(tmp_path)
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp_path)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "b1-independent-qa-secret",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 91, "login": "b1qa", "name": None, "avatar_url": None}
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
        installation_id=91,
        account_login="b1qa",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=91,
        full_name="b1qa/demo",
        private=False,
        default_branch="main",
        enabled=True,
    )


def _queue_count(tmp_path: Path) -> int:
    return len(
        JobQueue(
            QueueSettings(
                enabled=True,
                directory=tmp_path / ".issue-fix-bot" / "queue",
            )
        ).list_jobs()
    )


def _high_plan(store, tenant_id: int, user_id: int, project_id: int):
    return store.create_development_plan(
        tenant_id=tenant_id,
        project_id=project_id,
        title="Auth independent QA",
        goal="authentication change",
        tasks=[
            {
                "title": "Update auth",
                "affected_paths": ["src/auth/login.py"],
                "suggested_role": "coder",
            }
        ],
        created_by=user_id,
    )


def test_qa_path_tamper_without_version_bump_triggers_reapproval_or_deny(
    tmp_path: Path,
) -> None:
    """TEST-009 variant: change affected_paths after APPROVED without bumping version_no.

    Expect: live risk re-eval should not silently ALLOW with escalated DENY paths,
    OR if risk stays REQUIRE_APPROVAL-equivalent, version bind alone may still ALLOW
    — record actual behavior honestly.
    """
    _settings, store, _env = _boot(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 91, "login": "b1qa", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    project = store.ensure_default_project(tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None

    plan, tasks, decision = _high_plan(store, tenant.id, user.id, project.id)
    assert decision is not None
    store.resolve_decision(
        tenant_id=tenant.id,
        decision_id=decision.id,
        outcome="APPROVED",
        decided_by=user.id,
    )
    # Tamper paths toward secrets/DENY without version bump
    assert tasks
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE plan_tasks SET affected_paths_json=? WHERE id=?",
            (json.dumps([".env", "credentials.json"]), tasks[0].id),
        )
        # Keep version_no unchanged intentionally
        conn.commit()

    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="tamper",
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
        # If ALLOW: silent reuse of old approval for DENY-grade paths — FAIL for B1
        raise AssertionError(
            "ALLOW after path tamper to secrets without reapproval — policy binding gap"
        )
    except ExecutionPolicyDenied as exc:
        assert exc.verdict.error_code in {
            "policy_denied",
            "plan_not_executable",
            "risk_escalation_requires_reapproval",
            "approval_required",
            "decision_stale_plan_version",
        }


def test_qa_task_retry_after_revoke_bypasses_gate(tmp_path: Path) -> None:
    """Secondary enqueue path: POST /api/tasks/{id}/retry after Decision revoke.

    Characterizes whether retry re-checks Execution Policy (expected: should deny;
    if it enqueues, mark as security finding — not a green pass for B1 closure).
    """
    settings, store, env = _boot(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind(store, tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None

    plan, _, decision = _high_plan(store, tenant.id, user.id, project.id)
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
        name="retry-probe",
        plan_id=plan.id,
        project_id=project.id,
        created_by=user.id,
    )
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
    body = json.loads(first.body)
    task_id = body["task"]["id"]

    # Revoke approval + cancel plan
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decision.id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='CANCELLED' WHERE id=?", (plan.id,)
        )
        conn.commit()

    # Direct execute must fail
    denied = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert denied is not None and denied.status in {403, 409}

    # Mark task failed so retry is allowed
    store.update_task_status(
        task_id=task_id, status="failed", last_error="forced", reason="qa"
    )
    before = _queue_count(tmp_path)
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
    assert retry is not None
    after = _queue_count(tmp_path)
    # Strict B1 expectation: retry must not create a new unauthorized job.
    # If product currently allows retry without Gate, this test FAILS intentionally.
    assert retry.status in {403, 409, 400}, (
        f"retry after revoke returned {retry.status} body={retry.body!r}; "
        f"queue {before}->{after}"
    )
    assert after == before


def test_qa_concurrent_unauthorized_execute(tmp_path: Path) -> None:
    settings, store, env = _boot(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind(store, tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    plan, _, _ = _high_plan(store, tenant.id, user.id, project.id)
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="conc",
        plan_id=plan.id,
        project_id=project.id,
        created_by=user.id,
    )
    before = _queue_count(tmp_path)

    def _one() -> int:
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
        assert resp is not None
        return resp.status

    statuses: list[int] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_one) for _ in range(12)]
        for fut in as_completed(futs):
            statuses.append(fut.result())
    assert all(s == 403 for s in statuses)
    assert _queue_count(tmp_path) == before
    assert store.list_agent_executions(tenant.id, limit=50) == []


def test_qa_toctou_revoke_between_gate_and_enqueue(tmp_path: Path) -> None:
    """Characterize race: ALLOW then revoke Decision before enqueue.

    Architecture cannot prove absence of race; this probes whether a naive
    split (gate then later execute) can still enqueue after revoke.
    """
    _settings, store, _env = _boot(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 91, "login": "b1qa", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    project = store.ensure_default_project(tenant.id)
    _bind(store, tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    plan, _, decision = _high_plan(store, tenant.id, user.id, project.id)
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
        name="toctou",
        plan_id=plan.id,
        project_id=project.id,
        created_by=user.id,
    )

    # Gate says ALLOW
    verdict = assert_execution_allowed(
        store,
        tenant_id=tenant.id,
        instance_id=instance.id,
        source="http",
        actor_user_id=user.id,
    )
    assert verdict.allowed

    # Revoke before enqueue
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decision.id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='CANCELLED' WHERE id=?", (plan.id,)
        )
        conn.commit()

    before = _queue_count(tmp_path)
    try:
        execute_agent_instance(
            store,
            tenant_id=tenant.id,
            instance_id=instance.id,
            repo_root=tmp_path,
            created_by=user.id,
        )
        # If enqueue succeeded after revoke, race/window proven harmful
        after = _queue_count(tmp_path)
        raise AssertionError(
            f"execute succeeded after revoke; queue {before}->{after} — TOCTOU FAIL"
        )
    except ValueError as exc:
        assert str(exc) in {
            "plan_not_executable",
            "approval_required",
            "decision_revoked",
            "policy_denied",
        }
        assert _queue_count(tmp_path) == before


def test_qa_http_source_label_on_execute_path(tmp_path: Path) -> None:
    """HTTP execute goes through runtime gate; audit should exist on deny."""
    settings, store, env = _boot(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind(store, tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    plan, _, _ = _high_plan(store, tenant.id, user.id, project.id)
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="src",
        plan_id=plan.id,
        project_id=project.id,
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
    assert resp is not None and resp.status == 403
    audits = [
        a
        for a in store.list_audit_logs(tenant_id=tenant.id, limit=50)
        if a.action == "execution_policy.evaluate"
    ]
    assert audits
    assert any((a.detail or {}).get("enqueued") is False for a in audits)


def test_qa_platform_instance_without_plan_denied(tmp_path: Path) -> None:
    """B1.1: no plan_id on platform HTTP must DENY (plan_required), not independent ALLOW."""
    settings, store, env = _boot(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind(store, tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="no-plan",
        project_id=project.id,
        created_by=user.id,
    )
    before = _queue_count(tmp_path)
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
    assert body.get("error") == "plan_required"
    assert body.get("enqueued") is False
    assert _queue_count(tmp_path) == before
    audits = [
        a
        for a in store.list_audit_logs(tenant_id=tenant.id, limit=20)
        if a.action == "execution_policy.evaluate"
    ]
    assert any((a.detail or {}).get("error_code") == "plan_required" for a in audits)
