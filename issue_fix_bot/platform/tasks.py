"""Queue job ↔ platform task sync helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from issue_fix_bot.platform.store import PlatformStore, TaskRow
from issue_fix_bot.queue import QueueJob

_DISPATCH_MODE_RE = re.compile(r"^dispatch\s+(\w+)", re.IGNORECASE)


def issue_fields_from_payload(payload: dict[str, Any]) -> tuple[int | None, str | None]:
    issue = payload.get("issue")
    if not isinstance(issue, dict):
        return None, None
    number = issue.get("number")
    title = issue.get("title")
    issue_number = int(number) if isinstance(number, int) else None
    issue_title = str(title) if isinstance(title, str) and title else None
    return issue_number, issue_title


def mode_from_job(*, reason: str, payload: dict[str, Any]) -> str | None:
    match = _DISPATCH_MODE_RE.match(reason or "")
    if match:
        return match.group(1).lower()
    comment = payload.get("comment")
    if isinstance(comment, dict):
        body = comment.get("body")
        if isinstance(body, str) and body:
            from issue_fix_bot.github_events import detect_bot_mode

            detected = detect_bot_mode(body)
            if detected:
                return detected
    explicit = payload.get("mode")
    if isinstance(explicit, str) and explicit:
        return explicit.lower()
    return None


def resolve_tenant_id_for_repository(
    store: PlatformStore,
    full_name: str,
) -> int | None:
    row = store.get_repository_by_full_name(full_name)
    if row is not None:
        return row.tenant_id
    if "/" not in full_name:
        return None
    owner = full_name.split("/", 1)[0]
    with store.db.connect() as conn:
        inst = conn.execute(
            "SELECT tenant_id FROM github_installations "
            "WHERE lower(account_login) = lower(?) ORDER BY id ASC LIMIT 1",
            (owner,),
        ).fetchone()
    if inst is not None:
        return int(inst["tenant_id"])
    return None


def stamp_platform_task_id(job: QueueJob) -> QueueJob:
    payload = dict(job.client_payload) if isinstance(job.client_payload, dict) else {}
    payload["platform_task_id"] = job.id
    job.client_payload = payload
    return job


def upsert_task_from_queue_job(
    store: PlatformStore,
    job: QueueJob,
    *,
    tenant_id: int | None = None,
) -> TaskRow | None:
    tid = tenant_id
    if tid is None:
        tid = resolve_tenant_id_for_repository(store, job.repository)
    if tid is None:
        return None
    payload = job.client_payload if isinstance(job.client_payload, dict) else {}
    issue_number, issue_title = issue_fields_from_payload(payload)
    mode = mode_from_job(reason=job.reason, payload=payload)
    return store.upsert_task(
        id=job.id,
        tenant_id=tid,
        repository=job.repository,
        issue_number=issue_number,
        issue_title=issue_title,
        mode=mode,
        status=job.status,
        queue_job_id=job.id,
        delivery_id=job.delivery_id,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        last_error=job.last_error,
        reason=job.reason,
        client_payload=payload,
        created_at=job.created_at or None,
    )


def sync_task_from_queue_job(
    job: QueueJob,
    *,
    repo_root: Path,
    env: dict[str, str] | None = None,
    store: PlatformStore | None = None,
) -> TaskRow | None:
    if store is not None:
        resolved = store
    else:
        from issue_fix_bot.platform.bindings import open_platform_store

        resolved = open_platform_store(repo_root, env=env)
    if resolved is None:
        return None
    try:
        return upsert_task_from_queue_job(resolved, job)
    except Exception as exc:  # noqa: BLE001 - never break queue
        print(f"warning: platform task sync failed: {type(exc).__name__}: {exc}")
        return None


def task_to_dict(task: TaskRow) -> dict[str, Any]:
    return {
        "id": task.id,
        "tenant_id": task.tenant_id,
        "repository": task.repository,
        "issue_number": task.issue_number,
        "issue_title": task.issue_title,
        "mode": task.mode,
        "status": task.status,
        "queue_job_id": task.queue_job_id,
        "delivery_id": task.delivery_id,
        "attempts": task.attempts,
        "max_attempts": task.max_attempts,
        "last_error": task.last_error,
        "reason": task.reason or "",
        "github_run_id": task.github_run_id,
        "github_run_url": task.github_run_url,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


def parse_client_payload(task: TaskRow) -> dict[str, Any]:
    if not task.client_payload_json:
        return {}
    try:
        data = json.loads(task.client_payload_json)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}
