"""Tenant overview: task counts, recent failures, artifact-based cost rollups."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from issue_fix_bot.platform.artifacts import read_artifact_bytes
from issue_fix_bot.platform.store import PlatformStore, TaskRow
from issue_fix_bot.platform.tasks import task_to_dict

_FAILED = frozenset({"failed", "dead"})


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _cost_from_payload(data: dict[str, Any]) -> tuple[float | None, str | None, int | None]:
    cost = data.get("cost")
    if isinstance(cost, dict):
        usd = cost.get("cost_usd")
        model = cost.get("model_name")
        calls = cost.get("api_calls")
        try:
            usd_f = float(usd) if usd is not None else None
        except (TypeError, ValueError):
            usd_f = None
        model_s = str(model) if isinstance(model, str) and model.strip() else None
        try:
            calls_i = int(calls) if calls is not None else None
        except (TypeError, ValueError):
            calls_i = None
        if usd_f is not None:
            return usd_f, model_s, calls_i
    # bare cost-report.json shape
    if "cost_usd" in data:
        try:
            usd_f = float(data.get("cost_usd") or 0)
        except (TypeError, ValueError):
            return None, None, None
        model = data.get("model_name")
        model_s = str(model) if isinstance(model, str) and model.strip() else None
        try:
            calls_i = int(data["api_calls"]) if data.get("api_calls") is not None else None
        except (TypeError, ValueError):
            calls_i = None
        return usd_f, model_s, calls_i
    return None, None, None


def extract_task_cost(
    store: PlatformStore,
    *,
    task_id: str,
    repo_root: Path | None = None,
) -> dict[str, Any] | None:
    for kind in ("cost_report", "agent_result"):
        art = store.get_task_artifact(task_id=task_id, kind=kind)
        if art is None:
            continue
        raw = read_artifact_bytes(store, art, repo_root=repo_root)
        if raw is None:
            continue
        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        usd, model, calls = _cost_from_payload(data)
        if usd is None:
            continue
        return {"cost_usd": usd, "model_name": model, "api_calls": calls}
    return None


def _bump(bucket: dict[str, float], key: str, amount: float) -> None:
    bucket[key] = bucket.get(key, 0.0) + amount


def _sorted_rows(bucket: dict[str, float], *, key_name: str) -> list[dict[str, Any]]:
    rows = [{key_name: k, "cost_usd": round(v, 6)} for k, v in bucket.items()]
    rows.sort(key=lambda r: (-float(r["cost_usd"]), str(r[key_name])))
    return rows


def build_overview(
    store: PlatformStore,
    *,
    tenant_id: int,
    repo_root: Path | None = None,
    task_scan_limit: int = 500,
) -> dict[str, Any]:
    now = _utc_now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=today_start.weekday())
    month_start = today_start.replace(day=1)

    repos = store.list_repositories(tenant_id)
    enabled = sum(1 for r in repos if r.enabled)
    by_status = store.count_tasks_by_status(tenant_id=tenant_id)
    total = sum(by_status.values())
    pending = sum(by_status.get(s, 0) for s in ("pending", "queued"))
    running = by_status.get("running", 0)
    succeeded = by_status.get("succeeded", 0)
    failed = sum(by_status.get(s, 0) for s in _FAILED)
    cancelled = by_status.get("cancelled", 0)

    recent = store.list_tasks(tenant_id=tenant_id, limit=12)
    recent_errors = [
        t
        for t in store.list_tasks(tenant_id=tenant_id, limit=80)
        if t.status in _FAILED or (t.last_error and t.status != "succeeded")
    ][:8]

    scan = store.list_tasks(tenant_id=tenant_id, limit=task_scan_limit)
    today_usd = 0.0
    week_usd = 0.0
    month_usd = 0.0
    with_cost = 0
    by_repo_today: dict[str, float] = {}
    by_repo_total: dict[str, float] = {}
    by_mode: dict[str, float] = {}
    by_model: dict[str, float] = {}

    for task in scan:
        cost = extract_task_cost(store, task_id=task.id, repo_root=repo_root)
        if cost is None:
            continue
        usd = float(cost["cost_usd"])
        with_cost += 1
        ts = _parse_ts(task.updated_at) or _parse_ts(task.created_at)
        repo = task.repository or "unknown"
        mode = (task.mode or "unknown").lower()
        model = cost.get("model_name") or "unknown"
        _bump(by_repo_total, repo, usd)
        _bump(by_mode, mode, usd)
        _bump(by_model, str(model), usd)
        if ts is None:
            continue
        if ts >= month_start:
            month_usd += usd
        if ts >= week_start:
            week_usd += usd
        if ts >= today_start:
            today_usd += usd
            _bump(by_repo_today, repo, usd)

    provider = store.get_provider_config(tenant_id)
    daily_limit = provider.daily_cost_limit if provider else None
    over = daily_limit is not None and today_usd >= float(daily_limit)

    by_repository = []
    for name in sorted(set(by_repo_total) | set(by_repo_today)):
        by_repository.append(
            {
                "repository": name,
                "today_usd": round(by_repo_today.get(name, 0.0), 6),
                "total_usd": round(by_repo_total.get(name, 0.0), 6),
            }
        )
    by_repository.sort(
        key=lambda r: (-float(r["today_usd"]), -float(r["total_usd"]), r["repository"])
    )

    def _task_brief(task: TaskRow) -> dict[str, Any]:
        row = task_to_dict(task)
        return {
            "id": row["id"],
            "repository": row["repository"],
            "issue_number": row["issue_number"],
            "issue_title": row["issue_title"],
            "mode": row["mode"],
            "status": row["status"],
            "last_error": row["last_error"],
            "reason": row["reason"],
            "updated_at": row["updated_at"],
            "created_at": row["created_at"],
        }

    return {
        "generated_at": now.isoformat().replace("+00:00", "Z"),
        "repositories": {
            "bound": len(repos),
            "enabled": enabled,
        },
        "tasks": {
            "total": total,
            "pending": pending,
            "running": running,
            "succeeded": succeeded,
            "failed": failed,
            "cancelled": cancelled,
            "by_status": by_status,
            "recent": [_task_brief(t) for t in recent],
            "recent_errors": [_task_brief(t) for t in recent_errors],
        },
        "costs": {
            "today_usd": round(today_usd, 6),
            "week_usd": round(week_usd, 6),
            "month_usd": round(month_usd, 6),
            "task_count_with_cost": with_cost,
            "scanned_tasks": len(scan),
            "daily_cost_limit": daily_limit,
            "over_daily_limit": over,
            "by_repository": by_repository,
            "by_mode": _sorted_rows(by_mode, key_name="mode"),
            "by_model": _sorted_rows(by_model, key_name="model"),
            "source": "platform_task_artifacts",
            "note": "仅汇总已索引产物中的成本；未同步产物的任务不计入。",
        },
        "health": {
            "platform_db": True,
            "has_enabled_repos": enabled > 0,
            "active_tasks": pending + running,
            "worker": _worker_health(repo_root),
            "sandbox": _sandbox_health(repo_root),
            "webhook": _webhook_health(repo_root),
        },
    }


def _worker_health(repo_root: Path | None) -> dict[str, Any]:
    from issue_fix_bot.worker_heartbeat import read_worker_heartbeat

    if repo_root is None:
        return {
            "alive": False,
            "stale": True,
            "seen": False,
            "status": "unknown",
            "updated_at": None,
        }
    return read_worker_heartbeat(repo_root)


def _sandbox_health(repo_root: Path | None) -> dict[str, Any]:
    if repo_root is None:
        return {"docker_available": False, "active_leases": 0}
    try:
        from issue_fix_bot.sandbox_lease import sandbox_health

        return sandbox_health(repo_root)
    except Exception as exc:  # noqa: BLE001
        return {"docker_available": False, "active_leases": 0, "error": str(exc)}


def _webhook_health(repo_root: Path | None) -> dict[str, Any]:
    from issue_fix_bot.webhook_heartbeat import read_webhook_heartbeat

    if repo_root is None:
        return {
            "alive": False,
            "stale": True,
            "seen": False,
            "status": "unknown",
            "updated_at": None,
            "last_delivery_at": None,
            "last_event": None,
        }
    return read_webhook_heartbeat(repo_root)
