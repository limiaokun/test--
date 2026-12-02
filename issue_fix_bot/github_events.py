from typing import Literal

from issue_fix_bot.models import IssueCommentEvent, WorkflowRunEvent

FIX_TRIGGER = "@bot fix this"
EXPLAIN_TRIGGER = "@bot explain"
REVIEW_TRIGGER = "@bot review"
DEFAULT_TRIGGER = FIX_TRIGGER

BotMode = Literal["fix", "explain", "review"]


def detect_bot_mode(comment_body: str) -> BotMode | None:
    body = comment_body.lower()
    # Prefer fix when multiple triggers appear in the same comment.
    if FIX_TRIGGER.lower() in body:
        return "fix"
    if REVIEW_TRIGGER.lower() in body:
        return "review"
    if EXPLAIN_TRIGGER.lower() in body:
        return "explain"
    return None


def _mode_from_trigger(trigger: str) -> BotMode:
    lowered = trigger.lower()
    if lowered == REVIEW_TRIGGER.lower():
        return "review"
    if lowered == EXPLAIN_TRIGGER.lower():
        return "explain"
    return "fix"


def normalize_issue_comment_payload(payload: dict) -> dict:
    """Accept native issue_comment or repository_dispatch client_payload wrappers."""
    if not isinstance(payload, dict):
        return {}
    if payload.get("action") and payload.get("comment") and payload.get("issue"):
        return payload
    client_payload = payload.get("client_payload")
    if isinstance(client_payload, dict):
        if client_payload.get("action") and client_payload.get("comment"):
            return client_payload
        nested = client_payload.get("issue_comment")
        if isinstance(nested, dict):
            return nested
    return payload


def parse_issue_comment_event(
    payload: dict, trigger: str | None = None
) -> IssueCommentEvent | None:
    payload = normalize_issue_comment_payload(payload)
    if payload.get("action") != "created":
        return None

    issue = payload.get("issue") or {}
    is_pull_request = bool(issue.get("pull_request"))

    comment = payload.get("comment") or {}
    commenter = comment.get("user") or {}
    if commenter.get("type") == "Bot":
        return None

    comment_body = comment.get("body") or ""
    if trigger is None:
        mode = detect_bot_mode(comment_body)
    else:
        if trigger.lower() not in comment_body.lower():
            return None
        mode = _mode_from_trigger(trigger)
    if mode is None:
        return None

    # Review only runs on PR comments; fix/explain only run on Issue comments.
    if is_pull_request and mode != "review":
        return None
    if not is_pull_request and mode == "review":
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
    actor = (
        ((workflow_run.get("actor") or {}).get("login"))
        or ((payload.get("sender") or {}).get("login"))
        or "unknown"
    )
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
