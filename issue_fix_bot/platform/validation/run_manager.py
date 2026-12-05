"""Create / cancel validation runs and enqueue queue jobs."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.platform.validation.models import TestRunRow
from issue_fix_bot.platform.validation.persistence import ValidationStore


def resolve_commit_sha(repo_root: Path) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    sha = (completed.stdout or "").strip()
    return sha or None


def create_and_enqueue_run(
    store: PlatformStore,
    *,
    tenant_id: int,
    repo_root: Path,
    run_type: str,
    suite_id: str | None = None,
    case_id: str | None = None,
    environment_id: str | None = None,
    triggered_by: str | None = None,
    sync: bool = False,
    force_new: bool = False,
) -> TestRunRow:
    from issue_fix_bot.platform.validation.runner import execute_validation_run
    from issue_fix_bot.queue import create_job_queue, load_queue_settings

    vstore = ValidationStore(store)
    vstore.ensure_builtins(tenant_id)

    if run_type == "CASE":
        if not case_id:
            raise ValueError("case_id_required")
        case = vstore.get_case(tenant_id=tenant_id, case_id=case_id)
        if case is None:
            raise ValueError("case_not_found")
        suite_id = case.suite_id
    elif run_type == "SUITE":
        if not suite_id:
            raise ValueError("suite_id_required")
        suite = vstore.get_suite(tenant_id=tenant_id, suite_id=suite_id)
        if suite is None:
            raise ValueError("suite_not_found")
    else:
        raise ValueError("invalid_run_type")

    if not force_new:
        active = vstore.find_active_run(
            tenant_id=tenant_id,
            run_type=run_type,
            suite_id=suite_id if run_type == "SUITE" else None,
            case_id=case_id if run_type == "CASE" else None,
        )
        if active is not None:
            vstore.append_log(
                tenant_id=tenant_id,
                run_id=active.id,
                level="INFO",
                message="重复提交：复用仍在进行中的运行",
            )
            return active

    if environment_id:
        env = vstore.get_environment(tenant_id=tenant_id, environment_id=environment_id)
        if env is None:
            raise ValueError("environment_not_found")
    else:
        env = vstore.ensure_default_environment(tenant_id)
        environment_id = env.id

    env_ok, env_checks = evaluate_environment(env)
    run = vstore.create_run(
        tenant_id=tenant_id,
        run_type=run_type,
        suite_id=suite_id,
        case_id=case_id if run_type == "CASE" else None,
        environment_id=environment_id,
        commit_sha=resolve_commit_sha(repo_root),
        triggered_by=triggered_by,
    )

    cases = (
        [vstore.get_case(tenant_id=tenant_id, case_id=case_id)]  # type: ignore[list-item]
        if run_type == "CASE"
        else vstore.list_cases(tenant_id, suite_id=suite_id, enabled_only=True)
    )

    if not env_ok:
        blocked = 0
        finished = _now()
        for case in cases:
            if case is None:
                continue
            cr = vstore.create_case_run(
                tenant_id=tenant_id,
                run_id=run.id,
                case_id=case.id,
                status="BLOCKED",
            )
            vstore.update_case_run(
                tenant_id=tenant_id,
                case_run_id=cr.id,
                status="BLOCKED",
                finished_at=finished,
                error_message="environment_unavailable",
                result={"checks": env_checks, "blocked": True},
            )
            blocked += 1
        vstore.append_log(
            tenant_id=tenant_id,
            run_id=run.id,
            level="ERROR",
            message="环境不可用，本次运行已阻塞",
        )
        updated = vstore.update_run(
            tenant_id=tenant_id,
            run_id=run.id,
            status="BLOCKED",
            started_at=finished,
            finished_at=finished,
            summary={
                "passed": 0,
                "failed": 0,
                "blocked": blocked,
                "skipped": 0,
                "cancelled": 0,
                "timeout": 0,
                "total": blocked,
                "environment_checks": env_checks,
            },
        )
        return updated or run

    for case in cases:
        if case is None:
            continue
        vstore.create_case_run(
            tenant_id=tenant_id, run_id=run.id, case_id=case.id, status="QUEUED"
        )

    if sync:
        return execute_validation_run(
            store, tenant_id=tenant_id, run_id=run.id, repo_root=repo_root
        )

    settings_q = load_queue_settings(repo_root=repo_root)
    queue = create_job_queue(settings_q)
    payload: dict[str, Any] = {
        "source": "validation_runner",
        "validation_run_id": run.id,
        "tenant_id": tenant_id,
        "run_type": run_type,
    }
    job = queue.enqueue(
        repository=f"validation/{tenant_id}",
        client_payload=payload,
        delivery_id=None,
        reason=f"validation run {run.id}",
    )
    queue.save(job)
    updated = vstore.update_run(
        tenant_id=tenant_id, run_id=run.id, queue_job_id=job.id
    )
    return updated or run


def evaluate_environment(env: Any) -> tuple[bool, list[dict[str, Any]]]:
    """Return (ok, checks). Unavailable status / force flag blocks runs."""
    status = str(getattr(env, "status", "") or "").upper()
    config = getattr(env, "config", None) or {}
    if not isinstance(config, dict):
        config = {}
    checks: list[dict[str, Any]] = []

    forced = bool(config.get("force_unavailable"))
    checks.append(
        {
            "id": "force_flag",
            "ok": not forced,
            "message": "force_unavailable=true" if forced else "未强制不可用",
        }
    )

    bad_status = status in {"UNAVAILABLE", "DOWN", "ERROR", "OFFLINE"}
    checks.append(
        {
            "id": "status",
            "ok": not bad_status,
            "message": f"status={status or 'UNKNOWN'}",
        }
    )

    # Local/default environments are usable when AVAILABLE/READY/empty.
    ok_status = status in {"", "AVAILABLE", "READY", "OK"}
    checks.append(
        {
            "id": "status_allowed",
            "ok": ok_status and not bad_status,
            "message": "环境状态允许执行" if ok_status else "环境状态不允许执行",
        }
    )

    ok = (not forced) and ok_status and (not bad_status)
    return ok, checks


def request_cancel(
    store: PlatformStore,
    *,
    tenant_id: int,
    run_id: str,
    repo_root: Path,
) -> TestRunRow:
    from issue_fix_bot.queue import clear_lease, create_job_queue, load_queue_settings

    vstore = ValidationStore(store)
    run = vstore.get_run(tenant_id=tenant_id, run_id=run_id)
    if run is None:
        raise ValueError("run_not_found")
    if run.status in {"PASSED", "FAILED", "BLOCKED", "CANCELLED", "TIMEOUT"}:
        raise ValueError("run_not_cancellable")

    # Always set the cooperative flag. Only finalize CANCELLED immediately when
    # the run has not started executing yet (still QUEUED / pending queue job).
    vstore.update_run(
        tenant_id=tenant_id,
        run_id=run_id,
        cancel_requested=True,
        keep_started=True,
    )
    vstore.append_log(
        tenant_id=tenant_id,
        run_id=run_id,
        level="WARN",
        message="已请求取消本次运行",
    )

    finalized_early = False
    if run.queue_job_id:
        settings_q = load_queue_settings(repo_root=repo_root)
        queue = create_job_queue(settings_q)
        job = queue.load(run.queue_job_id)
        if job is not None and job.status == "pending" and run.status == "QUEUED":
            job.status = "dead"
            job.reason = "validation run cancelled"
            job.last_error = "cancelled"
            clear_lease(job)
            queue.save(job)
            finalized_early = True

    if run.status == "QUEUED" or finalized_early:
        for case_run in vstore.list_case_runs(tenant_id=tenant_id, run_id=run_id):
            if case_run.status in {"QUEUED", "RUNNING"}:
                vstore.update_case_run(
                    tenant_id=tenant_id,
                    case_run_id=case_run.id,
                    status="CANCELLED",
                    finished_at=_now(),
                    error_message="cancelled",
                )
        updated = vstore.update_run(
            tenant_id=tenant_id,
            run_id=run_id,
            status="CANCELLED",
            finished_at=_now(),
            cancel_requested=True,
            summary={
                **run.summary,
                "cancelled": True,
                "reason": "cancelled_before_start",
            },
        )
        return updated or run

    # RUNNING: leave status as RUNNING; runner will flip to CANCELLED and must
    # not record case PASSED after seeing cancel_requested.
    refreshed = vstore.get_run(tenant_id=tenant_id, run_id=run_id)
    assert refreshed is not None
    return refreshed


def _now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat().replace("+00:00", "Z")
