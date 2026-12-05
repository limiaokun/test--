"""P5: Agent Registry templates and instances."""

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


def test_builtin_templates_seeded(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, _tenant = _auth_headers(settings, store)

    listed = handle_platform_request(
        method="GET",
        path="/api/agents/templates",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    assert listed is not None and listed.status == 200
    templates = json.loads(listed.body)["templates"]
    slugs = {t["slug"] for t in templates}
    assert {"coder", "reviewer", "planner", "explainer", "tester"} <= slugs
    assert all(t["builtin"] for t in templates if t["slug"] == "coder")


def test_create_instance_from_template(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, _tenant = _auth_headers(settings, store)

    listed = handle_platform_request(
        method="GET",
        path="/api/agents/templates",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    templates = json.loads(listed.body)["templates"]
    coder = next(t for t in templates if t["slug"] == "coder")

    created = handle_platform_request(
        method="POST",
        path="/api/agents/instances",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"template_id": coder["id"], "name": "Coder run 1"}).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert created is not None and created.status == 200
    instance = json.loads(created.body)["instance"]
    assert instance["template_id"] == coder["id"]
    assert instance["status"] == "CREATED"
    assert instance["template_version_id"]

    detail = handle_platform_request(
        method="GET",
        path=f"/api/agents/templates/{coder['id']}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    assert detail is not None and detail.status == 200
    body = json.loads(detail.body)
    assert body["latest_version"]["version_no"] == 1
    assert "code" in body["latest_version"]["capabilities"]
