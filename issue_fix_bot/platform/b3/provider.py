"""Execution Environment Provider — mode config + fail-closed Docker placeholder."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from issue_fix_bot.platform.store import OrchestrationAssignmentRow, PlatformStore

ExecutionEnvironmentMode = Literal["local", "docker"]


@dataclass(frozen=True)
class ExecutionEnvironment:
    kind: str  # "local" | "docker"
    workspace_path: str | None = None
    sandbox_id: str | None = None
    ready: bool = True
    detail: dict | None = None


@dataclass(frozen=True)
class ExecutionEnvironmentConfig:
    """Platform orchestration EE mode. Explicit — never implicit silent switch.

    Separate from BotConfig.sandbox=auto used by legacy agent_runner.
    Default local preserves existing Assignment → local path.
    """

    mode: ExecutionEnvironmentMode = "local"
    # When mode=docker and placeholder not ready, must fail (default True).
    docker_fail_closed: bool = True


class DockerEnvironmentNotReady(RuntimeError):
    """Docker EE requested but provider is not ready (B3.0 placeholder)."""


class ExecutionEnvironmentProvider(Protocol):
    def resolve(
        self,
        store: PlatformStore,
        *,
        tenant_id: int,
        assignment: OrchestrationAssignmentRow,
        repo_root: Path,
    ) -> ExecutionEnvironment: ...

    @property
    def mode(self) -> ExecutionEnvironmentMode: ...

    def ensure_ready(self) -> None:
        """Raise if this provider cannot host executions."""


class LocalExecutionEnvironmentProvider:
    """Default V1 / B3.0 local provider — no Docker lifecycle."""

    def __init__(self, config: ExecutionEnvironmentConfig | None = None) -> None:
        self._config = config or ExecutionEnvironmentConfig(mode="local")

    @property
    def mode(self) -> ExecutionEnvironmentMode:
        return "local"

    def ensure_ready(self) -> None:
        return None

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
            ready=True,
            detail={
                "assignment_id": assignment.id,
                "agent_instance_id": assignment.agent_instance_id,
                "tenant_id": tenant_id,
                "repo_root": str(Path(repo_root).resolve()),
                "note": "local mode; Docker tools not used",
            },
        )


class DockerPlaceholderProvider:
    """B3.0 Docker provider stub — not ready for create/start/exec.

    Must not silently fall back to host Local execution.
    """

    def __init__(self, config: ExecutionEnvironmentConfig | None = None) -> None:
        self._config = config or ExecutionEnvironmentConfig(mode="docker")

    @property
    def mode(self) -> ExecutionEnvironmentMode:
        return "docker"

    def ensure_ready(self) -> None:
        raise DockerEnvironmentNotReady(
            "B3.0 Docker Execution Environment Provider is a placeholder; "
            "real create/start/inspect/exec is not available. "
            "Fail-closed: will not fall back to local/host execution."
        )

    def resolve(
        self,
        store: PlatformStore,
        *,
        tenant_id: int,
        assignment: OrchestrationAssignmentRow,
        repo_root: Path,
    ) -> ExecutionEnvironment:
        self.ensure_ready()
        # Unreachable until B3.1b readiness; kept for interface stability.
        return ExecutionEnvironment(
            kind="docker",
            ready=False,
            detail={"assignment_id": assignment.id, "tenant_id": tenant_id},
        )


def resolve_execution_environment_mode(
    *,
    explicit: str | None = None,
    env: dict[str, str] | None = None,
) -> ExecutionEnvironmentMode:
    """Resolve platform EE mode from explicit arg or env. No auto-docker.

    Env: ISSUE_FIX_BOT_EXECUTION_ENVIRONMENT=local|docker
    Default: local
    """
    raw = (explicit or "").strip().lower()
    if not raw:
        environ = env if env is not None else os.environ
        raw = (environ.get("ISSUE_FIX_BOT_EXECUTION_ENVIRONMENT") or "local").strip().lower()
    if raw not in ("local", "docker"):
        raise ValueError(
            f"execution_environment mode must be 'local' or 'docker', got {raw!r}"
        )
    return raw  # type: ignore[return-value]


def build_execution_environment_provider(
    config: ExecutionEnvironmentConfig | None = None,
    *,
    mode: ExecutionEnvironmentMode | None = None,
) -> ExecutionEnvironmentProvider:
    """Factory: mode from config/arg only — never silent Local when docker selected."""
    cfg = config or ExecutionEnvironmentConfig(
        mode=mode or resolve_execution_environment_mode()
    )
    if mode is not None:
        cfg = ExecutionEnvironmentConfig(
            mode=mode,
            docker_fail_closed=cfg.docker_fail_closed,
        )
    if cfg.mode == "docker":
        return DockerPlaceholderProvider(cfg)
    return LocalExecutionEnvironmentProvider(cfg)
