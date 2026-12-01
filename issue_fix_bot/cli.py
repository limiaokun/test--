import argparse
import html
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from issue_fix_bot import __version__
from issue_fix_bot.github_client import GitHubClient
from issue_fix_bot.models import AgentResult, RunContext, TestResult
from issue_fix_bot.prepare import DEFAULT_TRIGGER, prepare_run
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


def _failure_message(result: AgentResult) -> str:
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


def _publish(args: argparse.Namespace) -> int:
    context = RunContext.model_validate_json(Path(args.context).read_text(encoding="utf-8"))
    result_path = Path(args.artifact_dir) / "agent-result.json"
    if result_path.exists():
        result = AgentResult.model_validate_json(result_path.read_text(encoding="utf-8"))
    else:
        result = AgentResult(
            status="failed",
            test=TestResult(status="not_run"),
            error="agent job did not produce a result artifact",
        )

    client = GitHubClient(_token())
    issue = client.get_issue(client.get_repo(context.repository), context.issue_number)
    if result.status != "success" or result.test.status == "failed":
        client.post_status(issue, _failure_message(result))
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
        client.post_status(issue, f"修复已生成，但发布 PR 失败：`{exc}`")
        return 1

    if published.status == "skipped":
        client.post_status(
            issue,
            f"检测到已有 PR，跳过重复发布：{published.pull_request_url}",
        )
    else:
        client.post_status(
            issue,
            f"修复已完成并创建 Draft PR：{published.pull_request_url}\n\n请人工审查后再合并。",
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="issue-fix-bot")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    ping_parser = subparsers.add_parser("ping", help="check that the CLI is working")
    ping_parser.set_defaults(func=_ping)

    status_parser = subparsers.add_parser("status", help="check that the CLI is healthy")
    status_parser.set_defaults(func=_status)

    prepare_parser = subparsers.add_parser("prepare", help="validate trigger and build run context")
    prepare_parser.add_argument("--event-path", default=os.getenv("GITHUB_EVENT_PATH"))
    prepare_parser.add_argument("--repo-root", default=".")
    prepare_parser.add_argument("--output", default=".issue-fix-bot/run-context.json")
    prepare_parser.add_argument("--github-output", default=os.getenv("GITHUB_OUTPUT"))
    prepare_parser.add_argument("--trigger", default=DEFAULT_TRIGGER)
    prepare_parser.add_argument("--model")
    prepare_parser.set_defaults(func=_prepare)

    agent_parser = subparsers.add_parser("agent", help="run the coding agent and tests")
    agent_parser.add_argument("--context", required=True)
    agent_parser.add_argument("--repo-root", default=".")
    agent_parser.add_argument("--output-dir", required=True)
    agent_parser.set_defaults(func=_agent)

    publish_parser = subparsers.add_parser("publish", help="publish a Draft PR")
    publish_parser.add_argument("--context", required=True)
    publish_parser.add_argument("--artifact-dir", required=True)
    publish_parser.add_argument("--repo-root", default=".")
    publish_parser.set_defaults(func=_publish)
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
