from __future__ import annotations

import json
import os
import socket
import threading
import time
import uuid
from dataclasses import asdict, dataclass, fields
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


def _default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def job_from_dict(data: dict[str, Any]) -> QueueJob:
    allowed = {item.name for item in fields(QueueJob)}
    return QueueJob(**{key: value for key, value in data.items() if key in allowed})


def assign_lease(
    job: QueueJob,
    *,
    lease_seconds: float,
    worker_id: str | None = None,
    now: datetime | None = None,
) -> QueueJob:
    current = now or _utc_now()
    job.worker_id = worker_id or _default_worker_id()
    job.started_at = job.started_at or _iso(current)
    job.last_heartbeat_at = _iso(current)
    job.lease_expires_at = _iso(current + timedelta(seconds=max(10.0, float(lease_seconds))))
    return job


def clear_lease(job: QueueJob) -> QueueJob:
    job.worker_id = None
    job.lease_expires_at = None
    job.last_heartbeat_at = None
    # keep started_at for history
    return job


def touch_lease(
    job: QueueJob,
    *,
    lease_seconds: float,
    now: datetime | None = None,
) -> QueueJob:
    current = now or _utc_now()
    job.last_heartbeat_at = _iso(current)
    job.lease_expires_at = _iso(current + timedelta(seconds=max(10.0, float(lease_seconds))))
    return job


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
    worker_id: str | None = None
    started_at: str | None = None
    last_heartbeat_at: str | None = None
    lease_expires_at: str | None = None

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
    lease_seconds: float = 120.0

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
            lease_seconds=fleet.queue_lease_seconds,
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
    def reclaim_expired_leases(self, *, now: datetime | None = None) -> list[QueueJob]: ...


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
        return job_from_dict(data)

    def list_jobs(self) -> list[QueueJob]:
        jobs: list[QueueJob] = []
        for path in sorted(self.jobs_dir.glob("*.json")):
            try:
                jobs.append(job_from_dict(json.loads(path.read_text(encoding="utf-8"))))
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


def reclaim_expired_leases_for(
    queue: JobQueueProtocol,
    *,
    now: datetime | None = None,
) -> list[QueueJob]:
    """Move running jobs with expired leases back to failed/dead for retry."""
    current = now or _utc_now()
    reclaimed: list[QueueJob] = []
    for job in list(queue.list_jobs()):
        if job.status != "running":
            continue
        expires = job.lease_expires_at
        if expires:
            try:
                if _parse_iso(expires) > current:
                    continue
            except ValueError:
                pass
        elif job.updated_at:
            # Legacy running jobs without lease: treat as expired after lease_seconds.
            try:
                if _parse_iso(job.updated_at) + timedelta(
                    seconds=queue.settings.lease_seconds
                ) > current:
                    continue
            except ValueError:
                pass
        queue.mark_failure(
            job,
            error=f"lease expired (worker={job.worker_id or 'unknown'})",
        )
        reclaimed.append(job)
    return reclaimed


# Back-compat alias used by run_worker / API
def reclaim_expired_leases(
    queue: JobQueueProtocol,
    *,
    now: datetime | None = None,
) -> list[QueueJob]:
    return reclaim_expired_leases_for(queue, now=now)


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
    from issue_fix_bot.platform.provider_config import apply_provider_to_payload_for_repo

    merged_payload = apply_provider_to_payload_for_repo(
        repo_root=repo_root,
        repository=decision.repository,
        payload=dict(decision.client_payload),
    )
    job = q.enqueue(
        repository=decision.repository,
        client_payload=merged_payload,
        delivery_id=decision.delivery_id,
        reason=decision.reason,
    )
    from issue_fix_bot.platform.tasks import stamp_platform_task_id, sync_task_from_queue_job

    stamped = stamp_platform_task_id(job)
    q.save(stamped)
    sync_task_from_queue_job(stamped, repo_root=repo_root)
    return stamped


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
    touch_lease(job, lease_seconds=queue.settings.lease_seconds)
    queue.save(job)
    from issue_fix_bot.platform.tasks import sync_task_from_queue_job

    sync_task_from_queue_job(job, repo_root=repo_root)
    try:
        from issue_fix_bot.platform.execution_policy import (
            ExecutionPolicyDenied,
            authorize_platform_job_payload,
            is_platform_agent_payload,
            resolve_tenant_id_for_platform_payload,
        )
        from issue_fix_bot.platform.execution_runner import (
            is_local_sandbox_job,
            run_local_sandbox_job,
        )
        from issue_fix_bot.platform.validation.runner import (
            is_validation_job,
            process_validation_job,
        )

        # B1.1: claim-time re-auth closes Gate→enqueue TOCTOU for platform agent jobs.
        if is_platform_agent_payload(job.client_payload):
            denied_reason: str | None = None
            claim_store = None
            claim_tenant_id: int | None = None
            try:
                from issue_fix_bot.platform.bindings import open_platform_store

                claim_store = open_platform_store(repo_root=repo_root, env=token_env)
                if claim_store is None:
                    denied_reason = "policy_denied: platform_store_unavailable"
                else:
                    payload = (
                        dict(job.client_payload)
                        if isinstance(job.client_payload, dict)
                        else {}
                    )
                    claim_tenant_id = resolve_tenant_id_for_platform_payload(
                        claim_store, payload, repository=job.repository
                    )
                    if claim_tenant_id is None:
                        denied_reason = "policy_denied: tenant_unresolved"
                    else:
                        authorize_platform_job_payload(
                            claim_store,
                            tenant_id=claim_tenant_id,
                            payload=payload,
                            source="other",
                            audit=True,
                        )
            except ExecutionPolicyDenied as exc:
                denied_reason = exc.verdict.error_code or "policy_denied"
            if denied_reason:
                queue.mark_failure(job, error=denied_reason)
                final_denied = queue.load(job.id) or job
                sync_task_from_queue_job(final_denied, repo_root=repo_root)
                return final_denied
            # B4: after claim+auth, advance Assignment QUEUED → RUNNING
            try:
                payload_asg = (
                    dict(job.client_payload)
                    if isinstance(job.client_payload, dict)
                    else {}
                )
                asg_id = str(payload_asg.get("assignment_id") or "").strip()
                if asg_id and claim_store is not None and claim_tenant_id is not None:
                    from issue_fix_bot.platform.assignment_scheduler import (
                        mark_assignment_started_on_claim,
                    )

                    mark_assignment_started_on_claim(
                        claim_store,
                        tenant_id=claim_tenant_id,
                        assignment_id=asg_id,
                    )
            except Exception:  # noqa: BLE001 - never block job on status mirror
                pass

        if is_validation_job(job.client_payload):
            ok, reason = process_validation_job(
                job,
                repo_root=repo_root,
            )
            if ok:
                queue.mark_succeeded(job, reason=reason)
            else:
                queue.mark_failure(job, error=reason)
        elif is_local_sandbox_job(job.client_payload):
            local = run_local_sandbox_job(
                job,
                repo_root=repo_root,
                fleet_path=fleet_path,
                env=token_env,
            )
            if local.ok:
                queue.mark_succeeded(job, reason=local.reason)
            else:
                queue.mark_failure(job, error=local.reason)
        else:
            decision = WebhookDecision(
                should_dispatch=True,
                event_name="issue_comment",
                delivery_id=job.delivery_id,
                repository=job.repository,
                reason=job.reason or "queued dispatch",
                client_payload=job.client_payload,
            )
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
    final = queue.load(job.id) or job
    sync_task_from_queue_job(final, repo_root=repo_root)
    return final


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
    from issue_fix_bot.worker_heartbeat import touch_worker_heartbeat

    settings = load_queue_settings(repo_root=repo_root, fleet_path=fleet_path)
    q = queue or create_job_queue(settings)
    processed = 0
    source = "worker-once" if once else "worker-loop"
    while True:
        touch_worker_heartbeat(
            repo_root,
            source=source,
            processed=processed,
        )
        reclaimed = reclaim_expired_leases(q)
        if reclaimed:
            print(f"queue reclaimed {len(reclaimed)} expired lease(s)")
            try:
                from issue_fix_bot.platform.recovery import sync_jobs_to_platform

                synced = sync_jobs_to_platform(reclaimed, repo_root=repo_root)
                if synced:
                    print(f"platform synced {len(synced)} recovered task(s)")
            except Exception as exc:  # noqa: BLE001 - never break worker
                print(f"warning: platform recover sync failed: {type(exc).__name__}: {exc}")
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
        touch_worker_heartbeat(
            repo_root,
            source=source,
            processed=processed,
            extra={"last_job_id": job.id, "last_job_status": job.status},
        )
        print(
            f"queue job={job.id} repo={job.repository} status={job.status} "
            f"attempts={job.attempts} reason={job.reason or job.last_error or ''}"
        )
        if once:
            return processed


def drain_pending_jobs(
    *,
    repo_root: Path,
    fleet_path: Path | None = None,
    queue: JobQueueProtocol | None = None,
    include_failed: bool = True,
    reason: str = "drained by operator",
) -> dict[str, Any]:
    """Mark pending (and optionally failed) jobs as dead; sync platform tasks."""
    settings = load_queue_settings(repo_root=repo_root, fleet_path=fleet_path)
    q = queue or create_job_queue(settings)
    statuses = {"pending", "failed"} if include_failed else {"pending"}
    drained: list[str] = []
    for job in list(q.list_jobs()):
        if job.status not in statuses:
            continue
        job.status = "dead"
        job.last_error = reason
        job.reason = reason
        job.next_attempt_at = None
        q.save(job)
        drained.append(job.id)
        from issue_fix_bot.platform.tasks import sync_task_from_queue_job

        sync_task_from_queue_job(job, repo_root=repo_root)
    return {
        "ok": True,
        "drained": len(drained),
        "job_ids": drained,
        "include_failed": include_failed,
        "reason": reason,
    }
