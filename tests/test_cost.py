from datetime import UTC, datetime, timedelta

from issue_fix_bot.cost import (
    CostEntry,
    CostInfo,
    format_cost_lines,
    parse_cost_entries,
    quota_exceeded_message,
    serialize_cost_entry,
    summarize_daily_cost,
)


def test_serialize_and_parse_cost_entry() -> None:
    entry = CostEntry(
        ts="2026-05-01T12:00:00Z",
        cost_usd=0.1234,
        mode="fix",
        issue_number=7,
        model_name="deepseek/deepseek-flash",
        api_calls=4,
        run_url="https://example.invalid/runs/1",
        exit_status="Submitted",
    )
    text = serialize_cost_entry(entry)
    parsed = parse_cost_entries([text])
    assert len(parsed) == 1
    assert parsed[0].cost_usd == 0.1234
    assert parsed[0].issue_number == 7
    assert parsed[0].mode == "fix"


def test_summarize_daily_cost_filters_old_entries() -> None:
    now = datetime(2026, 5, 2, 12, 0, tzinfo=UTC)
    recent = CostEntry(
        ts=(now - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        cost_usd=1.5,
        mode="explain",
        issue_number=1,
    )
    old = CostEntry(
        ts=(now - timedelta(hours=30)).isoformat().replace("+00:00", "Z"),
        cost_usd=9.0,
        mode="fix",
        issue_number=2,
    )
    summary = summarize_daily_cost(
        [serialize_cost_entry(recent), serialize_cost_entry(old)],
        daily_limit=5.0,
        now=now,
    )
    assert summary.total_usd == 1.5
    assert summary.entry_count == 1
    assert summary.remaining_usd == 3.5


def test_format_cost_lines_includes_daily_summary() -> None:
    cost = CostInfo(
        cost_usd=0.25,
        cost_limit=3.0,
        api_calls=2,
        mode="fix",
        model_name="deepseek/deepseek-chat",
        attempted_models=["deepseek/deepseek-flash", "deepseek/deepseek-chat"],
    )
    lines = format_cost_lines(
        cost,
        daily=summarize_daily_cost([], daily_limit=10.0),
    )
    assert "- 本次成本：`$0.2500`" in lines
    assert "- API 调用：`2`" in lines
    assert "- 模型：`deepseek/deepseek-chat`" in lines
    assert "- 尝试模型：`deepseek/deepseek-flash → deepseek/deepseek-chat`" in lines
    assert "- 单次上限：`$3.0000`" in lines
    assert "- 今日累计：`$0.0000` / 上限 `$10.0000`" in lines


def test_quota_exceeded_message() -> None:
    summary = summarize_daily_cost(
        [
            serialize_cost_entry(
                CostEntry(
                    ts=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    cost_usd=12.0,
                    mode="fix",
                    issue_number=3,
                )
            )
        ],
        daily_limit=10.0,
    )
    message = quota_exceeded_message(summary)
    assert "每日成本配额" in message
    assert "$12.0000" in message
    assert "$10.0000" in message
