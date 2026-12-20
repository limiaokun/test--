"""REL-040: fresh-install / packaging smoke acceptance.

Usage:
  python scripts/accept_install.py
  python scripts/accept_install.py --base-url http://127.0.0.1:8788
  python scripts/accept_install.py --json
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@dataclass
class CheckResult:
    id: str
    ok: bool
    detail: str


def _check_files() -> list[CheckResult]:
    required = [
        "LICENSE",
        "README.md",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "COMMERCIAL.md",
        "CHANGELOG.md",
        "docker-compose.yml",
        "Dockerfile",
        "deploy/INSTALL.md",
        "deploy/INIT.md",
        "deploy/COMPOSE.md",
        "deploy/UPGRADE.md",
        "deploy/LOGGING.md",
        "deploy/backup.sh",
        "deploy/restore.sh",
        "deploy/upgrade.sh",
        "deploy/compose-up.sh",
        "scripts/accept_release.py",
        "scripts/pack_release.py",
        "deploy/env.production.example",
        "deploy/compose.env.example",
        "docs/GITHUB_APP_SETUP.md",
        "docs/PROVIDER_SETUP.md",
        "docs/SKILLS_GUIDE.md",
        "docs/WORKFLOW_GUIDE.md",
        "examples/README.md",
        "examples/bot-config/issue-fix-bot.yml",
        "examples/demo-checklist.md",
    ]
    out: list[CheckResult] = []
    for rel in required:
        path = ROOT / rel
        out.append(
            CheckResult(
                id=f"file:{rel}",
                ok=path.is_file(),
                detail="present" if path.is_file() else "missing",
            )
        )
    return out


def _check_fresh_db() -> list[CheckResult]:
    import gc
    import shutil

    from issue_fix_bot.platform.config import load_platform_settings
    from issue_fix_bot.platform.db import PlatformDB
    from issue_fix_bot.platform.migrate import (
        HEAD_REVISION,
        backup_database,
        migration_status,
        upgrade_database,
    )
    from issue_fix_bot.platform.setup_check import collect_setup_status
    from issue_fix_bot.platform.store import PlatformStore

    out: list[CheckResult] = []
    tmp_path = Path(tempfile.mkdtemp(prefix="ifb-accept-"))
    try:
        db_path = tmp_path / "platform.sqlite3"
        result = upgrade_database(db_path, do_backup=False)
        out.append(
            CheckResult(
                id="fresh_db.migrate",
                ok=bool(result.get("ok")),
                detail=(
                    f"applied={result.get('applied_now')} "
                    f"current={result.get('after', {}).get('current')}"
                ),
            )
        )
        status = migration_status(db_path)
        out.append(
            CheckResult(
                id="fresh_db.head",
                ok=status.up_to_date and status.current == HEAD_REVISION,
                detail=f"current={status.current} head={status.head}",
            )
        )
        backup = backup_database(db_path, backup_dir=tmp_path / "backups")
        out.append(
            CheckResult(
                id="fresh_db.backup",
                ok=backup.is_file() and backup.stat().st_size > 0,
                detail=str(backup),
            )
        )
        env = {
            "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
            "ISSUE_FIX_BOT_PLATFORM_DB": str(db_path),
            "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
            "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "accept-client",
            "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "accept-secret",
            "ISSUE_FIX_BOT_SESSION_SECRET": "accept-session-secret-long",
        }
        settings = load_platform_settings(repo_root=tmp_path, env=env)
        store = PlatformStore(PlatformDB(db_path))
        setup = collect_setup_status(
            settings=settings,
            store=store,
            env=env,
            repo_root=ROOT,
            check_redis=False,
        )
        out.append(
            CheckResult(
                id="fresh_db.setup_ready",
                ok=setup.ready,
                detail=(
                    f"bootstrap_needed={setup.bootstrap_needed} errors="
                    f"{[c.id for c in setup.checks if not c.ok and c.level == 'error']}"
                ),
            )
        )
        out.append(
            CheckResult(
                id="fresh_db.bootstrap_open",
                ok=setup.bootstrap_needed and setup.user_count == 0,
                detail=f"user_count={setup.user_count}",
            )
        )
        del store
        del settings
        gc.collect()
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)
    return out


def _check_examples() -> list[CheckResult]:
    import yaml

    from issue_fix_bot.platform.workflow_manager import validate_workflow_schema

    out: list[CheckResult] = []
    bot_path = ROOT / "examples" / "bot-config" / "issue-fix-bot.yml"
    try:
        bot = yaml.safe_load(bot_path.read_text(encoding="utf-8"))
        out.append(
            CheckResult(
                id="examples.bot_config",
                ok=bool(bot and bot.get("model") and bot.get("allowed_paths")),
                detail=f"model={bot.get('model')}",
            )
        )
    except Exception as exc:  # noqa: BLE001
        out.append(CheckResult(id="examples.bot_config", ok=False, detail=str(exc)))

    schema_path = ROOT / "examples" / "workflow" / "minimal-schema.json"
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        validated = validate_workflow_schema(schema)
        out.append(
            CheckResult(
                id="examples.workflow_schema",
                ok=len(validated["nodes"]) >= 4,
                detail=f"nodes={len(validated['nodes'])}",
            )
        )
    except Exception as exc:  # noqa: BLE001
        out.append(CheckResult(id="examples.workflow_schema", ok=False, detail=str(exc)))
    return out


def _http_json(url: str, timeout: float = 10.0) -> tuple[int, dict | str]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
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
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc)


def _check_live(base_url: str) -> list[CheckResult]:
    base = base_url.rstrip("/")
    out: list[CheckResult] = []
    code, body = _http_json(f"{base}/health")
    ok = code == 200 and isinstance(body, dict) and bool(body.get("ok"))
    out.append(
        CheckResult(
            id="live.health",
            ok=ok,
            detail=f"status={code} body={body if isinstance(body, dict) else body[:200]}",
        )
    )
    code, body = _http_json(f"{base}/ready")
    ok = (
        code == 200
        and isinstance(body, dict)
        and body.get("status")
        in {
            "ready",
            "degraded",
        }
    )
    out.append(
        CheckResult(
            id="live.ready",
            ok=ok,
            detail=(
                f"status={code} "
                f"payload_status={body.get('status') if isinstance(body, dict) else body}"
            ),
        )
    )
    code, body = _http_json(f"{base}/api/setup/status")
    ok = code == 200 and isinstance(body, dict) and "checks" in body
    out.append(
        CheckResult(
            id="live.setup_status",
            ok=ok,
            detail=f"status={code} ready={body.get('ready') if isinstance(body, dict) else None}",
        )
    )
    return out


def run(base_url: str | None = None) -> list[CheckResult]:
    checks: list[CheckResult] = []
    checks.extend(_check_files())
    checks.extend(_check_examples())
    checks.extend(_check_fresh_db())
    if base_url:
        checks.extend(_check_live(base_url))
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="REL-040 install smoke acceptance")
    parser.add_argument(
        "--base-url",
        default=None,
        help="optional live console base URL (e.g. http://127.0.0.1:8788)",
    )
    parser.add_argument("--json", action="store_true", help="print JSON report")
    args = parser.parse_args(argv)

    checks = run(base_url=args.base_url)
    failed = [c for c in checks if not c.ok]
    report = {
        "ok": not failed,
        "passed": len(checks) - len(failed),
        "failed": len(failed),
        "checks": [asdict(c) for c in checks],
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for c in checks:
            mark = "PASS" if c.ok else "FAIL"
            print(f"[{mark}] {c.id}: {c.detail}")
        print(
            f"\nsummary: passed={report['passed']} failed={report['failed']} "
            f"ok={'yes' if report['ok'] else 'no'}"
        )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
