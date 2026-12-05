"""Agent B: B4 concurrency — in-process threads + optional multi-process probe."""

from __future__ import annotations

import multiprocessing as mp
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from issue_fix_bot.platform.assignment_scheduler import (
    dispatch_assignment,
    mark_assignment_started_on_claim,
)
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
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
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8802",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "c",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "s",
        "ISSUE_FIX_BOT_SESSION_SECRET": "b4-conc-secret",
    }
    settings = load_platform_settings(repo_root=tmp, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _setup(tmp: Path):
    settings, store, env = _boot(tmp)
    user = store.upsert_user_from_github(
        {"id": 811, "login": "b4conc", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    store.upsert_installation(
        tenant_id=tenant.id,
        installation_id=811,
        account_login="b4conc",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant.id,
        installation_id=811,
        full_name="b4conc/demo",
        private=False,
        default_branch="main",
        enabled=True,
    )
    store.ensure_builtin_agent_templates(tenant.id)
    project = store.ensure_default_project(tenant.id)
    plan, _, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="conc",
        goal="docs",
        tasks=[
            {
                "title": "t",
                "affected_paths": ["README.md"],
                "suggested_role": "explainer",
            }
        ],
        created_by=user.id,
    )
    if decision is not None:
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
        max_concurrency=4,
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
    asg = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg.id)
    assert asg is not None
    return store, env, user, tenant, asg, instances[0]


def test_thread_dispatch_single_winner(tmp_path: Path) -> None:
    store, env, user, tenant, asg, inst = _setup(tmp_path)

    def _once():
        fresh = store.get_orchestration_assignment(
            tenant_id=tenant.id, assignment_id=asg.id
        )
        assert fresh is not None
        return dispatch_assignment(
            store,
            tenant_id=tenant.id,
            assignment=fresh,
            repo_root=tmp_path,
            created_by=user.id,
            env=env,
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_once) for _ in range(8)]
        results = [f.result() for f in as_completed(futs)]
    wins = [r for r in results if r.ok]
    assert len(wins) == 1, f"expected 1 dispatch win, got {len(wins)}"
    final = store.get_orchestration_assignment(
        tenant_id=tenant.id, assignment_id=asg.id
    )
    assert final is not None and final.status == "QUEUED"
    # Agent slot should be 1 (or released only on complete — after dispatch held)
    inst2 = store.get_agent_instance(tenant_id=tenant.id, instance_id=inst.id)
    assert inst2 is not None
    assert inst2.running_assignment_count == 1


def test_thread_claim_single_started_at(tmp_path: Path) -> None:
    store, env, user, tenant, asg, inst = _setup(tmp_path)
    assert dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    ).ok

    def _claim():
        return mark_assignment_started_on_claim(
            store, tenant_id=tenant.id, assignment_id=asg.id
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = [f.result() for f in as_completed([pool.submit(_claim) for _ in range(8)])]
    statuses = {r.status for r in rows if r is not None}
    assert statuses == {"RUNNING"}
    started_ats = {r.started_at for r in rows if r is not None}
    assert len(started_ats) == 1


def test_agent_max_concurrent_blocks_second_assignment(tmp_path: Path) -> None:
    store, env, user, tenant, asg, inst = _setup(tmp_path)
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE agent_instances SET max_concurrent_assignments=1, "
            "running_assignment_count=0 WHERE id=?",
            (inst.id,),
        )
        conn.commit()
    assert dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    ).ok
    # Second synthetic READY assignment same agent
    asg2_id = None
    with store.db.connect() as conn:
        import secrets

        asg2_id = f"oas_{secrets.token_hex(6)}"
        conn.execute(
            "INSERT INTO orchestration_assignments "
            "(id, run_id, tenant_id, plan_task_id, agent_instance_id, template_id, "
            "role, parallel_group, depends_on_json, status, sort_order, priority, "
            "retry_count, max_retries, concurrency_released, created_at, updated_at) "
            "SELECT ?, run_id, tenant_id, plan_task_id, agent_instance_id, template_id, "
            "role, parallel_group, depends_on_json, 'READY', sort_order+1, 0, 0, 2, 0, "
            "created_at, updated_at FROM orchestration_assignments WHERE id=?",
            (asg2_id, asg.id),
        )
        conn.commit()
    asg2 = store.get_orchestration_assignment(tenant_id=tenant.id, assignment_id=asg2_id)
    assert asg2 is not None
    r2 = dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg2,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    )
    assert not r2.ok
    assert r2.error in {"concurrency_limit", "no_eligible_agent"}
    inst2 = store.get_agent_instance(tenant_id=tenant.id, instance_id=inst.id)
    assert inst2 is not None
    assert inst2.running_assignment_count == 1


def _mp_claim_worker(db_path: str, tenant_id: int, assignment_id: str, out_q):
    store = PlatformStore(PlatformDB(db_path))
    row = mark_assignment_started_on_claim(
        store, tenant_id=tenant_id, assignment_id=assignment_id
    )
    out_q.put(None if row is None else row.status)


def test_multiprocess_claim_probe(tmp_path: Path) -> None:
    """Real multi-process claim against shared SQLite file.

    File-queue cross-process safety is a known limitation; this probes Assignment
    QUEUED→RUNNING conditional update under multiple processes.
    """
    store, env, user, tenant, asg, inst = _setup(tmp_path)
    assert dispatch_assignment(
        store,
        tenant_id=tenant.id,
        assignment=asg,
        repo_root=tmp_path,
        created_by=user.id,
        env=env,
    ).ok
    db_path = str(store.db.path)
    # Close connections before forking/spawning workers on Windows
    del store

    ctx = mp.get_context("spawn")
    out_q: mp.Queue = ctx.Queue()
    procs = [
        ctx.Process(
            target=_mp_claim_worker,
            args=(db_path, tenant.id, asg.id, out_q),
        )
        for _ in range(4)
    ]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=30)
        assert p.exitcode == 0
    statuses = [out_q.get(timeout=5) for _ in range(4)]
    assert all(s == "RUNNING" for s in statuses)
    store2 = PlatformStore(PlatformDB(db_path))
    final = store2.get_orchestration_assignment(
        tenant_id=tenant.id, assignment_id=asg.id
    )
    assert final is not None and final.status == "RUNNING"
