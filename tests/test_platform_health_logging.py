"""REL-025: health/ready payload + structured logging setup."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.health import build_health_report
from issue_fix_bot.platform.logging_setup import configure_logging
from issue_fix_bot.platform.store import PlatformStore


def _platform(tmp_path: Path, **extra: str):
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(tmp_path / "platform.sqlite3"),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret-long-enough",
        **extra,
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def test_health_ready_with_admin(tmp_path: Path) -> None:
    settings, store, _ = _platform(tmp_path)
    store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    report = build_health_report(
        settings=settings, store=store, repo_root=tmp_path, deep=False
    )
    assert report.ok is True
    assert report.status in {"ready", "degraded"}
    assert report.payload["admin_initialized"] is True
    assert report.payload["checks"]["database"]["ok"] is True
    assert report.payload["checks"]["schema"]["ok"] is True


def test_health_degraded_without_oauth(tmp_path: Path) -> None:
    settings, store, _ = _platform(
        tmp_path,
        ISSUE_FIX_BOT_OAUTH_CLIENT_ID="",
        ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET="",
    )
    # reload settings without oauth
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(tmp_path / "platform.sqlite3"),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret-long-enough",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    report = build_health_report(
        settings=settings, store=store, repo_root=tmp_path, deep=False
    )
    assert report.ok is True
    assert report.status == "degraded"
    assert report.http_status == 200
    assert report.payload["checks"]["oauth"]["ok"] is False


def test_health_bare_console() -> None:
    report = build_health_report(settings=None, store=None, deep=False)
    assert report.ok is True
    assert report.payload["checks"]["platform"]["enabled"] is False


def test_configure_logging_writes_file(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "app.log"
    info = configure_logging(
        repo_root=tmp_path,
        env={
            "ISSUE_FIX_BOT_LOG_LEVEL": "INFO",
            "ISSUE_FIX_BOT_LOG_JSON": "1",
            "ISSUE_FIX_BOT_LOG_FILE": str(log_path),
        },
        force=True,
    )
    assert info["file"] == str(log_path)
    logging.getLogger("issue_fix_bot.test").info("hello-rel025")
    for h in logging.getLogger().handlers:
        h.flush()
    text = log_path.read_text(encoding="utf-8")
    assert "hello-rel025" in text
    line = [ln for ln in text.splitlines() if "hello-rel025" in ln][-1]
    payload = json.loads(line)
    assert payload["level"] == "INFO"
    assert "correlation_id" in payload


def test_logging_docs_exist() -> None:
    root = Path(__file__).resolve().parents[1]
    assert (root / "deploy" / "LOGGING.md").is_file()
