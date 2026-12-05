"""Platform audit_logs: write on mutations, list + tenant isolation."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore


def _settings(tmp_path: Path):
    db_path = default_db_path(tmp_path)
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(db_path),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
        "ISSUE_FIX_BOT_APP_SLUG": "issue-fix-bot",
        "ISSUE_FIX_BOT_CONFIG_SECRET": "config-secret-for-tests-32b!!",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _session(store: PlatformStore, settings, *, login: str, github_id: int):
    user = store.upsert_user_from_github(
        {"id": github_id, "login": login, "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    headers = {"Cookie": cookie.split(";", 1)[0]}
    return user, tenant, headers


def test_bind_and_list_audit_isolated(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    user, tenant, headers = _session(store, settings, login="alice", github_id=1)
    _bob, bob_tenant, bob_headers = _session(store, settings, login="bob", github_id=2)

    store.upsert_installation(
        tenant_id=tenant.id,
        installation_id=42,
        account_login="alice",
        account_type="User",
    )

    resp = handle_platform_request(
        method="POST",
        path="/api/repositories/bind",
        headers=headers,
        body=json.dumps(
            {
                "full_name": "alice/demo",
                "installation_id": 42,
                "private": False,
                "enabled": True,
            }
        ).encode("utf-8"),
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200

    logs = store.list_audit_logs(tenant_id=tenant.id)
    assert len(logs) == 1
    assert logs[0].action == "repository.bind"
    assert logs[0].resource_id == "alice/demo"
    assert logs[0].user_id == user.id
    assert logs[0].actor_login == "alice"

    # bob cannot see alice logs
    resp_bob = handle_platform_request(
        method="GET",
        path="/api/audit-logs",
        headers=bob_headers,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert resp_bob is not None and resp_bob.status == 200
    body_bob = json.loads(resp_bob.body.decode("utf-8"))
    assert body_bob["logs"] == []
    assert store.list_audit_logs(tenant_id=bob_tenant.id) == []

    resp_list = handle_platform_request(
        method="GET",
        path="/api/audit-logs?action=repository.bind",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert resp_list is not None and resp_list.status == 200
    body = json.loads(resp_list.body.decode("utf-8"))
    assert len(body["logs"]) == 1
    assert body["logs"][0]["action"] == "repository.bind"

    unauth = handle_platform_request(
        method="GET",
        path="/api/audit-logs",
        headers={},
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert unauth is not None and unauth.status == 401


def test_model_update_audited(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _user, _tenant, headers = _session(store, settings, login="alice", github_id=1)

    resp = handle_platform_request(
        method="PUT",
        path="/api/settings/model",
        headers=headers,
        body=json.dumps(
            {
                "provider": "deepseek",
                "model": "deepseek-chat",
                "cost_limit": 2,
                "daily_cost_limit": 5,
            }
        ).encode("utf-8"),
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    logs = store.list_audit_logs(tenant_id=_tenant.id, action="settings.model.update")
    assert len(logs) == 1
    assert logs[0].detail and logs[0].detail.get("model") == "deepseek-chat"


def test_logout_audited(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    user, tenant, headers = _session(store, settings, login="alice", github_id=1)
    resp = handle_platform_request(
        method="POST",
        path="/api/auth/logout",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    logs = store.list_audit_logs(tenant_id=tenant.id, action="auth.logout")
    assert len(logs) == 1
    assert logs[0].user_id == user.id
