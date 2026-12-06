"""B3.1a Execution Permit — SQLite BEGIN IMMEDIATE Acquire / Reclaim / release."""

from __future__ import annotations

import secrets
import sqlite3
from dataclasses import dataclass

from issue_fix_bot.platform.b3.dbutil import immediate_transaction
from issue_fix_bot.platform.b3.interrupt import (
    DEFAULT_INTERRUPT,
    ContainerInterrupt,
    InterruptResult,
)
from issue_fix_bot.platform.b3.models import ExecutionAttemptRow, ToolOperationRow
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.timeutil import iso_utc, utc_now

_WRITE_OP_TYPES = frozenset({"write", "shell", "test", "build", "git", "apply_agent"})


class PermitError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        detail: dict | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.detail = dict(detail or {})
        super().__init__(f"{code}: {message}")


@dataclass(frozen=True)
class AcquiredPermit:
    attempt_id: str
    attempt_generation: int
    tool_op_id: str
    workspace_key: str | None
    requires_write: bool
    worker_id: str


def _now() -> str:
    return iso_utc(utc_now())


def _attempt_row(row: sqlite3.Row) -> ExecutionAttemptRow:
    return ExecutionAttemptRow(
        id=str(row["id"]),
        tenant_id=int(row["tenant_id"]),
        execution_id=str(row["execution_id"]),
        attempt_generation=int(row["attempt_generation"]),
        status=str(row["status"]),
        provision_lease_owner=row["provision_lease_owner"],
        provision_lease_until=row["provision_lease_until"],
        scanner_claim_owner=row["scanner_claim_owner"],
        scanner_claim_until=row["scanner_claim_until"],
        bound_container_id=row["bound_container_id"],
        tools_armed=bool(row["tools_armed"]),
        workspace_key=row["workspace_key"],
        error=row["error"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _tool_row(row: sqlite3.Row) -> ToolOperationRow:
    return ToolOperationRow(
        id=str(row["id"]),
        tenant_id=int(row["tenant_id"]),
        attempt_id=str(row["attempt_id"]),
        attempt_generation=int(row["attempt_generation"]),
        workspace_key=row["workspace_key"],
        op_type=str(row["op_type"]),
        status=str(row["status"]),
        created_at=str(row["created_at"]),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


def acquire_permit(
    db: PlatformDB,
    *,
    attempt_id: str,
    expected_generation: int,
    worker_id: str,
    op_type: str,
    workspace_key: str | None = None,
    requires_write: bool | None = None,
) -> AcquiredPermit:
    """Atomically validate Attempt + Workspace and register a tool_operation.

    Single BEGIN IMMEDIATE transaction — never split check / insert.
    """
    write = bool(requires_write) if requires_write is not None else op_type in _WRITE_OP_TYPES
    op_id = f"top_{secrets.token_hex(8)}"
    now = _now()

    with immediate_transaction(db) as conn:
        att = conn.execute(
            "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
        ).fetchone()
        if att is None:
            raise PermitError("attempt_not_found", f"attempt {attempt_id} missing")
        if int(att["attempt_generation"]) != int(expected_generation):
            raise PermitError(
                "generation_mismatch",
                f"expected generation {expected_generation}, got {att['attempt_generation']}",
            )
        if str(att["status"]) != "RUNNING":
            raise PermitError(
                "attempt_not_running",
                f"status={att['status']} (need RUNNING)",
            )
        if not bool(att["tools_armed"]):
            raise PermitError("tools_not_armed", "tools_armed=false")

        ws_key = workspace_key or att["workspace_key"]
        if write:
            if not ws_key:
                raise PermitError("workspace_required", "write op requires workspace_key")
            ws = conn.execute(
                "SELECT * FROM workspaces WHERE workspace_key = ?", (ws_key,)
            ).fetchone()
            if ws is None:
                raise PermitError("workspace_not_found", ws_key)
            if str(ws["status"]) != "WRITABLE":
                raise PermitError(
                    "workspace_not_writable",
                    f"workspace status={ws['status']}",
                )
            if ws["active_agent_write_op_id"] or ws["active_apply_operation_id"]:
                raise PermitError("workspace_busy", "another writer is active")
            # Transition to AGENT_WRITING in same transaction
            conn.execute(
                "UPDATE workspaces SET status='AGENT_WRITING', "
                "active_agent_write_op_id=?, writer_owner=?, writer_kind='agent', "
                "writer_generation=?, updated_at=? WHERE workspace_key=? AND status='WRITABLE'",
                (op_id, worker_id, int(expected_generation), now, ws_key),
            )
            if conn.execute(
                "SELECT changes()"
            ).fetchone()[0] != 1:
                raise PermitError("workspace_cas_failed", "lost workspace write race")

        conn.execute(
            "INSERT INTO tool_operations "
            "(id, tenant_id, attempt_id, attempt_generation, workspace_key, "
            "op_type, status, created_at, started_at, finished_at, worker_id, requires_write) "
            "VALUES (?, ?, ?, ?, ?, ?, 'RUNNING', ?, ?, NULL, ?, ?)",
            (
                op_id,
                int(att["tenant_id"]),
                attempt_id,
                int(expected_generation),
                ws_key,
                op_type,
                now,
                now,
                worker_id,
                1 if write else 0,
            ),
        )

    return AcquiredPermit(
        attempt_id=attempt_id,
        attempt_generation=int(expected_generation),
        tool_op_id=op_id,
        workspace_key=ws_key,
        requires_write=write,
        worker_id=worker_id,
    )


def release_tool_operation(
    db: PlatformDB,
    *,
    tool_op_id: str,
    expected_generation: int,
    worker_id: str,
    final_status: str,
    release_workspace: bool = True,
) -> ToolOperationRow:
    """Close a tool_op with identity/generation CAS. Old workers cannot force SUCCEEDED."""
    if final_status not in {"SUCCEEDED", "FAILED", "FENCED_ABORTED", "ORPHANED"}:
        raise PermitError("invalid_status", final_status)
    now = _now()
    with immediate_transaction(db) as conn:
        op = conn.execute(
            "SELECT * FROM tool_operations WHERE id = ?", (tool_op_id,)
        ).fetchone()
        if op is None:
            raise PermitError("tool_op_not_found", tool_op_id)
        if int(op["attempt_generation"]) != int(expected_generation):
            raise PermitError("generation_mismatch", "tool_op generation mismatch")
        if op["worker_id"] and str(op["worker_id"]) != worker_id:
            raise PermitError("worker_mismatch", "tool_op worker mismatch")
        if str(op["status"]) not in {"PENDING", "RUNNING"}:
            raise PermitError("tool_op_not_active", f"status={op['status']}")

        # Attempt fencing: cannot succeed if attempt no longer RUNNING or generation drifted
        att = conn.execute(
            "SELECT * FROM execution_attempts WHERE id = ?", (op["attempt_id"],)
        ).fetchone()
        if att is None:
            raise PermitError("attempt_not_found", op["attempt_id"])
        if int(att["attempt_generation"]) != int(expected_generation):
            final_status = "FENCED_ABORTED"
        if str(att["status"]) not in {"RUNNING"} and final_status == "SUCCEEDED":
            raise PermitError(
                "attempt_fenced",
                f"cannot SUCCEEDED while attempt status={att['status']}",
            )
        if not bool(att["tools_armed"]) and final_status == "SUCCEEDED":
            raise PermitError("tools_not_armed", "cannot SUCCEEDED after disarm")

        conn.execute(
            "UPDATE tool_operations SET status=?, finished_at=? "
            "WHERE id=? AND status IN ('PENDING','RUNNING')",
            (final_status, now, tool_op_id),
        )
        if conn.execute("SELECT changes()").fetchone()[0] != 1:
            raise PermitError("tool_op_cas_failed", "status race")

        if release_workspace and int(op["requires_write"] or 0) == 1 and op["workspace_key"]:
            ws = conn.execute(
                "SELECT * FROM workspaces WHERE workspace_key = ?",
                (op["workspace_key"],),
            ).fetchone()
            if ws is not None and str(ws["status"]) == "AGENT_WRITING":
                if final_status == "SUCCEEDED" and str(ws["active_agent_write_op_id"]) == tool_op_id:
                    conn.execute(
                        "UPDATE workspaces SET status='WRITABLE', "
                        "active_agent_write_op_id=NULL, writer_owner=NULL, "
                        "writer_kind=NULL, writer_generation=NULL, updated_at=? "
                        "WHERE workspace_key=? AND active_agent_write_op_id=?",
                        (now, op["workspace_key"], tool_op_id),
                    )
                elif final_status != "SUCCEEDED":
                    # Conservative isolation when write did not cleanly succeed
                    conn.execute(
                        "UPDATE workspaces SET status='DIRTY', "
                        "dirty_reason=?, active_agent_write_op_id=NULL, "
                        "writer_owner=NULL, writer_kind=NULL, updated_at=? "
                        "WHERE workspace_key=?",
                        (f"agent_write_{final_status.lower()}", now, op["workspace_key"]),
                    )

        row = conn.execute(
            "SELECT * FROM tool_operations WHERE id = ?", (tool_op_id,)
        ).fetchone()
        assert row is not None
        return _tool_row(row)


def reclaim_attempt(
    db: PlatformDB,
    *,
    attempt_id: str,
    expected_generation: int,
    interrupt: ContainerInterrupt | None = None,
) -> tuple[ExecutionAttemptRow, InterruptResult, list[str]]:
    """CAS Attempt → RECLAIMING, disarm tools, fence in-flight ops.

    Real container stop is fail-closed via interrupt; unconfirmed stop → STOP_FAILED.
    """
    interrupt = interrupt or DEFAULT_INTERRUPT
    now = _now()
    fenced_ops: list[str] = []
    container_id: str | None = None

    with immediate_transaction(db) as conn:
        att = conn.execute(
            "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
        ).fetchone()
        if att is None:
            raise PermitError("attempt_not_found", attempt_id)
        if int(att["attempt_generation"]) != int(expected_generation):
            raise PermitError("generation_mismatch", "reclaim generation mismatch")
        if str(att["status"]) not in {
            "CLAIMED",
            "PROVISIONING",
            "RUNNING",
        }:
            raise PermitError("invalid_reclaim_status", str(att["status"]))

        cur = conn.execute(
            "UPDATE execution_attempts SET status='RECLAIMING', tools_armed=0, "
            "updated_at=? WHERE id=? AND attempt_generation=? "
            "AND status IN ('CLAIMED','PROVISIONING','RUNNING')",
            (now, attempt_id, int(expected_generation)),
        )
        if cur.rowcount != 1:
            raise PermitError("reclaim_cas_failed", "lost reclaim race")

        rows = conn.execute(
            "SELECT id FROM tool_operations WHERE attempt_id=? "
            "AND status IN ('PENDING','RUNNING')",
            (attempt_id,),
        ).fetchall()
        for r in rows:
            conn.execute(
                "UPDATE tool_operations SET status='FENCED_ABORTED', finished_at=? "
                "WHERE id=?",
                (now, r["id"]),
            )
            fenced_ops.append(str(r["id"]))

        # Workspace: if this attempt held AGENT_WRITING, mark DIRTY (cannot confirm stop yet)
        if att["workspace_key"]:
            conn.execute(
                "UPDATE workspaces SET status='DIRTY', dirty_reason='reclaim', "
                "active_agent_write_op_id=NULL, writer_owner=NULL, writer_kind=NULL, "
                "updated_at=? WHERE workspace_key=? AND status IN ('AGENT_WRITING','APPLYING')",
                (now, att["workspace_key"]),
            )

        container_id = att["bound_container_id"]
        row = conn.execute(
            "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
        ).fetchone()
        assert row is not None
        attempt = _attempt_row(row)

    ir = interrupt.interrupt_attempt(
        attempt_id=attempt_id, container_id=container_id
    )
    if not ir.confirmed_stopped:
        # Cannot re-arm; escalate to STOP_FAILED + keep workspace isolated
        with immediate_transaction(db) as conn:
            conn.execute(
                "UPDATE execution_attempts SET status='STOP_FAILED', tools_armed=0, "
                "stop_failed_reason=?, updated_at=? WHERE id=? AND attempt_generation=?",
                (ir.reason, _now(), attempt_id, int(expected_generation)),
            )
            if attempt.workspace_key:
                conn.execute(
                    "UPDATE workspaces SET status='DIRTY', dirty_reason='stop_failed', "
                    "updated_at=? WHERE workspace_key=?",
                    (_now(), attempt.workspace_key),
                )
            row = conn.execute(
                "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
            ).fetchone()
            assert row is not None
            attempt = _attempt_row(row)

    return attempt, ir, fenced_ops


def mark_attempt_running(
    db: PlatformDB,
    *,
    attempt_id: str,
    expected_generation: int,
) -> ExecutionAttemptRow:
    """CLAIMED/PROVISIONING → RUNNING (generation CAS)."""
    now = _now()
    with immediate_transaction(db) as conn:
        cur = conn.execute(
            "UPDATE execution_attempts SET status='RUNNING', updated_at=? "
            "WHERE id=? AND attempt_generation=? AND status IN ('CLAIMED','PROVISIONING')",
            (now, attempt_id, int(expected_generation)),
        )
        if cur.rowcount != 1:
            raise PermitError("mark_running_failed", "CAS failed")
        row = conn.execute(
            "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
        ).fetchone()
        assert row is not None
        return _attempt_row(row)


def mark_attempt_terminal(
    db: PlatformDB,
    *,
    attempt_id: str,
    expected_generation: int,
    status: str,
    error: str | None = None,
) -> ExecutionAttemptRow:
    """CAS terminal transition for current generation only."""
    if status not in {
        "SUCCEEDED",
        "FAILED",
        "CANCELLED",
        "TIMED_OUT",
        "STOP_FAILED",
    }:
        raise PermitError("invalid_terminal", status)
    now = _now()
    with immediate_transaction(db) as conn:
        cur = conn.execute(
            "UPDATE execution_attempts SET status=?, error=?, tools_armed=0, "
            "updated_at=? WHERE id=? AND attempt_generation=? "
            "AND status IN ('CLAIMED','PROVISIONING','RUNNING','RECLAIMING')",
            (status, error, now, attempt_id, int(expected_generation)),
        )
        if cur.rowcount != 1:
            raise PermitError("terminal_cas_failed", "generation/status fence")
        row = conn.execute(
            "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
        ).fetchone()
        assert row is not None
        return _attempt_row(row)


def set_tools_armed(
    db: PlatformDB,
    *,
    attempt_id: str,
    expected_generation: int,
    armed: bool,
    auditor: object | None = None,
    audit_detail: dict | None = None,
) -> ExecutionAttemptRow:
    """Only trusted callers (Baseline Inspector path) may arm tools."""
    from typing import Any, Callable

    now = _now()
    with immediate_transaction(db) as conn:
        att = conn.execute(
            "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
        ).fetchone()
        if att is None:
            raise PermitError("attempt_not_found", attempt_id)
        if int(att["attempt_generation"]) != int(expected_generation):
            raise PermitError("generation_mismatch", "arm generation mismatch")
        if str(att["status"]) in {"RECLAIMING", "STOP_FAILED", "FAILED", "CANCELLED"}:
            raise PermitError("cannot_arm", f"status={att['status']}")
        conn.execute(
            "UPDATE execution_attempts SET tools_armed=?, updated_at=? "
            "WHERE id=? AND attempt_generation=?",
            (1 if armed else 0, now, attempt_id, int(expected_generation)),
        )
        row = conn.execute(
            "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
        ).fetchone()
        assert row is not None
        result = _attempt_row(row)
    if auditor is not None and callable(auditor):
        fn: Callable[..., Any] = auditor  # type: ignore[assignment]
        fn(
            action="tools_armed_changed",
            attempt_id=attempt_id,
            generation=expected_generation,
            tools_armed=armed,
            detail=audit_detail or {},
        )
    return result
