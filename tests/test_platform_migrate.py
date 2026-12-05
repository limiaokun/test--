"""REL-024: schema migration ledger + upgrade helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.migrate import (
    HEAD_REVISION,
    backup_database,
    migration_status,
    upgrade_database,
)


def test_new_db_applies_tracked_migrations(tmp_path: Path) -> None:
    db_path = tmp_path / "platform.sqlite3"
    before = migration_status(db_path)
    assert before.up_to_date is False
    assert "inline_schema_v1" in before.pending

    result = upgrade_database(db_path, do_backup=False)
    assert result["ok"] is True
    assert "inline_schema_v1" in result["applied_now"]
    assert HEAD_REVISION in result["applied_now"] or HEAD_REVISION in result["after"]["applied"]

    after = migration_status(db_path)
    assert after.up_to_date is True
    assert after.current == HEAD_REVISION
    assert after.pending == []

    # Idempotent second run
    again = upgrade_database(db_path, do_backup=False)
    assert again["applied_now"] == []
    assert again["ok"] is True


def test_legacy_db_gets_ledger_on_open(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE users (id INTEGER PRIMARY KEY, github_id INTEGER, login TEXT, "
        "name TEXT, avatar_url TEXT, created_at TEXT, updated_at TEXT)"
    )
    conn.commit()
    conn.close()

    status = migration_status(db_path)
    assert status.up_to_date is False

    PlatformDB(db_path)  # auto migrate + ledger
    status2 = migration_status(db_path)
    assert status2.up_to_date is True
    assert "inline_schema_v1" in status2.applied
    assert HEAD_REVISION in status2.applied


def test_backup_database(tmp_path: Path) -> None:
    db_path = tmp_path / "platform.sqlite3"
    PlatformDB(db_path)
    backup = backup_database(db_path, backup_dir=tmp_path / "backups")
    assert backup.is_file()
    assert backup.stat().st_size > 0


def test_upgrade_docs_exist() -> None:
    root = Path(__file__).resolve().parents[1]
    assert (root / "deploy" / "UPGRADE.md").is_file()
    assert (root / "deploy" / "upgrade.sh").is_file()
