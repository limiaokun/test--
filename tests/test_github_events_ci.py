from issue_fix_bot.github_events import parse_workflow_run_event


def workflow_payload(**overrides: object) -> dict:
    payload = {
        "action": "completed",
        "workflow_run": {
            "id": 99,
            "name": "CI",
            "conclusion": "failure",
            "event": "push",
            "head_branch": "main",
            "head_sha": "abcdef1234567890",
            "html_url": "https://example.invalid/actions/runs/99",
            "actor": {"login": "maintainer"},
        },
        "repository": {"full_name": "owner/repo", "default_branch": "main"},
        "sender": {"login": "maintainer"},
    }
    payload.update(overrides)
    return payload


def test_parses_failed_workflow_run() -> None:
    event = parse_workflow_run_event(workflow_payload())
    assert event is not None
    assert event.workflow_run_id == 99
    assert event.workflow_name == "CI"
    assert event.head_branch == "main"
    assert event.head_sha == "abcdef1234567890"
    assert event.actor == "maintainer"


def test_ignores_successful_workflow_run() -> None:
    payload = workflow_payload()
    payload["workflow_run"]["conclusion"] = "success"
    assert parse_workflow_run_event(payload) is None


def test_ignores_non_completed_action() -> None:
    payload = workflow_payload(action="requested")
    assert parse_workflow_run_event(payload) is None
