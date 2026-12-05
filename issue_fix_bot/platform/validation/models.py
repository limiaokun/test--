"""Dataclasses for Validation Center."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TestSuiteRow:
    id: str
    tenant_id: int
    name: str
    key: str
    description: str | None
    category: str
    enabled: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class TestCaseRow:
    id: str
    tenant_id: int
    suite_id: str
    key: str
    name: str
    description: str | None
    test_type: str
    priority: str
    executor_key: str
    config: dict[str, Any]
    required: bool
    enabled: bool
    sort_order: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class TestEnvironmentRow:
    id: str
    tenant_id: int
    name: str
    environment_type: str
    config: dict[str, Any]
    credential_ref: str | None
    status: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class TestRunRow:
    id: str
    tenant_id: int
    run_type: str
    status: str
    suite_id: str | None
    case_id: str | None
    environment_id: str | None
    commit_sha: str | None
    queue_job_id: str | None
    cancel_requested: bool
    started_at: str | None
    finished_at: str | None
    triggered_by: str | None
    summary: dict[str, Any]
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class TestCaseRunRow:
    id: str
    tenant_id: int
    run_id: str
    case_id: str
    status: str
    attempt: int
    started_at: str | None
    finished_at: str | None
    duration_ms: int | None
    result: dict[str, Any]
    error_message: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class TestEvidenceRow:
    id: str
    tenant_id: int
    run_id: str
    case_run_id: str | None
    evidence_type: str
    storage_path: str | None
    metadata: dict[str, Any]
    checksum: str | None
    created_at: str


@dataclass(frozen=True)
class TestRunLogRow:
    id: int
    tenant_id: int
    run_id: str
    case_run_id: str | None
    level: str
    message: str
    created_at: str


class ValidationCancelled(Exception):
    """Raised when a case cooperatively aborts due to cancel_requested."""


@dataclass
class CaseContext:
    tenant_id: int
    run_id: str
    case_run_id: str
    case_key: str
    repo_root: Any
    config: dict[str, Any] = field(default_factory=dict)
    evidence_dir: Any = None
    is_cancelled: Any = None  # Callable[[], bool] | None

    def check_cancelled(self) -> None:
        checker = self.is_cancelled
        if callable(checker) and checker():
            raise ValidationCancelled("cancelled")


@dataclass
class CaseResult:
    ok: bool
    assertions: list[dict[str, Any]] = field(default_factory=list)
    message: str = ""
    blocked: bool = False
    error: str | None = None
    evidence: list[dict[str, Any]] = field(default_factory=list)
