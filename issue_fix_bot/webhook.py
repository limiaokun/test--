from __future__ import annotations

import hashlib
import hmac
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from issue_fix_bot.github_events import detect_bot_mode, normalize_issue_comment_payload

WEBHOOK_DISPATCH_EVENT = "issue-fix-bot"
SIGNATURE_HEADER = "X-Hub-Signature-256"
EVENT_HEADER = "X-GitHub-Event"
DELIVERY_HEADER = "X-GitHub-Delivery"


@dataclass(frozen=True)
class WebhookDecision:
    should_dispatch: bool
    event_name: str
    delivery_id: str | None
    repository: str | None
    reason: str
    client_payload: dict[str, Any] | None = None


def load_webhook_secret(env: dict[str, str] | None = None) -> str | None:
    source = os.environ if env is None else env
    secret = (
        source.get("ISSUE_FIX_BOT_WEBHOOK_SECRET") or source.get("GITHUB_WEBHOOK_SECRET") or ""
    ).strip()
    return secret or None


def verify_signature(*, secret: str, body: bytes, signature_header: str | None) -> bool:
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    provided = signature_header.removeprefix("sha256=").strip()
    return hmac.compare_digest(expected, provided)


def decide_webhook_action(
    *,
    event_name: str,
    payload: dict[str, Any],
    delivery_id: str | None = None,
) -> WebhookDecision:
    if event_name == "ping":
        return WebhookDecision(
            should_dispatch=False,
            event_name=event_name,
            delivery_id=delivery_id,
            repository=(payload.get("repository") or {}).get("full_name"),
            reason="ping acknowledged",
        )

    if event_name != "issue_comment":
        return WebhookDecision(
            should_dispatch=False,
            event_name=event_name,
            delivery_id=delivery_id,
            repository=(payload.get("repository") or {}).get("full_name"),
            reason=f"ignored event {event_name}",
        )

    normalized = normalize_issue_comment_payload(payload)
    comment_body = ((normalized.get("comment") or {}).get("body")) or ""
    mode = detect_bot_mode(comment_body)
    repository = (normalized.get("repository") or {}).get("full_name")
    if mode is None:
        return WebhookDecision(
            should_dispatch=False,
            event_name=event_name,
            delivery_id=delivery_id,
            repository=repository,
            reason="comment does not contain a bot trigger",
        )

    # Review only on PR comments; fix/explain only on Issues — mirror prepare filters.
    is_pull_request = bool((normalized.get("issue") or {}).get("pull_request"))
    if is_pull_request and mode != "review":
        return WebhookDecision(
            should_dispatch=False,
            event_name=event_name,
            delivery_id=delivery_id,
            repository=repository,
            reason="fix/explain ignored on pull request comments",
        )
    if not is_pull_request and mode == "review":
        return WebhookDecision(
            should_dispatch=False,
            event_name=event_name,
            delivery_id=delivery_id,
            repository=repository,
            reason="review ignored on non-pull-request comments",
        )

    if (normalized.get("action") or "") != "created":
        return WebhookDecision(
            should_dispatch=False,
            event_name=event_name,
            delivery_id=delivery_id,
            repository=repository,
            reason=f"ignored action {normalized.get('action')!r}",
        )

    commenter = (normalized.get("comment") or {}).get("user") or {}
    if commenter.get("type") == "Bot":
        return WebhookDecision(
            should_dispatch=False,
            event_name=event_name,
            delivery_id=delivery_id,
            repository=repository,
            reason="ignored bot commenter",
        )

    return WebhookDecision(
        should_dispatch=True,
        event_name=event_name,
        delivery_id=delivery_id,
        repository=repository,
        reason=f"dispatch {mode}",
        client_payload=normalized,
    )


def handle_webhook_delivery(
    *,
    secret: str,
    body: bytes,
    headers: dict[str, str],
    repo_root: Path | None = None,
    probe_source: str | None = None,
) -> WebhookDecision:
    signature = _header(headers, SIGNATURE_HEADER)
    if not verify_signature(secret=secret, body=body, signature_header=signature):
        raise PermissionError("invalid webhook signature")

    event_name = (_header(headers, EVENT_HEADER) or "").strip() or "unknown"
    delivery_id = (_header(headers, DELIVERY_HEADER) or "").strip() or None
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid webhook JSON body: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("webhook payload must be a JSON object")
    decision = decide_webhook_action(
        event_name=event_name,
        payload=payload,
        delivery_id=delivery_id,
    )
    if repo_root is not None:
        try:
            from issue_fix_bot.webhook_heartbeat import record_webhook_delivery

            record_webhook_delivery(
                repo_root,
                event_name=decision.event_name,
                delivery_id=decision.delivery_id,
                repository=decision.repository,
                reason=decision.reason,
                should_dispatch=decision.should_dispatch,
                source=probe_source or "webhook",
            )
        except Exception:  # noqa: BLE001 - probe must never break webhook handling
            pass
    return decision


def _header(headers: dict[str, str], name: str) -> str | None:
    lower = {key.lower(): value for key, value in headers.items()}
    return lower.get(name.lower())


class WebhookRequestHandler(BaseHTTPRequestHandler):
    secret: str = ""
    on_decision: Callable[[WebhookDecision], None] | None = None
    repo_root: Path | None = None
    probe_source: str = "webhook-serve"

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        print(f"webhook: {self.address_string()} - {format % args}")

    def do_GET(self) -> None:  # noqa: N802
        if self.path not in {"/", "/health", "/healthz"}:
            self.send_error(404)
            return
        probe: dict[str, Any] = {"ok": True}
        if self.repo_root is not None:
            try:
                from issue_fix_bot.webhook_heartbeat import (
                    read_webhook_heartbeat,
                    touch_webhook_heartbeat,
                )

                touch_webhook_heartbeat(
                    self.repo_root,
                    source=self.probe_source,
                    kind="listener",
                )
                probe["webhook"] = read_webhook_heartbeat(self.repo_root)
            except Exception as exc:  # noqa: BLE001
                probe["webhook_error"] = str(exc)
        body = (json.dumps(probe) + "\n").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        if self.path not in {"/", "/webhook", "/github/webhook"}:
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length") or "0")
        body = self.rfile.read(length) if length > 0 else b""
        headers = {key: value for key, value in self.headers.items()}
        try:
            decision = handle_webhook_delivery(
                secret=self.secret,
                body=body,
                headers=headers,
                repo_root=self.repo_root,
                probe_source=self.probe_source,
            )
        except PermissionError:
            self.send_error(401, "invalid signature")
            return
        except ValueError as exc:
            self.send_error(400, str(exc))
            return

        if self.on_decision is not None:
            try:
                self.on_decision(decision)
            except Exception as exc:
                self.log_message("dispatch failed: %s", exc)
                self.send_error(500, "dispatch failed")
                return

        response = {
            "ok": True,
            "should_dispatch": decision.should_dispatch,
            "reason": decision.reason,
            "repository": decision.repository,
            "delivery_id": decision.delivery_id,
        }
        payload = (json.dumps(response) + "\n").encode("utf-8")
        self.send_response(202 if decision.should_dispatch else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def serve_webhook(
    *,
    host: str,
    port: int,
    secret: str,
    on_decision: Callable[[WebhookDecision], None] | None = None,
    repo_root: Path | None = None,
    probe_source: str = "webhook-serve",
    heartbeat_interval_seconds: float = 30.0,
) -> ThreadingHTTPServer:
    class BoundHandler(WebhookRequestHandler):
        pass

    BoundHandler.secret = secret
    BoundHandler.on_decision = on_decision
    BoundHandler.repo_root = Path(repo_root).resolve() if repo_root is not None else None
    BoundHandler.probe_source = probe_source
    server = ThreadingHTTPServer((host, port), BoundHandler)
    if BoundHandler.repo_root is not None:
        from issue_fix_bot.webhook_heartbeat import WebhookHeartbeatKeeper

        keeper = WebhookHeartbeatKeeper(
            BoundHandler.repo_root,
            source=probe_source,
            interval_seconds=heartbeat_interval_seconds,
        )
        keeper.start()
        server.webhook_heartbeat_keeper = keeper  # type: ignore[attr-defined]
    return server
