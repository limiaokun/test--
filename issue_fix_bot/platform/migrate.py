"""REL-024: tracked platform DB migrations + upgrade helpers."""

from __future__ import annotations

import shutil
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

from issue_fix_bot import __version__

# Ordered list of named revisions applied after the idempotent SCHEMA/_migrate path.
HEAD_REVISION = "20261206_b3_1a_fencing_workspace"

MigrationFn = Callable[[sqlite3.Connection], None]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _ensure_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
          id TEXT PRIMARY KEY,
          applied_at TEXT NOT NULL,
          app_version TEXT,
          notes TEXT
        )
        """
    )


def _ensure_platform_meta(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS platform_meta (
          key TEXT PRIMARY KEY,
          value TEXT NOT NULL,
          updated_at TEXT NOT NULL
        )
        """
    )


def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    _ensure_platform_meta(conn)
    now = _utc_now()
    conn.execute(
        "INSERT INTO platform_meta (key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        (key, value, now),
    )


def _migration_rel024_meta(conn: sqlite3.Connection) -> None:
    """Create platform_meta and stamp head revision for operators."""
    _ensure_platform_meta(conn)
    _set_meta(conn, "schema_revision", HEAD_REVISION)
    _set_meta(conn, "schema_head", HEAD_REVISION)


def _migration_b3_0_sandbox_foundation(conn: sqlite3.Connection) -> None:
    """B3.0: attempts/tool_ops/outbox/dispatcher/workspaces/apply_operations."""
    from issue_fix_bot.platform.b3.schema import apply_b3_0_schema

    apply_b3_0_schema(conn)
    _set_meta(conn, "schema_revision", "20261205_b3_0_sandbox_foundation")
    _set_meta(conn, "schema_head", HEAD_REVISION)


def _migration_b3_1a_fencing_workspace(conn: sqlite3.Connection) -> None:
    """B3.1a: fencing columns, workspace writer fields, artifact triple."""
    from issue_fix_bot.platform.b3.schema_b31a import apply_b3_1a_schema

    apply_b3_1a_schema(conn)
    _set_meta(conn, "schema_revision", HEAD_REVISION)
    _set_meta(conn, "schema_head", HEAD_REVISION)


NAMED_MIGRATIONS: list[tuple[str, str, MigrationFn]] = [
    (
        "20260404_rel024_meta",
        "platform_meta + schema_revision tracking (REL-024)",
        _migration_rel024_meta,
    ),
    (
        "20261205_b3_0_sandbox_foundation",
        "B3.0 Docker Sandbox foundation schema (no real Docker tools)",
        _migration_b3_0_sandbox_foundation,
    ),
    (
        "20261206_b3_1a_fencing_workspace",
        "B3.1a fencing / workspace writer / artifact triple columns",
        _migration_b3_1a_fencing_workspace,
    ),
]


@dataclass(frozen=True)
class MigrationStatus:
    head: str
    applied: list[str]
    pending: list[str]
    current: str | None
    db_path: str

    @property
    def up_to_date(self) -> bool:
        return len(self.pending) == 0


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone()
    return row is not None


def list_applied(conn: sqlite3.Connection) -> list[str]:
    if not _table_exists(conn, "schema_migrations"):
        return []
    rows = conn.execute(
        "SELECT id FROM schema_migrations ORDER BY applied_at ASC, id ASC"
    ).fetchall()
    return [str(r[0] if not hasattr(r, "keys") else r["id"]) for r in rows]


def migration_status(db_path: Path) -> MigrationStatus:
    path = Path(db_path)
    expected = ["inline_schema_v1", *[mid for mid, _, _ in NAMED_MIGRATIONS]]
    if not path.is_file():
        return MigrationStatus(
            head=HEAD_REVISION,
            applied=[],
            pending=list(expected),
            current=None,
            db_path=str(path),
        )
    # URI form keeps status read-only (no accidental CREATE on inspect).
    uri = path.resolve().as_posix()
    conn = sqlite3.connect(f"file:{uri}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        applied = list_applied(conn)
        pending = [mid for mid in expected if mid not in applied]
        current = applied[-1] if applied else None
        return MigrationStatus(
            head=HEAD_REVISION,
            applied=applied,
            pending=pending,
            current=current,
            db_path=str(path),
        )
    finally:
        conn.close()


def _record(
    conn: sqlite3.Connection,
    migration_id: str,
    *,
    notes: str,
    app_version: str | None = None,
) -> None:
    _ensure_migrations_table(conn)
    conn.execute(
        "INSERT OR IGNORE INTO schema_migrations (id, applied_at, app_version, notes) "
        "VALUES (?, ?, ?, ?)",
        (migration_id, _utc_now(), app_version or __version__, notes),
    )


def apply_tracked_migrations(conn: sqlite3.Connection) -> list[str]:
    """Record inline schema stamp + apply any pending named migrations.

    Call after SCHEMA/_migrate has already run (idempotent).
    """
    _ensure_migrations_table(conn)
    applied_now: list[str] = []
    existing = set(list_applied(conn))
    if "inline_schema_v1" not in existing:
        _record(
            conn,
            "inline_schema_v1",
            notes="idempotent SCHEMA + PlatformDB._migrate",
        )
        applied_now.append("inline_schema_v1")
        existing.add("inline_schema_v1")

    for mid, notes, fn in NAMED_MIGRATIONS:
        if mid in existing:
            continue
        fn(conn)
        _record(conn, mid, notes=notes)
        applied_now.append(mid)
        existing.add(mid)
    return applied_now


def backup_database(db_path: Path, *, backup_dir: Path | None = None) -> Path:
    src = Path(db_path)
    if not src.is_file():
        raise FileNotFoundError(f"database not found: {src}")
    out_dir = Path(backup_dir) if backup_dir else src.parent / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dest = out_dir / f"platform-{stamp}.sqlite3"
    # Prefer SQLite backup API for consistency under readers.
    src_conn = sqlite3.connect(src, timeout=30)
    try:
        dst_conn = sqlite3.connect(dest)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()
    # Also keep a simple copy sibling marker for ops that expect .bak
    shutil.copy2(dest, out_dir / f"platform-{stamp}.sqlite3.bak")
    return dest


def _unlink_sqlite_sidecars(db_path: Path) -> None:
    """Best-effort remove WAL/SHM companions so replace/copy can succeed on Windows."""
    for suffix in ("-wal", "-shm", "-journal"):
        side = Path(str(db_path) + suffix)
        if side.exists():
            try:
                side.unlink()
            except OSError:
                pass


def restore_database(
    backup_path: Path,
    db_path: Path,
    *,
    safety_backup_dir: Path | None = None,
) -> dict:
    """REL-044: replace live SQLite with a prior backup file.

    Makes a safety copy of the current DB (if present) before overwrite.
    """
    import gc

    src = Path(backup_path)
    if not src.is_file():
        raise FileNotFoundError(f"backup not found: {src}")
    dest = Path(db_path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    safety: str | None = None
    if dest.is_file():
        safety_dir = (
            Path(safety_backup_dir)
            if safety_backup_dir
            else dest.parent / "backups"
        )
        safety = str(backup_database(dest, backup_dir=safety_dir))

    # Materialize restore into a sibling temp DB first.
    tmp = dest.with_name(dest.name + ".restore-tmp")
    if tmp.exists():
        try:
            tmp.unlink()
        except OSError:
            pass
    _unlink_sqlite_sidecars(tmp)

    src_conn = sqlite3.connect(src, timeout=30)
    try:
        dst_conn = sqlite3.connect(tmp)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()
    gc.collect()

    # Windows often denies os.replace onto a just-touched SQLite file; prefer
    # copy2 overwrite, then remove temp. Fall back to unlink+replace.
    _unlink_sqlite_sidecars(dest)
    try:
        shutil.copy2(tmp, dest)
    except OSError:
        if dest.exists():
            dest.unlink()
        tmp.replace(dest)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        _unlink_sqlite_sidecars(tmp)

    return {
        "ok": True,
        "restored_from": str(src),
        "db_path": str(dest),
        "safety_backup": safety,
        "app_version": __version__,
    }


def upgrade_database(
    db_path: Path,
    *,
    do_backup: bool = False,
    backup_dir: Path | None = None,
) -> dict:
    """Open PlatformDB (runs SCHEMA/_migrate) then apply tracked revisions."""
    from issue_fix_bot.platform.db import PlatformDB

    path = Path(db_path)
    backup_path: str | None = None
    if do_backup and path.is_file():
        backup_path = str(backup_database(path, backup_dir=backup_dir))

    before = migration_status(path)
    # PlatformDB.__init__ runs SCHEMA + _migrate + apply_tracked_migrations.
    PlatformDB(path)
    after = migration_status(path)
    newly = [mid for mid in after.applied if mid not in before.applied]
    return {
        "ok": after.up_to_date,
        "db_path": str(path),
        "backup": backup_path,
        "applied_now": newly,
        "before": {
            "current": before.current,
            "pending": before.pending,
        },
        "after": {
            "current": after.current,
            "head": after.head,
            "pending": after.pending,
            "applied": after.applied,
        },
        "app_version": __version__,
    }


def format_migration_status(status: MigrationStatus) -> str:
    lines = [
        f"db={status.db_path}",
        f"head={status.head}",
        f"current={status.current or '(none)'}",
        f"up_to_date={'yes' if status.up_to_date else 'no'}",
        f"applied={len(status.applied)} pending={len(status.pending)}",
    ]
    if status.pending:
        lines.append("pending_ids:")
        for mid in status.pending:
            lines.append(f"  - {mid}")
    if status.applied:
        lines.append("applied_ids:")
        for mid in status.applied:
            lines.append(f"  - {mid}")
    return "\n".join(lines) + "\n"
