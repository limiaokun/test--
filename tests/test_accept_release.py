"""REL-041～045: release readiness acceptance."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_accept_release_offline_passes() -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "accept_release.py")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    assert proc.returncode == 0, out
    assert "rel044.roundtrip" in out
    assert "rel045.pack" in out
    assert "ok=yes" in out


def test_restore_sh_and_pack_release_exist() -> None:
    assert (ROOT / "deploy" / "restore.sh").is_file()
    assert (ROOT / "scripts" / "pack_release.py").is_file()
    assert (ROOT / "scripts" / "accept_release.py").is_file()


def test_db_restore_roundtrip(tmp_path: Path) -> None:
    import sqlite3

    from issue_fix_bot.platform.migrate import (
        backup_database,
        restore_database,
        upgrade_database,
    )

    db = tmp_path / "platform.sqlite3"
    upgrade_database(db, do_backup=False)
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE IF NOT EXISTS t (id TEXT PRIMARY KEY, v TEXT)")
    conn.execute("INSERT INTO t(id, v) VALUES ('a', 'keep')")
    conn.commit()
    conn.close()

    bak = backup_database(db, backup_dir=tmp_path / "bak")
    conn = sqlite3.connect(db)
    conn.execute("UPDATE t SET v='gone'")
    conn.commit()
    conn.close()

    restore_database(bak, db, safety_backup_dir=tmp_path / "safety")
    conn = sqlite3.connect(db)
    row = conn.execute("SELECT v FROM t WHERE id='a'").fetchone()
    conn.close()
    assert row == ("keep",)
