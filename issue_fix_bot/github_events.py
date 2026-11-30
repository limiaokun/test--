from issue_fix_bot.models import IssueCommentEvent

DEFAULT_TRIGGER = "@bot fix this"


def parse_issue_comment_event(
    payload: dict, trigger: str = DEFAULT_TRIGGER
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
    if trigger.lower() not in comment_body.lower():
        return None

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
    )
