"""B4/B3 boundary: resolve where an Assignment executes.

V1 default is local / existing sandbox rows. B3 will plug in Docker without
changing Assignment scheduling.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from issue_fix_bot.platform.store import OrchestrationAssignmentRow, PlatformStore


@dataclass(frozen=True)
class ExecutionEnvironment:
    kind: str  # "local" | "docker" (future)
    workspace_path: str | None = None
    sandbox_id: str | None = None
    detail: dict | None = None


class ExecutionEnvironmentProvider(Protocol):
    def resolve(
        self,
        store: PlatformStore,
        *,
        tenant_id: int,
        assignment: OrchestrationAssignmentRow,
        repo_root: Path,
    ) -> ExecutionEnvironment: ...


class LocalExecutionEnvironmentProvider:
    """Default V1 provider — no Docker lifecycle."""

    def resolve(
        self,
        store: PlatformStore,
        *,
        tenant_id: int,
        assignment: OrchestrationAssignmentRow,
        repo_root: Path,
    ) -> ExecutionEnvironment:
        return ExecutionEnvironment(
            kind="local",
            detail={
                "assignment_id": assignment.id,
                "agent_instance_id": assignment.agent_instance_id,
                "note": "B3 Docker provider replaces this implementation",
            },
        )


DEFAULT_EXECUTION_ENVIRONMENT_PROVIDER: ExecutionEnvironmentProvider = (
    LocalExecutionEnvironmentProvider()
)
