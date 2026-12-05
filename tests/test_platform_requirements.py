"""P2: Requirement Center model + API."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.http_api import handle_platform_request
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


def test_requirement_store_crud(tmp_path: Path) -> None:
    _, store, _ = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 11, "login": "req-user", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    project = store.ensure_default_project(tenant.id)

    created = store.create_requirement(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Add dark mode",
        description="theme toggle",
        req_type="Feature",
        priority="high",
        created_by=user.id,
    )
    assert created.id.startswith("req_")
    assert created.status == "NEW"
    assert created.project_id == project.id

    listed = store.list_requirements(tenant.id, project_id=project.id)
    assert len(listed) == 1
    assert listed[0].title == "Add dark mode"

    updated = store.update_requirement(
        tenant_id=tenant.id,
        requirement_id=created.id,
        status="TRIAGED",
        priority="critical",
    )
    assert updated is not None
    assert updated.status == "TRIAGED"
    assert updated.priority == "critical"


def test_requirements_api_crud(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth_headers(settings, store)
    project = store.ensure_default_project(tenant.id)

    created = handle_platform_request(
        method="POST",
        path="/api/requirements",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps(
            {
                "title": "Fix login redirect",
                "project_id": project.id,
                "req_type": "Bug",
                "priority": "high",
                "description": "oauth next param",
            }
        ).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert created is not None and created.status == 200
    body = json.loads(created.body)
    req = body["requirement"]
    assert req["title"] == "Fix login redirect"
    assert req["req_type"] == "Bug"
    assert req["workspace_id"] == tenant.id
    req_id = req["id"]

    listed = handle_platform_request(
        method="GET",
        path=f"/api/requirements?project_id={project.id}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    assert listed is not None and listed.status == 200
    items = json.loads(listed.body)["requirements"]
    assert any(r["id"] == req_id for r in items)

    detail = handle_platform_request(
        method="GET",
        path=f"/api/requirements/{req_id}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    assert detail is not None and detail.status == 200
    assert json.loads(detail.body)["requirement"]["id"] == req_id

    patched = handle_platform_request(
        method="PATCH",
        path=f"/api/requirements/{req_id}",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"status": "IN_PROGRESS", "priority": "critical"}).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert patched is not None and patched.status == 200
    updated = json.loads(patched.body)["requirement"]
    assert updated["status"] == "IN_PROGRESS"
    assert updated["priority"] == "critical"


def test_requirements_api_rejects_bad_status(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth_headers(settings, store)
    project = store.ensure_default_project(tenant.id)

    bad = handle_platform_request(
        method="POST",
        path="/api/requirements",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps(
            {
                "title": "x",
                "project_id": project.id,
                "status": "NOPE",
            }
        ).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert bad is not None and bad.status == 400
    assert json.loads(bad.body)["error"] == "invalid_status"
