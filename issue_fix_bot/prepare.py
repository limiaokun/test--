import json
import os
from pathlib import Path

from issue_fix_bot.cost import quota_exceeded_message, summarize_daily_cost
from issue_fix_bot.fleet import load_effective_bot_config
from issue_fix_bot.github_client import BOT_COMMENT_MARKER, GitHubClient
from issue_fix_bot.github_events import parse_issue_comment_event
from issue_fix_bot.model_routing import resolve_model_candidates
from issue_fix_bot.models import RunContext
from issue_fix_bot.naming import branch_for_issue
from issue_fix_bot.permissions import has_write_permission


class PrepareError(RuntimeError):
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


def prepare_run(
    *,
    event_path: Path,
    repo_root: Path,
    output_path: Path,
    github_output: Path | None,
    token: str,
    trigger: str | None = None,
    model_override: str | None = None,
) -> int:
    payload = json.loads(event_path.read_text(encoding="utf-8"))
    event = parse_issue_comment_event(payload, trigger=trigger)
    if event is None:
        _write_outputs(github_output, {"should_run": "false"})
        print("event does not require a bot run")
        return 0

    # Platform may stamp model prefs onto repository_dispatch client_payload.
    platform_blob = payload.get("client_payload")
    if not isinstance(platform_blob, dict):
        platform_blob = payload if isinstance(payload, dict) else {}
    if model_override is None:
        stamped = platform_blob.get("model")
        if isinstance(stamped, str) and stamped.strip():
            model_override = stamped.strip()

    client = GitHubClient(token)
    repo = client.get_repo(event.repository)
    issue = client.get_issue(repo, event.issue_number)

    permission = client.get_permission(repo, event.commenter)
    if not has_write_permission(permission):
        client.post_status(
            issue,
            f"@{event.commenter} 只有具备仓库写权限的维护者可以触发机器人。",
        )
        _write_outputs(github_output, {"should_run": "false", "mode": event.mode})
        print("commenter does not have write permission")
        return 0

    trigger_marker = f"{BOT_COMMENT_MARKER}:trigger:{event.comment_id}"
    if client.has_trigger_marker(issue, event.comment_id):
        _write_outputs(github_output, {"should_run": "false", "mode": event.mode})
        print(f"trigger comment {event.comment_id} already accepted")
        return 0

    try:
        effective = load_effective_bot_config(repo_root, repository=event.repository)
    except Exception as exc:
        client.post_status(issue, f"机器人配置无效，已停止运行：`{exc}`")
        _write_outputs(github_output, {"should_run": "false", "mode": event.mode})
        raise PrepareError(f"invalid bot config: {exc}") from exc

    if not effective.enabled:
        reason = effective.disabled_reason or "disabled by fleet config"
        client.post_status(issue, f"此仓库的机器人已被 fleet 配置停用：{reason}")
        _write_outputs(github_output, {"should_run": "false", "mode": event.mode})
        print(f"repository disabled by fleet: {reason}")
        return 0

    config = effective.config
    # Merge optional platform-stamped routing / limits from client_payload.
    updates: dict = {}
    fb = platform_blob.get("fallback_models")
    if isinstance(fb, list) and fb:
        updates["fallback_models"] = [str(x).strip() for x in fb if str(x).strip()]
    mm = platform_blob.get("mode_models")
    if isinstance(mm, dict) and mm:
        from issue_fix_bot.config import ModeModels

        updates["mode_models"] = ModeModels.model_validate(
            {**config.mode_models.model_dump(), **mm}
        )
    for key in ("cost_limit", "daily_cost_limit", "max_steps", "timeout_seconds"):
        if key in platform_blob and platform_blob[key] is not None:
            updates[key] = platform_blob[key]
    if updates:
        config = config.model_copy(update=updates)

    if config.daily_cost_limit is not None:
        ledger_texts = client.list_cost_ledger_comments(repo)
        daily = summarize_daily_cost(ledger_texts, daily_limit=config.daily_cost_limit)
        if daily.total_usd >= config.daily_cost_limit:
            client.post_status(issue, quota_exceeded_message(daily))
            _write_outputs(github_output, {"should_run": "false", "mode": event.mode})
            print("daily cost quota exceeded")
            return 0

    if event.mode == "fix":
        branch = branch_for_issue(event.issue_number)
        existing_pr = client.get_open_pr_for_branch(repo, branch, event.base_branch)
        if existing_pr is not None:
            client.post_status(
                issue,
                f"Issue #{event.issue_number} 已有进行中的修复 PR：{existing_pr.html_url}",
            )
            _write_outputs(github_output, {"should_run": "false", "mode": event.mode})
            print("an open pull request already exists for this issue")
            return 0

    review_diff: str | None = None
    review_files: list[str] = []
    if event.mode == "review":
        pull = client.get_pull(repo, event.issue_number)
        review_diff, review_files, base_sha = client.get_pull_review_bundle(
            pull,
            max_chars=config.max_comment_chars,
        )
        if not review_files and not (review_diff or "").strip():
            client.post_status(issue, f"PR #{event.issue_number} 没有可审查的改动，已跳过。")
            _write_outputs(github_output, {"should_run": "false", "mode": event.mode})
            print("pull request has no reviewable changes")
            return 0
    else:
        base_sha = client.get_base_sha(repo, event.base_branch)

    model_candidates = resolve_model_candidates(config, event.mode, override=model_override)
    model_name = model_candidates[0]
    comments = client.get_issue_comments(issue)
    run_url = None
    if os.getenv("GITHUB_RUN_ID"):
        run_url = (
            f"{os.getenv('GITHUB_SERVER_URL', 'https://github.com')}/"
            f"{event.repository}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
        )

    context = RunContext(
        repository=event.repository,
        issue_number=event.issue_number,
        issue_title=event.issue_title,
        issue_body=_truncate(event.issue_body, config.max_comment_chars),
        issue_comments=[_truncate(comment, config.max_comment_chars) for comment in comments],
        base_branch=event.base_branch,
        base_sha=base_sha,
        triggered_by=event.commenter,
        trigger_comment_id=event.comment_id,
        model_name=model_name,
        model_candidates=model_candidates,
        mode=event.mode,
        run_url=run_url,
        review_diff=_truncate(review_diff, config.max_comment_chars) if review_diff else None,
        review_files=review_files,
        config=config,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(context.model_dump_json(indent=2), encoding="utf-8")
    # Side-car for platform GHA artifact sync (uploaded with issue-fix-context).
    platform_task_id = platform_blob.get("platform_task_id")
    meta = {
        "platform_task_id": platform_task_id
        if isinstance(platform_task_id, str) and platform_task_id.strip()
        else None,
        "issue_number": event.issue_number,
        "repository": event.repository,
        "mode": event.mode,
    }
    (output_path.parent / "platform-meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    run_link = f"\n\n运行记录：{run_url}" if run_url else ""
    if event.mode == "explain":
        accepted = (
            f"已受理 Issue #{event.issue_number} 的只读分析请求。"
            f"Agent 将阅读代码并在评论中回复结论，不会修改仓库或创建 PR。"
            f"请勿重复触发。{run_link}"
        )
    elif event.mode == "review":
        accepted = (
            f"已受理 PR #{event.issue_number} 的只读审查请求。"
            "Agent 将阅读 diff 与代码并在评论中回复审查意见，不会修改仓库。"
            f"请勿重复触发。{run_link}"
        )
    else:
        accepted = (
            f"已受理 Issue #{event.issue_number}。"
            "Agent 将在只读作业中分析代码、实施修改并运行测试。"
            f"请勿重复触发。{run_link}"
        )
    client.post_status(issue, f"{trigger_marker}\n{accepted}")
    _write_outputs(
        github_output,
        {
            "should_run": "true",
            "base_sha": base_sha,
            "model_name": model_name,
            "issue_number": str(event.issue_number),
            "mode": event.mode,
        },
    )
    print(f"prepared {event.mode} for issue #{event.issue_number} at {base_sha}")
    return 0
