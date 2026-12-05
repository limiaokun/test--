"""Sandbox session leases for local/docker agent runs."""

from __future__ import annotations

import json
import os
import socket
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from issue_fix_bot.sandbox import docker_available
from issue_fix_bot.timeutil import iso_utc, parse_iso, utc_now


def leases_dir(repo_root: Path) -> Path:
    return Path(repo_root).resolve() / ".issue-fix-bot" / "sandbox-leases"


def start_sandbox_lease(
    repo_root: Path,
    *,
    mode: str,
    task_id: str | None = None,
    lease_seconds: float = 600,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root = leases_dir(repo_root)
    root.mkdir(parents=True, exist_ok=True)
    now = utc_now()
    lease_id = str(uuid.uuid4())
    payload: dict[str, Any] = {
        "id": lease_id,
        "mode": mode,
        "task_id": task_id,
        "pid": os.getpid(),
        "hostname": socket.gethostname(),
        "started_at": iso_utc(now),
        "last_heartbeat_at": iso_utc(now),
        "lease_expires_at": iso_utc(now + timedelta(seconds=max(30.0, float(lease_seconds)))),
        "meta": meta or {},
    }
    path = root / f"{lease_id}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    payload["path"] = str(path)
    return payload


def touch_sandbox_lease(
    repo_root: Path,
    lease_id: str,
    *,
    lease_seconds: float = 600,
) -> dict[str, Any] | None:
    path = leases_dir(repo_root) / f"{lease_id}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    now = utc_now()
    data["last_heartbeat_at"] = iso_utc(now)
    data["lease_expires_at"] = iso_utc(now + timedelta(seconds=max(30.0, float(lease_seconds))))
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    data["path"] = str(path)
    return data


def release_sandbox_lease(repo_root: Path, lease_id: str) -> bool:
    path = leases_dir(repo_root) / f"{lease_id}.json"
    if not path.exists():
        return False
    try:
        path.unlink()
        return True
    except OSError:
        return False


def list_sandbox_leases(repo_root: Path) -> list[dict[str, Any]]:
    root = leases_dir(repo_root)
    if not root.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            data = dict(data)
            data["path"] = str(path)
            rows.append(data)
    return rows


def reclaim_expired_sandbox_leases(
    repo_root: Path,
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    current = now or utc_now()
    removed: list[dict[str, Any]] = []
    for row in list_sandbox_leases(repo_root):
        expires = parse_iso(str(row.get("lease_expires_at") or "") or None)
        if expires is not None and expires > current:
            continue
        lease_id = str(row.get("id") or "")
        if lease_id and release_sandbox_lease(repo_root, lease_id):
            removed.append(row)
    return removed


def sandbox_health(repo_root: Path) -> dict[str, Any]:
    reclaim_expired_sandbox_leases(repo_root)
    active = list_sandbox_leases(repo_root)
    return {
        "docker_available": docker_available(),
        "active_leases": len(active),
        "leases": [
            {
                "id": row.get("id"),
                "mode": row.get("mode"),
                "task_id": row.get("task_id"),
                "lease_expires_at": row.get("lease_expires_at"),
                "last_heartbeat_at": row.get("last_heartbeat_at"),
            }
            for row in active[:20]
        ],
    }
