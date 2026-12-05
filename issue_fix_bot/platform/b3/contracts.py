"""B3.0 ToolExecutor / Permit / Outbox contracts (no runtime authorization)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ToolExecutionRequest:
    """Project-tool request. Must carry attempt identity + workspace_key."""

    attempt_id: str
    attempt_generation: int
    workspace_key: str
    op_type: str  # shell|read|write|list|test|build|git|other
    payload: dict[str, Any] = field(default_factory=dict)
    op_id: str | None = None


@dataclass(frozen=True)
class ToolExecutionResult:
    ok: bool
    status: str  # aligns with TOOL_OP_STATUSES
    output: str = ""
    error: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)


class ToolExecutor(Protocol):
    """Unified project I/O entry. Implementations must not bind to Docker SDK in B3.0.

    Docker mode must not expose host project file APIs as a fallback tool surface.
    Permit acquire hooks land in B3.1a (BEGIN IMMEDIATE) — not authorized here.
    """

    def execute(self, request: ToolExecutionRequest) -> ToolExecutionResult: ...


@dataclass(frozen=True)
class ExecutionPermitView:
    """Permit data contract for B3.1a atomic Acquire/Reclaim.

    B3.0: shape only. Does **not** grant runtime tool authorization.
    """

    attempt_id: str
    attempt_generation: int
    status: str
    tools_armed: bool
    worker_id: str | None = None


@dataclass(frozen=True)
class OutboxStatusUpdate:
    """Contract for conditional Outbox updates (owner + fence_token in B3.1a).

    B3.0 does not claim atomic delivery across SQLite Outbox and File Queue.
    """

    outbox_id: str
    expected_status: str
    new_status: str
    queue_job_id: str | None = None
    dispatcher_owner: str | None = None
    fence_token: int | None = None


class UnimplementedToolExecutor:
    """Fail-closed stub: no Shell/file/test/build in B3.0."""

    def execute(self, request: ToolExecutionRequest) -> ToolExecutionResult:
        return ToolExecutionResult(
            ok=False,
            status="FAILED",
            error=(
                "B3.0: ToolExecutor is contract-only; real project tools are not open. "
                f"refused op_type={request.op_type!r} attempt={request.attempt_id}"
            ),
            detail={"phase": "B3.0", "tools_open": False},
        )
