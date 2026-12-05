"""P6: Orchestrator team planning and run lifecycle."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.orchestrator import normalize_role
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore


def _settings(tmp_path: Path):
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(tmp_path / "platform.sqlite3"),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth_headers(settings, store, login: str = "alice"):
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


def test_normalize_role_heuristics() -> None:
    assert normalize_role("reviewer") == "reviewer"
    assert normalize_role(None, title="Write unit tests") == "tester"
    assert normalize_role(None, title="Implement login") == "coder"


def test_orchestration_api_lifecycle(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth_headers(settings, store)
    project = store.ensure_default_project(tenant.id)

    plan, _tasks, _decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Docs update",
        goal="Update documentation wording",
        tasks=[
            {
                "title": "Edit README",
                "acceptance": "README updated",
                "affected_paths": ["README.md"],
                "suggested_role": "explainer",
            },
            {
                "title": "Polish copy",
                "acceptance": "typos fixed",
                "affected_paths": ["docs/guide.md"],
                "suggested_role": "explainer",
            },
        ],
    )
    assert plan.status == "READY"

    created = handle_platform_request(
        method="POST",
        path="/api/orchestrations",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"plan_id": plan.id}).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert created is not None and created.status == 200
    body = json.loads(created.body)
    run = body["orchestration"]
    assert run["status"] == "PLANNED"
    assert run["trace_id"].startswith("tr_")
    assert len(body["assignments"]) == 2
    assert len(body["instances"]) == 2
    run_id = run["id"]

    started = handle_platform_request(
        method="POST",
        path=f"/api/orchestrations/{run_id}/start",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
    )
    assert started is not None and started.status == 200
    assert json.loads(started.body)["orchestration"]["status"] == "RUNNING"

    paused = handle_platform_request(
        method="POST",
        path=f"/api/orchestrations/{run_id}/pause",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
    )
    assert paused is not None and paused.status == 200
    assert json.loads(paused.body)["orchestration"]["status"] == "PAUSED"

    detail = handle_platform_request(
        method="GET",
        path=f"/api/orchestrations/{run_id}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    assert detail is not None and detail.status == 200
    detail_body = json.loads(detail.body)
    assert len(detail_body["events"]) >= 3
    assert detail_body["orchestration"]["status"] == "PAUSED"


def test_orchestration_rejects_unapproved_high_risk(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth_headers(settings, store)
    project = store.ensure_default_project(tenant.id)
    plan, _tasks, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth change",
        tech_approach="touch authentication",
        tasks=[{"title": "Change oauth", "affected_paths": ["auth/oauth.py"]}],
    )
    assert plan.status == "AWAITING_APPROVAL"
    assert decision is not None

    bad = handle_platform_request(
        method="POST",
        path="/api/orchestrations",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"plan_id": plan.id}).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert bad is not None and bad.status == 400
    assert json.loads(bad.body)["error"] == "plan_not_executable"
