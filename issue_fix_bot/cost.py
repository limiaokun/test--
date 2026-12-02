from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

COST_ENTRY_PREFIX = "<!-- issue-fix-bot:cost-entry"
COST_LEDGER_TITLE = "[issue-fix-bot] cost ledger"
COST_LEDGER_MARKER = "<!-- issue-fix-bot:cost-ledger -->"

_ENTRY_RE = re.compile(
    r"<!-- issue-fix-bot:cost-entry\s+(\{.*?\})\s*-->",
    re.DOTALL,
)


class CostInfo(BaseModel):
    cost_usd: float = 0.0
    cost_limit: float | None = None
    daily_cost_limit: float | None = None
    api_calls: int = 0
    model_name: str = ""
    attempted_models: list[str] = Field(default_factory=list)
    mode: str = ""
    recorded_at: str | None = None


class CostEntry(BaseModel):
    ts: str
    cost_usd: float
    mode: str
    issue_number: int
    model_name: str = ""
    api_calls: int = 0
    run_url: str | None = None
    exit_status: str = ""


class DailyCostSummary(BaseModel):
    total_usd: float = 0.0
    limit_usd: float | None = None
    entry_count: int = 0
    remaining_usd: float | None = None
    entries: list[CostEntry] = Field(default_factory=list)


def format_usd(value: float) -> str:
    return f"${value:.4f}"


def format_cost_lines(cost: CostInfo | None, *, daily: DailyCostSummary | None = None) -> list[str]:
    if cost is None:
        return []
    lines = [
        f"- 本次成本：`{format_usd(cost.cost_usd)}`",
        f"- API 调用：`{cost.api_calls}`",
    ]
    if cost.model_name:
        lines.append(f"- 模型：`{cost.model_name}`")
    if len(cost.attempted_models) > 1:
        lines.append(f"- 尝试模型：`{' → '.join(cost.attempted_models)}`")
    if cost.cost_limit is not None:
        lines.append(f"- 单次上限：`{format_usd(cost.cost_limit)}`")
    if daily is not None and daily.limit_usd is not None:
        lines.append(
            f"- 今日累计：`{format_usd(daily.total_usd)}` / 上限 `{format_usd(daily.limit_usd)}`"
        )
    elif cost.daily_cost_limit is not None:
        lines.append(f"- 每日上限：`{format_usd(cost.daily_cost_limit)}`")
    return lines


def serialize_cost_entry(entry: CostEntry) -> str:
    payload = entry.model_dump(mode="json")
    return (
        f"{COST_ENTRY_PREFIX} {json.dumps(payload, ensure_ascii=True)} -->\n"
        f"Cost recorded: {format_usd(entry.cost_usd)} "
        f"(mode={entry.mode}, issue=#{entry.issue_number}, calls={entry.api_calls})"
    )


def parse_cost_entries(texts: list[str], *, since: datetime | None = None) -> list[CostEntry]:
    entries: list[CostEntry] = []
    for text in texts:
        for match in _ENTRY_RE.finditer(text or ""):
            try:
                raw: dict[str, Any] = json.loads(match.group(1))
                entry = CostEntry.model_validate(raw)
            except Exception:
                continue
            if since is not None:
                try:
                    ts = datetime.fromisoformat(entry.ts.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=UTC)
                if ts < since:
                    continue
            entries.append(entry)
    return entries


def summarize_daily_cost(
    texts: list[str],
    *,
    daily_limit: float | None,
    now: datetime | None = None,
) -> DailyCostSummary:
    current = now or datetime.now(UTC)
    since = current - timedelta(hours=24)
    entries = parse_cost_entries(texts, since=since)
    total = sum(entry.cost_usd for entry in entries)
    remaining = None if daily_limit is None else max(daily_limit - total, 0.0)
    return DailyCostSummary(
        total_usd=total,
        limit_usd=daily_limit,
        entry_count=len(entries),
        remaining_usd=remaining,
        entries=entries,
    )


def quota_exceeded_message(summary: DailyCostSummary) -> str:
    limit = summary.limit_usd if summary.limit_usd is not None else 0.0
    return (
        "已达到每日成本配额，已停止启动 Agent。\n"
        f"- 近 24 小时累计：`{format_usd(summary.total_usd)}`\n"
        f"- 每日上限：`{format_usd(limit)}`\n"
        f"- 记账条目：`{summary.entry_count}`"
    )
