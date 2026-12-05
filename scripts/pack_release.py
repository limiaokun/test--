"""REL-045: build a versioned source release tarball (no secrets / caches).

Usage:
  python scripts/pack_release.py
  python scripts/pack_release.py --out dist
  python scripts/pack_release.py --json
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SKIP_DIR_NAMES = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    ".issue-fix-bot",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".agents",
    ".cursor",
    "dist",
    "backups",
    "secrets",
}
SKIP_FILE_SUFFIXES = {".pyc", ".pyo"}
SKIP_FILE_NAMES = {".env", "issue-fix-bot-deploy.tgz"}


def read_version() -> str:
    from issue_fix_bot import __version__

    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', pyproject)
    if not m:
        raise RuntimeError("version not found in pyproject.toml")
    py_ver = m.group(1)
    if py_ver != __version__:
        raise RuntimeError(
            f"version mismatch: __init__={__version__} pyproject={py_ver}"
        )
    return __version__


def _should_skip(path: Path, root: Path) -> bool:
    rel = path.relative_to(root)
    parts = rel.parts
    if any(p in SKIP_DIR_NAMES for p in parts[:-1]):
        return True
    if path.is_dir() and path.name in SKIP_DIR_NAMES:
        return True
    if path.is_file():
        if path.name in SKIP_FILE_NAMES or path.suffix in SKIP_FILE_SUFFIXES:
            return True
        if path.name.endswith(".sqlite3") or path.name.endswith(".sqlite3.bak"):
            return True
    return False


def pack_release(*, out_dir: Path) -> dict:
    version = read_version()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    archive_name = f"issue-fix-bot-{version}.tgz"
    archive_path = out_dir / archive_name

    with tempfile.TemporaryDirectory(prefix="ifb-release-") as tmp:
        staging = Path(tmp) / f"issue-fix-bot-{version}"
        staging.mkdir(parents=True)
        file_count = 0
        for src in ROOT.rglob("*"):
            if _should_skip(src, ROOT):
                continue
            if not src.is_file():
                continue
            rel = src.relative_to(ROOT)
            dest = staging / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            file_count += 1

        if archive_path.exists():
            archive_path.unlink()
        with tarfile.open(archive_path, "w:gz") as tar:
            tar.add(staging, arcname=staging.name)

    return {
        "ok": True,
        "version": version,
        "archive": str(archive_path),
        "size_bytes": archive_path.stat().st_size,
        "files": file_count,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="REL-045 pack versioned release tarball")
    parser.add_argument(
        "--out",
        default=str(ROOT / "dist"),
        help="output directory (default: dist/)",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = pack_release(out_dir=Path(args.out))
    except Exception as exc:  # noqa: BLE001
        report = {"ok": False, "error": str(exc)}
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"Packed {report['archive']} "
            f"(v{report['version']}, {report['files']} files, "
            f"{report['size_bytes']} bytes)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
