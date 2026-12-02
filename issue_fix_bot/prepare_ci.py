import json
import os
from pathlib import Path

from issue_fix_bot.cost import summarize_daily_cost
from issue_fix_bot.fleet import load_effective_bot_config
from issue_fix_bot.github_client import BOT_COMMENT_MARKER, GitHubClient
from issue_fix_bot.github_events import parse_workflow_run_event
from issue_fix_bot.model_routing import resolve_model_candidates
from issue_fix_bot.models import RunContext
from issue_fix_bot.naming import branch_for_ci


class PrepareCiError(RuntimeError):
    pass


def _write_outputs(path: Path | None, values: dict[str, str]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(f"{key}={value.replace(chr(10), ' ')}\n")


def _truncate(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[:limit] + "\n...[truncated]"


def prepare_ci_run(
    *,
    event_path: Path,
    repo_root: Path,
    output_path: Path,
    github_output: Path | None,
    token: str,
    model_override: str | None = None,
) -> int:
    payload = json.loads(event_path.read_text(encoding="utf-8"))
    event = parse_workflow_run_event(payload)
    if event is None:
        _write_outputs(github_output, {"should_run": "false", "mode": "ci_fix"})
        print("workflow_run event does not require a CI fix run")
        return 0

    client = GitHubClient(token)
    repo = client.get_repo(event.repository)

    try:
        effective = load_effective_bot_config(repo_root, repository=event.repository)
    except Exception as exc:
        _write_outputs(github_output, {"should_run": "false", "mode": "ci_fix"})
        raise PrepareCiError(f"invalid bot config: {exc}") from exc

    if not effective.enabled:
        reason = effective.disabled_reason or "disabled by fleet config"
        _write_outputs(github_output, {"should_run": "false", "mode": "ci_fix"})
        print(f"repository disabled by fleet: {reason}")
        return 0

    config = effective.config

    if not config.ci_fix_enabled:
        _write_outputs(github_output, {"should_run": "false", "mode": "ci_fix"})
        print("CI fix is disabled in bot config")
        return 0

    if event.workflow_name != config.ci_fix_workflow_name:
        _write_outputs(github_output, {"should_run": "false", "mode": "ci_fix"})
        print(f"ignoring workflow {event.workflow_name!r}")
        return 0

    if event.head_branch.startswith("bot/"):
        _write_outputs(github_output, {"should_run": "false", "mode": "ci_fix"})
        print(f"ignoring bot branch {event.head_branch}")
        return 0

    allowed_branches = set(config.ci_fix_branches)
    if event.head_branch not in allowed_branches:
        _write_outputs(github_output, {"should_run": "false", "mode": "ci_fix"})
        print(f"ignoring branch {event.head_branch}; allowed={sorted(allowed_branches)}")
        return 0

    branch = branch_for_ci(event.head_sha)
    existing_pr = client.get_open_pr_for_branch(repo, branch, event.default_branch)
    if existing_pr is not None:
        _write_outputs(github_output, {"should_run": "false", "mode": "ci_fix"})
        print(f"open CI fix PR already exists: {existing_pr.html_url}")
        return 0

    if config.daily_cost_limit is not None:
        ledger_texts = client.list_cost_ledger_comments(repo)
        daily = summarize_daily_cost(ledger_texts, daily_limit=config.daily_cost_limit)
        if daily.total_usd >= config.daily_cost_limit:
            _write_outputs(github_output, {"should_run": "false", "mode": "ci_fix"})
            print(f"daily cost quota exceeded: {daily.total_usd:.4f}/{config.daily_cost_limit:.4f}")
            return 0

    failed_logs = client.get_failed_job_logs(
        repo,
        event.workflow_run_id,
        limit=config.max_ci_log_chars,
    )
    if not failed_logs:
        failed_logs = "_Failed job logs were unavailable._"

    marker = f"{BOT_COMMENT_MARKER}:ci-fix:{event.head_sha}"
    issue_body = (
        f"{marker}\n"
        f"Automated CI failure tracking issue.\n\n"
        f"- Workflow: `{event.workflow_name}`\n"
        f"- Run: {event.workflow_run_url or event.workflow_run_id}\n"
        f"- Branch: `{event.head_branch}`\n"
        f"- SHA: `{event.head_sha}`\n"
        f"- Actor: `@{event.actor}`\n\n"
        f"## Failed job logs\n\n"
        f"{failed_logs}\n"
    )
    try:
        issue = client.create_issue(
            repo,
            title=f"CI failed on {event.head_branch} ({event.head_sha[:7]})",
            body=_truncate(issue_body, config.max_comment_chars),
            labels=["ci-fix"],
        )
    except Exception:
        # Label may not exist yet in the target repository.
        issue = client.create_issue(
            repo,
            title=f"CI failed on {event.head_branch} ({event.head_sha[:7]})",
            body=_truncate(issue_body, config.max_comment_chars),
        )

    model_candidates = resolve_model_candidates(config, "ci_fix", override=model_override)
    model_name = model_candidates[0]
    bot_run_url = None
    if os.getenv("GITHUB_RUN_ID"):
        bot_run_url = (
            f"{os.getenv('GITHUB_SERVER_URL', 'https://github.com')}/"
            f"{event.repository}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
        )

    context = RunContext(
        repository=event.repository,
        issue_number=issue.number,
        issue_title=issue.title,
        issue_body=_truncate(issue.body or issue_body, config.max_comment_chars),
        issue_comments=[],
        base_branch=event.default_branch,
        base_sha=event.head_sha,
        triggered_by=event.actor,
        trigger_comment_id=0,
        model_name=model_name,
        model_candidates=model_candidates,
        mode="ci_fix",
        branch_name=branch,
        run_url=bot_run_url,
        ci_run_id=event.workflow_run_id,
        ci_run_url=event.workflow_run_url or None,
        config=config,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(context.model_dump_json(indent=2), encoding="utf-8")

    run_link = f"\n\n修复运行：{bot_run_url}" if bot_run_url else ""
    client.post_status(
        issue,
        "已受理 CI 失败自动修复。"
        "Agent 将基于失败日志修改代码并运行测试，成功后创建 Draft PR。"
        f"请勿重复触发。{run_link}",
    )
    _write_outputs(
        github_output,
        {
            "should_run": "true",
            "base_sha": event.head_sha,
            "model_name": model_name,
            "issue_number": str(issue.number),
            "mode": "ci_fix",
            "branch_name": branch,
        },
    )
    print(f"prepared ci_fix for issue #{issue.number} at {event.head_sha}")
    return 0
