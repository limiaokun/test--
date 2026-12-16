#!/usr/bin/env python3
"""Print non-secret diagnostics for the locally installed Codex CLI.

Run on the machine where Codex is logged in:
    uv run python scripts/diagnose_local_codex.py

It never reads or prints auth.json, API keys or tokens. Config values whose
names look secret are masked before printing.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

_SECRET_LINE = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|credential)\s*="
)
_SECRET_VALUE = re.compile(
    r"(?i)(sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{12,}|"
    r"[A-Za-z0-9_-]{32,})"
)


def _run(args: list[str], timeout: int = 30) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            args,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, f"{type(exc).__name__}: {exc}"
    return completed.returncode, (completed.stdout or completed.stderr or "").strip()


def _mask(text: str) -> str:
    lines = []
    for line in text.splitlines():
        if _SECRET_LINE.search(line):
            key = line.split("=", 1)[0].strip()
            lines.append(f"{key} = <redacted>")
        else:
            lines.append(_SECRET_VALUE.sub("<redacted>", line))
    return "\n".join(lines)


def _print_config() -> None:
    home = os.environ.get("CODEX_HOME")
    root = Path(home) if home else Path.home() / ".codex"
    config = root / "config.toml"
    print(f"CODEX_HOME: {root}")
    print(f"config.toml: {'present' if config.is_file() else 'missing'}")
    if not config.is_file():
        return
    print("--- config.toml (secrets masked) ---")
    print(_mask(config.read_text(encoding="utf-8", errors="replace")))


def main() -> int:
    exe = shutil.which("codex")
    if not exe:
        print("FAIL: codex not found on PATH")
        return 2
    print(f"codex: {exe}")
    code, version = _run([exe, "--version"], timeout=15)
    print(f"version ({code}): {version}")
    code, status = _run([exe, "login", "status"], timeout=15)
    print(f"login status ({code}): {status}")
    code, doctor = _run([exe, "doctor"], timeout=30)
    print(f"doctor exit: {code}")
    print(_mask(doctor)[:6000])
    _print_config()
    code, raw = _run([exe, "debug", "models"], timeout=30)
    print(f"debug models exit: {code}")
    try:
        rows = json.loads(raw).get("models", [])
    except json.JSONDecodeError:
        print("debug models returned non-JSON output")
        return 0
    visible = [
        row
        for row in rows
        if isinstance(row, dict) and row.get("visibility") == "list"
    ]
    visible.sort(key=lambda row: int(row.get("priority") or 1000))
    print("visible models:")
    for row in visible:
        print(
            f"  {row.get('slug')}  priority={row.get('priority')}  "
            f"api={row.get('supported_in_api')}"
        )
    if visible:
        print(f"auto would pick: {visible[0].get('slug')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
