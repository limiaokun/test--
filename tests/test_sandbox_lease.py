"""Sandbox session leases."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from issue_fix_bot.console import build_console_snapshot
from issue_fix_bot.sandbox_lease import (
    list_sandbox_leases,
    reclaim_expired_sandbox_leases,
    release_sandbox_lease,
    sandbox_health,
    start_sandbox_lease,
    touch_sandbox_lease,
)


def test_start_touch_release_lease(tmp_path: Path) -> None:
    lease = start_sandbox_lease(
        tmp_path,
        mode="local",
        task_id="task-1",
        lease_seconds=60,
        meta={"repository": "owner/repo"},
    )
    assert lease["id"]
    assert lease["mode"] == "local"
    assert lease["task_id"] == "task-1"
    rows = list_sandbox_leases(tmp_path)
    assert len(rows) == 1

    touched = touch_sandbox_lease(tmp_path, lease["id"], lease_seconds=120)
    assert touched is not None
    assert touched["lease_expires_at"] != lease["lease_expires_at"]

    assert release_sandbox_lease(tmp_path, lease["id"]) is True
    assert list_sandbox_leases(tmp_path) == []


def test_reclaim_expired_sandbox_leases(tmp_path: Path) -> None:
    live = start_sandbox_lease(tmp_path, mode="local", lease_seconds=600)
    stale = start_sandbox_lease(tmp_path, mode="docker", lease_seconds=30)
    past = datetime.now(UTC) + timedelta(seconds=120)
    removed = reclaim_expired_sandbox_leases(tmp_path, now=past)
    removed_ids = {row["id"] for row in removed}
    assert stale["id"] in removed_ids
    assert live["id"] not in removed_ids
    remaining = {row["id"] for row in list_sandbox_leases(tmp_path)}
    assert remaining == {live["id"]}


def test_sandbox_health_and_snapshot(tmp_path: Path) -> None:
    start_sandbox_lease(tmp_path, mode="local", task_id="t1", lease_seconds=300)
    health = sandbox_health(tmp_path)
    assert health["active_leases"] == 1
    assert "docker_available" in health

    (tmp_path / ".github").mkdir(exist_ok=True)
    (tmp_path / ".github" / "issue-fix-bot.fleet.yml").write_text(
        "queue_enabled: true\nqueue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )
    snap = build_console_snapshot(repo_root=tmp_path, include_costs=False)
    assert snap.sandbox is not None
    assert snap.sandbox["active_leases"] == 1
    assert "lease_seconds" in snap.queue


def test_overview_includes_sandbox_health(tmp_path: Path) -> None:
    from issue_fix_bot.platform.config import load_platform_settings
    from issue_fix_bot.platform.db import PlatformDB, default_db_path
    from issue_fix_bot.platform.overview import build_overview
    from issue_fix_bot.platform.store import PlatformStore

    start_sandbox_lease(tmp_path, mode="local", lease_seconds=300)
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
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    overview = build_overview(store, tenant_id=tenant.id, repo_root=tmp_path)
    assert overview["health"]["sandbox"]["active_leases"] == 1
