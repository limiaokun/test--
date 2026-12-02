import copy

import pytest

from issue_fix_bot.github_events import (
    EXPLAIN_TRIGGER,
    REVIEW_TRIGGER,
    detect_bot_mode,
    normalize_issue_comment_payload,
    parse_issue_comment_event,
)


def event_payload() -> dict:
    return {
        "action": "created",
        "issue": {
            "number": 42,
            "title": "Example bug",
            "body": "Something is broken",
        },
        "comment": {
            "id": 100,
            "body": "Please @BOT FIX THIS",
            "user": {"login": "maintainer", "type": "User"},
        },
        "repository": {"full_name": "owner/repo", "default_branch": "main"},
    }


def test_parses_valid_trigger_case_insensitively() -> None:
    event = parse_issue_comment_event(event_payload())
    assert event is not None
    assert event.issue_number == 42
    assert event.commenter == "maintainer"
    assert event.base_branch == "main"
    assert event.mode == "fix"


def test_parses_explain_trigger() -> None:
    payload = event_payload()
    payload["comment"]["body"] = "Can you @bot explain this?"
    event = parse_issue_comment_event(payload)
    assert event is not None
    assert event.mode == "explain"


def test_prefers_fix_when_both_triggers_present() -> None:
    assert detect_bot_mode("@bot explain and also @bot fix this") == "fix"


def test_trigger_override_limits_detection() -> None:
    payload = event_payload()
    payload["comment"]["body"] = "@bot explain"
    assert parse_issue_comment_event(payload, trigger=EXPLAIN_TRIGGER) is not None
    assert parse_issue_comment_event(payload, trigger="@bot fix this") is None


@pytest.mark.parametrize("action", ["edited", "deleted"])
def test_ignores_non_created_comments(action: str) -> None:
    payload = event_payload()
    payload["action"] = action
    assert parse_issue_comment_event(payload) is None


def test_ignores_fix_and_explain_on_pull_request_comments() -> None:
    payload = event_payload()
    payload["issue"]["pull_request"] = {"url": "https://example.invalid/pr/1"}
    assert parse_issue_comment_event(payload) is None
    payload["comment"]["body"] = "@bot explain"
    assert parse_issue_comment_event(payload) is None


def test_parses_review_trigger_on_pull_request() -> None:
    payload = event_payload()
    payload["issue"]["pull_request"] = {"url": "https://example.invalid/pr/1"}
    payload["comment"]["body"] = "Please @bot review"
    event = parse_issue_comment_event(payload)
    assert event is not None
    assert event.mode == "review"
    assert event.issue_number == 42


def test_ignores_review_trigger_on_issue() -> None:
    payload = event_payload()
    payload["comment"]["body"] = "@bot review"
    assert parse_issue_comment_event(payload) is None
    assert parse_issue_comment_event(payload, trigger=REVIEW_TRIGGER) is None


def test_prefers_review_over_explain() -> None:
    assert detect_bot_mode("@bot explain and @bot review") == "review"


def test_ignores_bot_comments() -> None:
    payload = event_payload()
    payload["comment"]["user"]["type"] = "Bot"
    assert parse_issue_comment_event(payload) is None


def test_ignores_comments_without_trigger() -> None:
    payload = copy.deepcopy(event_payload())
    payload["comment"]["body"] = "Thanks for the report"
    assert parse_issue_comment_event(payload) is None


def test_normalize_unwraps_repository_dispatch_client_payload() -> None:
    inner = event_payload()
    wrapped = {"action": "issue-fix-bot", "client_payload": inner}
    assert normalize_issue_comment_payload(wrapped) == inner
    event = parse_issue_comment_event(wrapped)
    assert event is not None
    assert event.mode == "fix"
