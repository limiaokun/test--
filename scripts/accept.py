"""Unified acceptance entry: basic console checks and/or reliability APIs."""

from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(override=True)

from issue_fix_bot.platform.bootstrap import create_platform  # noqa: E402
from issue_fix_bot.platform.session import build_set_cookie  # noqa: E402

BASE = "http://127.0.0.1:8788"
ROOT = Path(__file__).resolve().parents[1]


def _session_cookie() -> tuple[object, str] | tuple[None, str]:
    settings, store = create_platform(repo_root=ROOT)
    if settings is None or store is None:
        return None, "FAIL platform disabled"
    with store.db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE login = ? ORDER BY id ASC LIMIT 1",
            ("limiaokun",),
        ).fetchone()
    if row is None:
        return None, "FAIL no user limiaokun — login once in browser first"
    user_id = int(row["id"])
    tenant = store.primary_tenant_for_user(user_id)
    if tenant is None:
        return None, "FAIL no tenant"
    session = store.create_session(user_id=user_id, tenant_id=tenant.id)
    cookie = build_set_cookie(settings=settings, session_id=session.id, max_age_seconds=3600).split(
        ";", 1
    )[0]
    return cookie, ""


def _requester(cookie: str):
    def req(method: str, path: str, body: dict | None = None) -> tuple[int, dict | str]:
        data = None
        headers = {"Cookie": cookie, "Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                try:
                    return resp.status, json.loads(raw)
                except json.JSONDecodeError:
                    return resp.status, raw
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                return exc.code, json.loads(raw)
            except json.JSONDecodeError:
                return exc.code, raw

    return req


def run_basic(req) -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = []

    code, me = req("GET", "/api/auth/me")
    ok = code == 200 and isinstance(me, dict) and me.get("authenticated") is True
    login = (me.get("user") or {}).get("login") if isinstance(me, dict) else None
    checks.append(("auth/me", ok, f"status={code} login={login}"))

    code, overview = req("GET", "/api/overview")
    ok = code == 200 and isinstance(overview, dict) and "tasks" in overview
    checks.append(
        (
            "overview",
            ok,
            f"status={code} repos="
            f"{overview.get('repositories') if isinstance(overview, dict) else None}",
        )
    )

    c = overview.get("costs") if isinstance(overview, dict) else None
    ok = isinstance(c, dict) and "today_usd" in c
    checks.append(
        (
            "costs",
            ok,
            f"today={None if not c else c.get('today_usd')} "
            f"limit={None if not c else c.get('daily_cost_limit')}",
        )
    )

    for label, enabled in (("enable", True), ("disable", False), ("re-enable", True)):
        code, body = req(
            "POST",
            "/api/repositories/enable",
            {"full_name": "limiaokun/test--", "enabled": enabled},
        )
        ok = code == 200 and isinstance(body, dict) and body.get("ok") is True
        checks.append((f"{label} limiaokun/test--", ok, f"status={code}"))

    code, logs = req("GET", "/api/audit-logs?limit=20")
    entries = logs.get("logs") if isinstance(logs, dict) else None
    ok = code == 200 and isinstance(entries, list) and len(entries) >= 1
    actions = [e.get("action") for e in (entries or [])[:8]]
    actors = sorted({e.get("actor_login") for e in (entries or []) if e.get("actor_login")})
    checks.append(
        (
            "audit-logs",
            ok,
            f"count={0 if entries is None else len(entries)} actions={actions} actors={actors}",
        )
    )

    code, status = req("GET", "/api/status")
    worker = status.get("worker") if isinstance(status, dict) else None
    checks.append(
        (
            "status",
            code == 200,
            f"status={code} worker="
            f"{None if not isinstance(worker, dict) else worker.get('status')}",
        )
    )
    return checks


def run_reliability(req) -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = []

    code, status = req("GET", "/api/status")
    checks.append(("status", code == 200, f"status={code}"))
    if isinstance(status, dict):
        wh = status.get("webhook") or {}
        sb = status.get("sandbox") or {}
        q = status.get("queue") or {}
        checks.append(
            (
                "status.webhook",
                isinstance(wh, dict) and "status" in wh,
                f"status={wh.get('status') if isinstance(wh, dict) else None}",
            )
        )
        checks.append(
            (
                "status.sandbox",
                isinstance(sb, dict) and "active_leases" in sb,
                f"active_leases={sb.get('active_leases') if isinstance(sb, dict) else None} "
                f"docker={sb.get('docker_available') if isinstance(sb, dict) else None}",
            )
        )
        checks.append(
            (
                "status.queue.lease_seconds",
                isinstance(q, dict) and "lease_seconds" in q,
                f"lease_seconds={q.get('lease_seconds') if isinstance(q, dict) else None}",
            )
        )

    code, overview = req("GET", "/api/overview")
    health = overview.get("health") if isinstance(overview, dict) else None
    checks.append(
        (
            "overview.health.webhook",
            isinstance(health, dict) and isinstance(health.get("webhook"), dict),
            str((health or {}).get("webhook"))[:160],
        )
    )
    checks.append(
        (
            "overview.health.sandbox",
            isinstance(health, dict) and isinstance(health.get("sandbox"), dict),
            str((health or {}).get("sandbox"))[:160],
        )
    )

    code, body = req("POST", "/api/queue/reclaim-stale")
    checks.append(
        (
            "reclaim-stale",
            code == 200 and isinstance(body, dict) and body.get("ok") is True,
            f"status={code} body={body}",
        )
    )

    code, body = req("POST", "/api/tasks/recover-stale", {"action": "release"})
    checks.append(
        (
            "tasks.recover-stale",
            code == 200 and isinstance(body, dict) and body.get("ok") is True,
            f"status={code} body={body}",
        )
    )

    code, tasks = req("GET", "/api/tasks?limit=5")
    task_list = tasks.get("tasks") if isinstance(tasks, dict) else None
    ok_list = code == 200 and isinstance(task_list, list)
    sample = task_list[0] if ok_list and task_list else {}
    has_recovery = (not sample) or ("recovery" in sample)
    checks.append(
        (
            "tasks.list+recovery",
            ok_list and has_recovery,
            f"count={0 if task_list is None else len(task_list)} "
            f"recovery_keys={list((sample.get('recovery') or {}).keys())}",
        )
    )
    return checks


def _print_checks(title: str, checks: list[tuple[str, bool, str]]) -> int:
    print(title)
    failed = 0
    for name, passed, detail in checks:
        mark = "PASS" if passed else "FAIL"
        if not passed:
            failed += 1
        print(f"{mark}  {name}: {detail}")
    print(f"result: {'OK' if failed == 0 else f'{failed} failed'}")
    return failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Console acceptance checks")
    parser.add_argument(
        "--reliability",
        action="store_true",
        help="Run reliability API checks only",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Run both basic and reliability checks",
    )
    args = parser.parse_args(argv)

    cookie, err = _session_cookie()
    if cookie is None:
        print(err)
        return 1
    req = _requester(cookie)

    failed = 0
    if args.all:
        failed += _print_checks("=== acceptance (no CDP) ===", run_basic(req))
        failed += _print_checks("=== acceptance reliability APIs ===", run_reliability(req))
    elif args.reliability:
        failed += _print_checks("=== acceptance reliability APIs ===", run_reliability(req))
    else:
        failed += _print_checks("=== acceptance (no CDP) ===", run_basic(req))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
