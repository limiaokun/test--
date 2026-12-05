"""B2: independent authorization for Patch Apply and Draft PR publish.

Reuses B1 `assert_execution_allowed` Plan/Decision checks. Does NOT treat a prior
Agent Execution ALLOW as sufficient — callers must invoke these at side-effect time.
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
    record_audit(
        store,
        tenant_id=tenant_id,
        user_id=actor_user_id,
        action=action,
        resource_type="integration_patch" if patch_id else "delivery",
        resource_id=patch_id or delivery_id or integration_run_id,
        detail=detail,
    )
