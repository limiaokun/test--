"""STOP_FAILED → B4 Assignment FAILED mapping (literal status unchanged)."""

from __future__ import annotations

from issue_fix_bot.platform.store import OrchestrationAssignmentRow, PlatformStore
from issue_fix_bot.timeutil import iso_utc, utc_now


def map_stop_failed_to_assignment(
    store: PlatformStore,
    *,
    tenant_id: int,
    assignment_id: str,
    expected_status: list[str] | None = None,
) -> OrchestrationAssignmentRow | None:
    """Set Assignment FAILED with failure_reason=stop_failed (B4 literals unchanged)."""
    return store.update_orchestration_assignment_status(
        tenant_id=tenant_id,
        assignment_id=assignment_id,
        status="FAILED",
        expected_status=expected_status or ["RUNNING", "QUEUED", "READY"],
        failure_reason="stop_failed",
        completed_at=iso_utc(utc_now()),
    )
