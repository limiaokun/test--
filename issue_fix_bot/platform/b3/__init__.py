"""B3 Docker Sandbox — B3.0 foundation + B3.1a fencing (no real Docker tools)."""

from __future__ import annotations

from issue_fix_bot.platform.b3.artifact_gate import (
    ArtifactGateResult,
    ArtifactTriple,
    assert_artifacts_deliverable,
    validate_artifact_for_apply,
)
from issue_fix_bot.platform.b3.baseline import (
    BaselineReport,
    arm_attempt_after_baseline,
    inspect_baseline_from_evidence,
)
from issue_fix_bot.platform.b3.claim import ClaimResult, assert_may_start_runtime, claim_attempt
from issue_fix_bot.platform.b3.contracts import (
    ExecutionPermitView,
    OutboxStatusUpdate,
    ToolExecutionRequest,
    ToolExecutionResult,
    ToolExecutor,
    UnimplementedToolExecutor,
)
from issue_fix_bot.platform.b3.dispatcher_lease import (
    DispatcherLease,
    acquire_dispatcher_lease,
    assert_dispatcher_holds,
    renew_dispatcher_lease,
    update_outbox_with_dispatcher_fence,
)
from issue_fix_bot.platform.b3.interrupt import (
    DEFAULT_INTERRUPT,
    InterruptResult,
    UnimplementedContainerInterrupt,
)
from issue_fix_bot.platform.b3.models import (
    APPLY_OPERATION_STATUSES,
    ATTEMPT_STATUSES,
    OUTBOX_STATUSES,
    TOOL_OP_STATUSES,
    WORKSPACE_STATUSES,
    ApplyOperationRow,
    DispatcherSingletonRow,
    ExecutionAttemptRow,
    ExecutionOutboxRow,
    ToolOperationRow,
    WorkspaceRow,
)
from issue_fix_bot.platform.b3.permit import (
    AcquiredPermit,
    PermitError,
    acquire_permit,
    mark_attempt_running,
    mark_attempt_terminal,
    reclaim_attempt,
    release_tool_operation,
    set_tools_armed,
)
from issue_fix_bot.platform.b3.provider import (
    DockerEnvironmentNotReady,
    DockerPlaceholderProvider,
    ExecutionEnvironmentConfig,
    ExecutionEnvironmentMode,
    LocalExecutionEnvironmentProvider,
    build_execution_environment_provider,
    resolve_execution_environment_mode,
)
from issue_fix_bot.platform.b3.workspace_coord import (
    ApplyWriteLease,
    begin_workspace_apply,
    complete_workspace_apply_success,
    fail_workspace_apply,
    recover_workspace,
)

__all__ = [
    "APPLY_OPERATION_STATUSES",
    "ATTEMPT_STATUSES",
    "AcquiredPermit",
    "ApplyOperationRow",
    "ApplyWriteLease",
    "ArtifactGateResult",
    "ArtifactTriple",
    "BaselineReport",
    "ClaimResult",
    "DEFAULT_INTERRUPT",
    "DispatcherLease",
    "DispatcherSingletonRow",
    "DockerEnvironmentNotReady",
    "DockerPlaceholderProvider",
    "ExecutionAttemptRow",
    "ExecutionEnvironmentConfig",
    "ExecutionEnvironmentMode",
    "ExecutionOutboxRow",
    "ExecutionPermitView",
    "InterruptResult",
    "LocalExecutionEnvironmentProvider",
    "OUTBOX_STATUSES",
    "OutboxStatusUpdate",
    "PermitError",
    "TOOL_OP_STATUSES",
    "ToolExecutionRequest",
    "ToolExecutionResult",
    "ToolExecutor",
    "ToolOperationRow",
    "UnimplementedContainerInterrupt",
    "UnimplementedToolExecutor",
    "WORKSPACE_STATUSES",
    "WorkspaceRow",
    "acquire_dispatcher_lease",
    "acquire_permit",
    "arm_attempt_after_baseline",
    "assert_artifacts_deliverable",
    "assert_dispatcher_holds",
    "assert_may_start_runtime",
    "begin_workspace_apply",
    "build_execution_environment_provider",
    "claim_attempt",
    "complete_workspace_apply_success",
    "fail_workspace_apply",
    "inspect_baseline_from_evidence",
    "mark_attempt_running",
    "mark_attempt_terminal",
    "reclaim_attempt",
    "recover_workspace",
    "release_tool_operation",
    "renew_dispatcher_lease",
    "resolve_execution_environment_mode",
    "set_tools_armed",
    "update_outbox_with_dispatcher_fence",
    "validate_artifact_for_apply",
]
