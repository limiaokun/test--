"""B4 Assignment scheduler: capability match, dispatch dual-write, completion."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from issue_fix_bot.platform.audit import record_audit
from issue_fix_bot.platform.store import (
    AgentInstanceRow,
    OrchestrationAssignmentRow,
    PlatformStore,
)
from issue_fix_bot.timeutil import utc_now

# Capability aliases: task required name → acceptable agent capability tags
CAPABILITY_ALIASES: dict[str, set[str]] = {
    "code_analysis": {"code", "code_analysis", "readonly", "explain"},
    "backend_development": {"code", "patch", "fix", "backend_development", "ci_fix"},
    "frontend_development": {"code", "patch", "fix", "frontend_development"},
    "test": {"test", "quality", "ci_fix"},
    "code_review": {"review", "diff", "code_review"},
    "documentation": {"explain", "docs", "documentation", "readonly"},
    # Passthrough common template tags
    "code": {"code", "patch", "fix"},
    "patch": {"patch", "code", "fix"},
    "review": {"review", "diff"},
    "plan": {"plan", "risk"},
    "explain": {"explain", "readonly"},
    "fix": {"fix", "code", "patch", "ci_fix"},
    "ci_fix": {"ci_fix", "fix", "code"},
    "quality": {"quality", "test"},
    "diff": {"diff", "review"},
    "risk": {"risk", "plan"},
    "readonly": {"readonly", "explain"},
}

TERMINAL = frozenset({"SUCCEEDED", "FAILED", "CANCELLED"})
DISPATCHABLE = frozenset({"READY", "RETRY_PENDING"})


@dataclass(frozen=True)
class SelectionDecision:
    selected: AgentInstanceRow | None
    reason: str
    rejected: list[dict[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class DispatchResult:
    assignment: OrchestrationAssignmentRow | None
    ok: bool
    error: str | None = None
    execute: Any | None = None


def normalize_capability(name: str) -> str:
    return (name or "").strip().lower()


def agent_satisfies_capabilities(
    agent_caps: list[str], required: list[str]
) -> bool:
    if not required:
        return True
    have = {normalize_capability(c) for c in agent_caps if c}
    for req in required:
        key = normalize_capability(req)
        if not key:
            continue
        allowed = CAPABILITY_ALIASES.get(key, {key})
        if have.isdisjoint(allowed) and key not in have:
            return False
    return True


def role_default_capabilities(role: str | None) -> list[str]:
    r = (role or "coder").strip().lower()
    mapping = {
        "coder": ["backend_development"],
        "reviewer": ["code_review"],
        "planner": ["documentation"],
        "explainer": ["documentation"],
        "tester": ["test"],
    }
    return list(mapping.get(r, ["backend_development"]))


def required_capabilities_for_assignment(
    store: PlatformStore,
    *,
    tenant_id: int,
    assignment: OrchestrationAssignmentRow,
) -> list[str]:
    if assignment.required_capabilities:
        return list(assignment.required_capabilities)
    return role_default_capabilities(assignment.role)


def instance_capabilities(
    store: PlatformStore, *, tenant_id: int, instance: AgentInstanceRow
) -> list[str]:
    version = store.get_agent_template_version(
        tenant_id=tenant_id, version_id=instance.template_version_id
    )
    if version is None:
        return []
    return list(version.capabilities or [])


def select_agent_for_assignment(
    store: PlatformStore,
    *,
    tenant_id: int,
    assignment: OrchestrationAssignmentRow,
    candidates: list[AgentInstanceRow] | None = None,
) -> SelectionDecision:
    """Deterministic selection: capability + availability + concurrency.

    Prefer already-bound agent_instance_id when still valid; otherwise scan candidates.
    """
    required = required_capabilities_for_assignment(
        store, tenant_id=tenant_id, assignment=assignment
    )
    rejected: list[dict[str, str]] = []

    pool: list[AgentInstanceRow] = []
    if candidates is not None:
        pool = list(candidates)
    elif assignment.agent_instance_id:
        inst = store.get_agent_instance(
            tenant_id=tenant_id, instance_id=assignment.agent_instance_id
        )
        if inst is not None:
            pool = [inst]

    # Stable order for determinism
    pool.sort(key=lambda i: (i.created_at, i.id))

    for inst in pool:
        if inst.status in {"DISABLED", "OFFLINE"}:
            rejected.append({"agent_id": inst.id, "reason": "agent_unavailable"})
            continue
        caps = instance_capabilities(store, tenant_id=tenant_id, instance=inst)
        if not agent_satisfies_capabilities(caps, required):
            rejected.append({"agent_id": inst.id, "reason": "capability_mismatch"})
            continue
        if inst.running_assignment_count >= inst.max_concurrent_assignments:
            rejected.append({"agent_id": inst.id, "reason": "concurrency_limit"})
            continue
        return SelectionDecision(
            selected=inst,
            reason="capability_and_availability_match",
            rejected=rejected,
        )

    if not pool:
        return SelectionDecision(
            selected=None, reason="no_candidate_agents", rejected=rejected
        )
    return SelectionDecision(
        selected=None, reason="no_eligible_agent", rejected=rejected
    )


def _deps_satisfied(
    assignment: OrchestrationAssignmentRow,
    by_task: dict[str, OrchestrationAssignmentRow],
) -> bool:
    for dep in assignment.depends_on:
        dep_asg = by_task.get(dep)
        if dep_asg is None:
            continue
        if dep_asg.status != "SUCCEEDED":
            return False
    return True


def complete_assignment_from_execution(
    store: PlatformStore,
    *,
    tenant_id: int,
    execution_id: str,
    actor_user_id: int | None = None,
    repo_root: Path | None = None,
    env: dict[str, str] | None = None,
    tick: bool = True,
) -> OrchestrationAssignmentRow | None:
    """Idempotent terminal callback. Wins once; no double release / double tick."""
    execution = store.get_agent_execution(
        tenant_id=tenant_id, execution_id=execution_id
    )
    if execution is None or not execution.assignment_id:
        return None
    assignment = store.get_orchestration_assignment(
        tenant_id=tenant_id, assignment_id=execution.assignment_id
    )
    if assignment is None:
        return None
    if assignment.status in TERMINAL:
        return assignment

    if execution.status == "SUCCEEDED":
        new_status = "SUCCEEDED"
        failure = None
    elif execution.status in {"CANCELLED"}:
        new_status = "CANCELLED"
        failure = execution.error or "execution_cancelled"
    else:
        # FAILED / TIMED_OUT / other → retry or fail
        if assignment.retry_count < assignment.max_retries and execution.status != "CANCELLED":
            new_status = "RETRY_PENDING"
            failure = execution.error or execution.status or "execution_failed"
        else:
            new_status = "FAILED"
            failure = execution.error or execution.status or "execution_failed"

    now = utc_now().isoformat().replace("+00:00", "Z")
    updated = store.update_orchestration_assignment_status(
        tenant_id=tenant_id,
        assignment_id=assignment.id,
        status=new_status,
        expected_status=["RUNNING", "QUEUED"],
        failure_reason=failure,
        completion_execution_id=execution.id,
        completed_at=now if new_status in TERMINAL else None,
        retry_count=(
            assignment.retry_count + 1 if new_status == "RETRY_PENDING" else None
        ),
        clear_failure_reason=new_status == "SUCCEEDED",
    )
    if updated is None:
        # Lost race — already terminal or moved
        return store.get_orchestration_assignment(
            tenant_id=tenant_id, assignment_id=assignment.id
        )

    # Release concurrency once (flag race-safe via expected_concurrency_released=0)
    if updated.concurrency_released == 0 and updated.agent_instance_id:
        released_asg = store.update_orchestration_assignment_status(
            tenant_id=tenant_id,
            assignment_id=updated.id,
            status=updated.status,
            expected_status=updated.status,
            expected_concurrency_released=0,
            concurrency_released=1,
        )
        if released_asg is not None and released_asg.concurrency_released == 1:
            store.release_agent_assignment_slot(
                tenant_id=tenant_id, instance_id=updated.agent_instance_id
            )
            updated = released_asg

    action = {
        "SUCCEEDED": "assignment.succeeded",
        "FAILED": "assignment.failed",
        "CANCELLED": "assignment.cancelled",
        "RETRY_PENDING": "assignment.retry_scheduled",
    }.get(updated.status, "assignment.completed")
    record_audit(
        store,
        tenant_id=tenant_id,
        user_id=actor_user_id,
        action=action,
        resource_type="orchestration_assignment",
        resource_id=updated.id,
        detail={
            "run_id": updated.run_id,
            "execution_id": execution_id,
            "agent_instance_id": updated.agent_instance_id,
            "status": updated.status,
            "failure_reason": updated.failure_reason,
            "retry_count": updated.retry_count,
        },
    )
    store.append_orchestration_event(
        tenant_id=tenant_id,
        run_id=updated.run_id,
        event_type=action,
        message=f"Assignment {updated.id} → {updated.status}",
        detail={
            "assignment_id": updated.id,
            "execution_id": execution_id,
            "status": updated.status,
        },
    )

    if tick and updated.status == "SUCCEEDED" and repo_root is not None:
        scheduler_tick(
            store,
            tenant_id=tenant_id,
            run_id=updated.run_id,
            repo_root=repo_root,
            created_by=actor_user_id,
            env=env,
        )
    elif tick and updated.status == "RETRY_PENDING" and repo_root is not None:
        scheduler_tick(
            store,
            tenant_id=tenant_id,
            run_id=updated.run_id,
            repo_root=repo_root,
            created_by=actor_user_id,
            env=env,
        )
    return updated


def mark_assignment_started_on_claim(
    store: PlatformStore,
    *,
    tenant_id: int,
    assignment_id: str,
) -> OrchestrationAssignmentRow | None:
    now = utc_now().isoformat().replace("+00:00", "Z")
    updated = store.update_orchestration_assignment_status(
        tenant_id=tenant_id,
        assignment_id=assignment_id,
        status="RUNNING",
        expected_status=["QUEUED"],
        started_at=now,
    )
    if updated is None:
        # Already RUNNING or not QUEUED — idempotent read
        return store.get_orchestration_assignment(
            tenant_id=tenant_id, assignment_id=assignment_id
        )
    record_audit(
        store,
        tenant_id=tenant_id,
        user_id=None,
        action="assignment.started",
        resource_type="orchestration_assignment",
        resource_id=updated.id,
        detail={"run_id": updated.run_id, "status": "RUNNING"},
    )
    store.append_orchestration_event(
        tenant_id=tenant_id,
        run_id=updated.run_id,
        event_type="assignment.started",
        message=f"Assignment {updated.id} claimed → RUNNING",
        detail={"assignment_id": updated.id},
    )
    return updated


def cancel_assignment(
    store: PlatformStore,
    *,
    tenant_id: int,
    assignment_id: str,
    actor_user_id: int | None = None,
    reason: str = "cancelled",
) -> OrchestrationAssignmentRow | None:
    now = utc_now().isoformat().replace("+00:00", "Z")
    updated = store.update_orchestration_assignment_status(
        tenant_id=tenant_id,
        assignment_id=assignment_id,
        status="CANCELLED",
        expected_status=["PENDING", "READY", "QUEUED", "RETRY_PENDING", "RUNNING"],
        failure_reason=reason,
        completed_at=now,
    )
    if updated is None:
        return store.get_orchestration_assignment(
            tenant_id=tenant_id, assignment_id=assignment_id
        )
    if updated.concurrency_released == 0 and updated.agent_instance_id:
        flagged = store.update_orchestration_assignment_status(
            tenant_id=tenant_id,
            assignment_id=updated.id,
            status="CANCELLED",
            expected_status="CANCELLED",
            expected_concurrency_released=0,
            concurrency_released=1,
        )
        if flagged is not None:
            store.release_agent_assignment_slot(
                tenant_id=tenant_id, instance_id=updated.agent_instance_id
            )
            updated = flagged
    record_audit(
        store,
        tenant_id=tenant_id,
        user_id=actor_user_id,
        action="assignment.cancelled",
        resource_type="orchestration_assignment",
        resource_id=updated.id,
        detail={"reason": reason, "run_id": updated.run_id},
    )
    return updated


def dispatch_assignment(
    store: PlatformStore,
    *,
    tenant_id: int,
    assignment: OrchestrationAssignmentRow,
    repo_root: Path,
    created_by: int | None = None,
    env: dict[str, str] | None = None,
) -> DispatchResult:
    """READY/RETRY_PENDING → QUEUED (DB) → acquire slot → Policy+enqueue."""
    if assignment.status not in DISPATCHABLE:
        return DispatchResult(
            assignment=assignment, ok=False, error="not_dispatchable"
        )
    if assignment.status == "CANCELLED":
        return DispatchResult(assignment=assignment, ok=False, error="cancelled")

    decision = select_agent_for_assignment(
        store, tenant_id=tenant_id, assignment=assignment
    )
    if decision.selected is None:
        store.append_orchestration_event(
            tenant_id=tenant_id,
            run_id=assignment.run_id,
            event_type="assignment.dispatch.denied",
            message=decision.reason,
            detail={
                "assignment_id": assignment.id,
                "rejected": decision.rejected,
                "required_capabilities": required_capabilities_for_assignment(
                    store, tenant_id=tenant_id, assignment=assignment
                ),
            },
        )
        record_audit(
            store,
            tenant_id=tenant_id,
            user_id=created_by,
            action="assignment.dispatch.denied",
            resource_type="orchestration_assignment",
            resource_id=assignment.id,
            detail={"reason": decision.reason, "rejected": decision.rejected},
        )
        return DispatchResult(
            assignment=assignment, ok=False, error=decision.reason
        )

    agent = decision.selected
    # New attempt on retry; reuse only when still READY with an unfinished attempt.
    if assignment.status == "RETRY_PENDING" or not assignment.dispatch_attempt_id:
        attempt_id = f"disp_{secrets.token_hex(8)}"
    else:
        attempt_id = assignment.dispatch_attempt_id
    now = utc_now().isoformat().replace("+00:00", "Z")

    claimed = store.update_orchestration_assignment_status(
        tenant_id=tenant_id,
        assignment_id=assignment.id,
        status="QUEUED",
        expected_status=["READY", "RETRY_PENDING"],
        dispatch_attempt_id=attempt_id,
        queued_at=now,
        clear_failure_reason=True,
        concurrency_released=0,
    )
    if claimed is None:
        return DispatchResult(
            assignment=assignment, ok=False, error="dispatch_race_lost"
        )

    slot = store.acquire_agent_assignment_slot(
        tenant_id=tenant_id, instance_id=agent.id
    )
    if slot is None:
        # Roll back QUEUED → READY/RETRY and audit
        store.update_orchestration_assignment_status(
            tenant_id=tenant_id,
            assignment_id=assignment.id,
            status="READY" if assignment.status == "READY" else "RETRY_PENDING",
            expected_status="QUEUED",
            failure_reason="concurrency_limit",
        )
        return DispatchResult(
            assignment=assignment, ok=False, error="concurrency_limit"
        )

    from issue_fix_bot.platform.runtime_adapter import execute_agent_instance
    from issue_fix_bot.platform.execution_policy import ExecutionPolicyDenied

    try:
        # Re-bind agent if selection differs (bound agent is usual path)
        result = execute_agent_instance(
            store,
            tenant_id=tenant_id,
            instance_id=agent.id,
            repo_root=repo_root,
            assignment_id=assignment.id,
            orchestration_run_id=assignment.run_id,
            created_by=created_by,
            env=env,
            dispatch_attempt_id=attempt_id,
            already_queued_status=True,
        )
    except ValueError as exc:
        code = str(exc) or "execute_failed"
        _rollback_queued_dispatch(
            store,
            tenant_id=tenant_id,
            assignment_id=assignment.id,
            agent_id=agent.id,
            error=code,
            prior_status=assignment.status,
        )
        store.append_orchestration_event(
            tenant_id=tenant_id,
            run_id=assignment.run_id,
            event_type="assignment_enqueue_denied",
            message=f"Assignment {assignment.id} 未能入队：{code}",
            detail={
                "assignment_id": assignment.id,
                "agent_instance_id": agent.id,
                "error": code,
            },
        )
        record_audit(
            store,
            tenant_id=tenant_id,
            user_id=created_by,
            action="assignment.dispatch.denied",
            resource_type="orchestration_assignment",
            resource_id=assignment.id,
            detail={"reason": code},
        )
        return DispatchResult(assignment=None, ok=False, error=code)
    except ExecutionPolicyDenied as exc:
        code = exc.verdict.error_code or "policy_denied"
        _rollback_queued_dispatch(
            store,
            tenant_id=tenant_id,
            assignment_id=assignment.id,
            agent_id=agent.id,
            error=code,
            prior_status=assignment.status,
        )
        store.append_orchestration_event(
            tenant_id=tenant_id,
            run_id=assignment.run_id,
            event_type="assignment_enqueue_denied",
            message=f"Assignment {assignment.id} 未能入队：{code}",
            detail={
                "assignment_id": assignment.id,
                "agent_instance_id": agent.id,
                "error": code,
            },
        )
        record_audit(
            store,
            tenant_id=tenant_id,
            user_id=created_by,
            action="assignment.dispatch.denied",
            resource_type="orchestration_assignment",
            resource_id=assignment.id,
            detail={"reason": code},
        )
        return DispatchResult(assignment=None, ok=False, error=code)

    # Bind queue job id from execute result
    asg = store.update_orchestration_assignment_status(
        tenant_id=tenant_id,
        assignment_id=assignment.id,
        status="QUEUED",
        expected_status="QUEUED",
        queue_job_id=result.queue_job_id,
        platform_task_id=result.queue_job_id,
    )
    record_audit(
        store,
        tenant_id=tenant_id,
        user_id=created_by,
        action="assignment.queued",
        resource_type="orchestration_assignment",
        resource_id=assignment.id,
        detail={
            "dispatch_attempt_id": attempt_id,
            "queue_job_id": result.queue_job_id,
            "agent_instance_id": agent.id,
            "selection_reason": decision.reason,
        },
    )
    return DispatchResult(assignment=asg or claimed, ok=True, execute=result)


def _rollback_queued_dispatch(
    store: PlatformStore,
    *,
    tenant_id: int,
    assignment_id: str,
    agent_id: str,
    error: str,
    prior_status: str,
) -> None:
    back = "READY" if prior_status == "READY" else "RETRY_PENDING"
    store.update_orchestration_assignment_status(
        tenant_id=tenant_id,
        assignment_id=assignment_id,
        status=back,
        expected_status="QUEUED",
        failure_reason=error,
    )
    # Release slot acquired for this failed dispatch
    store.release_agent_assignment_slot(tenant_id=tenant_id, instance_id=agent_id)


def scheduler_tick(
    store: PlatformStore,
    *,
    tenant_id: int,
    run_id: str,
    repo_root: Path,
    created_by: int | None = None,
    env: dict[str, str] | None = None,
    max_to_start: int | None = None,
) -> list[DispatchResult]:
    """Advance READY/RETRY_PENDING assignments respecting deps and concurrency."""
    run = store.get_orchestration_run(tenant_id=tenant_id, run_id=run_id)
    if run is None:
        raise ValueError("orchestration_not_found")
    if run.status != "RUNNING":
        return []

    assignments = store.list_orchestration_assignments(
        tenant_id=tenant_id, run_id=run_id
    )
    by_task = {a.plan_task_id: a for a in assignments if a.plan_task_id}
    ready = [
        a
        for a in assignments
        if a.status in DISPATCHABLE and a.agent_instance_id
    ]
    # Priority desc, then created_at asc, then id (deterministic; no aging)
    ready.sort(key=lambda a: (-int(a.priority or 0), a.created_at, a.id))

    running = sum(1 for a in assignments if a.status in {"RUNNING", "QUEUED"})
    budget = max(0, int(run.max_concurrency) - running)
    if max_to_start is not None:
        budget = min(budget, max(0, int(max_to_start)))

    results: list[DispatchResult] = []
    for assignment in ready:
        if len(results) >= budget:
            break
        if not _deps_satisfied(assignment, by_task):
            continue
        # Ensure required_capabilities persisted once
        if not assignment.required_capabilities:
            caps = required_capabilities_for_assignment(
                store, tenant_id=tenant_id, assignment=assignment
            )
            store.update_orchestration_assignment_status(
                tenant_id=tenant_id,
                assignment_id=assignment.id,
                status=assignment.status,
                expected_status=assignment.status,
                required_capabilities=caps,
            )
        disp = dispatch_assignment(
            store,
            tenant_id=tenant_id,
            assignment=assignment,
            repo_root=repo_root,
            created_by=created_by,
            env=env,
        )
        if disp.ok:
            results.append(disp)
            # Refresh budget accounting
            budget -= 1
    return results
