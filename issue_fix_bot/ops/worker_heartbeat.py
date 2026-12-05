"""File-backed worker heartbeat for console / overview health."""

from __future__ import annotations

import json
import os
import socket
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from issue_fix_bot.timeutil import iso_utc, parse_iso, utc_now

DEFAULT_STALE_AFTER_SECONDS = 90


def heartbeat_path(repo_root: Path) -> Path:
    return Path(repo_root).resolve() / ".issue-fix-bot" / "worker-heartbeat.json"


def touch_worker_heartbeat(
    repo_root: Path,
    *,
    source: str = "worker",
    processed: int | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    path = heartbeat_path(repo_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "updated_at": iso_utc(utc_now()),
        "pid": os.getpid(),
        "hostname": socket.gethostname(),
        "source": source,
    }
    if processed is not None:
        payload["last_processed"] = int(processed)
    if extra:
        payload.update(extra)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def read_worker_heartbeat(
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
        "last_processed": None,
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
        "last_processed": data.get("last_processed"),
        "status": status,
    }


def worker_stale_cutoff(
    *,
    stale_after_seconds: int = DEFAULT_STALE_AFTER_SECONDS,
    now: datetime | None = None,
) -> datetime:
    return (now or utc_now()) - timedelta(seconds=max(5, int(stale_after_seconds)))
