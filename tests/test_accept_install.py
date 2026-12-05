"""REL-040: install smoke acceptance script."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_accept_install_offline_passes() -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "accept_install.py")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "fresh_db.migrate" in proc.stdout
    assert "fresh_db.backup" in proc.stdout
    assert "ok=yes" in proc.stdout


def test_acceptance_doc_exists() -> None:
    assert (ROOT / "deploy" / "ACCEPTANCE.md").is_file()
    assert (ROOT / "scripts" / "accept_install.py").is_file()
