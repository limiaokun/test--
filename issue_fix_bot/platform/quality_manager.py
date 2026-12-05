"""P7.5 Quality gate: run configured test_command on integration workspace."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from issue_fix_bot.fleet import load_effective_bot_config
from issue_fix_bot.platform.integration_manager import integration_workspace_root
from issue_fix_bot.platform.store import PlatformStore, QualityRunRow
from issue_fix_bot.process import run_process, sanitize_text


@dataclass(frozen=True)
class QualityResult:
    run: QualityRunRow
    skipped: bool


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def resolve_test_command(
    repo_root: Path,
    *,
    repository: str | None = None,
) -> tuple[str | None, int]:
    effective = load_effective_bot_config(repo_root, repository=repository)
    command = (effective.config.test_command or "").strip() or None
    timeout = int(effective.config.timeout_seconds or 1800)
    return command, timeout


def ensure_quality_for_publish(
    store: PlatformStore,
    *,
    tenant_id: int,
    integration_run_id: str,
    repo_root: Path,
    repository: str | None,
    require_passed: bool = True,
) -> None:
    """Gate formal publish on quality.

    B2: formal path requires PASSED when test_command is configured.
    SKIPPED is not treated as PASSED. When no test_command is configured,
    formal publish raises ``quality_skipped`` (must not silently pass).
    """
    command, _timeout = resolve_test_command(repo_root, repository=repository)
    latest = store.latest_quality_run(
        tenant_id=tenant_id, integration_run_id=integration_run_id
    )
    if not command:
        if require_passed:
            # No configured tests: still require an explicit quality run marked SKIPPED
            # is insufficient for formal publish — callers must set allow via product later.
            raise ValueError("quality_skipped")
        return
    if latest is None:
        raise ValueError("quality_required")
    if require_passed:
        if latest.status == "SKIPPED":
            raise ValueError("quality_skipped")
        if latest.status != "PASSED":
            raise ValueError("quality_not_passed")
        return
    if latest.status not in {"PASSED", "SKIPPED", "FAILED"}:
        raise ValueError("quality_required")


def run_integration_quality(
    store: PlatformStore,
    *,
    tenant_id: int,
    integration_run_id: str,
    repo_root: Path,
    created_by: int | None = None,
    dry_run: bool = False,
    command_override: str | None = None,
) -> QualityResult:
    run = store.get_integration_run(tenant_id=tenant_id, run_id=integration_run_id)
    if run is None:
        raise ValueError("integration_not_found")
    if run.status != "SUCCEEDED":
        raise ValueError("integration_not_ready")

    workspace = integration_workspace_root(repo_root, run.id)
    if not workspace.is_dir():
        raise ValueError("integration_workspace_missing")

    command, timeout = resolve_test_command(
        repo_root, repository=run.repository
    )
    if command_override is not None:
        command = command_override.strip() or None

    pending = store.create_quality_run(
        tenant_id=tenant_id,
        integration_run_id=run.id,
        status="RUNNING",
        command=command,
        detail={"dry_run": dry_run, "workspace": str(workspace)},
        created_by=created_by,
        started_at=_now(),
    )

    if dry_run:
        updated = store.update_quality_run(
            tenant_id=tenant_id,
            quality_run_id=pending.id,
            status="PASSED",
            returncode=0,
            output="dry_run",
            detail={
                **pending.detail,
                "dry_run": True,
                "reason": "dry_run",
            },
            finished_at=_now(),
        )
        assert updated is not None
        return QualityResult(run=updated, skipped=False)

    if not command:
        updated = store.update_quality_run(
            tenant_id=tenant_id,
            quality_run_id=pending.id,
            status="SKIPPED",
            returncode=None,
            output="test_command not configured",
            detail={
                **pending.detail,
                "reason": "test_command_not_configured",
            },
            finished_at=_now(),
        )
        assert updated is not None
        return QualityResult(run=updated, skipped=True)

    try:
        completed = run_process(command, cwd=workspace, timeout=timeout)
        output = sanitize_text(completed.stdout or "")[-20_000:]
        status = "PASSED" if completed.returncode == 0 else "FAILED"
        updated = store.update_quality_run(
            tenant_id=tenant_id,
            quality_run_id=pending.id,
            status=status,
            returncode=int(completed.returncode),
            output=output,
            detail={
                **pending.detail,
                "timeout_seconds": timeout,
            },
            finished_at=_now(),
        )
        assert updated is not None
        return QualityResult(run=updated, skipped=False)
    except subprocess.TimeoutExpired as exc:
        raw = exc.output or ""
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        output = sanitize_text(str(raw))[-20_000:]
        updated = store.update_quality_run(
            tenant_id=tenant_id,
            quality_run_id=pending.id,
            status="FAILED",
            returncode=-1,
            output=output or "timeout",
            detail={
                **pending.detail,
                "timeout_seconds": timeout,
                "reason": "timeout",
            },
            finished_at=_now(),
        )
        assert updated is not None
        return QualityResult(run=updated, skipped=False)
    except OSError as exc:
        updated = store.update_quality_run(
            tenant_id=tenant_id,
            quality_run_id=pending.id,
            status="FAILED",
            returncode=-1,
            output=str(exc),
            detail={**pending.detail, "reason": "os_error"},
            finished_at=_now(),
        )
        assert updated is not None
        return QualityResult(run=updated, skipped=False)
