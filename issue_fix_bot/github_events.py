from typing import Literal

from issue_fix_bot.models import IssueCommentEvent, WorkflowRunEvent

FIX_TRIGGER = "@bot fix this"
EXPLAIN_TRIGGER = "@bot explain"
DEFAULT_TRIGGER = FIX_TRIGGER

BotMode = Literal["fix", "explain"]


def detect_bot_mode(comment_body: str) -> BotMode | None:
    body = comment_body.lower()
    # Prefer fix when both triggers appear in the same comment.
    if FIX_TRIGGER.lower() in body:
        return "fix"
    if EXPLAIN_TRIGGER.lower() in body:
        return "explain"
    return None


def parse_issue_comment_event(
    payload: dict, trigger: str | None = None
) -> IssueCommentEvent | None:
    if payload.get("action") != "created":
        return None

    issue = payload.get("issue") or {}
    if issue.get("pull_request"):
        return None

    comment = payload.get("comment") or {}
    commenter = comment.get("user") or {}
    if commenter.get("type") == "Bot":
        return None

    comment_body = comment.get("body") or ""
    if trigger is None:
        mode = detect_bot_mode(comment_body)
        if mode is None:
            return None
    else:
        if trigger.lower() not in comment_body.lower():
            return None
        mode = "explain" if trigger.lower() == EXPLAIN_TRIGGER.lower() else "fix"

    repository = payload.get("repository") or {}
    return IssueCommentEvent(
        repository=repository["full_name"],
        issue_number=issue["number"],
        issue_title=issue.get("title") or "",
        issue_body=issue.get("body") or "",
        comment_body=comment_body,
        comment_id=comment["id"],
        commenter=commenter["login"],
        commenter_type=commenter.get("type") or "Unknown",
        base_branch=repository.get("default_branch") or "main",
        mode=mode,
    )


def parse_workflow_run_event(payload: dict) -> WorkflowRunEvent | None:
    if payload.get("action") != "completed":
        return None

    workflow_run = payload.get("workflow_run") or {}
    conclusion = (workflow_run.get("conclusion") or "").lower()
    if conclusion != "failure":
        return None

    repository = payload.get("repository") or {}
    actor = ((workflow_run.get("actor") or {}).get("login")) or (
        (payload.get("sender") or {}).get("login")
    ) or "unknown"
    head_sha = workflow_run.get("head_sha") or ""
    head_branch = workflow_run.get("head_branch") or ""
    if not head_sha or not head_branch:
        return None

    return WorkflowRunEvent(
        repository=repository["full_name"],
        workflow_name=workflow_run.get("name") or "",
        workflow_run_id=int(workflow_run["id"]),
        workflow_run_url=workflow_run.get("html_url") or "",
        conclusion=conclusion,
        event_name=workflow_run.get("event") or "",
        head_branch=head_branch,
        head_sha=head_sha,
        default_branch=repository.get("default_branch") or "main",
        actor=actor,
    )
