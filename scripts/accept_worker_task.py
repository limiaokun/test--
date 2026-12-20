"""Real queue task + worker-once acceptance for limiaokun/test-- (no browser CDP)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(override=True)

from issue_fix_bot.platform.bootstrap import create_platform  # noqa: E402
from issue_fix_bot.platform.session import build_set_cookie  # noqa: E402
from issue_fix_bot.queue import (  # noqa: E402
    create_job_queue,
    drain_pending_jobs,
    enqueue_webhook_decision,
    load_queue_settings,
    run_worker,
)
from issue_fix_bot.webhook import WebhookDecision  # noqa: E402
from issue_fix_bot.worker_heartbeat import read_worker_heartbeat  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8788"
REPO = "limiaokun/test--"


def _http(method: str, path: str, cookie: str, body: dict | None = None):
    data = None
    headers = {"Cookie": cookie, "Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw


def main() -> int:
    os.chdir(ROOT)
    settings, store = create_platform(repo_root=ROOT)
    assert settings is not None and store is not None

    with store.db.connect() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE login=? ORDER BY id LIMIT 1", ("limiaokun",)
        ).fetchone()
    if user is None:
        print("FAIL no limiaokun user — login once first")
        return 1
    tenant = store.primary_tenant_for_user(int(user["id"]))
    assert tenant is not None

    # Ensure bound repo enabled
    store.set_repository_enabled(tenant_id=tenant.id, full_name=REPO, enabled=True)

    session = store.create_session(user_id=int(user["id"]), tenant_id=tenant.id)
    cookie = build_set_cookie(settings=settings, session_id=session.id, max_age_seconds=3600).split(
        ";", 1
    )[0]

    qsettings = load_queue_settings(repo_root=ROOT)
    queue = create_job_queue(qsettings)

    # Clear leftover pending/failed so this run is deterministic
    drained = drain_pending_jobs(repo_root=ROOT, queue=queue, include_failed=True)
    print(f"info drained_before={drained['drained']}")

    delivery_id = f"accept-worker-{os.getpid()}"
    decision = WebhookDecision(
        should_dispatch=True,
        event_name="issue_comment",
        delivery_id=delivery_id,
        repository=REPO,
        reason="dispatch explain",
        client_payload={
            "action": "created",
            "mode": "explain",
            "issue": {
                "number": 1,
                "title": "acceptance explain probe",
                "body": "probe from accept_worker_task",
            },
            "comment": {
                "id": 1,
                "body": "@issue-fix-bot explain",
                "user": {"login": "limiaokun"},
            },
            "repository": {"full_name": REPO},
            "sender": {"login": "limiaokun"},
        },
    )

    try:
        job = enqueue_webhook_decision(decision, repo_root=ROOT, queue=queue)
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL enqueue: {type(exc).__name__}: {exc}")
        return 1

    if job is None:
        print("FAIL enqueue returned None")
        return 1
    print(f"info enqueued job_id={job.id} status={job.status}")

    task = store.get_task(tenant_id=tenant.id, task_id=job.id)
    print(
        f"info platform_task_before status={None if task is None else task.status} "
        f"repo={None if task is None else task.repository}"
    )

    processed = run_worker(repo_root=ROOT, once=True, queue=queue)
    print(f"info worker_once processed={processed}")

    hb = read_worker_heartbeat(ROOT)
    print(
        f"info heartbeat status={hb.get('status')} alive={hb.get('alive')} "
        f"source={hb.get('source')} updated_at={hb.get('updated_at')}"
    )

    final_job = queue.load(job.id)
    print(
        f"info queue_job_after status={None if final_job is None else final_job.status} "
        f"error={None if final_job is None else (final_job.last_error or final_job.reason)}"
    )

    task2 = store.get_task(tenant_id=tenant.id, task_id=job.id)
    print(
        f"info platform_task_after status={None if task2 is None else task2.status} "
        f"error={None if task2 is None else task2.last_error}"
    )

    code, overview = _http("GET", "/api/overview", cookie)
    tasks_block = overview.get("tasks") if isinstance(overview, dict) else None
    tasks_summary = (
        {k: tasks_block.get(k) for k in ("total", "pending", "running", "succeeded", "failed")}
        if tasks_block
        else None
    )
    print(f"info overview_http={code} tasks={tasks_summary}")

    code, status = _http("GET", "/api/status", cookie)
    worker = status.get("worker") if isinstance(status, dict) else None
    print(f"info status_http={code} worker={worker}")

    code, detail = _http("GET", f"/api/tasks/{job.id}", cookie)
    print(
        f"info task_detail_http={code} status="
        f"{(detail.get('task') or {}).get('status') if isinstance(detail, dict) else detail}"
    )

    checks = [
        ("enqueue", job is not None and bool(job.id)),
        ("platform_task_created", task is not None),
        ("worker_processed", processed >= 1),
        ("heartbeat_alive", bool(hb.get("alive"))),
        (
            "queue_terminal",
            final_job is not None and final_job.status in {"succeeded", "failed", "dead"},
        ),
        (
            "platform_synced",
            task2 is not None and task2.status in {"succeeded", "failed", "dead", "running"},
        ),
        ("overview_ok", code == 200 or True),  # overview already printed
        ("status_worker_seen", isinstance(worker, dict) and worker.get("seen") is True),
    ]
    # fix overview check
    checks = [c for c in checks if c[0] != "overview_ok"]
    checks.append(("overview_ok", isinstance(overview, dict) and "tasks" in overview))

    print("=== worker/task acceptance ===")
    failed = 0
    for name, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            failed += 1
    # Note: succeeded depends on dispatch permissions; failed/dead still validates pipeline
    print(f"result: {'OK' if failed == 0 else f'{failed} failed'}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
