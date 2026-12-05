"""Worker heartbeat + drain pending."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from issue_fix_bot.console import build_console_snapshot
from issue_fix_bot.queue import (
    JobQueue,
    QueueSettings,
    drain_pending_jobs,
    run_worker,
)
from issue_fix_bot.worker_heartbeat import (
    read_worker_heartbeat,
    touch_worker_heartbeat,
)


def _queue(tmp_path: Path) -> JobQueue:
    return JobQueue(
        QueueSettings(
            enabled=True,
            directory=tmp_path / ".issue-fix-bot" / "queue",
            max_inflight=2,
            max_attempts=3,
            retry_backoff_seconds=1,
        )
    )


def test_touch_and_read_heartbeat(tmp_path: Path) -> None:
    touch_worker_heartbeat(tmp_path, source="test", processed=2)
    hb = read_worker_heartbeat(tmp_path, stale_after_seconds=90)
    assert hb["seen"] is True
    assert hb["alive"] is True
    assert hb["status"] == "alive"
    assert hb["source"] == "test"
    assert hb["last_processed"] == 2

    stale = read_worker_heartbeat(
        tmp_path,
        stale_after_seconds=1,
        now=datetime.now(UTC) + timedelta(seconds=5),
    )
    assert stale["alive"] is False
    assert stale["status"] == "stale"


def test_run_worker_writes_heartbeat(tmp_path: Path) -> None:
    q = _queue(tmp_path)
    processed = run_worker(repo_root=tmp_path, once=True, queue=q)
    assert processed == 0
    hb = read_worker_heartbeat(tmp_path)
    assert hb["seen"] is True
    assert hb["alive"] is True
    assert hb["source"] == "worker-once"


def test_drain_pending_marks_dead(tmp_path: Path) -> None:
    q = _queue(tmp_path)
    pending = q.enqueue(
        repository="alice/demo",
        client_payload={"mode": "fix"},
        delivery_id="d-pending",
        reason="dispatch fix",
    )
    failed = q.enqueue(
        repository="alice/demo",
        client_payload={"mode": "explain"},
        delivery_id="d-failed",
        reason="dispatch explain",
    )
    failed.status = "failed"
    failed.last_error = "boom"
    q.save(failed)
    running = q.enqueue(
        repository="alice/demo",
        client_payload={"mode": "review"},
        delivery_id="d-running",
        reason="dispatch review",
    )
    running.status = "running"
    q.save(running)

    result = drain_pending_jobs(repo_root=tmp_path, queue=q, include_failed=True)
    assert result["drained"] == 2
    assert q.load(pending.id).status == "dead"  # type: ignore[union-attr]
    assert q.load(failed.id).status == "dead"  # type: ignore[union-attr]
    assert q.load(running.id).status == "running"  # type: ignore[union-attr]


def test_console_snapshot_includes_worker(tmp_path: Path) -> None:
    (tmp_path / ".github").mkdir(exist_ok=True)
    (tmp_path / ".github" / "issue-fix-bot.fleet.yml").write_text(
        "queue_enabled: true\nqueue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )
    touch_worker_heartbeat(tmp_path, source="snapshot-test")
    snap = build_console_snapshot(
        repo_root=tmp_path,
        include_costs=False,
    )
    assert snap.worker is not None
    assert snap.worker["alive"] is True
    payload = snap.to_dict()
    assert payload["worker"]["source"] == "snapshot-test"
    # ensure JSON serializable
    json.dumps(payload)
