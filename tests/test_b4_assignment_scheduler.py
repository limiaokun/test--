"""B4 Assignment scheduler: lifecycle, deps, concurrency, completion idempotency."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from issue_fix_bot.platform.assignment_scheduler import (
    agent_satisfies_capabilities,
    cancel_assignment,
    complete_assignment_from_execution,
    dispatch_assignment,
    mark_assignment_started_on_claim,
    scheduler_tick,
    select_agent_for_assignment,
)
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore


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
        "ISSUE_FIX_BOT_SESSION_SECRET": "b4-gate-secret",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store, login: str = "b4"):
    user = store.upsert_user_from_github(
        {"id": 44, "login": login, "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    return {"Cookie": cookie.split(";", 1)[0]}, user, tenant


def _bind(store, tenant_id: int, full_name: str = "b4/demo") -> None:
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=44,
        account_login="b4",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=44,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
    )


def _seed_orch(store, tenant, user, *, tasks=None, max_concurrency: int = 4):
    store.ensure_builtin_agent_templates(tenant.id)
    project = store.ensure_default_project(tenant.id)
    task_list = tasks or [
        {
            "title": "Edit README",
            "acceptance": "README updated",
            "affected_paths": ["README.md"],
            "suggested_role": "explainer",
        }
    ]
    plan, plan_tasks, _ = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="B4 plan",
        goal="Schedule assignments",
        tasks=task_list,
    )
    orch, assignments, instances = store.create_orchestration_run(
        tenant_id=tenant.id,
        plan_id=plan.id,
        created_by=user.id,
        max_concurrency=max_concurrency,
    )
    store.transition_orchestration_run(
        tenant_id=tenant.id,
        run_id=orch.id,
        action="start",
        actor_id=user.id,
    )
    orch = store.get_orchestration_run(tenant_id=tenant.id, run_id=orch.id)
    assert orch is not None
    assignments = store.list_orchestration_assignments(
        tenant_id=tenant.id, run_id=orch.id
    )
    instances = [
        store.get_agent_instance(tenant_id=tenant.id, instance_id=a.agent_instance_id)
        for a in assignments
        if a.agent_instance_id
    ]
    instances = [i for i in instances if i is not None]
    return plan, plan_tasks, orch, assignments, instances


def test_capability_alias_match() -> None:
    assert agent_satisfies_capabilities(["code", "patch"], ["backend_development"])
    assert not agent_satisfies_capabilities(["explain"], ["code_review"])


def test_dispatch_ready_to_queued(tmp_path: Path) -> None:
    settings, store, env = _boot(tmp_path)
    _headers, user, tenant = _auth(settings, store)
    _bind(store, tenant.id)
    _plan, _pt, orch, assignments, _inst = _seed_orch(store, tenant, user)
    asg = assignments[0]
    assert asg.status == "READY"

    disp = dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    )
    assert disp.ok
    assert disp.assignment is not None
    assert disp.assignment.status == "QUEUED"
    assert disp.assignment.dispatch_attempt_id
    assert disp.assignment.queue_job_id
    inst = store.get_agent_instance(
        tenant_id=tenant.id, instance_id=asg.agent_instance_id or ""
    )
    assert inst is not None
    assert inst.running_assignment_count == 1
    assert inst.status == "BUSY"


def test_claim_moves_queued_to_running(tmp_path: Path) -> None:
    settings, store, env = _boot(tmp_path)
    _headers, user, tenant = _auth(settings, store)
    _bind(store, tenant.id)
    _plan, _pt, _orch, assignments, _inst = _seed_orch(store, tenant, user)
    disp = dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=assignments[0],
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    )
    assert disp.ok and disp.assignment is not None
    started = mark_assignment_started_on_claim(
        store, tenant_id=tenant.id, assignment_id=disp.assignment.id
    )
    assert started is not None
    assert started.status == "RUNNING"
    # Idempotent second claim
    again = mark_assignment_started_on_claim(
        store, tenant_id=tenant.id, assignment_id=disp.assignment.id
    )
    assert again is not None and again.status == "RUNNING"


def test_complete_assignment_idempotent_and_releases_slot(tmp_path: Path) -> None:
    settings, store, env = _boot(tmp_path)
    _headers, user, tenant = _auth(settings, store)
    _bind(store, tenant.id)
    _plan, _pt, orch, assignments, _inst = _seed_orch(store, tenant, user)
    asg = assignments[0]
    disp = dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    )
    assert disp.ok and disp.execute is not None
    mark_assignment_started_on_claim(
        store, tenant_id=tenant.id, assignment_id=asg.id
    )
    execution = disp.execute.execution
    store.update_agent_execution_status(
        tenant_id=tenant.id, execution_id=execution.id, status="SUCCEEDED"
    )

    first = complete_assignment_from_execution(
        store,
        tenant_id=tenant.id,
        execution_id=execution.id,
        repo_root=tmp_path,
        env=env,
        tick=False,
    )
    assert first is not None and first.status == "SUCCEEDED"
    assert first.concurrency_released == 1
    inst = store.get_agent_instance(
        tenant_id=tenant.id, instance_id=asg.agent_instance_id or ""
    )
    assert inst is not None
    assert inst.running_assignment_count == 0
    assert inst.status == "AVAILABLE"

    second = complete_assignment_from_execution(
        store,
        tenant_id=tenant.id,
        execution_id=execution.id,
        repo_root=tmp_path,
        env=env,
        tick=False,
    )
    assert second is not None and second.status == "SUCCEEDED"
    inst2 = store.get_agent_instance(
        tenant_id=tenant.id, instance_id=asg.agent_instance_id or ""
    )
    assert inst2 is not None
    assert inst2.running_assignment_count == 0


def test_dependency_blocks_until_upstream_succeeds(tmp_path: Path) -> None:
    settings, store, env = _boot(tmp_path)
    _headers, user, tenant = _auth(settings, store)
    _bind(store, tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    project = store.ensure_default_project(tenant.id)
    plan, plan_tasks, _ = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Chain",
        goal="A then B",
        tasks=[
            {
                "title": "Task A",
                "acceptance": "A done",
                "affected_paths": ["a.txt"],
                "suggested_role": "explainer",
            },
            {
                "title": "Task B",
                "acceptance": "B done",
                "affected_paths": ["b.txt"],
                "suggested_role": "explainer",
                "depends_on": [],  # filled after create via assignment
            },
        ],
    )
    orch, assignments, _instances = store.create_orchestration_run(
        tenant_id=tenant.id,
        plan_id=plan.id,
        created_by=user.id,
        max_concurrency=4,
    )
    store.transition_orchestration_run(
        tenant_id=tenant.id, run_id=orch.id, action="start", actor_id=user.id
    )
    assignments = store.list_orchestration_assignments(
        tenant_id=tenant.id, run_id=orch.id
    )
    assert len(assignments) >= 2
    a0, a1 = assignments[0], assignments[1]
    # Force B depends on A's plan_task_id
    store.update_orchestration_assignment_status(
        tenant_id=tenant.id,
        assignment_id=a1.id,
        status="READY",
        expected_status="READY",
    )
    # Patch depends_on via raw SQL (depends_on_json)
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE orchestration_assignments SET depends_on_json=? WHERE id=?",
            (json.dumps([a0.plan_task_id]), a1.id),
        )
        conn.commit()
    a1 = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=a1.id)
    assert a1 is not None
    assert a0.plan_task_id in (a1.depends_on or [])

    # Only A should dispatch on first tick
    results = scheduler_tick(
        store,
        tenant_id=tenant.id,
        run_id=orch.id,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    )
    statuses = {
        x.id: store.get_orchestration_assignment(
            tenant_id=tenant.id, assignment_id=x.id
        ).status  # type: ignore[union-attr]
        for x in (a0, a1)
    }
    assert statuses[a0.id] == "QUEUED"
    assert statuses[a1.id] == "READY"

    # Complete A → tick should queue B
    a0 = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=a0.id)
    assert a0 is not None
    mark_assignment_started_on_claim(
        store, tenant_id=tenant.id, assignment_id=a0.id
    )
    execs = store.list_agent_executions(
        tenant.id, orchestration_run_id=orch.id, limit=10
    )
    assert execs
    store.update_agent_execution_status(
        tenant_id=tenant.id, execution_id=execs[0].id, status="SUCCEEDED"
    )
    complete_assignment_from_execution(
        store,
        tenant_id=tenant.id,
        execution_id=execs[0].id,
        repo_root=tmp_path,
        env=env,
        tick=True,
    )
    a1_after = store.get_orchestration_assignment(
        tenant_id=tenant.id, assignment_id=a1.id
    )
    assert a1_after is not None
    assert a1_after.status == "QUEUED"


def test_concurrent_tick_no_double_enqueue(tmp_path: Path) -> None:
    settings, store, env = _boot(tmp_path)
    _headers, user, tenant = _auth(settings, store)
    _bind(store, tenant.id)
    _plan, _pt, orch, assignments, _inst = _seed_orch(
        store, tenant, user, max_concurrency=1
    )
    asg_id = assignments[0].id

    def _tick():
        return scheduler_tick(
            store,
            tenant_id=tenant.id,
            run_id=orch.id,
            repo_root=tmp_path,
            created_by=user.id,
            env=env,
            max_to_start=1,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_tick) for _ in range(4)]
        outs = [f.result() for f in as_completed(futs)]
    ok_count = sum(1 for batch in outs for d in batch if d.ok)
    assert ok_count == 1
    asg = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg_id)
    assert asg is not None and asg.status == "QUEUED"
    assert asg.queue_job_id
    # Exactly one successful dispatch_attempt / queue binding
    attempt_ids = {
        d.assignment.dispatch_attempt_id
        for batch in outs
        for d in batch
        if d.ok and d.assignment is not None
    }
    assert len(attempt_ids) == 1


def test_cancel_assignment_releases_slot(tmp_path: Path) -> None:
    settings, store, env = _boot(tmp_path)
    _headers, user, tenant = _auth(settings, store)
    _bind(store, tenant.id)
    _plan, _pt, _orch, assignments, _inst = _seed_orch(store, tenant, user)
    disp = dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=assignments[0],
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    )
    assert disp.ok
    cancelled = cancel_assignment(
        store,
        tenant_id=tenant.id,
        assignment_id=assignments[0].id,
        actor_user_id=user.id,
        reason="user_cancel",
    )
    assert cancelled is not None and cancelled.status == "CANCELLED"
    assert cancelled.concurrency_released == 1
    inst = store.get_agent_instance(
        tenant_id=tenant.id, instance_id=assignments[0].agent_instance_id or ""
    )
    assert inst is not None
    assert inst.running_assignment_count == 0


def test_disabled_agent_not_selected(tmp_path: Path) -> None:
    settings, store, env = _boot(tmp_path)
    _headers, user, tenant = _auth(settings, store)
    _bind(store, tenant.id)
    _plan, _pt, _orch, assignments, instances = _seed_orch(store, tenant, user)
    store.update_agent_instance_status(
        tenant_id=tenant.id, instance_id=instances[0].id, status="DISABLED"
    )
    decision = select_agent_for_assignment(
        store, tenant_id=tenant.id, assignment=assignments[0]
    )
    assert decision.selected is None
    assert decision.reason in {"no_eligible_agent", "agent_unavailable"} or any(
        r["reason"] == "agent_unavailable" for r in decision.rejected
    )


def test_http_tick_and_assignment_get_cancel(tmp_path: Path) -> None:
    settings, store, env = _boot(tmp_path)
    headers, user, tenant = _auth(settings, store)
    _bind(store, tenant.id)
    _plan, _pt, orch, assignments, _inst = _seed_orch(store, tenant, user)
    asg_id = assignments[0].id

    tick = handle_platform_request(
        method="POST",
        path=f"/api/orchestrations/{orch.id}/tick",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert tick is not None and tick.status == 200
    body = json.loads(tick.body)
    assert len(body.get("executions") or []) >= 1

    got = handle_platform_request(
        method="GET",
        path=f"/api/assignments/{asg_id}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert got is not None and got.status == 200
    asg_body = json.loads(got.body)["assignment"]
    assert asg_body["status"] == "QUEUED"
    assert asg_body["dispatch_attempt_id"]

    cancelled = handle_platform_request(
        method="POST",
        path=f"/api/assignments/{asg_id}/cancel",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"reason": "stop"}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert cancelled is not None and cancelled.status == 200
    assert json.loads(cancelled.body)["assignment"]["status"] == "CANCELLED"


def test_retry_pending_on_failure_under_max_retries(tmp_path: Path) -> None:
    settings, store, env = _boot(tmp_path)
    _headers, user, tenant = _auth(settings, store)
    _bind(store, tenant.id)
    _plan, _pt, orch, assignments, _inst = _seed_orch(store, tenant, user)
    asg = assignments[0]
    disp = dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    )
    assert disp.ok and disp.execute is not None
    mark_assignment_started_on_claim(
        store, tenant_id=tenant.id, assignment_id=asg.id
    )
    store.update_agent_execution_status(
        tenant_id=tenant.id,
        execution_id=disp.execute.execution.id,
        status="FAILED",
        error="boom",
    )
    updated = complete_assignment_from_execution(
        store,
        tenant_id=tenant.id,
        execution_id=disp.execute.execution.id,
        repo_root=tmp_path,
        env=env,
        tick=False,
    )
    assert updated is not None
    assert updated.status == "RETRY_PENDING"
    assert updated.retry_count == 1
    assert updated.concurrency_released == 1
