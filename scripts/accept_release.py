"""REL-041～045: release readiness + backup/restore + packaging acceptance.

Usage:
  python scripts/accept_release.py
  python scripts/accept_release.py --base-url http://127.0.0.1:8788
  python scripts/accept_release.py --json
"""

from __future__ import annotations

import argparse
import json
import re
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


def _http(url: str, *, timeout: float = 10.0, follow: bool = False) -> tuple[int, dict | str, dict]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    opener = urllib.request.build_opener(
        urllib.request.HTTPRedirectHandler() if follow else _NoRedirect()
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            headers = {k.lower(): v for k, v in resp.headers.items()}
            try:
                return resp.status, json.loads(raw), headers
            except json.JSONDecodeError:
                return resp.status, raw, headers
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        try:
            return exc.code, json.loads(raw), headers
        except json.JSONDecodeError:
            return exc.code, raw, headers
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc), {}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def _check_rel041_docs_and_routes() -> list[CheckResult]:
    out: list[CheckResult] = []
    doc = ROOT / "docs" / "GITHUB_APP_SETUP.md"
    text = doc.read_text(encoding="utf-8") if doc.is_file() else ""
    out.append(
        CheckResult(
            id="rel041.doc",
            ok=doc.is_file() and "/api/auth/callback" in text and "OAuth" in text,
            detail="GITHUB_APP_SETUP.md present with callback" if doc.is_file() else "missing",
        )
    )
    api = (ROOT / "issue_fix_bot" / "platform" / "http_api.py").read_text(encoding="utf-8")
    for route in (
        "/api/auth/login",
        "/api/auth/callback",
        "/api/auth/me",
        "/api/repositories/bind",
    ):
        out.append(
            CheckResult(
                id=f"rel041.route{route}",
                ok=route in api,
                detail="present" if route in api else "missing",
            )
        )
    env_ex = ROOT / "deploy" / "env.production.example"
    env_text = env_ex.read_text(encoding="utf-8") if env_ex.is_file() else ""
    out.append(
        CheckResult(
            id="rel041.env_oauth",
            ok="ISSUE_FIX_BOT_OAUTH_CLIENT_ID" in env_text
            and "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET" in env_text,
            detail="env.production.example oauth keys",
        )
    )
    return out


def _check_rel042_provider() -> list[CheckResult]:
    out: list[CheckResult] = []
    doc = ROOT / "docs" / "PROVIDER_SETUP.md"
    out.append(
        CheckResult(
            id="rel042.doc",
            ok=doc.is_file(),
            detail="present" if doc.is_file() else "missing",
        )
    )
    api = (ROOT / "issue_fix_bot" / "platform" / "http_api.py").read_text(encoding="utf-8")
    out.append(
        CheckResult(
            id="rel042.route_provider",
            ok="/api/provider" in api or "provider_config" in api,
            detail="provider API wired",
        )
    )
    env_ex = ROOT / "deploy" / "env.production.example"
    env_text = env_ex.read_text(encoding="utf-8") if env_ex.is_file() else ""
    out.append(
        CheckResult(
            id="rel042.env_model",
            ok="DEEPSEEK_API_KEY" in env_text or "ISSUE_FIX_BOT_MODEL" in env_text,
            detail="model env keys in example",
        )
    )
    setup = (ROOT / "issue_fix_bot" / "platform" / "setup_check.py").read_text(
        encoding="utf-8"
    )
    out.append(
        CheckResult(
            id="rel042.setup_model_check",
            ok='id="model"' in setup or "id='model'" in setup,
            detail="setup_check reports model",
        )
    )
    return out


def _check_rel043_delivery_path() -> list[CheckResult]:
    out: list[CheckResult] = []
    checklist = ROOT / "examples" / "demo-checklist.md"
    text = checklist.read_text(encoding="utf-8") if checklist.is_file() else ""
    out.append(
        CheckResult(
            id="rel043.demo_checklist",
            ok=checklist.is_file() and "Draft PR" in text,
            detail="demo-checklist mentions Draft PR",
        )
    )
    pub = ROOT / "issue_fix_bot" / "platform" / "delivery_publisher.py"
    pub_text = pub.read_text(encoding="utf-8") if pub.is_file() else ""
    out.append(
        CheckResult(
            id="rel043.delivery_dry_run",
            ok=pub.is_file() and "dry_run" in pub_text,
            detail="delivery_publisher supports dry_run",
        )
    )
    api = (ROOT / "issue_fix_bot" / "platform" / "http_api.py").read_text(encoding="utf-8")
    out.append(
        CheckResult(
            id="rel043.route_publish",
            ok="/api/deliveries" in api and "dry_run" in api,
            detail="deliveries publish API present",
        )
    )
    bot = ROOT / "examples" / "bot-config" / "issue-fix-bot.yml"
    out.append(
        CheckResult(
            id="rel043.bot_example",
            ok=bot.is_file(),
            detail="examples/bot-config present",
        )
    )
    return out


def _check_rel044_backup_restore() -> list[CheckResult]:
    import gc
    import shutil
    import sqlite3

    from issue_fix_bot.platform.migrate import (
        backup_database,
        restore_database,
        upgrade_database,
    )

    out: list[CheckResult] = []
    restore_sh = ROOT / "deploy" / "restore.sh"
    out.append(
        CheckResult(
            id="rel044.restore_sh",
            ok=restore_sh.is_file(),
            detail="present" if restore_sh.is_file() else "missing",
        )
    )
    backup_sh = ROOT / "deploy" / "backup.sh"
    out.append(
        CheckResult(
            id="rel044.backup_sh",
            ok=backup_sh.is_file(),
            detail="present" if backup_sh.is_file() else "missing",
        )
    )

    tmp = Path(tempfile.mkdtemp(prefix="ifb-rel044-"))
    try:
        db_path = tmp / "platform.sqlite3"
        upgrade_database(db_path, do_backup=False)
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS accept_marker (id TEXT PRIMARY KEY, note TEXT)"
            )
            conn.execute(
                "INSERT INTO accept_marker(id, note) VALUES (?, ?)",
                ("rel044", "roundtrip"),
            )
            conn.commit()
        finally:
            conn.close()

        bak = backup_database(db_path, backup_dir=tmp / "backups")
        out.append(
            CheckResult(
                id="rel044.backup",
                ok=bak.is_file() and bak.stat().st_size > 0,
                detail=str(bak.name),
            )
        )

        # Corrupt / replace live content, then restore.
        conn = sqlite3.connect(db_path)
        try:
            conn.execute("DELETE FROM accept_marker")
            conn.execute(
                "INSERT INTO accept_marker(id, note) VALUES (?, ?)",
                ("rel044", "wiped"),
            )
            conn.commit()
        finally:
            conn.close()

        result = restore_database(bak, db_path, safety_backup_dir=tmp / "safety")
        out.append(
            CheckResult(
                id="rel044.restore",
                ok=bool(result.get("ok")),
                detail=f"safety={bool(result.get('safety_backup'))}",
            )
        )

        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute(
                "SELECT note FROM accept_marker WHERE id=?", ("rel044",)
            ).fetchone()
        finally:
            conn.close()
        out.append(
            CheckResult(
                id="rel044.roundtrip",
                ok=row is not None and row[0] == "roundtrip",
                detail=f"note={row[0] if row else None}",
            )
        )
        gc.collect()
    except Exception as exc:  # noqa: BLE001
        out.append(CheckResult(id="rel044.roundtrip", ok=False, detail=str(exc)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def _load_pack_release():
    import importlib.util

    path = ROOT / "scripts" / "pack_release.py"
    spec = importlib.util.spec_from_file_location("ifb_pack_release", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load pack_release.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _check_rel045_release() -> list[CheckResult]:
    import shutil
    import tarfile

    from issue_fix_bot import __version__

    out: list[CheckResult] = []
    pack_mod = None
    try:
        pack_mod = _load_pack_release()
        ver = pack_mod.read_version()
        out.append(
            CheckResult(
                id="rel045.version_sync",
                ok=ver == __version__,
                detail=f"version={ver}",
            )
        )
    except Exception as exc:  # noqa: BLE001
        out.append(CheckResult(id="rel045.version_sync", ok=False, detail=str(exc)))
        return out

    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    # Accept either Unreleased notes or an explicit version heading.
    has_changelog = bool(
        re.search(rf"\[{re.escape(ver)}\]", changelog)
        or re.search(r"\[Unreleased\]", changelog)
    )
    out.append(
        CheckResult(
            id="rel045.changelog",
            ok=has_changelog,
            detail="CHANGELOG has Unreleased or version section",
        )
    )

    pack_script = ROOT / "scripts" / "pack_release.py"
    out.append(
        CheckResult(
            id="rel045.pack_script",
            ok=pack_script.is_file(),
            detail="present" if pack_script.is_file() else "missing",
        )
    )

    tmp = Path(tempfile.mkdtemp(prefix="ifb-rel045-"))
    try:
        report = pack_mod.pack_release(out_dir=tmp)
        archive = Path(report["archive"])
        out.append(
            CheckResult(
                id="rel045.pack",
                ok=report.get("ok") and archive.is_file() and archive.stat().st_size > 0,
                detail=f"{archive.name} bytes={archive.stat().st_size if archive.is_file() else 0}",
            )
        )
        names: list[str] = []
        if archive.is_file():
            with tarfile.open(archive, "r:gz") as tar:
                names = tar.getnames()
        required_bits = ("LICENSE", "pyproject.toml", "issue_fix_bot/", "deploy/INSTALL.md")
        missing = [b for b in required_bits if not any(b in n for n in names)]
        out.append(
            CheckResult(
                id="rel045.archive_contents",
                ok=not missing,
                detail="ok" if not missing else f"missing={missing}",
            )
        )
        # Ensure secrets / env not packed.
        leaked = [
            n
            for n in names
            if n.endswith("/.env") or "/secrets/" in n.replace("\\", "/")
        ]
        out.append(
            CheckResult(
                id="rel045.no_secrets",
                ok=not leaked,
                detail="clean" if not leaked else f"leaked={leaked[:5]}",
            )
        )
    except Exception as exc:  # noqa: BLE001
        out.append(CheckResult(id="rel045.pack", ok=False, detail=str(exc)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def _check_live(base_url: str) -> list[CheckResult]:
    base = base_url.rstrip("/")
    out: list[CheckResult] = []

    code, body, _ = _http(f"{base}/api/auth/me")
    out.append(
        CheckResult(
            id="live.auth_me",
            ok=code == 200 and isinstance(body, dict),
            detail=f"status={code}",
        )
    )

    code, body, headers = _http(f"{base}/api/auth/login")
    # Configured → 302 to GitHub; unconfigured → 503 oauth_not_configured.
    ok_login = code in {302, 303, 307, 308} or (
        code == 503
        and isinstance(body, dict)
        and body.get("error") == "oauth_not_configured"
    )
    loc = headers.get("location", "")
    out.append(
        CheckResult(
            id="live.auth_login",
            ok=ok_login,
            detail=f"status={code} location={loc[:80] if loc else (body if isinstance(body, dict) else body)}",
        )
    )

    code, body, _ = _http(f"{base}/api/setup/status")
    checks = body.get("checks") if isinstance(body, dict) else None
    ids = {c.get("id") for c in checks} if isinstance(checks, list) else set()
    out.append(
        CheckResult(
            id="live.setup_oauth_model",
            ok=code == 200 and ("oauth" in ids or "model" in ids),
            detail=f"status={code} check_ids={sorted(ids) if ids else None}",
        )
    )

    code, body, _ = _http(f"{base}/health")
    ver = body.get("version") if isinstance(body, dict) else None
    out.append(
        CheckResult(
            id="live.health_version",
            ok=code == 200 and bool(ver),
            detail=f"status={code} version={ver}",
        )
    )
    return out


def run(base_url: str | None = None) -> list[CheckResult]:
    checks: list[CheckResult] = []
    checks.extend(_check_rel041_docs_and_routes())
    checks.extend(_check_rel042_provider())
    checks.extend(_check_rel043_delivery_path())
    checks.extend(_check_rel044_backup_restore())
    checks.extend(_check_rel045_release())
    if base_url:
        checks.extend(_check_live(base_url))
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="REL-041～045 release readiness acceptance"
    )
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--json", action="store_true")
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
