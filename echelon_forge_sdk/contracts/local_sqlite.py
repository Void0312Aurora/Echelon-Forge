"""Shared existing-file SQLite connection discipline for selected local journals.

Connection handling only: journal schemas, selection, transitions and owner
semantics remain with their respective owners. No database is created by
opening; rw is intentional so SQLite can roll back a hot journal.
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Literal


class LocalSQLiteJournalError(RuntimeError):
    """The selected path, local journal mode or durable sync level is unavailable."""


def connect_existing_local_journal(
    path: Path, *, synchronous: Literal["FULL", "EXTRA"],
) -> sqlite3.Connection:
    if type(synchronous) is not str or synchronous not in ("FULL", "EXTRA"):
        raise ValueError("exact FULL or EXTRA durability level required")
    try:
        uri = Path(path).resolve().as_uri() + "?mode=rw"
    except (OSError, RuntimeError, ValueError):
        # Path.resolve can fail before SQLite opens anything (e.g. a
        # symlink cycle). Its diagnostic can expose the selected local path.
        raise LocalSQLiteJournalError("selected local journal path unavailable") from None
    db = sqlite3.connect(uri, uri=True, timeout=0)
    try:
        if db.execute("PRAGMA journal_mode").fetchone() != ("delete",):
            raise LocalSQLiteJournalError("unsupported local journal storage mode")
        # Explicit fixed selection above; never interpolate caller SQL.
        db.execute("PRAGMA synchronous=FULL" if synchronous == "FULL" else "PRAGMA synchronous=EXTRA")
        if db.execute("PRAGMA synchronous").fetchone() != (2 if synchronous == "FULL" else 3,):
            raise LocalSQLiteJournalError("required durable SQLite sync mode unavailable")
        db.execute("PRAGMA trusted_schema=OFF")
        return db
    except BaseException:
        db.close()
        raise
