"""EXE-025: cancel / timeout / reclaim for agent executions and sandboxes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from issue_fix_bot.platform.sandbox_manager import reclaim_sandboxes, release_sandbox
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.queue import clear_lease, create_job_queue, load_queue_settings

_ACTIVE_EXECUTION = frozenset({"QUEUED", "RUNNING", "ALLOCATED", "PROVISIONING"})
_ACTIVE_SANDBOX = frozenset({"READY", "ALLOCATED", "PROVISIONING", "RUNNING", "COLLECTING"})


def cancel_task_resources(
    store: PlatformStore,
    *,
    tenant_id: int,
    task_id: str,
    repo_root: Path,
    reason: str = "cancelled",
) -> dict[str, Any]:
    """Cancel queue job (caller may already) + release linked sandboxes/executions."""
    released_sandboxes: list[str] = []
    cancelled_executions: list[str] = []

    sandboxes = store.list_sandbox_instances(tenant_id, limit=200)
    for sbx in sandboxes:
        if sbx.platform_task_id != task_id:
            continue
        if sbx.status not in _ACTIVE_SANDBOX:
            continue
        released = release_sandbox(
            store,
            tenant_id=tenant_id,
            sandbox_id=sbx.id,
            repo_root=repo_root,
            status="CANCELLED",
        )
        if released is not None:
            released_sandboxes.append(sbx.id)
        if sbx.agent_execution_id:
            store.update_agent_execution_status(
                tenant_id=tenant_id,
                execution_id=sbx.agent_execution_id,
                status="CANCELLED",
                error=reason,
            )
            cancelled_executions.append(sbx.agent_execution_id)

    for execution in store.list_agent_executions(tenant_id, limit=200):
        if execution.platform_task_id != task_id:
            continue
        if execution.id in cancelled_executions:
            continue
        if execution.status not in _ACTIVE_EXECUTION:
            continue
        store.update_agent_execution_status(
            tenant_id=tenant_id,
            execution_id=execution.id,
            status="CANCELLED",
            error=reason,
        )
        cancelled_executions.append(execution.id)

    return {
        "ok": True,
        "task_id": task_id,
        "released_sandboxes": released_sandboxes,
        "cancelled_executions": cancelled_executions,
        "reason": reason,
    }


def cancel_execution(
    store: PlatformStore,
    *,
    tenant_id: int,
    execution_id: str,
    repo_root: Path,
    reason: str = "cancelled",
    also_cancel_task: bool = True,
) -> dict[str, Any]:
    """Mark execution cancelled, destroy its sandbox, optionally kill queue task."""
    execution = store.get_agent_execution(
        tenant_id=tenant_id, execution_id=execution_id
    )
    if execution is None:
        return {"ok": False, "error": "not_found"}

    released: list[str] = []
    for sbx in store.list_sandbox_instances(
        tenant_id, agent_execution_id=execution_id, limit=20
    ):
        if sbx.status in _ACTIVE_SANDBOX:
            row = release_sandbox(
                store,
                tenant_id=tenant_id,
                sandbox_id=sbx.id,
                repo_root=repo_root,
                status="CANCELLED",
            )
            if row is not None:
                released.append(sbx.id)

    updated = store.update_agent_execution_status(
        tenant_id=tenant_id,
        execution_id=execution_id,
        status="CANCELLED",
        error=reason,
    )

    task_cancelled = False
    if also_cancel_task and execution.platform_task_id:
        task = store.get_task(tenant_id=tenant_id, task_id=execution.platform_task_id)
        if task is not None and task.status in {"pending", "running"}:
            settings_q = load_queue_settings(repo_root=repo_root)
            queue = create_job_queue(settings_q)
            job = queue.load(task.queue_job_id)
            if job is not None and job.status in {"pending", "running"}:
                job.status = "dead"
                job.reason = reason
                job.last_error = reason
                job.next_attempt_at = None
                clear_lease(job)
                queue.save(job)
            store.update_task_status(
                task_id=task.id,
                status="cancelled",
                last_error=reason,
                reason=reason,
            )
            task_cancelled = True

    return {
        "ok": True,
        "execution": updated.id if updated else execution_id,
        "released_sandboxes": released,
        "task_cancelled": task_cancelled,
        "reason": reason,
    }


def reclaim_timed_out(
    store: PlatformStore,
    *,
    tenant_id: int,
    repo_root: Path,
) -> dict[str, Any]:
    """EXE-025: reclaim expired leases → EXPIRED sandboxes + TIMED_OUT executions."""
    reclaimed = reclaim_sandboxes(store, tenant_id=tenant_id, repo_root=repo_root)
    timed_out_executions: list[str] = []
    for sbx in reclaimed:
        exec_id = sbx.agent_execution_id
        if not exec_id:
            continue
        execution = store.get_agent_execution(
            tenant_id=tenant_id, execution_id=exec_id
        )
        if execution is None:
            continue
        if execution.status in {"SUCCEEDED", "FAILED", "CANCELLED", "TIMED_OUT"}:
            continue
        store.update_agent_execution_status(
            tenant_id=tenant_id,
            execution_id=exec_id,
            status="TIMED_OUT",
            error="sandbox lease expired",
        )
        timed_out_executions.append(exec_id)
        if execution.platform_task_id:
            task = store.get_task(
                tenant_id=tenant_id, task_id=execution.platform_task_id
            )
            if task is not None and task.status in {"pending", "running"}:
                settings_q = load_queue_settings(repo_root=repo_root)
                queue = create_job_queue(settings_q)
                job = queue.load(task.queue_job_id)
                if job is not None and job.status in {"pending", "running"}:
                    job.status = "dead"
                    job.reason = "sandbox lease expired"
                    job.last_error = "timeout"
                    job.next_attempt_at = None
                    clear_lease(job)
                    queue.save(job)
                store.update_task_status(
                    task_id=task.id,
                    status="failed",
                    last_error="timeout",
                    reason="sandbox lease expired",
                )

    return {
        "ok": True,
        "reclaimed_sandboxes": [s.id for s in reclaimed],
        "timed_out_executions": timed_out_executions,
    }
