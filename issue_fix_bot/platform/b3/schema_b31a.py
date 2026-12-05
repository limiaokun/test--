"""B3.1a schema extensions on top of B3.0 foundation."""

from __future__ import annotations

import sqlite3

B3_1A_MIGRATION_ID = "20261206_b3_1a_fencing_workspace"
B3_1A_MIGRATION_NOTES = (
    "B3.1a: attempt claim_owner, workspace writer fields, "
    "integration_patches attempt triple, baseline audit support"
)


def _table_cols(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_col(conn: sqlite3.Connection, table: str, col: str, decl: str) -> None:
    cols = _table_cols(conn, table)
    if col not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")


def apply_b3_1a_schema(conn: sqlite3.Connection) -> None:
    """Idempotent column extensions for B3.1a fencing / workspace / artifacts."""
    # Attempt claim identity
    _add_col(conn, "execution_attempts", "claim_owner", "TEXT")
    _add_col(conn, "execution_attempts", "claimed_at", "TEXT")
    _add_col(conn, "execution_attempts", "stop_failed_reason", "TEXT")

    # Workspace writer coordination (same authoritative row as status)
    _add_col(conn, "workspaces", "writer_owner", "TEXT")
    _add_col(conn, "workspaces", "writer_kind", "TEXT")  # agent|apply
    _add_col(conn, "workspaces", "writer_generation", "INTEGER")
    _add_col(conn, "workspaces", "writer_lease_until", "TEXT")

    # Artifact delivery triple on existing B2 patch rows
    _add_col(conn, "integration_patches", "attempt_id", "TEXT")
    _add_col(conn, "integration_patches", "attempt_generation", "INTEGER")

    # Tool op identity for release CAS
    _add_col(conn, "tool_operations", "worker_id", "TEXT")
    _add_col(conn, "tool_operations", "requires_write", "INTEGER NOT NULL DEFAULT 0")

    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_integration_patches_attempt "
        "ON integration_patches(attempt_id)"
    )
