"""Platform Phase 1: OAuth state, session, tenant isolation, repo bind."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.oauth import build_authorize_url, new_oauth_state
from issue_fix_bot.platform.session import (
    build_set_cookie,
    session_id_from_headers,
    sign_session_id,
    verify_signed_session,
)
from issue_fix_bot.platform.store import PlatformStore


def _settings(tmp_path: Path, **env_extra: str):
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(tmp_path / "platform.sqlite3"),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
        "ISSUE_FIX_BOT_APP_SLUG": "issue-fix-bot",
        **env_extra,
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def test_oauth_state_and_authorize_url(tmp_path: Path) -> None:
    settings, store, _ = _settings(tmp_path)
    state = new_oauth_state()
    store.save_oauth_state(state, next_path="/onboarding")
    assert store.consume_oauth_state(state) == "/onboarding"
    assert store.consume_oauth_state(state) is None
    url = build_authorize_url(settings, state="abc")
    assert "client_id=client" in url
    assert "state=abc" in url


def test_session_cookie_roundtrip(tmp_path: Path) -> None:
    settings, store, _ = _settings(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 42, "login": "alice", "name": "Alice", "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id, ttl_hours=1)
    signed = sign_session_id(session.id, settings.session_secret)
    assert verify_signed_session(signed, settings.session_secret) == session.id
    cookie = build_set_cookie(settings=settings, session_id=session.id, max_age_seconds=3600)
    headers = {"Cookie": cookie.split(";", 1)[0]}
    assert session_id_from_headers(headers, settings) == session.id


def test_tenant_isolation_on_bind(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    alice = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    bob = store.upsert_user_from_github({"id": 2, "login": "bob", "name": None, "avatar_url": None})
    alice_tenant = store.primary_tenant_for_user(alice.id)
    bob_tenant = store.primary_tenant_for_user(bob.id)
    assert alice_tenant and bob_tenant and alice_tenant.id != bob_tenant.id

    store.upsert_installation(
        tenant_id=alice_tenant.id,
        installation_id=100,
        account_login="alice",
        account_type="User",
    )
    alice_session = store.create_session(user_id=alice.id, tenant_id=alice_tenant.id)
    bob_session = store.create_session(user_id=bob.id, tenant_id=bob_tenant.id)

    alice_cookie = build_set_cookie(
        settings=settings, session_id=alice_session.id, max_age_seconds=3600
    )
    bob_cookie = build_set_cookie(
        settings=settings, session_id=bob_session.id, max_age_seconds=3600
    )

    # bob cannot bind using alice installation
    forbidden = handle_platform_request(
        method="POST",
        path="/api/repositories/bind",
        headers={"Cookie": bob_cookie.split(";", 1)[0], "Content-Type": "application/json"},
        body=json.dumps(
            {
                "full_name": "alice/repo",
                "installation_id": 100,
                "private": False,
            }
        ).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert forbidden is not None
    assert forbidden.status == 403

    ok = handle_platform_request(
        method="POST",
        path="/api/repositories/bind",
        headers={"Cookie": alice_cookie.split(";", 1)[0], "Content-Type": "application/json"},
        body=json.dumps(
            {
                "full_name": "alice/repo",
                "installation_id": 100,
                "private": True,
                "default_branch": "main",
            }
        ).encode(),
        settings=settings,
        store=store,
        env=env,
    )
    assert ok is not None and ok.status == 200
    repos = store.list_repositories(alice_tenant.id)
    assert len(repos) == 1
    assert repos[0].full_name == "alice/repo"
    assert store.list_repositories(bob_tenant.id) == []


def test_oauth_callback_rejects_bad_state(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    resp = handle_platform_request(
        method="GET",
        path="/api/auth/callback?code=x&state=nope",
        headers={},
        body=b"",
        settings=settings,
        store=store,
        env=env,
    )
    assert resp is not None
    assert resp.status == 400


def test_console_serves_platform_me(tmp_path: Path) -> None:
    from issue_fix_bot.console import serve_console

    env_backup = {}
    import os

    updates = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(tmp_path / "p.sqlite3"),
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "c",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "s",
        "ISSUE_FIX_BOT_SESSION_SECRET": "secret",
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:0",
    }
    for key, value in updates.items():
        env_backup[key] = os.environ.get(key)
        os.environ[key] = value
    try:
        server = serve_console(
            host="127.0.0.1",
            port=0,
            repo_root=tmp_path,
            include_costs=False,
        )
        host, port = server.server_address
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://{host}:{port}/api/auth/me", timeout=5) as resp:
                data = json.loads(resp.read().decode())
            assert data["authenticated"] is False
            assert data["oauth_configured"] is True

            with urllib.request.urlopen(f"http://{host}:{port}/api/status", timeout=30) as resp:
                status = json.loads(resp.read().decode())
            assert "platform" in status
            assert status["platform"]["enabled"] is True
        finally:
            server.shutdown()
            server.server_close()
    finally:
        for key, old in env_backup.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old


def test_login_redirect_requires_oauth_config(tmp_path: Path) -> None:
    settings, store, env = _settings(
        tmp_path,
        ISSUE_FIX_BOT_OAUTH_CLIENT_ID="",
        ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET="",
    )
    # empty strings become None via load - re-load without oauth
    settings = load_platform_settings(
        repo_root=tmp_path,
        env={
            "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
            "ISSUE_FIX_BOT_PLATFORM_DB": str(tmp_path / "platform.sqlite3"),
            "ISSUE_FIX_BOT_SESSION_SECRET": "x",
        },
    )
    store = PlatformStore(PlatformDB(settings.db_path))
    resp = handle_platform_request(
        method="GET",
        path="/api/auth/login",
        headers={},
        body=b"",
        settings=settings,
        store=store,
        env={},
    )
    assert resp is not None
    assert resp.status == 503
