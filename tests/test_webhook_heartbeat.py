"""Webhook probe / heartbeat."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from issue_fix_bot.console import build_console_snapshot
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.overview import build_overview
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.webhook import handle_webhook_delivery
from issue_fix_bot.webhook_heartbeat import (
    read_webhook_heartbeat,
    record_webhook_delivery,
    touch_webhook_heartbeat,
)


def _sign(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_touch_and_read_webhook_heartbeat(tmp_path: Path) -> None:
    touch_webhook_heartbeat(tmp_path, source="test", kind="listener")
    hb = read_webhook_heartbeat(tmp_path, stale_after_seconds=90)
    assert hb["seen"] is True
    assert hb["alive"] is True
    assert hb["status"] == "alive"
    assert hb["source"] == "test"
    assert hb["listener_started_at"]

    stale = read_webhook_heartbeat(
        tmp_path,
        stale_after_seconds=1,
        now=datetime.now(UTC) + timedelta(seconds=5),
    )
    assert stale["alive"] is False
    assert stale["status"] == "stale"


def test_record_delivery_preserves_listener(tmp_path: Path) -> None:
    touch_webhook_heartbeat(tmp_path, source="serve", kind="listener")
    record_webhook_delivery(
        tmp_path,
        event_name="ping",
        delivery_id="d-1",
        repository="owner/repo",
        reason="ping acknowledged",
        should_dispatch=False,
        source="serve",
    )
    hb = read_webhook_heartbeat(tmp_path)
    assert hb["last_event"] == "ping"
    assert hb["last_delivery_id"] == "d-1"
    assert hb["last_repository"] == "owner/repo"
    assert hb["listener_started_at"]
    assert hb["kind"] == "delivery"


def test_handle_webhook_delivery_writes_probe(tmp_path: Path) -> None:
    body = json.dumps({"zen": "ok", "repository": {"full_name": "a/b"}}).encode("utf-8")
    decision = handle_webhook_delivery(
        secret="s3cret",
        body=body,
        headers={
            "X-Hub-Signature-256": _sign("s3cret", body),
            "X-GitHub-Event": "ping",
            "X-GitHub-Delivery": "del-ping",
        },
        repo_root=tmp_path,
        probe_source="unit-test",
    )
    assert decision.event_name == "ping"
    hb = read_webhook_heartbeat(tmp_path)
    assert hb["seen"] is True
    assert hb["last_event"] == "ping"
    assert hb["last_delivery_id"] == "del-ping"
    assert hb["source"] == "unit-test"


def test_console_and_overview_include_webhook(tmp_path: Path) -> None:
    (tmp_path / ".github").mkdir(exist_ok=True)
    (tmp_path / ".github" / "issue-fix-bot.fleet.yml").write_text(
        "queue_enabled: true\nqueue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )
    record_webhook_delivery(
        tmp_path,
        event_name="issue_comment",
        delivery_id="d-2",
        repository="alice/demo",
        reason="dispatch fix",
        should_dispatch=True,
        source="test",
    )
    snap = build_console_snapshot(repo_root=tmp_path, include_costs=False)
    assert snap.webhook is not None
    assert snap.webhook["last_event"] == "issue_comment"
    payload = snap.to_dict()
    assert payload["webhook"]["last_delivery_id"] == "d-2"
    json.dumps(payload)

    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp_path)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
        "ISSUE_FIX_BOT_APP_SLUG": "issue-fix-bot",
        "ISSUE_FIX_BOT_CONFIG_SECRET": "config-secret-for-tests-32b!!",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    user = store.upsert_user_from_github(
        {"id": 9, "login": "bob", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    overview = build_overview(store, tenant_id=tenant.id, repo_root=tmp_path)
    assert overview["health"]["webhook"]["last_event"] == "issue_comment"
