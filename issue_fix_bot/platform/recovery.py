"""Task-level recovery when queue leases expire or workers disappear."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from issue_fix_bot.platform.store import PlatformStore, TaskRow
from issue_fix_bot.platform.tasks import (
    parse_client_payload,
    stamp_platform_task_id,
    sync_task_from_queue_job,
    task_to_dict,
    upsert_task_from_queue_job,
)
from issue_fix_bot.queue import (
    JobQueueProtocol,
    QueueJob,
    create_job_queue,
    load_queue_settings,
    reclaim_expired_leases,
)
from issue_fix_bot.timeutil import parse_iso, utc_now

RecoverAction = Literal["release", "requeue"]


def job_lease_stale(
    job: QueueJob | None,
    *,
    lease_seconds: float,
    now: datetime | None = None,
) -> bool:
    if job is None or job.status != "running":
        return False
    current = now or utc_now()
    expires = parse_iso(job.lease_expires_at)
    if expires is not None:
        return expires <= current
    updated = parse_iso(job.updated_at)
    if updated is None:
        return True
    return updated + timedelta(seconds=max(10.0, float(lease_seconds))) <= current


def describe_task_recovery(
    task: TaskRow,
    queue: JobQueueProtocol,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    job = queue.load(task.queue_job_id) if task.queue_job_id else None
    current = now or utc_now()
    stale = False
    orphan_running = task.status == "running" and (
        job is None or job.status in {"failed", "dead", "succeeded", "pending"}
    )
    if job is not None and job.status == "running":
        stale = job_lease_stale(
            job,
            lease_seconds=queue.settings.lease_seconds,
            now=current,
        )
    recoverable = bool(
        (task.status == "running" and (stale or orphan_running))
        or (job is not None and job.status == "running" and stale)
    )
    return {
        "recoverable": recoverable,
        "stale_lease": stale,
        "orphan_running": orphan_running,
        "queue_status": job.status if job is not None else None,
        "worker_id": job.worker_id if job is not None else None,
        "lease_expires_at": job.lease_expires_at if job is not None else None,
        "last_heartbeat_at": job.last_heartbeat_at if job is not None else None,
        "started_at": job.started_at if job is not None else None,
    }


def sync_jobs_to_platform(
    jobs: list[QueueJob],
    *,
    repo_root: Path,
    store: PlatformStore | None = None,
) -> list[str]:
    synced: list[str] = []
    for job in jobs:
        row = sync_task_from_queue_job(job, repo_root=repo_root, store=store)
        if row is not None:
            synced.append(row.id)
    return synced


def recover_task(
    store: PlatformStore,
    *,
    tenant_id: int,
    task_id: str,
    repo_root: Path,
    action: RecoverAction = "release",
    queue: JobQueueProtocol | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    task = store.get_task(tenant_id=tenant_id, task_id=task_id)
    if task is None:
        return {"ok": False, "error": "not_found"}

    settings = load_queue_settings(repo_root=repo_root)
    q = queue or create_job_queue(settings)
    info = describe_task_recovery(task, q, now=now)
    if not info["recoverable"]:
        return {
            "ok": False,
            "error": "not_recoverable",
            "recovery": info,
            "task": task_to_dict(task),
        }

    job = q.load(task.queue_job_id) if task.queue_job_id else None
    if job is not None and job.status == "running":
        q.mark_failure(
            job,
            error=f"recovered stale lease (worker={job.worker_id or 'unknown'})",
        )
        job = q.load(job.id) or job
        sync_task_from_queue_job(job, repo_root=repo_root, store=store)
    else:
        store.update_task_status(
            task_id=task_id,
            status="failed",
            last_error="recovered orphan running task",
            reason="worker lease lost",
        )

    task = store.get_task(tenant_id=tenant_id, task_id=task_id) or task
    result: dict[str, Any] = {
        "ok": True,
        "action": "release",
        "task": task_to_dict(task),
        "recovery": describe_task_recovery(task, q, now=now),
    }

    if action == "requeue":
        payload = parse_client_payload(task)
        if not payload:
            result["ok"] = False
            result["error"] = "missing_payload"
            result["requeue_error"] = "missing_payload"
            return result
        from issue_fix_bot.platform.execution_policy import (
            ExecutionPolicyDenied,
            authorize_platform_job_payload,
            is_platform_agent_payload,
        )

        if is_platform_agent_payload(payload):
            if payload.get("tenant_id") is None:
                payload = {**payload, "tenant_id": tenant_id}
            try:
                authorize_platform_job_payload(
                    store,
                    tenant_id=tenant_id,
                    payload=payload,
                    source="other",
                    audit=True,
                )
            except ExecutionPolicyDenied as exc:
                code = exc.verdict.error_code or "policy_denied"
                result["ok"] = False
                result["error"] = code
                result["enqueued"] = False
                result["requeue_error"] = code
                return result
        new_job = q.enqueue(
            repository=task.repository,
            client_payload=payload,
            delivery_id=None,
            reason=f"recover/requeue of {task.id}",
        )
        stamped = stamp_platform_task_id(new_job)
        q.save(stamped)
        new_task = upsert_task_from_queue_job(store, stamped, tenant_id=tenant_id)
        store.create_task_attempt(
            task_id=stamped.id,
            attempt_no=1,
            status="queued",
            error=f"recover/requeue of {task.id}",
            finished=False,
        )
        result["action"] = "requeue"
        result["new_task"] = task_to_dict(new_task) if new_task else None
        result["requeued_from"] = task.id

    return result


def recover_stale_tasks(
    store: PlatformStore,
    *,
    tenant_id: int,
    repo_root: Path,
    action: RecoverAction = "release",
    queue: JobQueueProtocol | None = None,
    now: datetime | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    settings = load_queue_settings(repo_root=repo_root)
    q = queue or create_job_queue(settings)

    # First reclaim any expired queue leases and sync.
    reclaimed_jobs = reclaim_expired_leases(q, now=now)
    synced = sync_jobs_to_platform(reclaimed_jobs, repo_root=repo_root, store=store)

    recovered: list[dict[str, Any]] = []
    tasks = store.list_tasks(tenant_id=tenant_id, status="running", limit=limit)
    for task in tasks:
        info = describe_task_recovery(task, q, now=now)
        if not info["recoverable"]:
            continue
        item = recover_task(
            store,
            tenant_id=tenant_id,
            task_id=task.id,
            repo_root=repo_root,
            action=action,
            queue=q,
            now=now,
        )
        if item.get("ok"):
            recovered.append(
                {
                    "task_id": task.id,
                    "action": item.get("action"),
                    "new_task_id": (item.get("new_task") or {}).get("id"),
                }
            )

    return {
        "ok": True,
        "reclaimed_jobs": len(reclaimed_jobs),
        "synced_task_ids": synced,
        "recovered": recovered,
        "recovered_count": len(recovered),
        "action": action,
    }
