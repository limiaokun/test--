from __future__ import annotations

import json
import threading
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Any

from issue_fix_bot.queue import (
    QueueJob,
    QueueSettings,
    QueueStats,
    _iso,
    _parse_iso,
    _utc_now,
    assign_lease,
    clear_lease,
    job_from_dict,
    reclaim_expired_leases_for,
)


def connect_redis(url: str) -> Any:
    try:
        import redis
    except ImportError as exc:  # pragma: no cover - exercised when extra missing
        raise RuntimeError(
            "queue_backend=redis requires the redis package; install with: uv sync --extra redis"
        ) from exc
    return redis.Redis.from_url(url, decode_responses=True)


class RedisJobQueue:
    """Redis-backed queue with the same operations as the file JobQueue."""

    def __init__(self, settings: QueueSettings, client: Any | None = None) -> None:
        if not settings.redis_url:
            raise RuntimeError(
                "queue_backend=redis requires queue_redis_url or ISSUE_FIX_BOT_REDIS_URL"
            )
        self.settings = settings
        self.client = client or connect_redis(settings.redis_url)
        self.prefix = settings.redis_prefix.rstrip(":")
        self._lock = threading.Lock()
        self.root = settings.directory  # unused for storage; kept for stats.location parity

    def _jobs_key(self) -> str:
        return f"{self.prefix}:jobs"

    def _delivery_key(self) -> str:
        return f"{self.prefix}:delivery"

    def save(self, job: QueueJob) -> None:
        job.updated_at = _iso(_utc_now())
        pipe = self.client.pipeline()
        pipe.hset(self._jobs_key(), job.id, json.dumps(asdict(job)))
        if job.delivery_id:
            pipe.hset(self._delivery_key(), job.delivery_id, job.id)
        pipe.execute()

    def load(self, job_id: str) -> QueueJob | None:
        raw = self.client.hget(self._jobs_key(), job_id)
        if not raw:
            return None
        return job_from_dict(json.loads(raw))

    def list_jobs(self) -> list[QueueJob]:
        jobs: list[QueueJob] = []
        for raw in self.client.hvals(self._jobs_key()):
            try:
                jobs.append(job_from_dict(json.loads(raw)))
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
        jobs.sort(key=lambda item: item.created_at)
        return jobs

    def stats(self) -> QueueStats:
        counts = {"pending": 0, "running": 0, "succeeded": 0, "failed": 0, "dead": 0}
        for job in self.list_jobs():
            if job.status in counts:
                counts[job.status] += 1
        return QueueStats(
            pending=counts["pending"],
            running=counts["running"],
            succeeded=counts["succeeded"],
            failed=counts["failed"],
            dead=counts["dead"],
            directory=self.settings.directory,
            backend="redis",
            location=f"{self.settings.redis_url}#{self.prefix}",
        )

    def find_by_delivery(self, delivery_id: str) -> QueueJob | None:
        job_id = self.client.hget(self._delivery_key(), delivery_id)
        if not job_id:
            return None
        return self.load(str(job_id))

    def enqueue(
        self,
        *,
        repository: str,
        client_payload: dict[str, Any],
        delivery_id: str | None = None,
        reason: str = "",
    ) -> QueueJob:
        with self._lock:
            if delivery_id:
                existing = self.find_by_delivery(delivery_id)
                if existing is not None:
                    return existing
            job = QueueJob.create(
                repository=repository,
                client_payload=client_payload,
                delivery_id=delivery_id,
                max_attempts=self.settings.max_attempts,
                reason=reason,
            )
            self.save(job)
            return job

    def claim_next(self, *, now: datetime | None = None) -> QueueJob | None:
        now = now or _utc_now()
        with self._lock:
            jobs = self.list_jobs()
            running = sum(1 for job in jobs if job.status == "running")
            if running >= self.settings.max_inflight:
                return None
            candidates = [
                job
                for job in jobs
                if job.status in {"pending", "failed"}
                and job.attempts < job.max_attempts
                and (job.next_attempt_at is None or _parse_iso(job.next_attempt_at) <= now)
            ]
            candidates.sort(key=lambda job: job.created_at)
            if not candidates:
                return None
            job = candidates[0]
            job.status = "running"
            job.attempts += 1
            assign_lease(job, lease_seconds=self.settings.lease_seconds, now=now)
            self.save(job)
            return job

    def mark_succeeded(self, job: QueueJob, *, reason: str) -> None:
        job.status = "succeeded"
        job.reason = reason
        job.last_error = None
        job.next_attempt_at = None
        clear_lease(job)
        self.save(job)

    def mark_failure(self, job: QueueJob, *, error: str) -> None:
        job.last_error = error
        if job.attempts >= job.max_attempts:
            job.status = "dead"
            job.next_attempt_at = None
            job.reason = f"dead after {job.attempts} attempts"
        else:
            delay = self.settings.retry_backoff_seconds * (2 ** max(job.attempts - 1, 0))
            job.status = "failed"
            job.next_attempt_at = _iso(_utc_now() + timedelta(seconds=delay))
            job.reason = f"retry scheduled in {delay:.1f}s"
        clear_lease(job)
        self.save(job)

    def reclaim_expired_leases(self, *, now: datetime | None = None) -> list[QueueJob]:
        return reclaim_expired_leases_for(self, now=now)
