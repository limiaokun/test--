"""Agent B independent QA: B4 Assignment model, state machine, capability, priority, cancel, audit."""

from __future__ import annotations

import json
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
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8801",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "b4b",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "b4b",
        "ISSUE_FIX_BOT_SESSION_SECRET": "b4-ind-qa-secret",
    }
    settings = load_platform_settings(repo_root=tmp, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store, *, login="b4ind", uid=801):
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


def _bind(store, tenant_id: int, full_name="b4ind/demo") -> None:
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=801,
        account_login=full_name.split("/")[0],
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=801,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
    )


def _seed_orch(tmp: Path, *, tasks=None, max_concurrency=4, approve=True):
    settings, store, env = _boot(tmp)
    headers, user, tenant = _auth(settings, store)
    _bind(store, tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    project = store.ensure_default_project(tenant.id)
    task_list = tasks or [
        {
            "title": "Docs",
            "acceptance": "ok",
            "affected_paths": ["README.md"],
            "suggested_role": "explainer",
        }
    ]
    plan, plan_tasks, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="B4 QA plan",
        goal="docs only",
        tasks=task_list,
        created_by=user.id,
    )
    if approve and decision is not None:
        store.resolve_decision(
            tenant_id=tenant.id,
            decision_id=decision.id,
            outcome="APPROVED",
            decided_by=user.id,
        )
    elif approve and decision is None:
        # low-risk may auto-allow without decision — force APPROVED path via resolve if any
        pass
    orch, assignments, instances = store.create_orchestration_run(
        tenant_id=tenant.id,
        plan_id=plan.id,
        created_by=user.id,
        max_concurrency=max_concurrency,
    )
    store.transition_orchestration_run(
        tenant_id=tenant.id, run_id=orch.id, action="start", actor_id=user.id
    )
    return (
        settings,
        store,
        env,
        headers,
        user,
        tenant,
        project,
        plan,
        orch,
        assignments,
        instances,
        plan_tasks,
    )


# ---------- Model ----------


def test_mdl_assignment_persists_capabilities_and_retries(tmp_path: Path) -> None:
    (
        _settings,
        store,
        _env,
        _headers,
        _user,
        tenant,
        _project,
        _plan,
        orch,
        assignments,
        _instances,
        _plan_tasks,
    ) = _seed_orch(tmp_path)
    # Refresh after orch start (PENDING→READY in DB; create return is stale)
    asg = store.get_orchestration_assignment(
        tenant_id=tenant.id, assignment_id=assignments[0].id
    )
    assert asg is not None
    assert asg.id.startswith("orcas_")
    assert asg.run_id == orch.id
    assert asg.tenant_id == tenant.id
    assert asg.agent_instance_id
    assert asg.plan_task_id
    assert asg.status == "READY"
    caps = ["backend_development", "code_analysis"]
    updated = store.update_orchestration_assignment_status(
        tenant_id=tenant.id,
        assignment_id=asg.id,
        status=asg.status,
        expected_status=asg.status,
        required_capabilities=caps,
        priority=10,
    )
    assert updated is not None
    assert updated.required_capabilities == caps
    assert updated.priority == 10
    assert updated.retry_count == 0
    assert updated.max_retries >= 0
    # Project via orchestration run
    run = store.get_orchestration_run(tenant_id=tenant.id, run_id=orch.id)
    assert run is not None and run.project_id is not None


def test_mdl_cross_tenant_get_assignment_isolated(tmp_path: Path) -> None:
    settings, store, env, _headers, _user, tenant, *_rest = _seed_orch(tmp_path)
    assignments = _rest[3]
    asg = assignments[0]
    _, user_b, tenant_b = _auth(settings, store, login="other", uid=802)
    assert tenant_b.id != tenant.id
    leaked = store.get_orchestration_assignment(
        tenant_id=tenant_b.id, assignment_id=asg.id
    )
    assert leaked is None
    resp = handle_platform_request(
        method="GET",
        path=f"/api/assignments/{asg.id}",
        headers=_auth(settings, store, login="other", uid=802)[0],
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    # foreign session → 404
    assert resp is not None and resp.status == 404


# ---------- State machine ----------


def test_sm_happy_path_ready_queued_running_succeeded(tmp_path: Path) -> None:
    settings, store, env, _headers, user, tenant, *_rest = _seed_orch(tmp_path)
    orch, assignments, instances = _rest[2], _rest[3], _rest[4]
    asg = assignments[0]
    # After create+start transition assignments typically READY
    assert asg.status in {"PENDING", "READY"}
    # Move to READY if still PENDING
    if asg.status == "PENDING":
        store.update_orchestration_assignment_status(
            tenant_id=tenant.id,
            assignment_id=asg.id,
            status="READY",
            expected_status="PENDING",
        )
        asg = store.get_orchestration_assignment(
            tenant_id=tenant.id, assignment_id=asg.id
        )
        assert asg is not None

    disp = dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    )
    assert disp.ok, disp.error
    asg = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg.id)
    assert asg is not None and asg.status == "QUEUED"
    assert asg.queued_at
    assert asg.dispatch_attempt_id

    started = mark_assignment_started_on_claim(
        store, tenant_id=tenant.id, assignment_id=asg.id
    )
    assert started is not None and started.status == "RUNNING"
    assert started.started_at

    # Fabricate SUCCEEDED execution linked to assignment
    ex = store.create_agent_execution(
        tenant_id=tenant.id,
        agent_instance_id=asg.agent_instance_id or instances[0].id,
        orchestration_run_id=orch.id,
        assignment_id=asg.id,
        platform_task_id=asg.queue_job_id or asg.id,
        status="SUCCEEDED",
        created_by=user.id,
    )
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE agent_executions SET status='SUCCEEDED', finished_at=created_at "
            "WHERE id=?",
            (ex.id,),
        )
        conn.commit()
    done = complete_assignment_from_execution(
        store,
        tenant_id=tenant.id,
        execution_id=ex.id,
        actor_user_id=user.id,
        repo_root=tmp_path,
        env=env,
        tick=False,
    )
    assert done is not None and done.status == "SUCCEEDED"
    assert done.completed_at
    assert done.concurrency_released == 1


def test_sm_illegal_transitions_rejected(tmp_path: Path) -> None:
    (
        _settings,
        store,
        _env,
        _headers,
        user,
        tenant,
        _project,
        _plan,
        _orch,
        assignments,
        _instances,
        _plan_tasks,
    ) = _seed_orch(tmp_path)
    asg = assignments[0]
    # PENDING/READY → SUCCEEDED without going through RUNNING should fail conditional update
    bad = store.update_orchestration_assignment_status(
        tenant_id=tenant.id,
        assignment_id=asg.id,
        status="SUCCEEDED",
        expected_status=["RUNNING", "QUEUED"],
    )
    assert bad is None
    cur = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg.id)
    assert cur is not None and cur.status != "SUCCEEDED"

    # Force CANCELLED then try RUNNING
    cancel_assignment(
        store, tenant_id=tenant.id, assignment_id=asg.id, actor_user_id=user.id
    )
    again = store.update_orchestration_assignment_status(
        tenant_id=tenant.id,
        assignment_id=asg.id,
        status="RUNNING",
        expected_status=["QUEUED"],
    )
    assert again is None
    cur = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg.id)
    assert cur is not None and cur.status == "CANCELLED"


def test_sm_duplicate_running_claim_idempotent(tmp_path: Path) -> None:
    settings, store, env, _headers, user, tenant, *_rest = _seed_orch(tmp_path)
    assignments = _rest[3]
    asg = assignments[0]
    if asg.status == "PENDING":
        store.update_orchestration_assignment_status(
            tenant_id=tenant.id,
            assignment_id=asg.id,
            status="READY",
            expected_status="PENDING",
        )
        asg = store.get_orchestration_assignment(
            tenant_id=tenant.id, assignment_id=asg.id
        )
        assert asg is not None
    assert dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    ).ok
    r1 = mark_assignment_started_on_claim(
        store, tenant_id=tenant.id, assignment_id=asg.id
    )
    r2 = mark_assignment_started_on_claim(
        store, tenant_id=tenant.id, assignment_id=asg.id
    )
    assert r1 is not None and r2 is not None
    assert r1.status == "RUNNING" and r2.status == "RUNNING"
    # Only one started_at path; second is idempotent read
    assert r1.started_at == r2.started_at


# ---------- Capability ----------


def test_cap_matching_matrix() -> None:
    assert agent_satisfies_capabilities(
        ["code", "patch"], ["backend_development"]
    )
    assert agent_satisfies_capabilities(["review"], ["code_review"])
    assert not agent_satisfies_capabilities(["review"], ["backend_development"])
    assert agent_satisfies_capabilities(
        ["code", "patch", "readonly"],
        ["backend_development", "code_analysis"],
    )
    assert not agent_satisfies_capabilities(
        ["code"], ["backend_development", "test"]
    )


def test_cap_disabled_and_concurrency_excluded(tmp_path: Path) -> None:
    (
        _settings,
        store,
        _env,
        _headers,
        _user,
        tenant,
        _project,
        _plan,
        _orch,
        assignments,
        instances,
        _plan_tasks,
    ) = _seed_orch(tmp_path)
    asg = assignments[0]
    inst = instances[0]
    store.update_agent_instance_status(
        tenant_id=tenant.id, instance_id=inst.id, status="DISABLED"
    )
    # refresh assignment required caps
    store.update_orchestration_assignment_status(
        tenant_id=tenant.id,
        assignment_id=asg.id,
        status=asg.status,
        expected_status=asg.status,
        required_capabilities=["documentation"],
    )
    asg = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg.id)
    assert asg is not None
    decision = select_agent_for_assignment(
        store, tenant_id=tenant.id, assignment=asg
    )
    assert decision.selected is None
    assert decision.reason in {"no_eligible_agent", "no_candidate_agents"}
    assert any(r["reason"] == "agent_unavailable" for r in decision.rejected)

    # Re-enable but hit concurrency
    store.update_agent_instance_status(
        tenant_id=tenant.id, instance_id=inst.id, status="AVAILABLE"
    )
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE agent_instances SET max_concurrent_assignments=1, "
            "running_assignment_count=1 WHERE id=?",
            (inst.id,),
        )
        conn.commit()
    decision2 = select_agent_for_assignment(
        store, tenant_id=tenant.id, assignment=asg
    )
    assert decision2.selected is None
    assert any(r["reason"] == "concurrency_limit" for r in decision2.rejected)


# ---------- Priority ----------


def test_priority_order_in_tick(tmp_path: Path) -> None:
    tasks = [
        {
            "title": "low",
            "acceptance": "a",
            "affected_paths": ["a.md"],
            "suggested_role": "explainer",
        },
        {
            "title": "high",
            "acceptance": "b",
            "affected_paths": ["b.md"],
            "suggested_role": "explainer",
        },
        {
            "title": "mid",
            "acceptance": "c",
            "affected_paths": ["c.md"],
            "suggested_role": "explainer",
        },
    ]
    settings, store, env, _headers, user, tenant, *_rest = _seed_orch(
        tmp_path, tasks=tasks, max_concurrency=1
    )
    plan, orch, assignments = _rest[1], _rest[2], _rest[3]
    by_title = {}
    for a in assignments:
        fresh = store.get_orchestration_assignment(
            tenant_id=tenant.id, assignment_id=a.id
        )
        assert fresh is not None
        pt = None
        for t in store.list_plan_tasks(tenant_id=tenant.id, plan_id=plan.id):
            if t.id == fresh.plan_task_id:
                pt = t
                break
        assert pt is not None
        by_title[pt.title] = fresh
        upd = store.update_orchestration_assignment_status(
            tenant_id=tenant.id,
            assignment_id=fresh.id,
            status="READY",
            expected_status=fresh.status,
            priority={"low": 1, "mid": 5, "high": 100}[pt.title],
        )
        assert upd is not None
        by_title[pt.title] = upd
    # Only first by priority should dispatch with budget 1
    results = scheduler_tick(
        store,
        tenant_id=tenant.id,
        run_id=orch.id,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
        max_to_start=1,
    )
    assert len(results) == 1
    assert results[0].ok
    queued = [
        a
        for a in store.list_orchestration_assignments(
            tenant_id=tenant.id, run_id=orch.id
        )
        if a.status == "QUEUED"
    ]
    assert len(queued) == 1
    assert queued[0].id == by_title["high"].id


# ---------- Cancel ----------


def test_cancel_before_queue_blocks_dispatch(tmp_path: Path) -> None:
    settings, store, env, _headers, user, tenant, *_rest = _seed_orch(tmp_path)
    assignments = _rest[3]
    asg = assignments[0]
    cancel_assignment(
        store, tenant_id=tenant.id, assignment_id=asg.id, actor_user_id=user.id
    )
    asg = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg.id)
    assert asg is not None and asg.status == "CANCELLED"
    disp = dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    )
    assert not disp.ok
    audits = store.list_audit_logs(tenant_id=tenant.id, limit=100)
    assert any(a.action == "assignment.cancelled" for a in audits)


def test_cancel_queued_prevents_second_claim_transition(tmp_path: Path) -> None:
    settings, store, env, _headers, user, tenant, *_rest = _seed_orch(tmp_path)
    assignments = _rest[3]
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
    assert dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    ).ok
    cancel_assignment(
        store, tenant_id=tenant.id, assignment_id=asg.id, actor_user_id=user.id
    )
    # Claim transition expects QUEUED — must not move CANCELLED → RUNNING
    started = mark_assignment_started_on_claim(
        store, tenant_id=tenant.id, assignment_id=asg.id
    )
    assert started is not None and started.status == "CANCELLED"


# ---------- Audit smoke ----------


def test_audit_dispatch_and_lifecycle_events(tmp_path: Path) -> None:
    settings, store, env, _headers, user, tenant, *_rest = _seed_orch(tmp_path)
    assignments = _rest[3]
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
    assert dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    ).ok
    mark_assignment_started_on_claim(
        store, tenant_id=tenant.id, assignment_id=asg.id
    )
    actions = {a.action for a in store.list_audit_logs(tenant_id=tenant.id, limit=200)}
    assert "assignment.queued" in actions
    assert "assignment.started" in actions
    # Ensure no obvious secrets dumped in details
    for a in store.list_audit_logs(tenant_id=tenant.id, limit=200):
        blob = json.dumps(a.detail or {})
        assert "oauth" not in blob.lower()
        assert "client_secret" not in blob.lower()
