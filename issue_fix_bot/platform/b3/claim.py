"""Attempt unique execution right: PENDING → CLAIMED (DB CAS)."""

from __future__ import annotations

from dataclasses import dataclass

from issue_fix_bot.platform.b3.dbutil import immediate_transaction
from issue_fix_bot.platform.b3.models import ExecutionAttemptRow
from issue_fix_bot.platform.b3.permit import PermitError, _attempt_row
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.timeutil import iso_utc, utc_now


@dataclass(frozen=True)
class ClaimResult:
    ok: bool
    attempt: ExecutionAttemptRow | None
    error: str | None = None


def claim_attempt(
    db: PlatformDB,
    *,
    attempt_id: str,
    expected_generation: int,
    worker_id: str,
) -> ClaimResult:
    """Only rowcount=1 wins. Failed claim must not start Agent Runtime."""
    now = iso_utc(utc_now())
    with immediate_transaction(db) as conn:
        cur = conn.execute(
            "UPDATE execution_attempts SET status='CLAIMED', claim_owner=?, "
            "claimed_at=?, updated_at=? "
            "WHERE id=? AND attempt_generation=? AND status='PENDING'",
            (worker_id, now, now, attempt_id, int(expected_generation)),
        )
        if cur.rowcount != 1:
            row = conn.execute(
                "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
            ).fetchone()
            if row is None:
                return ClaimResult(ok=False, attempt=None, error="attempt_not_found")
            return ClaimResult(
                ok=False,
                attempt=_attempt_row(row),
                error=f"claim_failed status={row['status']} gen={row['attempt_generation']}",
            )
        row = conn.execute(
            "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
        ).fetchone()
        assert row is not None
        return ClaimResult(ok=True, attempt=_attempt_row(row), error=None)


def assert_may_start_runtime(claim: ClaimResult) -> ExecutionAttemptRow:
    if not claim.ok or claim.attempt is None:
        raise PermitError("claim_required", claim.error or "claim failed")
    return claim.attempt
