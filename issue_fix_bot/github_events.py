from typing import Literal

from issue_fix_bot.models import IssueCommentEvent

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
