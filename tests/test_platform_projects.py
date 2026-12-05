"""P1: Project model + API under tenant workspace."""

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


def test_default_project_created_with_user(tmp_path: Path) -> None:
    _, store, _ = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 9, "login": "carol", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    projects = store.list_projects(tenant.id)
    assert len(projects) == 1
    assert projects[0].slug == "default"


def test_bind_repository_attaches_default_project(tmp_path: Path) -> None:
    _, store, _ = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 2, "login": "dave", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    store.upsert_installation(
        tenant_id=tenant.id,
        installation_id=55,
        account_login="dave",
        account_type="User",
    )
    repo = store.bind_repository(
        tenant_id=tenant.id,
        installation_id=55,
        full_name="dave/app",
        private=False,
        default_branch="main",
    )
    assert repo.project_id is not None
    project = store.get_project(tenant_id=tenant.id, project_id=repo.project_id)
    assert project is not None
    assert project.slug == "default"


def test_projects_api_crud(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth_headers(settings, store)

    listed = handle_platform_request(
        method="GET",
        path="/api/projects",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    assert listed is not None and listed.status == 200
    payload = json.loads(listed.body)
    assert len(payload["projects"]) >= 1

    created = handle_platform_request(
        method="POST",
        path="/api/projects",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"name": "Demo App", "description": "p1"}).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert created is not None and created.status == 200
    project = json.loads(created.body)["project"]
    assert project["name"] == "Demo App"
    assert project["workspace_id"] == tenant.id

    detail = handle_platform_request(
        method="GET",
        path=f"/api/projects/{project['id']}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    assert detail is not None and detail.status == 200
    body = json.loads(detail.body)
    assert body["project"]["slug"].startswith("demo")
    assert body["repositories"] == []

    patched = handle_platform_request(
        method="PATCH",
        path=f"/api/projects/{project['id']}",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"name": "Demo Renamed", "archived": False}).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert patched is not None and patched.status == 200
    assert json.loads(patched.body)["project"]["name"] == "Demo Renamed"
