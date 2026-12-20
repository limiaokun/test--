"""Task recovery when queue leases expire / workers disappear."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.recovery import describe_task_recovery, recover_task
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.platform.tasks import stamp_platform_task_id, upsert_task_from_queue_job
from issue_fix_bot.queue import JobQueue, QueueJob, QueueSettings, assign_lease


def _write_fleet(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\n"
        "queue_enabled: true\n"
        "queue_directory: .issue-fix-bot/queue\n"
        "queue_lease_seconds: 30\n",
        encoding="utf-8",
    )


def _settings(tmp_path: Path):
    _write_fleet(tmp_path)
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp_path)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
        "ISSUE_FIX_BOT_APP_SLUG": "issue-fix-bot",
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
    cookie = build_set_cookie(settings=settings, session_id=session.id, max_age_seconds=3600)
    headers = {"Cookie": cookie.split(";", 1)[0]}
    return user, tenant, headers


def _bind(store: PlatformStore, *, tenant_id: int, full_name: str) -> None:
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=11,
        account_login=full_name.split("/")[0],
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=11,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
    )


def _queue(tmp_path: Path, *, lease_seconds: float = 30) -> JobQueue:
    return JobQueue(
        QueueSettings(
            enabled=True,
            directory=tmp_path / ".issue-fix-bot" / "queue",
            max_inflight=2,
            max_attempts=3,
            retry_backoff_seconds=0.1,
            lease_seconds=lease_seconds,
        )
    )


def _running_task(tmp_path: Path, store: PlatformStore, tenant_id: int, queue: JobQueue):
    job = QueueJob.create(
        repository="alice/demo",
        client_payload={"issue": {"number": 9, "title": "stuck"}, "mode": "fix"},
        delivery_id=None,
        max_attempts=3,
        reason="dispatch fix",
    )
    stamp_platform_task_id(job)
    job.status = "running"
    job.attempts = 1
    assign_lease(job, lease_seconds=30, worker_id="dead-worker:1")
    queue.save(job)
    task = upsert_task_from_queue_job(store, job, tenant_id=tenant_id)
    assert task is not None
    return job, task


def test_describe_marks_expired_lease_recoverable(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _user, tenant, _headers = _session(store, settings, login="alice", github_id=1)
    _bind(store, tenant_id=tenant.id, full_name="alice/demo")
    queue = _queue(tmp_path)
    _job, task = _running_task(tmp_path, store, tenant.id, queue)

    past = datetime.now(UTC) + timedelta(seconds=120)
    info = describe_task_recovery(task, queue, now=past)
    assert info["recoverable"] is True
    assert info["stale_lease"] is True
    assert info["worker_id"] == "dead-worker:1"


def test_recover_release_and_requeue_via_api(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _user, tenant, headers = _session(store, settings, login="alice", github_id=1)
    _bind(store, tenant_id=tenant.id, full_name="alice/demo")
    queue = _queue(tmp_path)
    job, task = _running_task(tmp_path, store, tenant.id, queue)

    past = datetime.now(UTC) + timedelta(seconds=120)
    released = recover_task(
        store,
        tenant_id=tenant.id,
        task_id=task.id,
        repo_root=tmp_path,
        action="release",
        queue=queue,
        now=past,
    )
    assert released["ok"] is True
    assert released["action"] == "release"
    reloaded = store.get_task(tenant_id=tenant.id, task_id=task.id)
    assert reloaded is not None
    assert reloaded.status in {"failed", "dead"}
    assert queue.load(job.id).status in {"failed", "dead"}

    # Fresh stale running task for requeue path via HTTP.
    job2, task2 = _running_task(tmp_path, store, tenant.id, queue)
    # Force lease expired by rewriting lease timestamp.
    job2.lease_expires_at = (
        (datetime.now(UTC) - timedelta(seconds=10)).isoformat().replace("+00:00", "Z")
    )
    queue.save(job2)
    upsert_task_from_queue_job(store, job2, tenant_id=tenant.id)

    resp = handle_platform_request(
        method="POST",
        path=f"/api/tasks/{task2.id}/recover",
        headers=headers,
        body=b'{"action":"requeue"}',
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    body = json.loads(resp.body)
    assert body["ok"] is True
    assert body["action"] == "requeue"
    assert body["new_task"]["id"] != task2.id
    assert store.get_task(tenant_id=tenant.id, task_id=body["new_task"]["id"]) is not None


def test_recover_stale_bulk_endpoint(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _user, tenant, headers = _session(store, settings, login="alice", github_id=1)
    _bind(store, tenant_id=tenant.id, full_name="alice/demo")
    queue = _queue(tmp_path)
    job, _task = _running_task(tmp_path, store, tenant.id, queue)
    job.lease_expires_at = (
        (datetime.now(UTC) - timedelta(seconds=5)).isoformat().replace("+00:00", "Z")
    )
    queue.save(job)
    upsert_task_from_queue_job(store, job, tenant_id=tenant.id)

    resp = handle_platform_request(
        method="POST",
        path="/api/tasks/recover-stale",
        headers=headers,
        body=b'{"action":"release"}',
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    body = json.loads(resp.body)
    assert body["ok"] is True
    assert body["recovered_count"] + body["reclaimed_jobs"] >= 1


def test_task_detail_includes_recovery(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _user, tenant, headers = _session(store, settings, login="alice", github_id=1)
    _bind(store, tenant_id=tenant.id, full_name="alice/demo")
    queue = _queue(tmp_path)
    job, task = _running_task(tmp_path, store, tenant.id, queue)
    job.lease_expires_at = (
        (datetime.now(UTC) - timedelta(seconds=5)).isoformat().replace("+00:00", "Z")
    )
    queue.save(job)

    resp = handle_platform_request(
        method="GET",
        path=f"/api/tasks/{task.id}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    body = json.loads(resp.body)
    assert body["recovery"]["recoverable"] is True
    assert body["task"]["recovery"]["stale_lease"] is True
