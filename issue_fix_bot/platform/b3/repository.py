"""B3.0 data-access helpers. No Permit/Apply concurrency algorithms."""

from __future__ import annotations

import secrets
import sqlite3
from typing import Any

from issue_fix_bot.platform.b3.contracts import OutboxStatusUpdate
from issue_fix_bot.platform.b3.models import (
    ApplyOperationRow,
    DispatcherSingletonRow,
    ExecutionAttemptRow,
    ExecutionOutboxRow,
    ToolOperationRow,
    WorkspaceRow,
)
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.timeutil import iso_utc, utc_now


def _now() -> str:
    return iso_utc(utc_now())


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def _attempt_from_row(row: sqlite3.Row) -> ExecutionAttemptRow:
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


def _tool_op_from_row(row: sqlite3.Row) -> ToolOperationRow:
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


def _outbox_from_row(row: sqlite3.Row) -> ExecutionOutboxRow:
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


def _workspace_from_row(row: sqlite3.Row) -> WorkspaceRow:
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


def _apply_from_row(row: sqlite3.Row) -> ApplyOperationRow:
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


def _dispatcher_from_row(row: sqlite3.Row) -> DispatcherSingletonRow:
    return DispatcherSingletonRow(
        id=str(row["id"]),
        owner=row["owner"],
        fence_token=int(row["fence_token"]),
        lease_until=row["lease_until"],
        updated_at=str(row["updated_at"]),
    )


class B3Repository:
    """CRUD/foundation access for B3 tables via PlatformDB."""

    def __init__(self, db: PlatformDB) -> None:
        self.db = db

    def create_execution_attempt(
        self,
        *,
        tenant_id: int,
        execution_id: str,
        attempt_generation: int = 1,
        status: str = "PENDING",
        workspace_key: str | None = None,
    ) -> ExecutionAttemptRow:
        now = _now()
        attempt_id = _new_id("att")
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO execution_attempts "
                "(id, tenant_id, execution_id, attempt_generation, status, "
                "provision_lease_owner, provision_lease_until, "
                "scanner_claim_owner, scanner_claim_until, bound_container_id, "
                "tools_armed, workspace_key, error, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, NULL, NULL, 0, ?, NULL, ?, ?)",
                (
                    attempt_id,
                    tenant_id,
                    execution_id,
                    attempt_generation,
                    status,
                    workspace_key,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
            ).fetchone()
        assert row is not None
        return _attempt_from_row(row)

    def get_execution_attempt(self, attempt_id: str) -> ExecutionAttemptRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM execution_attempts WHERE id = ?", (attempt_id,)
            ).fetchone()
        return None if row is None else _attempt_from_row(row)

    def create_tool_operation(
        self,
        *,
        tenant_id: int,
        attempt_id: str,
        attempt_generation: int,
        op_type: str,
        workspace_key: str | None = None,
        status: str = "PENDING",
    ) -> ToolOperationRow:
        now = _now()
        op_id = _new_id("top")
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO tool_operations "
                "(id, tenant_id, attempt_id, attempt_generation, workspace_key, "
                "op_type, status, created_at, started_at, finished_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)",
                (
                    op_id,
                    tenant_id,
                    attempt_id,
                    attempt_generation,
                    workspace_key,
                    op_type,
                    status,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM tool_operations WHERE id = ?", (op_id,)
            ).fetchone()
        assert row is not None
        return _tool_op_from_row(row)

    def upsert_workspace(
        self,
        *,
        workspace_key: str,
        tenant_id: int,
        status: str = "WRITABLE",
        path: str | None = None,
        sandbox_instance_id: str | None = None,
    ) -> WorkspaceRow:
        now = _now()
        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM workspaces WHERE workspace_key = ?",
                (workspace_key,),
            ).fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO workspaces "
                    "(workspace_key, tenant_id, status, sandbox_instance_id, path, "
                    "dirty_reason, recovery_notes, active_apply_operation_id, "
                    "active_agent_write_op_id, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, NULL, ?, ?)",
                    (
                        workspace_key,
                        tenant_id,
                        status,
                        sandbox_instance_id,
                        path,
                        now,
                        now,
                    ),
                )
            else:
                conn.execute(
                    "UPDATE workspaces SET status=?, path=COALESCE(?, path), "
                    "sandbox_instance_id=COALESCE(?, sandbox_instance_id), updated_at=? "
                    "WHERE workspace_key=?",
                    (status, path, sandbox_instance_id, now, workspace_key),
                )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM workspaces WHERE workspace_key = ?",
                (workspace_key,),
            ).fetchone()
        assert row is not None
        return _workspace_from_row(row)

    def get_workspace(self, workspace_key: str) -> WorkspaceRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM workspaces WHERE workspace_key = ?",
                (workspace_key,),
            ).fetchone()
        return None if row is None else _workspace_from_row(row)

    def set_workspace_status(
        self,
        workspace_key: str,
        *,
        status: str,
        dirty_reason: str | None = None,
        recovery_notes: str | None = None,
    ) -> WorkspaceRow:
        now = _now()
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE workspaces SET status=?, dirty_reason=?, recovery_notes=?, "
                "updated_at=? WHERE workspace_key=?",
                (status, dirty_reason, recovery_notes, now, workspace_key),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM workspaces WHERE workspace_key = ?",
                (workspace_key,),
            ).fetchone()
        assert row is not None
        return _workspace_from_row(row)

    def create_apply_operation(
        self,
        *,
        workspace_key: str,
        tenant_id: int,
        execution_id: str | None = None,
        attempt_id: str | None = None,
        attempt_generation: int | None = None,
        owner: str | None = None,
        status: str = "CLAIMED",
        lease_until: str | None = None,
        artifact_id: str | None = None,
    ) -> ApplyOperationRow:
        now = _now()
        op_id = _new_id("apl")
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO apply_operations "
                "(id, workspace_key, tenant_id, execution_id, attempt_id, "
                "attempt_generation, owner, status, lease_until, artifact_id, error, "
                "created_at, updated_at, finished_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, NULL)",
                (
                    op_id,
                    workspace_key,
                    tenant_id,
                    execution_id,
                    attempt_id,
                    attempt_generation,
                    owner,
                    status,
                    lease_until,
                    artifact_id,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM apply_operations WHERE id = ?", (op_id,)
            ).fetchone()
        assert row is not None
        return _apply_from_row(row)

    def finish_apply_operation(
        self,
        apply_operation_id: str,
        *,
        status: str,
        error: str | None = None,
    ) -> ApplyOperationRow:
        """Close operation. Does NOT change workspace.status (B3 contract)."""
        now = _now()
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE apply_operations SET status=?, error=?, updated_at=?, "
                "finished_at=? WHERE id=?",
                (status, error, now, now, apply_operation_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM apply_operations WHERE id = ?",
                (apply_operation_id,),
            ).fetchone()
        assert row is not None
        return _apply_from_row(row)

    def get_apply_operation(self, apply_operation_id: str) -> ApplyOperationRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM apply_operations WHERE id = ?",
                (apply_operation_id,),
            ).fetchone()
        return None if row is None else _apply_from_row(row)

    def insert_outbox(
        self,
        *,
        idempotency_key: str,
        delivery_id: str,
        execution_id: str,
        attempt_id: str | None = None,
        attempt_generation: int | None = None,
        purpose: str | None = None,
        status: str = "pending",
    ) -> ExecutionOutboxRow:
        now = _now()
        outbox_id = _new_id("obx")
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO execution_outbox "
                "(id, idempotency_key, delivery_id, execution_id, attempt_id, "
                "attempt_generation, purpose, status, queue_job_id, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)",
                (
                    outbox_id,
                    idempotency_key,
                    delivery_id,
                    execution_id,
                    attempt_id,
                    attempt_generation,
                    purpose,
                    status,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM execution_outbox WHERE id = ?", (outbox_id,)
            ).fetchone()
        assert row is not None
        return _outbox_from_row(row)

    def get_outbox_by_idempotency(self, key: str) -> ExecutionOutboxRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM execution_outbox WHERE idempotency_key = ?",
                (key,),
            ).fetchone()
        return None if row is None else _outbox_from_row(row)

    def update_outbox_status_conditional(
        self, update: OutboxStatusUpdate
    ) -> tuple[bool, ExecutionOutboxRow | None]:
        """Conditional status update. fence fields reserved for B3.1a dispatcher.

        B3.0: matches expected_status only. Does not claim File Queue atomicity.
        When dispatcher_owner/fence_token provided, also match dispatcher_singleton.
        """
        now = _now()
        with self.db.connect() as conn:
            if update.dispatcher_owner is not None and update.fence_token is not None:
                disp = conn.execute(
                    "SELECT owner, fence_token FROM dispatcher_singleton WHERE id='default'"
                ).fetchone()
                if (
                    disp is None
                    or disp["owner"] != update.dispatcher_owner
                    or int(disp["fence_token"]) != int(update.fence_token)
                ):
                    return False, None
            cur = conn.execute(
                "UPDATE execution_outbox SET status=?, queue_job_id=COALESCE(?, queue_job_id), "
                "updated_at=? WHERE id=? AND status=?",
                (
                    update.new_status,
                    update.queue_job_id,
                    now,
                    update.outbox_id,
                    update.expected_status,
                ),
            )
            conn.commit()
            if cur.rowcount != 1:
                return False, None
            row = conn.execute(
                "SELECT * FROM execution_outbox WHERE id = ?",
                (update.outbox_id,),
            ).fetchone()
        return True, None if row is None else _outbox_from_row(row)

    def get_dispatcher_singleton(self) -> DispatcherSingletonRow:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM dispatcher_singleton WHERE id = 'default'"
            ).fetchone()
        assert row is not None
        return _dispatcher_from_row(row)

    def bump_dispatcher_fence_for_test(
        self, *, owner: str, lease_until: str | None = None
    ) -> DispatcherSingletonRow:
        """Foundation helper: increment fence_token (full loop is B3.1a+)."""
        now = _now()
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE dispatcher_singleton SET owner=?, fence_token=fence_token+1, "
                "lease_until=?, updated_at=? WHERE id='default'",
                (owner, lease_until, now),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM dispatcher_singleton WHERE id = 'default'"
            ).fetchone()
        assert row is not None
        return _dispatcher_from_row(row)

    def schema_table_names(self) -> set[str]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        return {str(r[0]) for r in rows}

    def table_info(self, table: str) -> list[dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        return [
            {
                "cid": r[0],
                "name": r[1],
                "type": r[2],
                "notnull": r[3],
                "pk": r[5],
            }
            for r in rows
        ]
