"""B3.0 DDL fragment applied by migrate + included in PlatformDB SCHEMA."""

from __future__ import annotations

import sqlite3

B3_0_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS execution_attempts (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  execution_id TEXT NOT NULL REFERENCES agent_executions(id) ON DELETE CASCADE,
  attempt_generation INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'PENDING',
  provision_lease_owner TEXT,
  provision_lease_until TEXT,
  scanner_claim_owner TEXT,
  scanner_claim_until TEXT,
  bound_container_id TEXT,
  tools_armed INTEGER NOT NULL DEFAULT 0,
  workspace_key TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(execution_id, attempt_generation)
);

CREATE TABLE IF NOT EXISTS tool_operations (
  id TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  attempt_id TEXT NOT NULL REFERENCES execution_attempts(id) ON DELETE CASCADE,
  attempt_generation INTEGER NOT NULL,
  workspace_key TEXT,
  op_type TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'PENDING',
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS execution_outbox (
  id TEXT PRIMARY KEY,
  idempotency_key TEXT NOT NULL UNIQUE,
  delivery_id TEXT NOT NULL,
  execution_id TEXT NOT NULL REFERENCES agent_executions(id) ON DELETE CASCADE,
  attempt_id TEXT REFERENCES execution_attempts(id) ON DELETE SET NULL,
  attempt_generation INTEGER,
  purpose TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  queue_job_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dispatcher_singleton (
  id TEXT PRIMARY KEY CHECK (id = 'default'),
  owner TEXT,
  fence_token INTEGER NOT NULL DEFAULT 0,
  lease_until TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspaces (
  workspace_key TEXT PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'WRITABLE',
  sandbox_instance_id TEXT REFERENCES sandbox_instances(id) ON DELETE SET NULL,
  path TEXT,
  dirty_reason TEXT,
  recovery_notes TEXT,
  active_apply_operation_id TEXT,
  active_agent_write_op_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS apply_operations (
  id TEXT PRIMARY KEY,
  workspace_key TEXT NOT NULL REFERENCES workspaces(workspace_key) ON DELETE CASCADE,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  execution_id TEXT REFERENCES agent_executions(id) ON DELETE SET NULL,
  attempt_id TEXT REFERENCES execution_attempts(id) ON DELETE SET NULL,
  attempt_generation INTEGER,
  owner TEXT,
  status TEXT NOT NULL DEFAULT 'CLAIMED',
  lease_until TEXT,
  artifact_id TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_execution_attempts_execution
  ON execution_attempts(execution_id, attempt_generation DESC);
CREATE INDEX IF NOT EXISTS idx_execution_attempts_tenant
  ON execution_attempts(tenant_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_tool_operations_attempt
  ON tool_operations(attempt_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tool_operations_workspace
  ON tool_operations(workspace_key, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_execution_outbox_delivery
  ON execution_outbox(delivery_id);
CREATE INDEX IF NOT EXISTS idx_execution_outbox_status
  ON execution_outbox(status, updated_at);
CREATE INDEX IF NOT EXISTS idx_workspaces_tenant
  ON workspaces(tenant_id, status);
CREATE INDEX IF NOT EXISTS idx_apply_operations_workspace
  ON apply_operations(workspace_key, created_at DESC);
"""

B3_0_MIGRATION_ID = "20261205_b3_0_sandbox_foundation"
B3_0_MIGRATION_NOTES = (
    "B3.0: execution_attempts, tool_operations, execution_outbox, "
    "dispatcher_singleton, workspaces, apply_operations"
)


def apply_b3_0_schema(conn: sqlite3.Connection) -> None:
    """Idempotent DDL for B3.0 tables + seed dispatcher_singleton row."""
    conn.executescript(B3_0_SCHEMA_SQL)
    row = conn.execute(
        "SELECT 1 FROM dispatcher_singleton WHERE id = 'default'"
    ).fetchone()
    if row is None:
        from issue_fix_bot.timeutil import iso_utc, utc_now

        conn.execute(
            "INSERT INTO dispatcher_singleton (id, owner, fence_token, lease_until, updated_at) "
            "VALUES ('default', NULL, 0, NULL, ?)",
            (iso_utc(utc_now()),),
        )
