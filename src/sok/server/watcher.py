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
"""The automatic sorting of S.O.K Server: the source folders are watched,
and the new files are analyzed and renamed on their own.

When the auto_sort setting is on, the server looks at the files of the
source folders every auto_sort_minutes. It reads the folders again instead
of waiting for the events of the system, which most NAS shares and Docker
mounts do not send. A file is taken once it is finished: same size and same
date as at the check before, and not a download in progress (.part, .!qB,
.crdownload…).

When finished files are new (or changed) since the last automatic sorting,
an analysis runs, then the rows that are Ready are renamed, tab by tab, if
all their files are finished. The rows to pick, the missing ones and the
files to check wait in the tables. A row the user makes Ready later (a
match, a series folder, the languages of its tracks: rows.released) is
renamed at the next check, even with no new file; it is tried once, and a
failure leaves it on its row with why. The analyses and renames it starts are
marked "auto"; the history can undo them like the others.

A download client that says a download is finished (sort_now, by its name:
server/api/sort_now.py) does not wait for two checks, nor does what comes
from the seedbox (arrived): the files are sorted once they stay the same for SETTLE seconds, and only them. The others may
still be written: a pause of a few seconds proves nothing.
"""

import asyncio
import contextlib
import json
import logging
import os
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from sok.server.db import Database
from sok.server.events import EventBus
from sok.server.history import unchanged
from sok.server.jobs import Jobs
from sok.server.push import PhonePush
from sok.server.renames import RenameError, Renamer
from sok.server.scans import ScanError, Scans
from sok.server.settings import MEDIA_TYPES, Settings

logger = logging.getLogger(__name__)

# The endings of the files that a download client is still writing.
PARTIAL_SUFFIXES = (
    ".part",
    ".partial",
    ".!qb",
    ".!ut",
    ".crdownload",
    ".download",
    ".fret",
)

# Seconds between two looks at the clock: a change of auto_sort_minutes
# applies within this time.
TICK = 30

# Seconds the files of a download said finished must stay the same.
SETTLE = 5

# Seconds after which such a download that still changes is left to the
# checks: a move between two disks that never ends, a wrong name.
GIVE_UP = 600

# The key of the last automatic sorting in the options table.
LAST_RUN = "auto_sort_last_run"

# (size, mtime_ns) of a file.
Signature = Tuple[int, int]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def snapshot(sources: List[str]) -> Dict[str, Signature]:
    """The files of the source folders with their size and date, without
    hidden files and downloads in progress."""
    files: Dict[str, Signature] = {}
    for source in sources:
        for root, dirs, names in os.walk(source):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in names:
                if name.startswith(".") or name.lower().endswith(PARTIAL_SUFFIXES):
                    continue
                path = os.path.join(root, name)
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                files[path] = (stat.st_size, stat.st_mtime_ns)
    return files


def _plain(name: str) -> str:
    """A name to compare: macOS writes the accents in two characters."""
    return unicodedata.normalize("NFC", name)


def find_named(sources: List[str], name: str) -> List[str]:
    """The files and folders of the sources with this name, at any depth."""
    wanted = _plain(name)
    found: List[str] = []
    for source in sources:
        for root, folders, names in os.walk(source):
            folders[:] = [f for f in folders if not f.startswith(".")]
            inside = [f for f in folders if _plain(f) == wanted]
            found.extend(os.path.join(root, f) for f in inside)
            # A folder found is taken whole.
            folders[:] = [f for f in folders if f not in inside]
            found.extend(os.path.join(root, n) for n in names if _plain(n) == wanted)
    return found


def _files_of(roots: List[str]) -> Dict[str, Signature]:
    """The files of a download, a file or a folder, with their signature."""
    files = snapshot([root for root in roots if os.path.isdir(root)])
    for root in roots:
        with contextlib.suppress(OSError):
            if os.path.isfile(root):
                stat = os.stat(root)
                files[root] = (stat.st_size, stat.st_mtime_ns)
    return files


class SortingOff(Exception):
    """The automatic sorting is turned off."""


class NotFound(Exception):
    """No file or folder of this name in the source folders."""


@dataclass
class Finished:
    """A download said finished, until its files are sorted."""

    roots: List[str]
    until: float
    files: Dict[str, Signature] = field(default_factory=dict)
    # Since when its files are the same.
    since: float = 0.0


class Watcher:
    """Check the source folders and sort the new files, when auto_sort is on."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        scans: Scans,
        renamer: Renamer,
        jobs: Jobs,
        events: EventBus,
        clock: Callable[[], float] = time.monotonic,
        push: Optional[PhonePush] = None,
    ) -> None:
        self._push = push
        self._db = db
        self._settings = settings
        self._scans = scans
        self._renamer = renamer
        self._jobs = jobs
        self._events = events
        self._clock = clock
        # The files at the last check, to see which ones are finished.
        self._previous: Dict[str, Signature] = {}
        # The finished files the last automatic sorting saw.
        self._seen: Dict[str, Signature] = {}
        self._last_check: Optional[float] = None
        self._last_check_date: Optional[str] = None
        # The downloads said finished, by name, and what wakes the task.
        self._told: Dict[str, Finished] = {}
        self._wake = asyncio.Event()

    async def run(self) -> None:
        """Check the folders forever, every auto_sort_minutes (the task of
        the server)."""
        while True:
            try:
                if self._told:
                    await self._sort_told()
                if self._due():
                    await self.check()
            except Exception as exc:  # noqa: BLE001 - the watch must go on
                logger.exception("Automatic sorting failed", exc_info=exc)
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(
                    self._wake.wait(), SETTLE if self._told else TICK
                )
            self._wake.clear()

    def _due(self) -> bool:
        if not self._settings.value("auto_sort"):
            # Turned off: the next start begins again from nothing.
            self._previous = {}
            self._last_check = None
            return False
        minutes = self._settings.value("auto_sort_minutes")
        return (
            self._last_check is None or self._clock() - self._last_check >= minutes * 60
        )

    async def check(self) -> bool:
        """Look at the source folders once; sort the new finished files.

        Returns:
            Whether an automatic sorting ran.
        """
        if self._jobs.running():
            # An analysis or a rename by hand: the next tick tries again.
            return False
        self._last_check = self._clock()
        self._last_check_date = _now()
        sources = [s for s in self._settings.sources() if os.path.isdir(s)]
        current = await asyncio.to_thread(snapshot, sources)
        finished = {
            path: signature
            for path, signature in current.items()
            if self._previous.get(path) == signature
        }
        self._previous = current
        new = [
            path
            for path, signature in finished.items()
            if self._seen.get(path) != signature and not self._processed(path)
        ]
        if not new:
            released = self._released_rows(set(finished))
            if released:
                logger.info("Automatic sorting: %d rows released", len(released))
                await self._sort_released(released)
                return True
            self._publish()
            return False
        logger.info("Automatic sorting: %d new files", len(new))
        self._seen.update(finished)
        await self._sort(set(finished))
        return True

    async def sort_now(self, name: str) -> None:
        """Sort a download its client says finished, without waiting for the
        checks. Called on the loop of the server.

        Args:
            name: The name of its file or folder; of a path, the last part
                counts: the client may see the folders under other paths.

        Raises:
            SortingOff: auto_sort is off.
            NotFound: Nothing has this name in the source folders.
        """
        if not self._settings.value("auto_sort"):
            raise SortingOff
        last = PurePosixPath(name.strip().replace("\\", "/")).name
        sources = [s for s in self._settings.sources() if os.path.isdir(s)]
        roots = await asyncio.to_thread(find_named, sources, last) if last else []
        if not roots:
            raise NotFound
        self._told[last] = Finished(roots, self._clock() + GIVE_UP)
        self._wake.set()

    def arrived(self, files: List[str]) -> None:
        """Sort the files S.O.K just fetched from the seedbox, whole, without
        waiting for the checks. Called on the loop of the server."""
        if files and self._settings.value("auto_sort"):
            self._told[files[0]] = Finished(files, self._clock() + GIVE_UP)
            self._wake.set()

    async def _sort_told(self) -> None:
        """Sort the downloads said finished whose files no longer change."""
        if not self._settings.value("auto_sort"):
            self._told = {}
            return
        if self._jobs.running():
            return
        ready: Dict[str, Signature] = {}
        for name, told in list(self._told.items()):
            files = await asyncio.to_thread(_files_of, told.roots)
            now = self._clock()
            same = bool(files) and files == told.files
            if same and now - told.since >= SETTLE:
                ready.update(files)
                del self._told[name]
            elif same:
                continue  # another download woke the task: too early
            elif now >= told.until:
                logger.info("Automatic sorting: %s still changes", name)
                del self._told[name]
            else:
                told.files, told.since = files, now
        new = [
            path
            for path, signature in ready.items()
            if self._seen.get(path) != signature and not self._processed(path)
        ]
        if not new or self._jobs.running():
            # Sorted already; or a job just started: the checks take them.
            return
        logger.info("Automatic sorting: %d files said finished", len(new))
        # Not marked as seen: a row may hold other files, still on their way,
        # and the checks take it once they are all finished.
        await self._sort(set(ready))

    def _processed(self, path: str) -> bool:
        """Whether the file was renamed before and has not changed since."""
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT size, mtime_ns FROM processed WHERE path = ?", (path,)
            ).fetchone()
        return row is not None and unchanged(path, row["size"], row["mtime_ns"])

    async def _sort(self, finished: Set[str]) -> None:
        """Analyze, then rename the Ready rows whose files are all finished."""
        run: Dict[str, Any] = {
            "date": _now(),
            "scan": None,
            "renamed": 0,
            "errors": [],
        }
        before = self._waiting()
        try:
            run["scan"] = self._scans.start(auto=True)
        except ScanError as exc:
            run["errors"].append({"code": exc.code})
            self._save(run)
            return
        await self._jobs.wait()
        error = self._scans.summary()["scan"]["error"]
        if error:
            # A missing key: the rows of the other services can be Ready.
            run["errors"].append(error)
        await self._rename(run, {m: self._ready_rows(m, finished) for m in MEDIA_TYPES})
        self._save(run)
        self._tell_phones(before)

    async def _sort_released(self, released: Dict[str, List[int]]) -> None:
        """Rename the rows the user made Ready since the last check, without
        an analysis: nothing new came."""
        run: Dict[str, Any] = {
            "date": _now(),
            "scan": None,
            "renamed": 0,
            "errors": [],
        }
        before = self._waiting()
        await self._rename(run, released)
        self._save(run)
        self._tell_phones(before)

    def _waiting(self) -> Set[str]:
        """What waits for the user before a pass: seen or told already."""
        return self._push.waiting() if self._push is not None else set()

    def _tell_phones(self, before: Set[str]) -> None:
        """Tell the phones what the pass left for the user."""
        if self._push is not None:
            self._push.passed(before)

    async def _rename(self, run: Dict[str, Any], rows: Dict[str, List[int]]) -> None:
        """Rename rows, tab by tab, into the run; each row is tried once:
        its released mark goes, whatever comes of it."""
        for media_type, row_ids in rows.items():
            if not row_ids:
                continue
            self._unmark(row_ids)
            try:
                self._renamer.start(media_type, row_ids, auto=True)
            except RenameError as exc:
                run["errors"].append({"media_type": media_type, **exc.detail()})
                continue
            await self._jobs.wait()
            rename = self._renamer.current()["rename"]
            if rename["result"]:
                run["renamed"] += rename["result"]["renamed"]
            if rename["error"]:
                run["errors"].append({"media_type": media_type, **rename["error"]})

    def _released_rows(self, finished: Set[str]) -> Dict[str, List[int]]:
        """The rows released by the user, by tab, that a rename takes and
        whose files are all finished."""
        found: Dict[str, List[int]] = {}
        for media_type in MEDIA_TYPES:
            ids = self._ready_rows(media_type, finished, released=True)
            if ids:
                found[media_type] = ids
        return found

    def _unmark(self, row_ids: List[int]) -> None:
        with self._db.transaction() as conn:
            conn.executemany(
                "UPDATE rows SET released = 0 WHERE id = ?",
                [(row_id,) for row_id in row_ids],
            )

    def _ready_rows(
        self, media_type: str, finished: Set[str], released: bool = False
    ) -> List[int]:
        """The Ready rows of a tab whose files are all finished; with
        released, only those the user released."""
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT id, files FROM rows WHERE media_type = ? AND status = 'ok'"
                " AND selected IS NOT NULL AND folder_pending = 0"
                " AND language_pending = 0 AND kind_pending = 0"
                " AND copies_pending = 0"
                + (" AND released = 1" if released else "")
                + " ORDER BY id",
                (media_type,),
            ).fetchall()
        return [
            row["id"]
            for row in rows
            if all(f in finished for f in json.loads(row["files"]))
        ]

    def _save(self, run: Dict[str, Any]) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO options (key, value) VALUES (?, ?)",
                (LAST_RUN, json.dumps(run)),
            )
        self._publish()

    def _publish(self) -> None:
        self._events.publish({"type": "watch", **self.status()})

    # ------------------------------------------------------------ Reading

    def status(self) -> Dict[str, Any]:
        """Whether the sorting is on, its last check and its last run."""
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT value FROM options WHERE key = ?", (LAST_RUN,)
            ).fetchone()
        return {
            "enabled": self._settings.value("auto_sort"),
            "minutes": self._settings.value("auto_sort_minutes"),
            "last_check": self._last_check_date,
            "last_run": json.loads(row["value"]) if row else None,
        }
