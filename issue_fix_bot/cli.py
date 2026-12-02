import argparse
import html
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

from issue_fix_bot import __version__
from issue_fix_bot.cost import CostEntry, format_cost_lines, summarize_daily_cost
from issue_fix_bot.github_client import GitHubClient
from issue_fix_bot.models import AgentResult, RunContext, TestResult
from issue_fix_bot.prepare import prepare_run
from issue_fix_bot.prepare_ci import prepare_ci_run
from issue_fix_bot.process import normalize_no_proxy_env
from issue_fix_bot.publisher import publish_changes


def _ping(_args: argparse.Namespace) -> int:
    print("pong")
    return 0


def _status(_args: argparse.Namespace) -> int:
    print("ok")
    return 0


def _token() -> str:
    token = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required")
    return token


def _prepare(args: argparse.Namespace) -> int:
    event_path = Path(args.event_path) if args.event_path else None
    if event_path is None:
        raise RuntimeError("--event-path or GITHUB_EVENT_PATH is required")
    github_output = Path(args.github_output) if args.github_output else None
    return prepare_run(
        event_path=event_path,
        repo_root=Path(args.repo_root),
        output_path=Path(args.output),
        github_output=github_output,
        token=_token(),
        trigger=args.trigger,
        model_override=args.model,
    )


def _prepare_ci(args: argparse.Namespace) -> int:
    event_path = Path(args.event_path) if args.event_path else None
    if event_path is None:
        raise RuntimeError("--event-path or GITHUB_EVENT_PATH is required")
    github_output = Path(args.github_output) if args.github_output else None
    return prepare_ci_run(
        event_path=event_path,
        repo_root=Path(args.repo_root),
        output_path=Path(args.output),
        github_output=github_output,
        token=_token(),
        model_override=args.model,
    )


def _agent(args: argparse.Namespace) -> int:
    from issue_fix_bot.agent_runner import run_agent

    context = RunContext.model_validate_json(Path(args.context).read_text(encoding="utf-8"))
    result = run_agent(
        context,
        repo_dir=Path(args.repo_root),
        output_dir=Path(args.output_dir),
    )
    print(result.model_dump_json(indent=2))
    return 0 if result.status == "success" else 1


def _failure_message(result: AgentResult, *, mode: str) -> str:
    if mode == "explain":
        lines = [
            "只读分析失败，未发布结论。",
            f"- Agent 状态：`{result.exit_status or 'unknown'}`",
        ]
    elif mode == "review":
        lines = [
            "只读审查失败，未发布审查意见。",
            f"- Agent 状态：`{result.exit_status or 'unknown'}`",
        ]
    else:
        lines = [
            "自动修复失败，未创建 PR。",
            f"- Agent 状态：`{result.exit_status or 'unknown'}`",
            f"- 测试状态：`{result.test.status}`",
        ]
    if result.error:
        lines.append(f"- 错误：{result.error}")
    if result.test.output:
        lines.extend(
            [
                "",
                "<details><summary>测试输出</summary>",
                "",
                f"<pre>{html.escape(result.test.output[-3000:])}</pre>",
                "",
                "</details>",
            ]
        )
    return "\n".join(lines)


def _load_agent_result(artifact_dir: Path) -> AgentResult:
    result_path = artifact_dir / "agent-result.json"
    if result_path.exists():
        return AgentResult.model_validate_json(result_path.read_text(encoding="utf-8"))
    return AgentResult(
        status="failed",
        test=TestResult(status="not_run"),
        error="agent job did not produce a result artifact",
    )


def _record_cost(client: GitHubClient, context: RunContext, result: AgentResult) -> None:
    if result.cost is None:
        return
    entry = CostEntry(
        ts=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        cost_usd=result.cost.cost_usd,
        mode=context.mode,
        issue_number=context.issue_number,
        model_name=result.cost.model_name or context.model_name,
        api_calls=result.cost.api_calls,
        run_url=context.run_url,
        exit_status=result.exit_status,
    )
    try:
        client.record_cost_entry(client.get_repo(context.repository), entry)
    except Exception as exc:
        print(f"warning: failed to record cost entry: {exc}", file=sys.stderr)


def _daily_summary(client: GitHubClient, context: RunContext):
    limit = context.config.daily_cost_limit
    if limit is None:
        return None
    try:
        texts = client.list_cost_ledger_comments(client.get_repo(context.repository))
    except Exception as exc:
        print(f"warning: failed to load cost ledger: {exc}", file=sys.stderr)
        return None
    return summarize_daily_cost(texts, daily_limit=limit)


def _append_cost_footer(message: str, result: AgentResult, daily) -> str:
    lines = format_cost_lines(result.cost, daily=daily)
    if not lines:
        return message
    return message.rstrip() + "\n\n## Cost\n\n" + "\n".join(lines)


def _publish(args: argparse.Namespace) -> int:
    context = RunContext.model_validate_json(Path(args.context).read_text(encoding="utf-8"))
    if context.mode not in {"fix", "ci_fix"}:
        raise RuntimeError(f"publish requires fix or ci_fix mode, got {context.mode}")

    result = _load_agent_result(Path(args.artifact_dir))
    client = GitHubClient(_token())
    repo = client.get_repo(context.repository)
    issue = client.get_issue(repo, context.issue_number)
    _record_cost(client, context, result)
    daily = _daily_summary(client, context)

    if result.status != "success" or result.test.status == "failed":
        client.post_status(
            issue,
            _append_cost_footer(_failure_message(result, mode="fix"), result, daily),
        )
        return 0

    try:
        published = publish_changes(
            context,
            result,
            repo_dir=Path(args.repo_root),
            artifact_dir=Path(args.artifact_dir),
            client=client,
        )
    except Exception as exc:
        client.post_status(
            issue,
            _append_cost_footer(f"修复已生成，但发布 PR 失败：`{exc}`", result, daily),
        )
        return 1

    if published.status == "skipped":
        message = f"检测到已有 PR，跳过重复发布：{published.pull_request_url}"
    else:
        prefix = "CI 自动修复已完成" if context.mode == "ci_fix" else "修复已完成"
        message = f"{prefix}并创建 Draft PR：{published.pull_request_url}\n\n请人工审查后再合并。"
    client.post_status(issue, _append_cost_footer(message, result, daily))
    return 0


def _reply(args: argparse.Namespace) -> int:
    context = RunContext.model_validate_json(Path(args.context).read_text(encoding="utf-8"))
    if context.mode not in {"explain", "review"}:
        raise RuntimeError(f"reply requires explain or review mode, got {context.mode}")

    result = _load_agent_result(Path(args.artifact_dir))
    client = GitHubClient(_token())
    issue = client.get_issue(client.get_repo(context.repository), context.issue_number)
    _record_cost(client, context, result)
    daily = _daily_summary(client, context)

    if result.status != "success":
        client.post_status(
            issue,
            _append_cost_footer(_failure_message(result, mode=context.mode), result, daily),
        )
        return 0

    analysis = result.submission.strip() or "（未生成分析内容）"
    if context.mode == "review":
        message = (
            "只读审查完成：\n\n"
            f"{analysis}\n\n"
            "---\n"
            "此回复由 `issue-fix-bot` 的 `@bot review` 生成，未修改仓库代码，也未批准/合并 PR。"
        )
    else:
        message = (
            "只读分析完成：\n\n"
            f"{analysis}\n\n"
            "---\n"
            "此回复由 `issue-fix-bot` 的 `@bot explain` 生成，未修改仓库代码。"
        )
    client.post_status(issue, _append_cost_footer(message, result, daily))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="issue-fix-bot")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    ping_parser = subparsers.add_parser("ping", help="check that the CLI is working")
    ping_parser.set_defaults(func=_ping)

    status_parser = subparsers.add_parser("status", help="print ok if the CLI is ready")
    status_parser.set_defaults(func=_status)

    prepare_parser = subparsers.add_parser("prepare", help="validate trigger and build run context")
    prepare_parser.add_argument("--event-path", default=os.getenv("GITHUB_EVENT_PATH"))
    prepare_parser.add_argument("--repo-root", default=".")
    prepare_parser.add_argument("--output", default=".issue-fix-bot/run-context.json")
    prepare_parser.add_argument("--github-output", default=os.getenv("GITHUB_OUTPUT"))
    prepare_parser.add_argument(
        "--trigger",
        default=None,
        help="optional single trigger override; default auto-detects fix/explain",
    )
    prepare_parser.add_argument("--model")
    prepare_parser.set_defaults(func=_prepare)

    prepare_ci_parser = subparsers.add_parser(
        "prepare-ci",
        help="validate a failed CI workflow_run and build run context",
    )
    prepare_ci_parser.add_argument("--event-path", default=os.getenv("GITHUB_EVENT_PATH"))
    prepare_ci_parser.add_argument("--repo-root", default=".")
    prepare_ci_parser.add_argument("--output", default=".issue-fix-bot/run-context.json")
    prepare_ci_parser.add_argument("--github-output", default=os.getenv("GITHUB_OUTPUT"))
    prepare_ci_parser.add_argument("--model")
    prepare_ci_parser.set_defaults(func=_prepare_ci)

    agent_parser = subparsers.add_parser("agent", help="run the coding or explain agent")
    agent_parser.add_argument("--context", required=True)
    agent_parser.add_argument("--repo-root", default=".")
    agent_parser.add_argument("--output-dir", required=True)
    agent_parser.set_defaults(func=_agent)

    publish_parser = subparsers.add_parser(
        "publish",
        help="publish a Draft PR for fix or ci_fix mode",
    )
    publish_parser.add_argument("--context", required=True)
    publish_parser.add_argument("--artifact-dir", required=True)
    publish_parser.add_argument("--repo-root", default=".")
    publish_parser.set_defaults(func=_publish)

    reply_parser = subparsers.add_parser("reply", help="post an explain-mode analysis comment")
    reply_parser.add_argument("--context", required=True)
    reply_parser.add_argument("--artifact-dir", required=True)
    reply_parser.set_defaults(func=_reply)
    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv(override=True)
    normalize_no_proxy_env()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
