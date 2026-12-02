import hashlib
import hmac
import json
from pathlib import Path

from issue_fix_bot.webhook import (
    decide_webhook_action,
    handle_webhook_delivery,
    verify_signature,
)


def _sign(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_verify_signature_accepts_valid_hmac() -> None:
    body = b'{"ok":true}'
    assert verify_signature(
        secret="s3cret",
        body=body,
        signature_header=_sign("s3cret", body),
    )


def test_verify_signature_rejects_bad_hmac() -> None:
    assert not verify_signature(
        secret="s3cret",
        body=b"{}",
        signature_header="sha256=deadbeef",
    )


def test_decide_dispatches_fix_trigger() -> None:
    payload = {
        "action": "created",
        "issue": {"number": 1, "title": "bug", "body": "x"},
        "comment": {
            "id": 9,
            "body": "@bot fix this",
            "user": {"login": "maintainer", "type": "User"},
        },
        "repository": {"full_name": "owner/repo", "default_branch": "main"},
    }
    decision = decide_webhook_action(event_name="issue_comment", payload=payload)
    assert decision.should_dispatch
    assert decision.repository == "owner/repo"
    assert decision.client_payload is not None


def test_decide_ignores_non_trigger_comment() -> None:
    payload = {
        "action": "created",
        "issue": {"number": 1, "title": "bug", "body": "x"},
        "comment": {
            "id": 9,
            "body": "just chatting",
            "user": {"login": "maintainer", "type": "User"},
        },
        "repository": {"full_name": "owner/repo", "default_branch": "main"},
    }
    decision = decide_webhook_action(event_name="issue_comment", payload=payload)
    assert not decision.should_dispatch


def test_handle_webhook_delivery_roundtrip() -> None:
    payload = {
        "action": "created",
        "issue": {
            "number": 1,
            "title": "bug",
            "body": "x",
            "pull_request": {"url": "https://example.invalid/pr/1"},
        },
        "comment": {
            "id": 9,
            "body": "@bot review",
            "user": {"login": "maintainer", "type": "User"},
        },
        "repository": {"full_name": "owner/repo", "default_branch": "main"},
    }
    body = json.dumps(payload).encode("utf-8")
    decision = handle_webhook_delivery(
        secret="s3cret",
        body=body,
        headers={
            "X-Hub-Signature-256": _sign("s3cret", body),
            "X-GitHub-Event": "issue_comment",
            "X-GitHub-Delivery": "abc",
        },
    )
    assert decision.should_dispatch
    assert decision.delivery_id == "abc"
    assert "dispatch review" in decision.reason


def test_cli_webhook_verify(tmp_path: Path) -> None:
    from issue_fix_bot import cli

    body_path = tmp_path / "body.json"
    body = b'{"hello":"world"}'
    body_path.write_bytes(body)
    result = cli.main(
        [
            "webhook",
            "verify",
            "--body",
            str(body_path),
            "--signature",
            _sign("s3cret", body),
            "--secret",
            "s3cret",
        ]
    )
    assert result == 0
