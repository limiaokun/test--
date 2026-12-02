from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, Protocol

from issue_fix_bot.dispatch import execute_dispatch
from issue_fix_bot.fleet import FleetConfig, default_fleet_path, load_fleet_config
from issue_fix_bot.webhook import WebhookDecision

JobStatus = Literal["pending", "running", "succeeded", "failed", "dead"]
QueueBackendName = Literal["file", "redis"]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass
class QueueJob:
    id: str
    repository: str
    client_payload: dict[str, Any]
    status: JobStatus = "pending"
    delivery_id: str | None = None
    attempts: int = 0
    max_attempts: int = 3
    created_at: str = ""
    updated_at: str = ""
    next_attempt_at: str | None = None
    last_error: str | None = None
    reason: str = ""

    @classmethod
    def create(
        cls,
        *,
        repository: str,
        client_payload: dict[str, Any],
        delivery_id: str | None,
        max_attempts: int,
        reason: str = "",
    ) -> QueueJob:
        now = _iso(_utc_now())
        return cls(
            id=str(uuid.uuid4()),
            repository=repository,
            client_payload=client_payload,
            delivery_id=delivery_id,
            max_attempts=max_attempts,
            created_at=now,
            updated_at=now,
            next_attempt_at=now,
            reason=reason,
        )


@dataclass(frozen=True)
class QueueSettings:
    enabled: bool = False
    backend: QueueBackendName = "file"
    directory: Path = Path(".issue-fix-bot/queue")
    redis_url: str | None = None
    redis_prefix: str = "issue-fix-bot"
    max_inflight: int = 2
    max_attempts: int = 3
    retry_backoff_seconds: float = 5.0

    @classmethod
    def from_fleet(cls, fleet: FleetConfig, *, repo_root: Path) -> QueueSettings:
        directory = Path(fleet.queue_directory)
        if not directory.is_absolute():
            directory = repo_root / directory
        redis_url = (
            fleet.queue_redis_url or (os.environ.get("ISSUE_FIX_BOT_REDIS_URL") or "").strip()
        )
        return cls(
            enabled=fleet.queue_enabled,
            backend=fleet.queue_backend,
            directory=directory,
            redis_url=redis_url or None,
            redis_prefix=fleet.queue_redis_prefix,
            max_inflight=fleet.queue_max_inflight,
            max_attempts=fleet.queue_max_attempts,
            retry_backoff_seconds=fleet.queue_retry_backoff_seconds,
        )


@dataclass(frozen=True)
class QueueStats:
    pending: int
    running: int
    succeeded: int
    failed: int
    dead: int
    directory: Path
    backend: QueueBackendName = "file"
    location: str | None = None


class JobQueueProtocol(Protocol):
    settings: QueueSettings

    def save(self, job: QueueJob) -> None: ...
    def load(self, job_id: str) -> QueueJob | None: ...
    def list_jobs(self) -> list[QueueJob]: ...
    def stats(self) -> QueueStats: ...
    def find_by_delivery(self, delivery_id: str) -> QueueJob | None: ...
    def enqueue(
        self,
        *,
        repository: str,
        client_payload: dict[str, Any],
        delivery_id: str | None = None,
        reason: str = "",
    ) -> QueueJob: ...
    def claim_next(self, *, now: datetime | None = None) -> QueueJob | None: ...
    def mark_succeeded(self, job: QueueJob, *, reason: str) -> None: ...
    def mark_failure(self, job: QueueJob, *, error: str) -> None: ...


class JobQueue:
    """Simple file-backed queue for repository_dispatch fan-out."""

    def __init__(self, settings: QueueSettings) -> None:
        self.settings = settings
        self._lock = threading.Lock()
        self.root = settings.directory
        self.jobs_dir = self.root / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)

    def _job_path(self, job_id: str) -> Path:
        return self.jobs_dir / f"{job_id}.json"

    def save(self, job: QueueJob) -> None:
        job.updated_at = _iso(_utc_now())
        path = self._job_path(job.id)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(job), indent=2), encoding="utf-8")
        tmp.replace(path)

    def load(self, job_id: str) -> QueueJob | None:
        path = self._job_path(job_id)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return QueueJob(**data)

    def list_jobs(self) -> list[QueueJob]:
        jobs: list[QueueJob] = []
        for path in sorted(self.jobs_dir.glob("*.json")):
            try:
                jobs.append(QueueJob(**json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                continue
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
            directory=self.root,
            backend="file",
            location=str(self.root),
        )

    def find_by_delivery(self, delivery_id: str) -> QueueJob | None:
        for job in self.list_jobs():
            if job.delivery_id and job.delivery_id == delivery_id:
                return job
        return None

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
            running = sum(1 for job in self.list_jobs() if job.status == "running")
            if running >= self.settings.max_inflight:
                return None
            candidates = [
                job
                for job in self.list_jobs()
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
            self.save(job)
            return job

    def mark_succeeded(self, job: QueueJob, *, reason: str) -> None:
        job.status = "succeeded"
        job.reason = reason
        job.last_error = None
        job.next_attempt_at = None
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
        self.save(job)


def load_queue_settings(*, repo_root: Path, fleet_path: Path | None = None) -> QueueSettings:
    path = fleet_path if fleet_path is not None else default_fleet_path(repo_root)
    fleet = load_fleet_config(path) if path.exists() else FleetConfig()
    return QueueSettings.from_fleet(fleet, repo_root=repo_root)


def create_job_queue(
    settings: QueueSettings,
    *,
    redis_client: Any | None = None,
) -> JobQueueProtocol:
    if settings.backend == "redis":
        from issue_fix_bot.redis_queue import RedisJobQueue

        return RedisJobQueue(settings, client=redis_client)
    return JobQueue(settings)


def enqueue_webhook_decision(
    decision: WebhookDecision,
    *,
    repo_root: Path,
    fleet_path: Path | None = None,
    queue: JobQueueProtocol | None = None,
) -> QueueJob | None:
    from issue_fix_bot.dispatch import plan_dispatch

    if not decision.should_dispatch:
        return None
    if not decision.repository or decision.client_payload is None:
        raise RuntimeError("dispatch requested but repository/payload missing")
    plan = plan_dispatch(
        decision.repository,
        repo_root=repo_root,
        fleet_path=fleet_path,
    )
    if not plan.allowed:
        raise PermissionError(plan.reason)
    settings = load_queue_settings(repo_root=repo_root, fleet_path=fleet_path)
    q = queue or create_job_queue(settings)
    return q.enqueue(
        repository=decision.repository,
        client_payload=decision.client_payload,
        delivery_id=decision.delivery_id,
        reason=decision.reason,
    )


def process_one_job(
    queue: JobQueueProtocol,
    *,
    repo_root: Path,
    fleet_path: Path | None = None,
    client_factory: Any | None = None,
    token_env: dict[str, str] | None = None,
) -> QueueJob | None:
    job = queue.claim_next()
    if job is None:
        return None
    decision = WebhookDecision(
        should_dispatch=True,
        event_name="issue_comment",
        delivery_id=job.delivery_id,
        repository=job.repository,
        reason=job.reason or "queued dispatch",
        client_payload=job.client_payload,
    )
    try:
        result = execute_dispatch(
            decision,
            repo_root=repo_root,
            fleet_path=fleet_path,
            dry_run=False,
            client_factory=client_factory,
            token_env=token_env,
        )
        if result.dispatched:
            queue.mark_succeeded(job, reason=result.reason)
        else:
            queue.mark_failure(job, error=result.reason)
    except Exception as exc:  # noqa: BLE001 - failures become retries
        queue.mark_failure(job, error=f"{type(exc).__name__}: {exc}")
    return queue.load(job.id) or job


def run_worker(
    *,
    repo_root: Path,
    fleet_path: Path | None = None,
    once: bool = False,
    poll_interval: float = 1.0,
    client_factory: Any | None = None,
    queue: JobQueueProtocol | None = None,
    token_env: dict[str, str] | None = None,
) -> int:
    settings = load_queue_settings(repo_root=repo_root, fleet_path=fleet_path)
    q = queue or create_job_queue(settings)
    processed = 0
    while True:
        job = process_one_job(
            q,
            repo_root=repo_root,
            fleet_path=fleet_path,
            client_factory=client_factory,
            token_env=token_env,
        )
        if job is None:
            if once:
                return processed
            time.sleep(poll_interval)
            continue
        processed += 1
        print(
            f"queue job={job.id} repo={job.repository} status={job.status} "
            f"attempts={job.attempts} reason={job.reason or job.last_error or ''}"
        )
        if once:
            return processed
