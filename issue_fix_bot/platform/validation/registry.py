"""Registered validation case executors (executor_key → class)."""

from __future__ import annotations

from typing import Any, Protocol

from issue_fix_bot.platform.validation.models import CaseContext, CaseResult


class ValidationCase(Protocol):
    key: str

    def prepare(self, context: CaseContext) -> None: ...

    def execute(self, context: CaseContext) -> Any: ...

    def verify(self, context: CaseContext, result: Any) -> CaseResult: ...

    def cleanup(self, context: CaseContext) -> None: ...


_REGISTRY: dict[str, ValidationCase] = {}


def register_case(case: ValidationCase) -> ValidationCase:
    key = str(getattr(case, "key", "") or "").strip()
    if not key:
        raise ValueError("executor_key_required")
    _REGISTRY[key] = case
    return case


def get_case_executor(executor_key: str) -> ValidationCase | None:
    return _REGISTRY.get(executor_key)


def list_registered_executors() -> list[str]:
    return sorted(_REGISTRY.keys())


def ensure_builtin_cases_loaded() -> None:
    """Import builtin suites so register_case side-effects run."""
    from issue_fix_bot.platform.validation.builtin_suites import (  # noqa: F401
        demo,
        smoke,
    )

    _ = smoke, demo
