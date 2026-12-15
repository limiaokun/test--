"""Pluggable agent execution backends (API model or local coding CLI)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

BackendKind = Literal["api", "cli"]


@dataclass(frozen=True)
class RuntimeDescriptor:
    """A detected execution backend on the current host."""

    id: str
    label: str
    kind: BackendKind
    command: str | None
    detected: bool
    runnable: bool
    version: str | None = None
    notes: str | None = None
    capabilities: tuple[str, ...] = ()
    authenticated: bool | None = None
    auth_hint: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "kind": self.kind,
            "command": self.command,
            "detected": self.detected,
            "runnable": self.runnable,
            "version": self.version,
            "notes": self.notes,
            "capabilities": list(self.capabilities),
            "authenticated": self.authenticated,
            "auth_hint": self.auth_hint,
        }


@dataclass(frozen=True)
class CliInvocation:
    """A fully resolved local CLI invocation with the prompt kept off argv."""

    argv: list[str]
    display: list[str]
    stdin_text: str | None


@dataclass(frozen=True)
class CliRunResult:
    """Raw result from one local CLI backend invocation."""

    backend_id: str
    exit_code: int
    output: str
    timed_out: bool
    command_display: list[str]

    @property
    def ok(self) -> bool:
        return not self.timed_out and self.exit_code == 0
