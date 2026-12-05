"""Execution Policy Gate: authorize Agent enqueue before Queue admission.

Reuses evaluate_plan_risk; does not let Orchestrator/Agent mutate Policy conclusions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from issue_fix_bot.platform.audit import record_audit
from issue_fix_bot.platform.policy import evaluate_plan_risk
from issue_fix_bot.platform.store import (
    AgentInstanceRow,
    DecisionRow,
    DevelopmentPlanRow,
    PlatformStore,
)

_RISK_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}

ExecutionOutcome = Literal["ALLOW", "APPROVAL_REQUIRED", "DENY"]
ExecutionSource = Literal[
    "http",
    "orchestration",
    "cli",
    "cli_independent",
    "runtime",
    "other",
]


@dataclass(frozen=True)
class ExecutionPolicyVerdict:
    outcome: ExecutionOutcome
    reason: str
    error_code: str | None = None
    plan_id: str | None = None
    decision_id: str | None = None
    risk_level: str | None = None
    policy_decision: str | None = None
    source: str = "runtime"
    independent_mode: bool = False
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def allowed(self) -> bool:
        return self.outcome == "ALLOW"


class ExecutionPolicyDenied(Exception):
    """Raised when execution must not be enqueued."""

    def __init__(self, verdict: ExecutionPolicyVerdict) -> None:
        self.verdict = verdict
        super().__init__(verdict.error_code or verdict.outcome)


def assert_execution_allowed(
    store: PlatformStore,
    *,
    tenant_id: int,
    instance_id: str | None = None,
    plan_id: str | None = None,
    orchestration_run_id: str | None = None,
    assignment_id: str | None = None,
    source: ExecutionSource = "runtime",
    actor_user_id: int | None = None,
    requested_mode: str | None = None,
    requested_repository: str | None = None,
    audit: bool = True,
) -> ExecutionPolicyVerdict:
    """Authorize an execution attempt. Call before Queue enqueue.

    Standalone platform instances (no plan / orch) are ALLOW in independent scope
    with audit — see B1 report known limitations. Any resolved Plan is fully gated.
    """
    instance: AgentInstanceRow | None = None
    if instance_id:
        instance = store.get_agent_instance(tenant_id=tenant_id, instance_id=instance_id)
        if instance is None:
            verdict = ExecutionPolicyVerdict(
                outcome="DENY",
                reason="Agent Instance 不存在",
                error_code="instance_not_found",
                source=source,
            )
            _emit_audit(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                enqueued=False,
                instance_id=instance_id,
            )
            raise ExecutionPolicyDenied(verdict)

    resolved_plan_id = _resolve_plan_id(
        store,
        tenant_id=tenant_id,
        instance=instance,
        plan_id=plan_id,
        orchestration_run_id=orchestration_run_id,
        assignment_id=assignment_id,
    )

    if not resolved_plan_id:
        # B1.1: platform HTTP/runtime/orchestration must not bypass via unbound Instance.
        # Classic CLI without binding remains independent (not claimed platform-approved).
        if source in {"http", "runtime", "orchestration", "other"}:
            verdict = ExecutionPolicyVerdict(
                outcome="DENY",
                reason="平台执行必须关联有效 Development Plan，禁止无 Plan Instance 旁路",
                error_code="plan_required",
                source=source,
                independent_mode=False,
                detail={
                    "policy_scope": "platform_requires_plan",
                    "instance_id": instance.id if instance else None,
                    "requested_mode": requested_mode,
                    "requested_repository": requested_repository,
                },
            )
            _finish_denied(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                instance_id=instance.id if instance else None,
                audit=audit,
            )
        verdict = ExecutionPolicyVerdict(
            outcome="ALLOW",
            reason="独立执行：未关联 Platform Plan，不视为已通过平台 Policy 审批",
            error_code=None,
            source=source if source != "cli" else "cli_independent",
            independent_mode=True,
            detail={
                "policy_scope": "standalone",
                "instance_id": instance.id if instance else None,
                "requested_mode": requested_mode,
                "requested_repository": requested_repository,
            },
        )
        if audit:
            _emit_audit(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                enqueued=True,
                instance_id=instance.id if instance else None,
            )
        return verdict

    plan = store.get_development_plan(tenant_id=tenant_id, plan_id=resolved_plan_id)
    if plan is None:
        verdict = ExecutionPolicyVerdict(
            outcome="DENY",
            reason="关联的 Development Plan 不存在",
            error_code="plan_not_found",
            plan_id=resolved_plan_id,
            source=source,
        )
        _finish_denied(
            store,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            verdict=verdict,
            instance_id=instance.id if instance else None,
            audit=audit,
        )

    # Fresh read immediately before decision (mitigate TOCTOU; not a full transaction).
    plan = store.get_development_plan(tenant_id=tenant_id, plan_id=plan.id) or plan

    if instance and instance.plan_id and instance.plan_id != plan.id:
        verdict = ExecutionPolicyVerdict(
            outcome="DENY",
            reason="Agent Instance 关联的 Plan 与执行上下文不一致",
            error_code="plan_instance_mismatch",
            plan_id=plan.id,
            source=source,
            risk_level=plan.risk_level,
            policy_decision=plan.policy_decision,
        )
        _finish_denied(
            store,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            verdict=verdict,
            instance_id=instance.id,
            audit=audit,
        )

    if orchestration_run_id:
        orch = store.get_orchestration_run(
            tenant_id=tenant_id, run_id=orchestration_run_id
        )
        if orch is None:
            verdict = ExecutionPolicyVerdict(
                outcome="DENY",
                reason="Orchestration 不存在",
                error_code="orchestration_not_found",
                plan_id=plan.id,
                source=source,
            )
            _finish_denied(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                instance_id=instance.id if instance else None,
                audit=audit,
            )
        if orch.plan_id != plan.id:
            verdict = ExecutionPolicyVerdict(
                outcome="DENY",
                reason="Orchestration 与 Plan 不一致",
                error_code="orchestration_plan_mismatch",
                plan_id=plan.id,
                source=source,
            )
            _finish_denied(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                instance_id=instance.id if instance else None,
                audit=audit,
            )

    tasks = store.list_plan_tasks(tenant_id=tenant_id, plan_id=plan.id)
    paths: list[str] = []
    for task in tasks:
        paths.extend(task.affected_paths)
    assessment = evaluate_plan_risk(
        title=plan.title,
        goal=plan.goal,
        scope=plan.scope,
        tech_approach=plan.tech_approach,
        affected_paths=paths,
    )

    if plan.status in {"REJECTED", "CANCELLED"}:
        verdict = ExecutionPolicyVerdict(
            outcome="DENY",
            reason=f"Plan 状态为 {plan.status}，禁止执行",
            error_code="plan_not_executable",
            plan_id=plan.id,
            source=source,
            risk_level=assessment.risk_level,
            policy_decision=assessment.policy_decision,
            detail={"plan_status": plan.status},
        )
        _finish_denied(
            store,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            verdict=verdict,
            instance_id=instance.id if instance else None,
            audit=audit,
        )

    if plan.policy_decision == "DENY" or assessment.policy_decision == "DENY":
        verdict = ExecutionPolicyVerdict(
            outcome="DENY",
            reason=assessment.reason
            if assessment.policy_decision == "DENY"
            else "Plan 策略为 DENY",
            error_code="policy_denied",
            plan_id=plan.id,
            source=source,
            risk_level=assessment.risk_level,
            policy_decision="DENY",
            detail={"evidence": assessment.evidence},
        )
        _finish_denied(
            store,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            verdict=verdict,
            instance_id=instance.id if instance else None,
            audit=audit,
        )

    needs_approval = (
        assessment.policy_decision == "REQUIRE_APPROVAL"
        or plan.policy_decision == "REQUIRE_APPROVAL"
        or plan.status == "AWAITING_APPROVAL"
        or assessment.risk_level in {"high", "critical"}
    )

    approved: DecisionRow | None = None
    if needs_approval:
        approved, stale_approvals = _find_valid_approval(
            store, tenant_id=tenant_id, plan=plan
        )
        if approved is None:
            if stale_approvals:
                verdict = ExecutionPolicyVerdict(
                    outcome="APPROVAL_REQUIRED",
                    reason="Plan 版本已变化，原审批失效，需重新审批",
                    error_code="decision_stale_plan_version",
                    plan_id=plan.id,
                    decision_id=stale_approvals[0].id,
                    source=source,
                    risk_level=assessment.risk_level,
                    policy_decision=assessment.policy_decision,
                    detail={
                        "plan_version_no": plan.version_no,
                        "stale_decision_version": stale_approvals[0].plan_version_no,
                    },
                )
                _finish_denied(
                    store,
                    tenant_id=tenant_id,
                    actor_user_id=actor_user_id,
                    verdict=verdict,
                    instance_id=instance.id if instance else None,
                    audit=audit,
                )
            outcome: ExecutionOutcome = "APPROVAL_REQUIRED"
            if plan.status in {"REJECTED", "CANCELLED"}:
                outcome = "DENY"
            verdict = ExecutionPolicyVerdict(
                outcome=outcome,
                reason="高风险或 REQUIRE_APPROVAL：缺少有效 APPROVED Decision",
                error_code="approval_required"
                if outcome != "DENY"
                else "policy_denied",
                plan_id=plan.id,
                source=source,
                risk_level=assessment.risk_level,
                policy_decision=assessment.policy_decision,
                detail={
                    "plan_status": plan.status,
                    "stored_policy_decision": plan.policy_decision,
                    "live_assessment": assessment.policy_decision,
                },
            )
            _finish_denied(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                instance_id=instance.id if instance else None,
                audit=audit,
            )

        # Decision must belong to this plan (already filtered) + version bind
        if approved.plan_id != plan.id:
            verdict = ExecutionPolicyVerdict(
                outcome="DENY",
                reason="Decision 不属于当前 Plan",
                error_code="decision_plan_mismatch",
                plan_id=plan.id,
                decision_id=approved.id,
                source=source,
            )
            _finish_denied(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                instance_id=instance.id if instance else None,
                audit=audit,
            )
        if approved.plan_version_no != plan.version_no:
            verdict = ExecutionPolicyVerdict(
                outcome="APPROVAL_REQUIRED",
                reason="Plan 版本已变化，原审批失效，需重新审批",
                error_code="decision_stale_plan_version",
                plan_id=plan.id,
                decision_id=approved.id,
                source=source,
                risk_level=assessment.risk_level,
            )
            _finish_denied(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                instance_id=instance.id if instance else None,
                audit=audit,
            )
        if _decision_expired(approved):
            verdict = ExecutionPolicyVerdict(
                outcome="APPROVAL_REQUIRED",
                reason="审批已过期",
                error_code="decision_expired",
                plan_id=plan.id,
                decision_id=approved.id,
                source=source,
            )
            _finish_denied(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                instance_id=instance.id if instance else None,
                audit=audit,
            )
        # Risk escalation vs approved snapshot
        if _RISK_RANK.get(assessment.risk_level, 0) > _RISK_RANK.get(
            approved.risk_level, 0
        ):
            verdict = ExecutionPolicyVerdict(
                outcome="APPROVAL_REQUIRED",
                reason="执行时风险高于审批时，需重新审批",
                error_code="risk_escalation_requires_reapproval",
                plan_id=plan.id,
                decision_id=approved.id,
                source=source,
                risk_level=assessment.risk_level,
                detail={
                    "approved_risk": approved.risk_level,
                    "live_risk": assessment.risk_level,
                },
            )
            _finish_denied(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                instance_id=instance.id if instance else None,
                audit=audit,
            )

    if plan.status not in {"READY", "APPROVED"}:
        # e.g. CHANGES_REQUESTED without going through needs_approval path oddly
        if not needs_approval or approved is None:
            verdict = ExecutionPolicyVerdict(
                outcome="APPROVAL_REQUIRED"
                if plan.status == "AWAITING_APPROVAL"
                else "DENY",
                reason=f"Plan 状态 {plan.status} 不允许执行",
                error_code="plan_not_executable"
                if plan.status != "AWAITING_APPROVAL"
                else "approval_required",
                plan_id=plan.id,
                source=source,
                risk_level=assessment.risk_level,
            )
            _finish_denied(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                instance_id=instance.id if instance else None,
                audit=audit,
            )

    # Double-check plan status after reads (race mitigation note in report)
    plan_again = store.get_development_plan(tenant_id=tenant_id, plan_id=plan.id)
    if plan_again is None or plan_again.status not in {"READY", "APPROVED"}:
        verdict = ExecutionPolicyVerdict(
            outcome="DENY",
            reason="二次校验：Plan 状态已不可执行",
            error_code="plan_not_executable",
            plan_id=plan.id,
            source=source,
        )
        _finish_denied(
            store,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            verdict=verdict,
            instance_id=instance.id if instance else None,
            audit=audit,
        )
    if needs_approval and approved is not None:
        dec_again = store.get_decision(tenant_id=tenant_id, decision_id=approved.id)
        if dec_again is None or dec_again.status != "APPROVED":
            verdict = ExecutionPolicyVerdict(
                outcome="APPROVAL_REQUIRED",
                reason="二次校验：审批已撤销或失效",
                error_code="decision_revoked",
                plan_id=plan.id,
                decision_id=approved.id if approved else None,
                source=source,
            )
            _finish_denied(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                verdict=verdict,
                instance_id=instance.id if instance else None,
                audit=audit,
            )

    template_tools: list[str] = []
    template_caps: list[str] = []
    if instance is not None:
        version = store.get_agent_template_version(
            tenant_id=tenant_id, version_id=instance.template_version_id
        )
        if version is not None:
            template_tools = list(version.tools or [])
            template_caps = list(version.capabilities or [])

    verdict = ExecutionPolicyVerdict(
        outcome="ALLOW",
        reason="通过 Execution Policy Gate",
        plan_id=plan.id,
        decision_id=approved.id if approved else None,
        risk_level=assessment.risk_level,
        policy_decision=assessment.policy_decision,
        source=source,
        independent_mode=False,
        detail={
            "plan_status": plan_again.status if plan_again else plan.status,
            "plan_version_no": plan.version_no,
            "requested_mode": requested_mode,
            "requested_repository": requested_repository,
            "template_tools": template_tools,
            "template_capabilities": template_caps,
            "assignment_id": assignment_id,
            "orchestration_run_id": orchestration_run_id,
            "live_assessment": assessment.policy_decision,
        },
    )
    if audit:
        _emit_audit(
            store,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            verdict=verdict,
            enqueued=True,
            instance_id=instance.id if instance else None,
        )
    return verdict


def _resolve_plan_id(
    store: PlatformStore,
    *,
    tenant_id: int,
    instance: AgentInstanceRow | None,
    plan_id: str | None,
    orchestration_run_id: str | None,
    assignment_id: str | None,
) -> str | None:
    if plan_id:
        return plan_id
    if instance and instance.plan_id:
        return instance.plan_id
    if assignment_id:
        asg = store.get_orchestration_assignment(
            tenant_id=tenant_id, assignment_id=assignment_id
        )
        if asg is not None:
            run = store.get_orchestration_run(tenant_id=tenant_id, run_id=asg.run_id)
            if run is not None:
                return run.plan_id
    if orchestration_run_id:
        run = store.get_orchestration_run(
            tenant_id=tenant_id, run_id=orchestration_run_id
        )
        if run is not None:
            return run.plan_id
    if instance is not None:
        asg = store.find_latest_assignment_for_instance(
            tenant_id=tenant_id, agent_instance_id=instance.id
        )
        if asg is not None:
            run = store.get_orchestration_run(tenant_id=tenant_id, run_id=asg.run_id)
            if run is not None:
                return run.plan_id
    return None


def _find_valid_approval(
    store: PlatformStore, *, tenant_id: int, plan: DevelopmentPlanRow
) -> tuple[DecisionRow | None, list[DecisionRow]]:
    decisions = store.list_decisions(
        tenant_id, plan_id=plan.id, status="APPROVED", limit=20
    )
    stale: list[DecisionRow] = []
    for decision in decisions:
        if decision.plan_id != plan.id:
            continue
        if _decision_expired(decision):
            continue
        if decision.plan_version_no != plan.version_no:
            stale.append(decision)
            continue
        return decision, []
    return None, stale


def _decision_expired(decision: DecisionRow) -> bool:
    if not decision.expires_at:
        return False
    try:
        expires = datetime.fromisoformat(decision.expires_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    return datetime.now(UTC) >= expires


def _finish_denied(
    store: PlatformStore,
    *,
    tenant_id: int,
    actor_user_id: int | None,
    verdict: ExecutionPolicyVerdict,
    instance_id: str | None,
    audit: bool,
) -> None:
    if audit:
        _emit_audit(
            store,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            verdict=verdict,
            enqueued=False,
            instance_id=instance_id,
        )
    raise ExecutionPolicyDenied(verdict)


def _emit_audit(
    store: PlatformStore,
    *,
    tenant_id: int,
    actor_user_id: int | None,
    verdict: ExecutionPolicyVerdict,
    enqueued: bool,
    instance_id: str | None,
) -> None:
    record_audit(
        store,
        tenant_id=tenant_id,
        user_id=actor_user_id,
        action="execution_policy.evaluate",
        resource_type="agent_instance" if instance_id else "development_plan",
        resource_id=instance_id or verdict.plan_id,
        detail={
            "outcome": verdict.outcome,
            "reason": verdict.reason,
            "error_code": verdict.error_code,
            "plan_id": verdict.plan_id,
            "decision_id": verdict.decision_id,
            "risk_level": verdict.risk_level,
            "policy_decision": verdict.policy_decision,
            "source": verdict.source,
            "independent_mode": verdict.independent_mode,
            "enqueued": enqueued,
            "evaluated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            **(verdict.detail or {}),
        },
    )


def is_platform_agent_payload(payload: dict[str, Any] | None) -> bool:
    """True when a queue job is a platform Agent execution (must re-check Policy)."""
    if not isinstance(payload, dict):
        return False
    if str(payload.get("source") or "") == "validation_runner":
        return False
    if str(payload.get("source") or "") == "platform_runtime_adapter":
        return True
    if payload.get("agent_instance_id"):
        return True
    if payload.get("plan_id") and payload.get("adapter"):
        return True
    return False


def authorize_platform_job_payload(
    store: PlatformStore,
    *,
    tenant_id: int,
    payload: dict[str, Any],
    source: ExecutionSource = "other",
    actor_user_id: int | None = None,
    audit: bool = True,
) -> ExecutionPolicyVerdict:
    """Authorize retry/requeue/worker-claim using the job's client_payload."""
    instance_id = payload.get("agent_instance_id")
    plan_id = payload.get("plan_id")
    if isinstance(instance_id, str):
        instance_id = instance_id.strip() or None
    else:
        instance_id = None
    if isinstance(plan_id, str):
        plan_id = plan_id.strip() or None
    else:
        plan_id = None
    orch = payload.get("orchestration_run_id")
    assignment = payload.get("assignment_id")
    mode = payload.get("mode")
    repo = None
    raw_repo = payload.get("repository")
    if isinstance(raw_repo, dict):
        repo = raw_repo.get("full_name")
    elif isinstance(raw_repo, str):
        repo = raw_repo
    return assert_execution_allowed(
        store,
        tenant_id=tenant_id,
        instance_id=instance_id,
        plan_id=plan_id,
        orchestration_run_id=str(orch).strip() if orch else None,
        assignment_id=str(assignment).strip() if assignment else None,
        source=source,
        actor_user_id=actor_user_id,
        requested_mode=str(mode) if mode else None,
        requested_repository=str(repo) if repo else None,
        audit=audit,
    )


def policy_error_http_status(error_code: str | None) -> int:
    """Map Gate error codes to HTTP status for execute/retry/recover."""
    code = (error_code or "policy_denied").strip()
    if code.endswith("not_found"):
        return 404
    if code in {
        "approval_required",
        "policy_denied",
        "decision_plan_mismatch",
        "decision_stale_plan_version",
        "decision_expired",
        "decision_revoked",
        "risk_escalation_requires_reapproval",
        "plan_instance_mismatch",
        "orchestration_plan_mismatch",
        "plan_required",
        "actor_not_member",
        "project_mismatch",
        "repository_mismatch",
        "repository_project_mismatch",
        "plan_run_mismatch",
    }:
        return 403
    if code in {
        "instance_not_executable",
        "repository_required",
        "budget_exceeded",
        "plan_not_executable",
    }:
        return 409
    return 400


def resolve_tenant_id_for_platform_payload(
    store: PlatformStore,
    payload: dict[str, Any],
    *,
    repository: str | None = None,
) -> int | None:
    """Resolve tenant for worker/requeue auth (payload stamp or repo binding)."""
    raw = payload.get("tenant_id")
    if raw is not None:
        try:
            return int(raw)
        except (TypeError, ValueError):
            pass
    from issue_fix_bot.platform.tasks import resolve_tenant_id_for_repository

    repo = repository
    if not repo:
        raw_repo = payload.get("repository")
        if isinstance(raw_repo, dict):
            repo = raw_repo.get("full_name")
        elif isinstance(raw_repo, str):
            repo = raw_repo
    if repo:
        return resolve_tenant_id_for_repository(store, str(repo))
    return None
