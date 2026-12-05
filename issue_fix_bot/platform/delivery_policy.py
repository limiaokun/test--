"""B2/B2.1: independent authorization for Patch Apply and Draft PR publish.

Reuses B1 `assert_execution_allowed` Plan/Decision checks. Does NOT treat a prior
Agent Execution ALLOW as sufficient — callers must invoke these at side-effect time.

B2.1 adds Project / Repository / actor membership isolation against the
integration run target (not request-body retargeting).
"""

from __future__ import annotations

from typing import Any, Literal

from issue_fix_bot.platform.audit import record_audit
from issue_fix_bot.platform.execution_policy import (
    ExecutionPolicyDenied,
    ExecutionPolicyVerdict,
    assert_execution_allowed,
)
from issue_fix_bot.platform.store import PlatformStore

DeliveryOperation = Literal["patch_apply", "draft_pr_publish"]


def assert_patch_apply_allowed(
    store: PlatformStore,
    *,
    tenant_id: int,
    plan_id: str | None,
    repository: str | None = None,
    actor_user_id: int | None = None,
    integration_run_id: str | None = None,
    patch_id: str | None = None,
    audit: bool = True,
) -> ExecutionPolicyVerdict:
    return _assert_delivery_op(
        store,
        tenant_id=tenant_id,
        plan_id=plan_id,
        repository=repository,
        actor_user_id=actor_user_id,
        operation="patch_apply",
        integration_run_id=integration_run_id,
        patch_id=patch_id,
        audit=audit,
    )


def assert_draft_pr_publish_allowed(
    store: PlatformStore,
    *,
    tenant_id: int,
    plan_id: str | None,
    repository: str | None = None,
    actor_user_id: int | None = None,
    integration_run_id: str | None = None,
    delivery_id: str | None = None,
    audit: bool = True,
) -> ExecutionPolicyVerdict:
    return _assert_delivery_op(
        store,
        tenant_id=tenant_id,
        plan_id=plan_id,
        repository=repository,
        actor_user_id=actor_user_id,
        operation="draft_pr_publish",
        integration_run_id=integration_run_id,
        delivery_id=delivery_id,
        audit=audit,
    )


def _assert_delivery_op(
    store: PlatformStore,
    *,
    tenant_id: int,
    plan_id: str | None,
    repository: str | None,
    actor_user_id: int | None,
    operation: DeliveryOperation,
    integration_run_id: str | None = None,
    patch_id: str | None = None,
    delivery_id: str | None = None,
    audit: bool = True,
) -> ExecutionPolicyVerdict:
    action_prefix = (
        "patch.apply" if operation == "patch_apply" else "delivery.publish"
    )
    try:
        _assert_actor_and_target_isolation(
            store,
            tenant_id=tenant_id,
            plan_id=plan_id,
            repository=repository,
            actor_user_id=actor_user_id,
            integration_run_id=integration_run_id,
            source="other",
        )
        # Re-enter B1 gate with platform source semantics (no Plan => plan_required).
        verdict = assert_execution_allowed(
            store,
            tenant_id=tenant_id,
            plan_id=plan_id,
            source="other",
            actor_user_id=actor_user_id,
            requested_repository=repository,
            audit=False,
        )
    except ExecutionPolicyDenied as exc:
        if audit:
            _audit(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                action=f"{action_prefix}.denied",
                operation=operation,
                verdict=exc.verdict,
                integration_run_id=integration_run_id,
                patch_id=patch_id,
                delivery_id=delivery_id,
                result="denied",
            )
        raise

    if audit:
        _audit(
            store,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action=f"{action_prefix}.authorized",
            operation=operation,
            verdict=verdict,
            integration_run_id=integration_run_id,
            patch_id=patch_id,
            delivery_id=delivery_id,
            result="authorized",
        )
    return verdict


def _assert_actor_and_target_isolation(
    store: PlatformStore,
    *,
    tenant_id: int,
    plan_id: str | None,
    repository: str | None,
    actor_user_id: int | None,
    integration_run_id: str | None,
    source: str,
) -> None:
    """Deny cross-user / cross-project / cross-repository delivery targets.

    Authorization effective boundary: these checks run at gate entry (and again
    before each patch side-effect). They do not claim transactional FS atomicity.
    """
    if actor_user_id is not None and not store.user_is_tenant_member(
        tenant_id=tenant_id, user_id=actor_user_id
    ):
        _deny(
            error_code="actor_not_member",
            reason="操作者不是目标 Tenant 成员，禁止借用其他用户审批上下文",
            plan_id=plan_id,
            source=source,
            detail={
                "actor_user_id": actor_user_id,
                "tenant_id": tenant_id,
                "integration_run_id": integration_run_id,
            },
        )

    plan = None
    if plan_id:
        plan = store.get_development_plan(tenant_id=tenant_id, plan_id=plan_id)
        if plan is None:
            _deny(
                error_code="plan_not_found",
                reason="关联的 Development Plan 不存在",
                plan_id=plan_id,
                source=source,
            )

    run = None
    if integration_run_id:
        run = store.get_integration_run(
            tenant_id=tenant_id, run_id=integration_run_id
        )
        if run is None:
            _deny(
                error_code="integration_not_found",
                reason="Integration Run 不存在",
                plan_id=plan_id,
                source=source,
                detail={"integration_run_id": integration_run_id},
            )

    if run is not None and plan is not None:
        if run.plan_id and run.plan_id != plan.id:
            _deny(
                error_code="plan_run_mismatch",
                reason="Integration Run 与 Plan 不一致",
                plan_id=plan.id,
                source=source,
                detail={
                    "integration_run_id": run.id,
                    "run_plan_id": run.plan_id,
                },
            )
        if run.project_id is not None and plan.project_id != run.project_id:
            _deny(
                error_code="project_mismatch",
                reason="Decision/Plan 的 Project 与 Integration 目标 Project 不一致",
                plan_id=plan.id,
                source=source,
                detail={
                    "plan_project_id": plan.project_id,
                    "run_project_id": run.project_id,
                    "integration_run_id": run.id,
                },
            )

    target_repo = (repository or (run.repository if run else None) or "").strip() or None
    if run is not None and repository and run.repository:
        if repository.strip() != run.repository.strip():
            _deny(
                error_code="repository_mismatch",
                reason="请求仓库与 Integration Run 仓库不一致（禁止参数改写目标）",
                plan_id=plan.id if plan else plan_id,
                source=source,
                detail={
                    "requested_repository": repository,
                    "run_repository": run.repository,
                    "integration_run_id": run.id,
                },
            )

    if target_repo:
        binding = store.get_repository_binding(
            tenant_id=tenant_id, full_name=target_repo
        )
        if binding is None or not binding.enabled:
            _deny(
                error_code="repository_mismatch",
                reason="目标仓库未绑定或未启用",
                plan_id=plan.id if plan else plan_id,
                source=source,
                detail={
                    "requested_repository": target_repo,
                    "integration_run_id": integration_run_id,
                },
            )
        project_id = None
        if plan is not None:
            project_id = plan.project_id
        elif run is not None:
            project_id = run.project_id
        if (
            project_id is not None
            and binding.project_id is not None
            and int(binding.project_id) != int(project_id)
        ):
            _deny(
                error_code="repository_project_mismatch",
                reason="目标仓库绑定的 Project 与 Plan/Integration Project 不一致",
                plan_id=plan.id if plan else plan_id,
                source=source,
                detail={
                    "requested_repository": target_repo,
                    "repo_project_id": binding.project_id,
                    "plan_project_id": project_id,
                    "integration_run_id": integration_run_id,
                },
            )


def _deny(
    *,
    error_code: str,
    reason: str,
    plan_id: str | None,
    source: str,
    detail: dict[str, Any] | None = None,
) -> None:
    verdict = ExecutionPolicyVerdict(
        outcome="DENY",
        reason=reason,
        error_code=error_code,
        plan_id=plan_id,
        source=source,  # type: ignore[arg-type]
        detail=detail or {},
    )
    raise ExecutionPolicyDenied(verdict)


def _audit(
    store: PlatformStore,
    *,
    tenant_id: int,
    actor_user_id: int | None,
    action: str,
    operation: str,
    verdict: ExecutionPolicyVerdict,
    integration_run_id: str | None,
    patch_id: str | None,
    delivery_id: str | None,
    result: str,
) -> None:
    detail: dict[str, Any] = {
        "operation": operation,
        "result": result,
        "outcome": verdict.outcome,
        "reason": verdict.reason,
        "error_code": verdict.error_code,
        "plan_id": verdict.plan_id,
        "decision_id": verdict.decision_id,
        "policy_decision": verdict.policy_decision,
        "integration_run_id": integration_run_id,
        "patch_id": patch_id,
        "delivery_id": delivery_id,
    }
    if verdict.detail:
        detail["isolation"] = verdict.detail
    record_audit(
        store,
        tenant_id=tenant_id,
        user_id=actor_user_id,
        action=action,
        resource_type="integration_patch" if patch_id else "delivery",
        resource_id=patch_id or delivery_id or integration_run_id,
        detail=detail,
    )
