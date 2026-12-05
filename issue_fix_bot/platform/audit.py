"""Best-effort audit logging for platform mutating actions."""

from __future__ import annotations

from typing import Any

from issue_fix_bot.platform.correlation import get_correlation_id
from issue_fix_bot.platform.store import PlatformStore


def record_audit(
    store: PlatformStore,
    *,
    tenant_id: int,
    action: str,
    user_id: int | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    detail: dict[str, Any] | None = None,
    correlation_id: str | None = None,
) -> None:
    corr = correlation_id or get_correlation_id()
    merged = dict(detail or {})
    if corr and "correlation_id" not in merged:
        merged["correlation_id"] = corr
    try:
        store.insert_audit_log(
            tenant_id=tenant_id,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            detail=merged or None,
            correlation_id=corr,
        )
    except Exception as exc:  # noqa: BLE001 - never break request path
        print(f"warning: audit log failed: {type(exc).__name__}: {exc}")


def audit_to_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "user_id": row.user_id,
        "actor_login": getattr(row, "actor_login", None),
        "action": row.action,
        "resource_type": row.resource_type,
        "resource_id": row.resource_id,
        "correlation_id": getattr(row, "correlation_id", None),
        "detail": row.detail,
        "created_at": row.created_at,
    }
