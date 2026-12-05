"""P0 Validation Center: suites, sync run, logs, evidence, cancel, timeout, idempotency."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.platform.validation.persistence import ValidationStore
from issue_fix_bot.platform.validation.run_manager import (
    create_and_enqueue_run,
    request_cancel,
)
from issue_fix_bot.platform.validation.runner import execute_validation_run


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


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    return {"Cookie": cookie.split(";", 1)[0]}, user, tenant


def test_validation_tables_created(tmp_path: Path) -> None:
    _cfg, store, _env = _settings(tmp_path)
    with store.db.connect() as conn:
        names = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'test_%'"
            ).fetchall()
        }
    assert "test_suites" in names
    assert "test_runs" in names
    assert "test_run_logs" in names
    assert "test_evidence" in names


def test_overview_registers_smoke_and_sync_run_passes(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth(settings, store)

    overview = handle_platform_request(
        method="GET",
        path="/api/validation/overview",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert overview is not None and overview.status == 200
    body = json.loads(overview.body)
    assert body["total_cases"] >= 3
    assert any(m["key"] == "smoke" for m in body["modules"])
    assert any(m["key"] == "p0_demo" for m in body["modules"])
    smoke = next(m for m in body["modules"] if m["key"] == "smoke")
    assert smoke["status"] == "NOT_RUN"

    suites = handle_platform_request(
        method="GET",
        path="/api/validation/suites",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert suites is not None and suites.status == 200
    suite_list = json.loads(suites.body)["suites"]
    smoke_suite = next(s for s in suite_list if s["key"] == "smoke")

    ran = handle_platform_request(
        method="POST",
        path=f"/api/validation/suites/{smoke_suite['id']}/runs",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"sync": True}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert ran is not None and ran.status == 200, getattr(ran, "body", None)
    run = json.loads(ran.body)["run"]
    assert run["status"] == "PASSED"
    assert run["summary"]["passed"] >= 3
    assert run["summary"]["failed"] == 0

    detail = handle_platform_request(
        method="GET",
        path=f"/api/validation/runs/{run['id']}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert detail is not None and detail.status == 200
    detail_body = json.loads(detail.body)
    assert len(detail_body["case_runs"]) >= 3

    logs = handle_platform_request(
        method="GET",
        path=f"/api/validation/runs/{run['id']}/logs",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert logs is not None and logs.status == 200
    log_body = json.loads(logs.body)
    assert len(log_body["logs"]) >= 3
    assert any("运行结束" in item["message"] for item in log_body["logs"])

    evidence = handle_platform_request(
        method="GET",
        path=f"/api/validation/runs/{run['id']}/evidence",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert evidence is not None and evidence.status == 200
    ev = json.loads(evidence.body)["evidence"]
    assert any(item["evidence_type"] == "LOG" for item in ev)

    again = handle_platform_request(
        method="GET",
        path=f"/api/validation/runs/{run['id']}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert again is not None and json.loads(again.body)["run"]["status"] == "PASSED"

    overview2 = handle_platform_request(
        method="GET",
        path="/api/validation/overview",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert overview2 is not None
    smoke2 = next(
        m for m in json.loads(overview2.body)["modules"] if m["key"] == "smoke"
    )
    assert smoke2["status"] == "PASSED"


def test_cancel_queued_run(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth(settings, store)
    vstore = ValidationStore(store)
    vstore.ensure_builtins(tenant.id)
    suite = vstore.get_suite_by_key(tenant_id=tenant.id, key="smoke")
    assert suite is not None

    run = create_and_enqueue_run(
        store,
        tenant_id=tenant.id,
        repo_root=tmp_path,
        run_type="SUITE",
        suite_id=suite.id,
        triggered_by="alice",
        sync=False,
    )
    assert run.status == "QUEUED"
    assert run.queue_job_id

    cancelled = handle_platform_request(
        method="POST",
        path=f"/api/validation/runs/{run.id}/cancel",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert cancelled is not None and cancelled.status == 200
    body = json.loads(cancelled.body)["run"]
    assert body["status"] == "CANCELLED"
    assert body["cancel_requested"] is True


def test_cancel_running_case_does_not_pass(tmp_path: Path) -> None:
    """Cancel mid-flight must not leave case_run as PASSED (假取消回归)."""
    _settings_obj, store, _env = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    vstore = ValidationStore(store)
    vstore.ensure_builtins(tenant.id)
    case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-P0-CANCEL-DEMO")
    assert case is not None

    run = create_and_enqueue_run(
        store,
        tenant_id=tenant.id,
        repo_root=tmp_path,
        run_type="CASE",
        case_id=case.id,
        triggered_by="alice",
        sync=False,
        force_new=True,
    )
    assert run.status == "QUEUED"

    done = threading.Event()
    holder: dict[str, object] = {}

    def _worker() -> None:
        try:
            holder["result"] = execute_validation_run(
                store, tenant_id=tenant.id, run_id=run.id, repo_root=tmp_path
            )
        finally:
            done.set()

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()

    # Wait until RUNNING then cancel
    deadline = time.time() + 5
    while time.time() < deadline:
        fresh = vstore.get_run(tenant_id=tenant.id, run_id=run.id)
        if fresh and fresh.status == "RUNNING":
            break
        time.sleep(0.05)
    cancelled = request_cancel(
        store, tenant_id=tenant.id, run_id=run.id, repo_root=tmp_path
    )
    assert cancelled.cancel_requested is True
    # While still executing, must NOT pretend the whole run is finished CANCELLED
    # with a PASSED case — status may still be RUNNING until runner finishes.
    mid = vstore.get_run(tenant_id=tenant.id, run_id=run.id)
    assert mid is not None
    assert mid.cancel_requested is True

    assert done.wait(timeout=10)
    final = vstore.get_run(tenant_id=tenant.id, run_id=run.id)
    assert final is not None
    assert final.status == "CANCELLED"
    case_runs = vstore.list_case_runs(tenant_id=tenant.id, run_id=run.id)
    assert len(case_runs) == 1
    assert case_runs[0].status == "CANCELLED"
    assert case_runs[0].status != "PASSED"
    assert int(final.summary.get("cancelled") or 0) >= 1
    assert int(final.summary.get("passed") or 0) == 0


def test_idempotent_duplicate_submit(tmp_path: Path) -> None:
    _cfg, store, _env = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    vstore = ValidationStore(store)
    vstore.ensure_builtins(tenant.id)
    suite = vstore.get_suite_by_key(tenant_id=tenant.id, key="smoke")
    assert suite is not None

    first = create_and_enqueue_run(
        store,
        tenant_id=tenant.id,
        repo_root=tmp_path,
        run_type="SUITE",
        suite_id=suite.id,
        sync=False,
    )
    second = create_and_enqueue_run(
        store,
        tenant_id=tenant.id,
        repo_root=tmp_path,
        run_type="SUITE",
        suite_id=suite.id,
        sync=False,
    )
    assert first.id == second.id
    assert first.status == "QUEUED"


def test_timeout_demo_case(tmp_path: Path) -> None:
    _cfg, store, _env = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    vstore = ValidationStore(store)
    vstore.ensure_builtins(tenant.id)
    case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-P0-TIMEOUT-DEMO")
    assert case is not None

    run = create_and_enqueue_run(
        store,
        tenant_id=tenant.id,
        repo_root=tmp_path,
        run_type="CASE",
        case_id=case.id,
        sync=True,
        force_new=True,
    )
    assert run.status == "TIMEOUT"
    case_runs = vstore.list_case_runs(tenant_id=tenant.id, run_id=run.id)
    assert case_runs[0].status == "TIMEOUT"


def test_fail_demo_case(tmp_path: Path) -> None:
    _cfg, store, _env = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    vstore = ValidationStore(store)
    vstore.ensure_builtins(tenant.id)
    case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-P0-FAIL-DEMO")
    assert case is not None

    run = create_and_enqueue_run(
        store,
        tenant_id=tenant.id,
        repo_root=tmp_path,
        run_type="CASE",
        case_id=case.id,
        sync=True,
        force_new=True,
    )
    assert run.status == "FAILED"
    case_runs = vstore.list_case_runs(tenant_id=tenant.id, run_id=run.id)
    assert case_runs[0].status == "FAILED"
    assert "1 == 2" in (case_runs[0].error_message or "")


def test_environment_unavailable_blocks(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth(settings, store)
    vstore = ValidationStore(store)
    vstore.ensure_builtins(tenant.id)
    local = vstore.ensure_default_environment(tenant.id)
    vstore.update_environment_status(
        tenant_id=tenant.id,
        environment_id=local.id,
        status="UNAVAILABLE",
        config={**local.config, "force_unavailable": True},
    )
    case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-SMOKE-001")
    assert case is not None

    ran = handle_platform_request(
        method="POST",
        path=f"/api/validation/cases/{case.id}/runs",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps(
            {"sync": True, "environment_id": local.id}
        ).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert ran is not None and ran.status == 200
    body = json.loads(ran.body)["run"]
    assert body["status"] == "BLOCKED"


def test_case_detail_and_single_case_run(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth(settings, store)
    vstore = ValidationStore(store)
    vstore.ensure_builtins(tenant.id)
    case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-SMOKE-001")
    assert case is not None

    detail = handle_platform_request(
        method="GET",
        path=f"/api/validation/cases/{case.id}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert detail is not None and detail.status == 200
    assert json.loads(detail.body)["case"]["key"] == "TC-SMOKE-001"

    ran = handle_platform_request(
        method="POST",
        path=f"/api/validation/cases/{case.id}/runs",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"sync": True}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert ran is not None and ran.status == 200
    assert json.loads(ran.body)["run"]["status"] == "PASSED"
