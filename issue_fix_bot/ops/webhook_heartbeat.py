"""File-backed webhook probe status for console / overview health."""

from __future__ import annotations

import json
import os
import socket
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from issue_fix_bot.timeutil import iso_utc, parse_iso, utc_now

DEFAULT_STALE_AFTER_SECONDS = 120


def heartbeat_path(repo_root: Path) -> Path:
    return Path(repo_root).resolve() / ".issue-fix-bot" / "webhook-heartbeat.json"


def touch_webhook_heartbeat(
    repo_root: Path,
    *,
    source: str = "webhook",
    kind: str = "delivery",
    event_name: str | None = None,
    delivery_id: str | None = None,
    repository: str | None = None,
    reason: str | None = None,
    should_dispatch: bool | None = None,
    ok: bool = True,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    path = heartbeat_path(repo_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    previous: dict[str, Any] = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                previous = loaded
        except (OSError, json.JSONDecodeError):
            previous = {}

    now = utc_now()
    payload: dict[str, Any] = {
        "updated_at": iso_utc(now),
        "pid": os.getpid(),
        "hostname": socket.gethostname(),
        "source": source,
        "kind": kind,
        "ok": bool(ok),
        "listener_started_at": previous.get("listener_started_at"),
        "last_delivery_at": previous.get("last_delivery_at"),
        "last_event": previous.get("last_event"),
        "last_delivery_id": previous.get("last_delivery_id"),
        "last_repository": previous.get("last_repository"),
        "last_reason": previous.get("last_reason"),
        "last_should_dispatch": previous.get("last_should_dispatch"),
    }
    if kind == "listener" and not payload.get("listener_started_at"):
        payload["listener_started_at"] = iso_utc(now)
    if kind == "delivery":
        payload["last_delivery_at"] = iso_utc(now)
        if event_name is not None:
            payload["last_event"] = event_name
        if delivery_id is not None:
            payload["last_delivery_id"] = delivery_id
        if repository is not None:
            payload["last_repository"] = repository
        if reason is not None:
            payload["last_reason"] = reason
        if should_dispatch is not None:
            payload["last_should_dispatch"] = bool(should_dispatch)
    if extra:
        payload.update(extra)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def record_webhook_delivery(
    repo_root: Path,
    *,
    event_name: str | None,
    delivery_id: str | None = None,
    repository: str | None = None,
    reason: str | None = None,
    should_dispatch: bool | None = None,
    source: str = "webhook",
    ok: bool = True,
) -> dict[str, Any]:
    return touch_webhook_heartbeat(
        repo_root,
        source=source,
        kind="delivery",
        event_name=event_name,
        delivery_id=delivery_id,
        repository=repository,
        reason=reason,
        should_dispatch=should_dispatch,
        ok=ok,
    )


def read_webhook_heartbeat(
    repo_root: Path,
    *,
    stale_after_seconds: int = DEFAULT_STALE_AFTER_SECONDS,
    now: datetime | None = None,
) -> dict[str, Any]:
    path = heartbeat_path(repo_root)
    stale_after = max(5, int(stale_after_seconds))
    base: dict[str, Any] = {
        "path": str(path),
        "alive": False,
        "stale": True,
        "seen": False,
        "updated_at": None,
        "age_seconds": None,
        "stale_after_seconds": stale_after,
        "pid": None,
        "hostname": None,
        "source": None,
        "kind": None,
        "ok": None,
        "listener_started_at": None,
        "last_delivery_at": None,
        "last_event": None,
        "last_delivery_id": None,
        "last_repository": None,
        "last_reason": None,
        "last_should_dispatch": None,
        "status": "missing",
    }
    if not path.is_file():
        return base
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        base["status"] = "invalid"
        return base
    if not isinstance(data, dict):
        base["status"] = "invalid"
        return base

    updated_at = parse_iso(str(data.get("updated_at") or "") or None)
    current = now or utc_now()
    age = None if updated_at is None else max(0.0, (current - updated_at).total_seconds())
    stale = updated_at is None or age is None or age > stale_after
    alive = not stale
    status = "alive" if alive else "stale"

    return {
        "path": str(path),
        "alive": alive,
        "stale": stale,
        "seen": True,
        "updated_at": iso_utc(updated_at) if updated_at else data.get("updated_at"),
        "age_seconds": None if age is None else round(age, 1),
        "stale_after_seconds": stale_after,
        "pid": data.get("pid"),
        "hostname": data.get("hostname"),
        "source": data.get("source"),
        "kind": data.get("kind"),
        "ok": data.get("ok"),
        "listener_started_at": data.get("listener_started_at"),
        "last_delivery_at": data.get("last_delivery_at"),
        "last_event": data.get("last_event"),
        "last_delivery_id": data.get("last_delivery_id"),
        "last_repository": data.get("last_repository"),
        "last_reason": data.get("last_reason"),
        "last_should_dispatch": data.get("last_should_dispatch"),
        "status": status,
    }


class WebhookHeartbeatKeeper:
    """Background listener probe while a webhook HTTP server is running."""

    def __init__(
        self,
        repo_root: Path,
        *,
        source: str = "webhook-serve",
        interval_seconds: float = 30.0,
    ) -> None:
        self.repo_root = Path(repo_root)
        self.source = source
        self.interval_seconds = max(5.0, float(interval_seconds))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        touch_webhook_heartbeat(self.repo_root, source=self.source, kind="listener")
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name="webhook-heartbeat",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            try:
                touch_webhook_heartbeat(self.repo_root, source=self.source, kind="listener")
            except Exception:  # noqa: BLE001 - probe must never kill the server
                continue
