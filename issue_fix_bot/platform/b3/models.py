"""B3.0 persistent row shapes. Schema ≠ runtime concurrency (B3.1a+)."""

from __future__ import annotations

from dataclasses import dataclass

# Attempt lifecycle (fencing / provision). Algorithms not implemented in B3.0.
ATTEMPT_STATUSES = frozenset(
    {
        "PENDING",
        "CLAIMED",
        "PROVISIONING",
        "RUNNING",
        "RECLAIMING",
        "SUCCEEDED",
        "FAILED",
        "CANCELLED",
        "TIMED_OUT",
        "STOP_FAILED",
    }
)

TOOL_OP_STATUSES = frozenset(
    {
        "PENDING",
        "RUNNING",
        "SUCCEEDED",
        "FAILED",
        "FENCED_ABORTED",
        "ORPHANED",
    }
)

OUTBOX_STATUSES = frozenset({"pending", "sent", "done", "failed"})

# Workspace write coordination — authoritative for Apply + Agent writes.
WORKSPACE_STATUSES = frozenset(
    {
        "WRITABLE",
        "APPLYING",
        "AGENT_WRITING",
        "DIRTY",
    }
)

APPLY_OPERATION_STATUSES = frozenset(
    {
        "CLAIMED",
        "APPLYING",
        "SUCCEEDED",
        "FAILED",
        "FENCED",
        "STOP_FAILED",
    }
)


@dataclass(frozen=True)
class ExecutionAttemptRow:
    id: str
    tenant_id: int
    execution_id: str
    attempt_generation: int
    status: str
    provision_lease_owner: str | None
    provision_lease_until: str | None
    scanner_claim_owner: str | None
    scanner_claim_until: str | None
    bound_container_id: str | None
    tools_armed: bool
    workspace_key: str | None
    error: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ToolOperationRow:
    id: str
    tenant_id: int
    attempt_id: str
    attempt_generation: int
    workspace_key: str | None
    op_type: str
    status: str
    created_at: str
    started_at: str | None
    finished_at: str | None


@dataclass(frozen=True)
class ExecutionOutboxRow:
    id: str
    idempotency_key: str
    delivery_id: str
    execution_id: str
    attempt_id: str | None
    attempt_generation: int | None
    purpose: str | None
    status: str
    queue_job_id: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class DispatcherSingletonRow:
    id: str
    owner: str | None
    fence_token: int
    lease_until: str | None
    updated_at: str


@dataclass(frozen=True)
class WorkspaceRow:
    workspace_key: str
    tenant_id: int
    status: str
    sandbox_instance_id: str | None
    path: str | None
    dirty_reason: str | None
    recovery_notes: str | None
    active_apply_operation_id: str | None
    active_agent_write_op_id: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ApplyOperationRow:
    id: str
    workspace_key: str
    tenant_id: int
    execution_id: str | None
    attempt_id: str | None
    attempt_generation: int | None
    owner: str | None
    status: str
    lease_until: str | None
    artifact_id: str | None
    error: str | None
    created_at: str
    updated_at: str
    finished_at: str | None
