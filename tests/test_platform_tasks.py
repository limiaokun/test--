"""Phase 2: platform tasks, artifacts, cancel/retry, tenant isolation."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.artifacts import index_run_artifacts
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.platform.tasks import stamp_platform_task_id, upsert_task_from_queue_job
from issue_fix_bot.queue import (
    JobQueue,
    QueueJob,
    QueueSettings,
    enqueue_webhook_decision,
    process_one_job,
)
from issue_fix_bot.webhook import WebhookDecision


def _write_fleet(tmp_path: Path) -> Path:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    path = github / "issue-fix-bot.fleet.yml"
    path.write_text(
        "require_allowlist: false\nqueue_enabled: true\nqueue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )
    return path


def _settings(tmp_path: Path):
    _write_fleet(tmp_path)
    db_path = default_db_path(tmp_path)
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(db_path),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
        "ISSUE_FIX_BOT_APP_SLUG": "issue-fix-bot",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _user_session(store: PlatformStore, settings, *, login: str, github_id: int):
    user = store.upsert_user_from_github(
        {"id": github_id, "login": login, "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(settings=settings, session_id=session.id, max_age_seconds=3600)
    headers = {"Cookie": cookie.split(";", 1)[0]}
    return user, tenant, headers


def _bind_repo(store: PlatformStore, *, tenant_id: int, full_name: str, installation_id: int = 11):
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=installation_id,
        account_login=full_name.split("/")[0],
        account_type="User",
    )
    return store.bind_repository(
        tenant_id=tenant_id,
        installation_id=installation_id,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
    )


def _queue(tmp_path: Path) -> JobQueue:
    return JobQueue(
        QueueSettings(
            enabled=True,
            directory=tmp_path / ".issue-fix-bot" / "queue",
        )
    )


def test_enqueue_upserts_task(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _user, tenant, _headers = _user_session(store, settings, login="alice", github_id=1)
    _bind_repo(store, tenant_id=tenant.id, full_name="alice/demo")

    decision = WebhookDecision(
        should_dispatch=True,
        event_name="issue_comment",
        delivery_id="d1",
        repository="alice/demo",
        reason="dispatch fix",
        client_payload={
            "issue": {"number": 7, "title": "Bug"},
            "comment": {"body": "@bot fix"},
            "mode": "fix",
        },
    )
    job = enqueue_webhook_decision(decision, repo_root=tmp_path, queue=_queue(tmp_path))
    assert job is not None
    assert job.client_payload.get("platform_task_id") == job.id
    task = store.get_task(tenant_id=tenant.id, task_id=job.id)
    assert task is not None
    assert task.repository == "alice/demo"
    assert task.issue_number == 7
    assert task.status == "pending"


def test_process_one_job_updates_task_status(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _user, tenant, _headers = _user_session(store, settings, login="alice", github_id=1)
    _bind_repo(store, tenant_id=tenant.id, full_name="alice/demo")

    queue = _queue(tmp_path)
    job = QueueJob.create(
        repository="alice/demo",
        client_payload={"issue": {"number": 1, "title": "t"}, "mode": "fix"},
        delivery_id="d2",
        max_attempts=3,
        reason="dispatch fix",
    )
    stamp_platform_task_id(job)
    queue.save(job)
    upsert_task_from_queue_job(store, job, tenant_id=tenant.id)

    class FakeClient:
        def __init__(self, _token: str) -> None:
            pass

        def get_repo(self, name: str):
            return name

        def create_repository_dispatch(self, _repo, *, event_type: str, client_payload: dict):
            assert event_type
            assert client_payload

    final = process_one_job(
        queue,
        repo_root=tmp_path,
        client_factory=FakeClient,
        token_env={"GITHUB_TOKEN": "x"},
    )
    assert final is not None
    assert final.status == "succeeded"
    task = store.get_task(tenant_id=tenant.id, task_id=job.id)
    assert task is not None
    assert task.status == "succeeded"


def test_index_artifacts_and_get_kind(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _user, tenant, headers = _user_session(store, settings, login="alice", github_id=1)
    _bind_repo(store, tenant_id=tenant.id, full_name="alice/demo")

    job = QueueJob.create(
        repository="alice/demo",
        client_payload={"issue": {"number": 2, "title": "t"}, "mode": "fix"},
        delivery_id=None,
        max_attempts=3,
        reason="dispatch fix",
    )
    upsert_task_from_queue_job(store, job, tenant_id=tenant.id)

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "agent-result.json").write_text(
        json.dumps(
            {
                "status": "success",
                "exit_status": "submitted",
                "test": {"status": "passed", "output": "ok"},
                "cost": {"cost_usd": 0.01, "model_name": "m", "api_calls": 2},
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "changes.patch").write_text("diff --git a/x b/x\n", encoding="utf-8")

    index_run_artifacts(
        store, task_id=job.id, artifact_dir=run_dir, tenant_id=tenant.id, repo_root=tmp_path
    )

    detail = handle_platform_request(
        method="GET",
        path=f"/api/tasks/{job.id}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert detail is not None and detail.status == 200
    payload = json.loads(detail.body)
    kinds = {a["kind"] for a in payload["artifacts"]}
    assert "agent_result" in kinds
    assert "patch" in kinds
    assert payload["summary"]["agent_status"] == "success"

    art = handle_platform_request(
        method="GET",
        path=f"/api/tasks/{job.id}/artifacts/patch",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert art is not None and art.status == 200
    assert b"diff --git" in art.body


def test_tenant_isolation_on_tasks(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _a, alice_tenant, alice_headers = _user_session(store, settings, login="alice", github_id=1)
    _b, _bob_tenant, bob_headers = _user_session(store, settings, login="bob", github_id=2)
    _bind_repo(store, tenant_id=alice_tenant.id, full_name="alice/demo", installation_id=11)

    job = QueueJob.create(
        repository="alice/demo",
        client_payload={"issue": {"number": 3, "title": "t"}},
        delivery_id=None,
        max_attempts=3,
        reason="dispatch fix",
    )
    upsert_task_from_queue_job(store, job, tenant_id=alice_tenant.id)

    forbidden = handle_platform_request(
        method="GET",
        path=f"/api/tasks/{job.id}",
        headers=bob_headers,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert forbidden is not None and forbidden.status == 404

    listed = handle_platform_request(
        method="GET",
        path="/api/tasks",
        headers=bob_headers,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert listed is not None and listed.status == 200
    assert json.loads(listed.body)["tasks"] == []

    ok = handle_platform_request(
        method="GET",
        path=f"/api/tasks/{job.id}",
        headers=alice_headers,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert ok is not None and ok.status == 200


def test_cancel_pending_and_retry_failed(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _user, tenant, headers = _user_session(store, settings, login="alice", github_id=1)
    _bind_repo(store, tenant_id=tenant.id, full_name="alice/demo")

    queue = _queue(tmp_path)

    pending = QueueJob.create(
        repository="alice/demo",
        client_payload={"issue": {"number": 4, "title": "t"}, "mode": "fix"},
        delivery_id=None,
        max_attempts=3,
        reason="dispatch fix",
    )
    stamp_platform_task_id(pending)
    queue.save(pending)
    upsert_task_from_queue_job(store, pending, tenant_id=tenant.id)

    cancel = handle_platform_request(
        method="POST",
        path=f"/api/tasks/{pending.id}/cancel",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert cancel is not None and cancel.status == 200
    assert store.get_task(tenant_id=tenant.id, task_id=pending.id).status == "cancelled"
    assert queue.load(pending.id).status == "dead"

    failed = QueueJob.create(
        repository="alice/demo",
        client_payload={"issue": {"number": 5, "title": "retry-me"}, "mode": "explain"},
        delivery_id=None,
        max_attempts=3,
        reason="dispatch explain",
    )
    failed.status = "failed"
    failed.last_error = "boom"
    stamp_platform_task_id(failed)
    queue.save(failed)
    upsert_task_from_queue_job(store, failed, tenant_id=tenant.id)

    retry = handle_platform_request(
        method="POST",
        path=f"/api/tasks/{failed.id}/retry",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert retry is not None and retry.status == 200
    body = json.loads(retry.body)
    assert body["ok"] is True
    assert body["retried_from"] == failed.id
    new_id = body["task"]["id"]
    assert new_id != failed.id
    new_task = store.get_task(tenant_id=tenant.id, task_id=new_id)
    assert new_task is not None
    assert new_task.status == "pending"
    assert queue.load(new_id) is not None
