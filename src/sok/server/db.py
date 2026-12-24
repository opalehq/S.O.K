# ===----------------------------------------------------------------------=== #
#
# This source file is part of the S.O.K open source project
#
# Copyright (c) 2026 Opale
# Licensed under the MIT License
#
# See LICENSE for license information
#
# ===----------------------------------------------------------------------=== #
"""The database of S.O.K Server: sok.db, a SQLite file next to config.json.

The schema grows by steps (MIGRATIONS); PRAGMA user_version says how many
are applied, so an older database is brought up to date when it opens.
"""

import logging
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List

logger = logging.getLogger(__name__)

# One entry per version of the schema, applied in order and never changed
# once released: a change of the schema is a new entry.
MIGRATIONS: List[str] = [
    """
    CREATE TABLE account (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        username TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        created TEXT NOT NULL
    );
    CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY,
        created TEXT NOT NULL,
        expires TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE folders (
        role TEXT NOT NULL,
        position INTEGER NOT NULL,
        path TEXT NOT NULL,
        PRIMARY KEY (role, position)
    );
    """,
    """
    CREATE TABLE scans (
        id INTEGER PRIMARY KEY,
        started TEXT NOT NULL,
        finished TEXT,
        status TEXT NOT NULL,
        error TEXT,
        missing_sources TEXT NOT NULL DEFAULT '[]'
    );
    CREATE TABLE rows (
        id INTEGER PRIMARY KEY,
        key TEXT NOT NULL UNIQUE,
        media_type TEXT NOT NULL,
        kind TEXT NOT NULL,
        title TEXT,
        files TEXT NOT NULL,
        query TEXT,
        year INTEGER,
        candidates TEXT NOT NULL DEFAULT '[]',
        selected INTEGER,
        status TEXT NOT NULL,
        destination INTEGER NOT NULL DEFAULT 0,
        details TEXT
    );
    CREATE INDEX rows_media_type ON rows (media_type);
    CREATE TABLE to_check (
        path TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        title TEXT,
        reason TEXT NOT NULL
    );
    CREATE TABLE type_choices (
        path TEXT PRIMARY KEY,
        kind TEXT NOT NULL
    );
    """,
    """
    ALTER TABLE rows ADD COLUMN errors TEXT;
    CREATE TABLE renames (
        id INTEGER PRIMARY KEY,
        media_type TEXT NOT NULL,
        started TEXT NOT NULL,
        finished TEXT,
        status TEXT NOT NULL,
        error TEXT,
        result TEXT
    );
    CREATE TABLE history (
        id TEXT PRIMARY KEY,
        position INTEGER NOT NULL,
        date TEXT NOT NULL,
        kind TEXT NOT NULL,
        media_type TEXT NOT NULL,
        operation TEXT NOT NULL
    );
    """,
    """
    ALTER TABLE scans ADD COLUMN processed INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE processed (
        path TEXT PRIMARY KEY,
        size INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        target TEXT NOT NULL,
        operation_id TEXT NOT NULL,
        date TEXT NOT NULL
    );
    """,
    """
    ALTER TABLE scans ADD COLUMN auto INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE renames ADD COLUMN auto INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE options (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """,
    """
    ALTER TABLE rows ADD COLUMN series_folder TEXT;
    ALTER TABLE rows ADD COLUMN folder_pending INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE series_folders (
        series TEXT PRIMARY KEY,
        path TEXT NOT NULL,
        date TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE tracks (
        path TEXT PRIMARY KEY,
        size INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        tracks TEXT
    );
    ALTER TABLE rows ADD COLUMN track_choices TEXT;
    ALTER TABLE rows ADD COLUMN language_pending INTEGER NOT NULL DEFAULT 0;
    """,
    """
    ALTER TABLE rows ADD COLUMN released INTEGER NOT NULL DEFAULT 0;
    """,
    """
    ALTER TABLE rows ADD COLUMN series TEXT;
    """,
    """
    ALTER TABLE rows ADD COLUMN kind_pending INTEGER NOT NULL DEFAULT 0;
    """,
    """
    ALTER TABLE rows ADD COLUMN copies TEXT;
    ALTER TABLE rows ADD COLUMN replace_old INTEGER;
    ALTER TABLE rows ADD COLUMN copies_pending INTEGER NOT NULL DEFAULT 0;
    """,
    """
    CREATE TABLE seedbox_files (
        seedbox TEXT NOT NULL,
        path TEXT NOT NULL,
        size INTEGER NOT NULL,
        mtime INTEGER NOT NULL,
        fetched INTEGER NOT NULL DEFAULT 0,
        date TEXT NOT NULL,
        PRIMARY KEY (seedbox, path)
    );
    """,
    """
    CREATE TABLE notify_queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        target TEXT NOT NULL,
        event TEXT NOT NULL,
        date TEXT NOT NULL
    );
    """,
    """
    ALTER TABLE rows ADD COLUMN copies_left INTEGER NOT NULL DEFAULT 0;
    """,
    """
    ALTER TABLE seedbox_files ADD COLUMN gone TEXT;
    """,
    # A seedbox already in service is not asked what to fetch first.
    """
    INSERT OR IGNORE INTO options (key, value)
    SELECT 'seedbox_place:main', json_object(
        'host', coalesce(json_extract(value, '$.host'), ''),
        'folder', coalesce(
            nullif(rtrim(json_extract(value, '$.remote_folder'), '/'), ''), '/'
        ),
        'answered', json('true')
    )
    FROM options
    WHERE key = 'seedbox' AND (
        json_extract(value, '$.enabled') OR EXISTS (SELECT 1 FROM seedbox_files)
    );
    """,
    """
    CREATE TABLE library_items (
        id TEXT PRIMARY KEY,
        media_type TEXT NOT NULL,
        folder TEXT,
        data TEXT NOT NULL
    );
    CREATE TABLE library_files (
        path TEXT PRIMARY KEY,
        item TEXT NOT NULL,
        place INTEGER NOT NULL,
        size INTEGER NOT NULL,
        data TEXT NOT NULL
    );
    CREATE INDEX library_files_item ON library_files (item);
    CREATE TABLE library_quality (
        path TEXT PRIMARY KEY,
        size INTEGER NOT NULL,
        mtime REAL NOT NULL,
        quality TEXT NOT NULL
    );
    """,
    # The sorted videos whose missing subtitles are still to look for.
    """
    CREATE TABLE subtitle_queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        operation_id TEXT NOT NULL,
        target TEXT NOT NULL,
        what TEXT NOT NULL
    );
    """,
    # The phones linked to the server (server/phones.py).
    """
    CREATE TABLE phones (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        token_hash TEXT NOT NULL UNIQUE,
        created TEXT NOT NULL,
        last_seen TEXT NOT NULL
    );
    """,
    # Where to notify a phone, and of what (server/push.py).
    """
    ALTER TABLE phones ADD COLUMN push TEXT;
    """,
]


class Database:
    """The SQLite file, shared by the requests of the server."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        # True when this opening created the database: a new installation.
        self.created = self.version == 0
        self._migrate()

    def _migrate(self) -> None:
        with self._lock:
            version = self._connection.execute("PRAGMA user_version").fetchone()[0]
            for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
                self._connection.executescript(
                    f"BEGIN; {script} PRAGMA user_version = {number}; COMMIT;"
                )

    @property
    def version(self) -> int:
        """The number of migrations applied."""
        with self._lock:
            return self._connection.execute("PRAGMA user_version").fetchone()[0]

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run the statements of the block together: all of them, or none."""
        with self._lock:
            with self._connection:
                yield self._connection

    def compact(self) -> bool:
        """Write the file again without what was deleted or replaced: SQLite
        leaves it there until the room is used.

        Returns:
            Whether it was done; a disk too full for it stops nothing.
        """
        with self._lock:
            try:
                self._connection.execute("VACUUM")
            except sqlite3.OperationalError as exc:
                logger.warning("The database could not be compacted: %s", exc)
                return False
        return True

    def close(self) -> None:
        with self._lock:
            self._connection.close()
