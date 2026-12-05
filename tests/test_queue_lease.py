"""Queue job lease assign / reclaim."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from issue_fix_bot.queue import JobQueue, QueueSettings, reclaim_expired_leases


def _queue(tmp_path: Path, *, lease_seconds: float = 60) -> JobQueue:
    return JobQueue(
        QueueSettings(
            enabled=True,
            directory=tmp_path / "queue",
            max_inflight=2,
            max_attempts=3,
            retry_backoff_seconds=0.1,
            lease_seconds=lease_seconds,
        )
    )


def test_claim_assigns_lease(tmp_path: Path) -> None:
    q = _queue(tmp_path, lease_seconds=90)
    q.enqueue(repository="owner/repo", client_payload={}, delivery_id="d1")
    job = q.claim_next()
    assert job is not None
    assert job.status == "running"
    assert job.worker_id
    assert job.lease_expires_at
    assert job.last_heartbeat_at


def test_reclaim_expired_running_job(tmp_path: Path) -> None:
    q = _queue(tmp_path, lease_seconds=30)
    q.enqueue(repository="owner/repo", client_payload={}, delivery_id="d1")
    job = q.claim_next()
    assert job is not None

    past = datetime.now(UTC) + timedelta(seconds=120)
    reclaimed = reclaim_expired_leases(q, now=past)
    assert len(reclaimed) == 1
    reloaded = q.load(job.id)
    assert reloaded is not None
    assert reloaded.status == "failed"
    assert reloaded.last_error and "lease expired" in reloaded.last_error
    assert reloaded.worker_id is None
    assert reloaded.lease_expires_at is None


def test_reclaim_skips_fresh_lease(tmp_path: Path) -> None:
    q = _queue(tmp_path, lease_seconds=600)
    q.enqueue(repository="owner/repo", client_payload={}, delivery_id="d1")
    job = q.claim_next()
    assert job is not None
    reclaimed = reclaim_expired_leases(q)
    assert reclaimed == []
    reloaded = q.load(job.id)
    assert reloaded is not None
    assert reloaded.status == "running"
