"""Validation Center (P0): suites, cases, runs, evidence, runner."""

from __future__ import annotations

from issue_fix_bot.platform.validation.registry import (
    get_case_executor,
    list_registered_executors,
    register_case,
)

__all__ = [
    "get_case_executor",
    "list_registered_executors",
    "register_case",
]
