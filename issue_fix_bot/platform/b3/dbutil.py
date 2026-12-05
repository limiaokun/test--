"""SQLite helpers for B3.1a fencing (BEGIN IMMEDIATE)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from issue_fix_bot.platform.db import PlatformDB


@contextmanager
def immediate_transaction(db: PlatformDB | Path | str) -> Iterator[sqlite3.Connection]:
    """Open a connection and take an immediate write lock for the whole critical section.

    Callers must not nest SELECT-check then separate INSERT outside this block.
    """
    if isinstance(db, PlatformDB):
        path = db.path
    else:
        path = Path(db)
    conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
