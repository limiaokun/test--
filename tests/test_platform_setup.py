"""REL-021/022: first-boot setup status, env checks, admin bootstrap gate."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.setup_check import (
    BootstrapDenied,
    assert_oauth_login_allowed,
    collect_setup_status,
)
from issue_fix_bot.platform.store import PlatformStore


def _settings(tmp_path: Path, **env_extra: str):
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(tmp_path / "platform.sqlite3"),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret-long-enough",
        **env_extra,
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def test_setup_status_ready_on_localhost(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    # Copy minimal example files so env_examples check passes when rooted at tmp
    deploy = tmp_path / "deploy"
    deploy.mkdir()
    (deploy / "env.production.example").write_text("#x\n", encoding="utf-8")
    (deploy / "compose.env.example").write_text("#x\n", encoding="utf-8")
    status = collect_setup_status(
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
        check_redis=False,
    )
    assert status.ready is True
    assert status.bootstrap_needed is True
    assert status.admin_initialized is False
    assert status.user_count == 0
    ids = {c.id for c in status.checks}
    assert "oauth" in ids and "session_secret" in ids and "admin_bootstrap" in ids


def test_insecure_session_secret_blocks_non_local(tmp_path: Path) -> None:
    settings, store, env = _settings(
        tmp_path,
        ISSUE_FIX_BOT_PUBLIC_BASE_URL="https://bot.example.com",
        ISSUE_FIX_BOT_SESSION_SECRET="dev-insecure-session-secret",
    )
    status = collect_setup_status(
        settings=settings, store=store, env=env, check_redis=False
    )
    assert status.ready is False
    secret = next(c for c in status.checks if c.id == "session_secret")
    assert secret.ok is False and secret.level == "error"


def test_bootstrap_admin_allowlist(tmp_path: Path) -> None:
    settings, store, env = _settings(
        tmp_path, ISSUE_FIX_BOT_BOOTSTRAP_ADMIN_LOGINS="alice,bob"
    )
    try:
        assert_oauth_login_allowed(
            store, github_login="eve", github_id=99, env=env
        )
        raise AssertionError("expected BootstrapDenied")
    except BootstrapDenied as denied:
        assert denied.code == "bootstrap_admin_required"

    assert_oauth_login_allowed(store, github_login="Alice", github_id=1, env=env)
    store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    assert store.count_users() == 1

    # Existing user always allowed
    assert_oauth_login_allowed(store, github_login="alice", github_id=1, env=env)

    # New signup blocked when allow_signups=0
    env2 = {**env, "ISSUE_FIX_BOT_ALLOW_SIGNUPS": "0"}
    try:
        assert_oauth_login_allowed(
            store, github_login="carol", github_id=3, env=env2
        )
        raise AssertionError("expected signups_disabled")
    except BootstrapDenied as denied:
        assert denied.code == "signups_disabled"


def test_api_setup_status(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    resp = handle_platform_request(
        method="GET",
        path="/api/setup/status",
        headers={},
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    body = json.loads(resp.body.decode("utf-8"))
    assert "ready" in body and "checks" in body
    assert body["bootstrap_needed"] is True


def test_compose_init_docs_exist() -> None:
    root = Path(__file__).resolve().parents[1]
    assert (root / "deploy" / "INIT.md").is_file()
    assert "BOOTSTRAP_ADMIN" in (root / "deploy" / "env.production.example").read_text(
        encoding="utf-8"
    )
