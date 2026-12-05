"""Dispatcher singleton lease: owner + monotonic fence_token + Outbox CAS."""

from __future__ import annotations

from dataclasses import dataclass

from issue_fix_bot.platform.b3.contracts import OutboxStatusUpdate
from issue_fix_bot.platform.b3.dbutil import immediate_transaction
from issue_fix_bot.platform.b3.models import DispatcherSingletonRow, ExecutionOutboxRow
from issue_fix_bot.platform.b3.permit import PermitError
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.timeutil import iso_utc, utc_now


def _now() -> str:
    return iso_utc(utc_now())


def _disp(row) -> DispatcherSingletonRow:
    return DispatcherSingletonRow(
        id=str(row["id"]),
        owner=row["owner"],
        fence_token=int(row["fence_token"]),
        lease_until=row["lease_until"],
        updated_at=str(row["updated_at"]),
    )


def _outbox(row) -> ExecutionOutboxRow:
    return ExecutionOutboxRow(
        id=str(row["id"]),
        idempotency_key=str(row["idempotency_key"]),
        delivery_id=str(row["delivery_id"]),
        execution_id=str(row["execution_id"]),
        attempt_id=row["attempt_id"],
        attempt_generation=row["attempt_generation"],
        purpose=row["purpose"],
        status=str(row["status"]),
        queue_job_id=row["queue_job_id"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


@dataclass(frozen=True)
class DispatcherLease:
    owner: str
    fence_token: int
    lease_until: str | None


def acquire_dispatcher_lease(
    db: PlatformDB,
    *,
    owner: str,
    lease_until: str,
    steal_if_expired: bool = True,
) -> DispatcherLease:
    """CAS grab singleton. Increments fence_token on every successful acquire."""
    now = _now()
    with immediate_transaction(db) as conn:
        row = conn.execute(
            "SELECT * FROM dispatcher_singleton WHERE id='default'"
        ).fetchone()
        if row is None:
            raise PermitError("dispatcher_missing", "default row missing")
        current_owner = row["owner"]
        until = row["lease_until"]
        can_take = (
            current_owner is None
            or current_owner == owner
            or (steal_if_expired and until is not None and str(until) < now)
        )
        if not can_take:
            raise PermitError(
                "dispatcher_held",
                f"owner={current_owner} until={until}",
            )
        conn.execute(
            "UPDATE dispatcher_singleton SET owner=?, fence_token=fence_token+1, "
            "lease_until=?, updated_at=? WHERE id='default'",
            (owner, lease_until, now),
        )
        row2 = conn.execute(
            "SELECT * FROM dispatcher_singleton WHERE id='default'"
        ).fetchone()
        assert row2 is not None
        return DispatcherLease(
            owner=str(row2["owner"]),
            fence_token=int(row2["fence_token"]),
            lease_until=row2["lease_until"],
        )


def renew_dispatcher_lease(
    db: PlatformDB,
    *,
    owner: str,
    fence_token: int,
    lease_until: str,
) -> DispatcherLease:
    now = _now()
    with immediate_transaction(db) as conn:
        cur = conn.execute(
            "UPDATE dispatcher_singleton SET lease_until=?, updated_at=? "
            "WHERE id='default' AND owner=? AND fence_token=?",
            (lease_until, now, owner, int(fence_token)),
        )
        if cur.rowcount != 1:
            raise PermitError("dispatcher_renew_failed", "owner/token mismatch")
        row = conn.execute(
            "SELECT * FROM dispatcher_singleton WHERE id='default'"
        ).fetchone()
        assert row is not None
        return DispatcherLease(
            owner=str(row["owner"]),
            fence_token=int(row["fence_token"]),
            lease_until=row["lease_until"],
        )


def assert_dispatcher_holds(
    db: PlatformDB, *, owner: str, fence_token: int
) -> DispatcherLease:
    """Pre-enqueue check — does NOT close the race to actual enqueue/outbox update."""
    with immediate_transaction(db) as conn:
        row = conn.execute(
            "SELECT * FROM dispatcher_singleton WHERE id='default'"
        ).fetchone()
        if row is None:
            raise PermitError("dispatcher_missing", "default row missing")
        if str(row["owner"] or "") != owner or int(row["fence_token"]) != int(fence_token):
            raise PermitError("dispatcher_fenced", "owner/token no longer valid")
        return DispatcherLease(
            owner=str(row["owner"]),
            fence_token=int(row["fence_token"]),
            lease_until=row["lease_until"],
        )


def update_outbox_with_dispatcher_fence(
    db: PlatformDB,
    update: OutboxStatusUpdate,
) -> tuple[bool, ExecutionOutboxRow | None]:
    """Outbox status change requires matching dispatcher owner+token in same IMMEDIATE tx."""
    if update.dispatcher_owner is None or update.fence_token is None:
        raise PermitError("fence_required", "dispatcher owner+token required")
    now = _now()
    with immediate_transaction(db) as conn:
        disp = conn.execute(
            "SELECT owner, fence_token FROM dispatcher_singleton WHERE id='default'"
        ).fetchone()
        if (
            disp is None
            or str(disp["owner"] or "") != update.dispatcher_owner
            or int(disp["fence_token"]) != int(update.fence_token)
        ):
            return False, None
        cur = conn.execute(
            "UPDATE execution_outbox SET status=?, "
            "queue_job_id=COALESCE(?, queue_job_id), updated_at=? "
            "WHERE id=? AND status=?",
            (
                update.new_status,
                update.queue_job_id,
                now,
                update.outbox_id,
                update.expected_status,
            ),
        )
        if cur.rowcount != 1:
            return False, None
        row = conn.execute(
            "SELECT * FROM execution_outbox WHERE id = ?", (update.outbox_id,)
        ).fetchone()
        return True, None if row is None else _outbox(row)
