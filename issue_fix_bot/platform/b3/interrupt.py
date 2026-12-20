"""Container interrupt capability — B3.1a is fail-closed (no real Docker kill)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class InterruptResult:
    requested: bool
    confirmed_stopped: bool
    reason: str


class ContainerInterrupt(Protocol):
    def interrupt_attempt(
        self, *, attempt_id: str, container_id: str | None
    ) -> InterruptResult: ...


class UnimplementedContainerInterrupt:
    """Must not invent evidence that a container was killed."""

    def interrupt_attempt(self, *, attempt_id: str, container_id: str | None) -> InterruptResult:
        return InterruptResult(
            requested=True,
            confirmed_stopped=False,
            reason=(
                "B3.1a: real Docker kill/interrupt is not wired; "
                f"fail-closed for attempt={attempt_id} container={container_id!r}"
            ),
        )


DEFAULT_INTERRUPT: ContainerInterrupt = UnimplementedContainerInterrupt()
