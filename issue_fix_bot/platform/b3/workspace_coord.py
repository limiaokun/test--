"""Workspace-level Agent Write / Apply mutex (BEGIN IMMEDIATE)."""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from issue_fix_bot.platform.b3.dbutil import immediate_transaction
from issue_fix_bot.platform.b3.models import ApplyOperationRow, WorkspaceRow
from issue_fix_bot.platform.b3.permit import PermitError
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.timeutil import iso_utc, utc_now


def _now() -> str:
    return iso_utc(utc_now())


def _ws(row) -> WorkspaceRow:
    return WorkspaceRow(
        workspace_key=str(row["workspace_key"]),
        tenant_id=int(row["tenant_id"]),
        status=str(row["status"]),
        sandbox_instance_id=row["sandbox_instance_id"],
        path=row["path"],
        dirty_reason=row["dirty_reason"],
        recovery_notes=row["recovery_notes"],
        active_apply_operation_id=row["active_apply_operation_id"],
        active_agent_write_op_id=row["active_agent_write_op_id"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _apl(row) -> ApplyOperationRow:
    return ApplyOperationRow(
        id=str(row["id"]),
        workspace_key=str(row["workspace_key"]),
        tenant_id=int(row["tenant_id"]),
        execution_id=row["execution_id"],
        attempt_id=row["attempt_id"],
        attempt_generation=row["attempt_generation"],
        owner=row["owner"],
        status=str(row["status"]),
        lease_until=row["lease_until"],
        artifact_id=row["artifact_id"],
        error=row["error"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        finished_at=row["finished_at"],
    )


@dataclass(frozen=True)
class ApplyWriteLease:
    apply_operation_id: str
    workspace_key: str
    owner: str
    attempt_generation: int | None


def begin_workspace_apply(
    db: PlatformDB,
    *,
    workspace_key: str,
    tenant_id: int,
    owner: str,
    execution_id: str | None = None,
    attempt_id: str | None = None,
    attempt_generation: int | None = None,
    artifact_id: str | None = None,
    lease_until: str | None = None,
) -> ApplyWriteLease:
    """Claim Workspace APPLYING + create Apply Operation atomically.

    Requires WRITABLE and no active agent/apply writer.
    """
    op_id = f"apl_{secrets.token_hex(8)}"
    now = _now()
    with immediate_transaction(db) as conn:
        ws = conn.execute(
            "SELECT * FROM workspaces WHERE workspace_key = ?", (workspace_key,)
        ).fetchone()
        if ws is None:
            raise PermitError("workspace_not_found", workspace_key)
        if str(ws["status"]) == "DIRTY":
            raise PermitError("workspace_dirty", "DIRTY forbids Apply")
        if str(ws["status"]) != "WRITABLE":
            raise PermitError("workspace_not_writable", f"status={ws['status']}")
        if ws["active_agent_write_op_id"] or ws["active_apply_operation_id"]:
            raise PermitError("workspace_busy", "active writer present")

        cur = conn.execute(
            "UPDATE workspaces SET status='APPLYING', active_apply_operation_id=?, "
            "writer_owner=?, writer_kind='apply', writer_generation=?, "
            "writer_lease_until=?, updated_at=? "
            "WHERE workspace_key=? AND status='WRITABLE' "
            "AND active_agent_write_op_id IS NULL AND active_apply_operation_id IS NULL",
            (
                op_id,
                owner,
                attempt_generation,
                lease_until,
                now,
                workspace_key,
            ),
        )
        if cur.rowcount != 1:
            raise PermitError("apply_cas_failed", "lost apply race")

        conn.execute(
            "INSERT INTO apply_operations "
            "(id, workspace_key, tenant_id, execution_id, attempt_id, attempt_generation, "
            "owner, status, lease_until, artifact_id, error, created_at, updated_at, finished_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'APPLYING', ?, ?, NULL, ?, ?, NULL)",
            (
                op_id,
                workspace_key,
                tenant_id,
                execution_id,
                attempt_id,
                attempt_generation,
                owner,
                lease_until,
                artifact_id,
                now,
                now,
            ),
        )
    return ApplyWriteLease(
        apply_operation_id=op_id,
        workspace_key=workspace_key,
        owner=owner,
        attempt_generation=attempt_generation,
    )


def complete_workspace_apply_success(
    db: PlatformDB,
    *,
    apply_operation_id: str,
    workspace_key: str,
    owner: str,
) -> tuple[ApplyOperationRow, WorkspaceRow]:
    """Only after confirmed full patch land — close op and restore WRITABLE."""
    now = _now()
    with immediate_transaction(db) as conn:
        op = conn.execute(
            "SELECT * FROM apply_operations WHERE id = ?", (apply_operation_id,)
        ).fetchone()
        if op is None:
            raise PermitError("apply_op_not_found", apply_operation_id)
        if str(op["owner"]) != owner:
            raise PermitError("owner_mismatch", "apply owner mismatch")
        if str(op["status"]) != "APPLYING":
            raise PermitError("apply_not_active", str(op["status"]))

        conn.execute(
            "UPDATE apply_operations SET status='SUCCEEDED', finished_at=?, updated_at=? "
            "WHERE id=? AND status='APPLYING'",
            (now, now, apply_operation_id),
        )
        cur = conn.execute(
            "UPDATE workspaces SET status='WRITABLE', active_apply_operation_id=NULL, "
            "writer_owner=NULL, writer_kind=NULL, writer_generation=NULL, "
            "writer_lease_until=NULL, dirty_reason=NULL, updated_at=? "
            "WHERE workspace_key=? AND active_apply_operation_id=? AND status='APPLYING'",
            (now, workspace_key, apply_operation_id),
        )
        if cur.rowcount != 1:
            raise PermitError("workspace_unlock_failed", "apply success unlock CAS failed")

        op2 = conn.execute(
            "SELECT * FROM apply_operations WHERE id = ?", (apply_operation_id,)
        ).fetchone()
        ws2 = conn.execute(
            "SELECT * FROM workspaces WHERE workspace_key = ?", (workspace_key,)
        ).fetchone()
        assert op2 is not None and ws2 is not None
        return _apl(op2), _ws(ws2)


def fail_workspace_apply(
    db: PlatformDB,
    *,
    apply_operation_id: str,
    workspace_key: str,
    owner: str,
    error: str,
) -> tuple[ApplyOperationRow, WorkspaceRow]:
    """Close Apply Operation as FAILED; Workspace MUST remain DIRTY (not unlocked)."""
    now = _now()
    with immediate_transaction(db) as conn:
        op = conn.execute(
            "SELECT * FROM apply_operations WHERE id = ?", (apply_operation_id,)
        ).fetchone()
        if op is None:
            raise PermitError("apply_op_not_found", apply_operation_id)
        if str(op["owner"]) != owner:
            raise PermitError("owner_mismatch", "apply owner mismatch")

        conn.execute(
            "UPDATE apply_operations SET status='FAILED', error=?, finished_at=?, "
            "updated_at=? WHERE id=?",
            (error, now, now, apply_operation_id),
        )
        # Operation closed ≠ workspace unlocked
        conn.execute(
            "UPDATE workspaces SET status='DIRTY', dirty_reason=?, "
            "active_apply_operation_id=NULL, writer_owner=NULL, writer_kind=NULL, "
            "updated_at=? WHERE workspace_key=?",
            (f"apply_failed:{error}"[:500], now, workspace_key),
        )
        op2 = conn.execute(
            "SELECT * FROM apply_operations WHERE id = ?", (apply_operation_id,)
        ).fetchone()
        ws2 = conn.execute(
            "SELECT * FROM workspaces WHERE workspace_key = ?", (workspace_key,)
        ).fetchone()
        assert op2 is not None and ws2 is not None
        return _apl(op2), _ws(ws2)


def recover_workspace(
    db: PlatformDB,
    *,
    workspace_key: str,
    recovery_notes: str,
    verified: bool,
) -> WorkspaceRow:
    """Explicit recovery only — requires verified=True after operator validation."""
    if not verified:
        raise PermitError("recovery_not_verified", "verified=True required")
    now = _now()
    with immediate_transaction(db) as conn:
        ws = conn.execute(
            "SELECT * FROM workspaces WHERE workspace_key = ?", (workspace_key,)
        ).fetchone()
        if ws is None:
            raise PermitError("workspace_not_found", workspace_key)
        if str(ws["status"]) != "DIRTY":
            raise PermitError("not_dirty", f"status={ws['status']}")
        conn.execute(
            "UPDATE workspaces SET status='WRITABLE', dirty_reason=NULL, "
            "recovery_notes=?, active_apply_operation_id=NULL, "
            "active_agent_write_op_id=NULL, writer_owner=NULL, writer_kind=NULL, "
            "updated_at=? WHERE workspace_key=? AND status='DIRTY'",
            (recovery_notes, now, workspace_key),
        )
        row = conn.execute(
            "SELECT * FROM workspaces WHERE workspace_key = ?", (workspace_key,)
        ).fetchone()
        assert row is not None
        return _ws(row)


def assert_lease_not_enough_to_steal(
    db: PlatformDB,
    *,
    workspace_key: str,
) -> WorkspaceRow:
    """Lease expiry alone must not open a new writer (read helper for tests/API)."""
    with immediate_transaction(db) as conn:
        ws = conn.execute(
            "SELECT * FROM workspaces WHERE workspace_key = ?", (workspace_key,)
        ).fetchone()
        if ws is None:
            raise PermitError("workspace_not_found", workspace_key)
        return _ws(ws)
