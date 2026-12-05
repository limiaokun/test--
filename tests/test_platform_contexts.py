"""P3: Project Context model + scan/confirm API."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.context_scan import scan_local_tree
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


def test_scan_local_tree_builds_package(tmp_path: Path) -> None:
    root = tmp_path / "sample"
    (root / "src").mkdir(parents=True)
    (root / "src" / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (root / "README.md").write_text("# Sample App\n\nDemo.\n", encoding="utf-8")
    (root / "pyproject.toml").write_text("[project]\nname='sample'\n", encoding="utf-8")

    package, sources, _sha = scan_local_tree(root, project_name="Sample")
    assert "Python" in package["tech_stack"]["languages"]
    assert "src" in package["structure"]["root_dirs"]
    assert any(s.get("kind") == "readme" for s in sources)


def test_contexts_api_scan_edit_confirm(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth_headers(settings, store)
    project = store.ensure_default_project(tenant.id)

    scanned = handle_platform_request(
        method="POST",
        path="/api/contexts/scan",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"project_id": project.id}).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert scanned is not None and scanned.status == 200
    body = json.loads(scanned.body)
    context = body["context"]
    version = body["version"]
    assert context["status"] == "draft"
    assert version["status"] == "DRAFT"
    assert version["package"]["identity"]["name"] == project.name
    context_id = context["id"]
    version_id = version["id"]

    patched = handle_platform_request(
        method="PATCH",
        path=f"/api/contexts/{context_id}/versions/{version_id}",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps(
            {
                "package": {
                    **version["package"],
                    "summary": "edited summary",
                }
            }
        ).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert patched is not None and patched.status == 200
    assert json.loads(patched.body)["version"]["package"]["summary"] == "edited summary"

    confirmed = handle_platform_request(
        method="POST",
        path=f"/api/contexts/{context_id}/versions/{version_id}/confirm",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    assert confirmed is not None and confirmed.status == 200
    confirmed_body = json.loads(confirmed.body)
    assert confirmed_body["context"]["status"] == "confirmed"
    assert confirmed_body["version"]["status"] == "CONFIRMED"
    assert confirmed_body["context"]["current_version_id"] == version_id

    detail = handle_platform_request(
        method="GET",
        path=f"/api/contexts/{context_id}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    assert detail is not None and detail.status == 200
    detail_body = json.loads(detail.body)
    assert detail_body["current_version"]["id"] == version_id


def test_contexts_api_local_scan_root(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth_headers(settings, store)
    project = store.ensure_default_project(tenant.id)

    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.ts").write_text("export const x = 1\n", encoding="utf-8")
    (root / "package.json").write_text(
        json.dumps({"dependencies": {"react": "19.0.0"}}),
        encoding="utf-8",
    )

    scanned = handle_platform_request(
        method="POST",
        path="/api/contexts/scan",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps(
            {"project_id": project.id, "scan_root": str(root)}
        ).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert scanned is not None and scanned.status == 200
    version = json.loads(scanned.body)["version"]
    assert "TypeScript" in version["package"]["tech_stack"]["languages"]
    assert "React" in version["package"]["tech_stack"]["frameworks"]
