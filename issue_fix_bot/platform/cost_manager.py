"""P9 COST: usage ledger, aggregation, and hard budget gate."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from issue_fix_bot.platform.correlation import get_correlation_id
from issue_fix_bot.platform.overview import extract_task_cost
from issue_fix_bot.platform.store import PlatformStore, UsageRecordRow


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    reason: str
    today_usd: float
    daily_limit: float | None
    remaining_usd: float | None
    hard_stop: bool = False


def record_usage(
    store: PlatformStore,
    *,
    tenant_id: int,
    cost_usd: float,
    api_calls: int | None = None,
    model_name: str | None = None,
    mode: str | None = None,
    repository: str | None = None,
    task_id: str | None = None,
    attempt_id: int | None = None,
    agent_execution_id: str | None = None,
    agent_instance_id: str | None = None,
    project_id: int | None = None,
    correlation_id: str | None = None,
    source: str = "manual",
    detail: dict[str, Any] | None = None,
) -> UsageRecordRow:
    return store.insert_usage_record(
        tenant_id=tenant_id,
        cost_usd=float(cost_usd),
        api_calls=api_calls,
        model_name=model_name,
        mode=mode,
        repository=repository,
        task_id=task_id,
        attempt_id=attempt_id,
        agent_execution_id=agent_execution_id,
        agent_instance_id=agent_instance_id,
        project_id=project_id,
        correlation_id=correlation_id or get_correlation_id(),
        source=source,
        detail=detail,
    )


def record_usage_from_task_artifacts(
    store: PlatformStore,
    *,
    tenant_id: int,
    task_id: str,
    attempt_id: int | None = None,
    repo_root: Path | None = None,
    agent_execution_id: str | None = None,
    agent_instance_id: str | None = None,
    correlation_id: str | None = None,
) -> UsageRecordRow | None:
    cost = extract_task_cost(store, task_id=task_id, repo_root=repo_root)
    if cost is None:
        return None
    task = store.get_task_by_id(task_id)
    return record_usage(
        store,
        tenant_id=tenant_id,
        cost_usd=float(cost["cost_usd"] or 0),
        api_calls=cost.get("api_calls"),
        model_name=cost.get("model_name"),
        mode=task.mode if task else None,
        repository=task.repository if task else None,
        task_id=task_id,
        attempt_id=attempt_id,
        agent_execution_id=agent_execution_id,
        agent_instance_id=agent_instance_id,
        correlation_id=correlation_id,
        source="artifact",
        detail={"from": "task_artifacts"},
    )


def sum_usage_usd(
    store: PlatformStore,
    *,
    tenant_id: int,
    since: datetime | None = None,
) -> float:
    return store.sum_usage_usd(tenant_id=tenant_id, since=_iso(since) if since else None)


def evaluate_budget(
    store: PlatformStore,
    *,
    tenant_id: int,
    now: datetime | None = None,
) -> BudgetDecision:
    current = now or _utc_now()
    today_start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    provider = store.get_provider_config(tenant_id)
    daily_limit = provider.daily_cost_limit if provider else None
    # Prefer ledger; fall back is still fine if empty.
    today_usd = sum_usage_usd(store, tenant_id=tenant_id, since=today_start)
    if daily_limit is None:
        return BudgetDecision(
            allowed=True,
            reason="no_daily_limit",
            today_usd=today_usd,
            daily_limit=None,
            remaining_usd=None,
            hard_stop=False,
        )
    limit = float(daily_limit)
    remaining = max(limit - today_usd, 0.0)
    if today_usd >= limit:
        return BudgetDecision(
            allowed=False,
            reason="budget_exceeded",
            today_usd=today_usd,
            daily_limit=limit,
            remaining_usd=0.0,
            hard_stop=True,
        )
    return BudgetDecision(
        allowed=True,
        reason="within_budget",
        today_usd=today_usd,
        daily_limit=limit,
        remaining_usd=remaining,
        hard_stop=False,
    )


def enforce_budget(store: PlatformStore, *, tenant_id: int) -> BudgetDecision:
    decision = evaluate_budget(store, tenant_id=tenant_id)
    if not decision.allowed:
        raise ValueError("budget_exceeded")
    return decision


def build_cost_report(
    store: PlatformStore,
    *,
    tenant_id: int,
    limit: int = 50,
) -> dict[str, Any]:
    now = _utc_now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=today_start.weekday())
    month_start = today_start.replace(day=1)
    budget = evaluate_budget(store, tenant_id=tenant_id, now=now)
    today = sum_usage_usd(store, tenant_id=tenant_id, since=today_start)
    week = sum_usage_usd(store, tenant_id=tenant_id, since=week_start)
    month = sum_usage_usd(store, tenant_id=tenant_id, since=month_start)
    recent = store.list_usage_records(tenant_id=tenant_id, limit=limit)
    by_model: dict[str, float] = {}
    by_mode: dict[str, float] = {}
    by_repo: dict[str, float] = {}
    for row in store.list_usage_records(tenant_id=tenant_id, limit=500):
        model = row.model_name or "unknown"
        mode = (row.mode or "unknown").lower()
        repo = row.repository or "unknown"
        by_model[model] = by_model.get(model, 0.0) + float(row.cost_usd)
        by_mode[mode] = by_mode.get(mode, 0.0) + float(row.cost_usd)
        by_repo[repo] = by_repo.get(repo, 0.0) + float(row.cost_usd)

    def _sorted(bucket: dict[str, float], key_name: str) -> list[dict[str, Any]]:
        rows = [{key_name: k, "cost_usd": round(v, 6)} for k, v in bucket.items()]
        rows.sort(key=lambda r: (-float(r["cost_usd"]), str(r[key_name])))
        return rows

    return {
        "generated_at": _iso(now),
        "today_usd": round(today, 6),
        "week_usd": round(week, 6),
        "month_usd": round(month, 6),
        "daily_cost_limit": budget.daily_limit,
        "remaining_usd": budget.remaining_usd,
        "over_daily_limit": not budget.allowed,
        "hard_stop": budget.hard_stop,
        "budget_reason": budget.reason,
        "by_model": _sorted(by_model, "model"),
        "by_mode": _sorted(by_mode, "mode"),
        "by_repository": [
            {"repository": k, "total_usd": round(v, 6)}
            for k, v in sorted(by_repo.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "recent": [usage_to_dict(r) for r in recent],
        "source": "usage_records",
        "note": "台账来自执行产物与本地 sandbox 归集；超日限额时阻止新的 Agent Execution。",
    }


def usage_to_dict(row: UsageRecordRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "recorded_at": row.recorded_at,
        "cost_usd": row.cost_usd,
        "api_calls": row.api_calls,
        "model_name": row.model_name,
        "mode": row.mode,
        "repository": row.repository,
        "task_id": row.task_id,
        "attempt_id": row.attempt_id,
        "agent_execution_id": row.agent_execution_id,
        "agent_instance_id": row.agent_instance_id,
        "project_id": row.project_id,
        "correlation_id": row.correlation_id,
        "source": row.source,
        "detail": row.detail,
    }


def new_usage_id() -> str:
    return f"usage_{secrets.token_hex(8)}"
