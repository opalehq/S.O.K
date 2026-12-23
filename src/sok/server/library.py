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
"""The check of the library on S.O.K Server (sok.library, on the server).

A check reads the destination folders (check_library), then asks the
services what the series and albums lack (check_online). It runs in the
slot of the background work (jobs.py): never during an analysis or a
rename. The last report is kept in the options table, so it stays after a
restart; a check stopped, or that failed, keeps the one before.

The check also lists everything the library holds (sok.library.contents),
for the Library page: server/shelves.py keeps it. Its last step reads, in
the files, the quality their names do not tell: the report is already kept
then, and stopping there loses nothing.

Each check first empties the days of the S.O.K trash older than the delay
of the settings (library_trash_days); so does the server each night.
When library_weekly is on, the server also checks the library on its own,
at night, a week after the last check.

"Fix" moves files: it takes the slot too, and is one operation of the
history. The findings the user leaves as they are, and the series and
albums the user identifies, are kept in library-choices.json of the data
folder (sok.library.choices); an identified one is looked up at once.
"""

import asyncio
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from datetime import time as day_time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from sok.file_operations.subtitle_language import language_from_name
from sok.file_operations.subtitles import SUBTITLE_EXTENSIONS
from sok.file_operations.track_languages import AUDIO, SUBTITLES, read_tracks
from sok.file_operations.video_operations import VideoFileOperations
from sok.library import check_library, check_online
from sok.library.actions import (
    fix_findings,
    is_ready,
    purge_trash,
    remember_choice,
)
from sok.library.by_hand import followers, rename_by_hand
from sok.library.checks import ID_TAG, SEASON_FOLDER
from sok.library.choices import CHOICES_FILE, LibraryChoices
from sok.library.contents import Content, HeldFile, list_contents, names_before
from sok.library.counts import counts_of, history_mark
from sok.library.flac_check import checker
from sok.library.online import (
    ONLINE_DONE,
    CACHE_FILE,
    LookupCache,
    ServiceLookup,
    add_posters,
    candidate_of,
    check_item,
    search_candidates,
    tmdb_id_of,
)
from sok.library.report import (
    DUPLICATE,
    MOVIES,
    NAME_FORMAT,
    TV,
    UNIDENTIFIED,
    WRONG_SEASON_FOLDER,
    FileInfo,
    Finding,
    LibraryReport,
)
from sok.server.db import Database
from sok.server.events import EventBus
from sok.server.history import History
from sok.server.jobs import LIBRARY, Busy, Jobs
from sok.server.search import api_language
from sok.server.settings import COMICS, MEDIA_TYPES, Settings
from sok.server.shelves import Shelves

logger = logging.getLogger(__name__)

# The options table keeps the last report and the day of the last purge.
REPORT_OPTION = "library_report"
PURGED_OPTION = "library_purged_on"
# The last count of the library, for the home page (sok.library.counts).
COUNTS_OPTION = "library_counts"
# When a check first listed what the library holds (server/shelves.py).
CONTENTS_OPTION = "library_contents"

# The automatic check and the purge run from this hour (local time).
NIGHT_HOUR = 4
WEEK = timedelta(days=7)
TICK = 60

# At most one progress event in this many seconds.
PROGRESS_EVERY = 0.25

# Phases of a running check.
PURGE = "purge"
READ = "read"
FLAC = "flac"
ONLINE = "online"
QUALITY = "quality"


class LibraryError(Exception):
    """What cannot be done: already_running, scan_running, rename_running,
    no_destination, not_running, unknown_finding, not_unidentified,
    unknown_candidate, empty_search, unknown_item, unknown_file,
    not_renamable."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def languages_of(
    held: List[Dict[str, Any]], quality: Dict[str, Any]
) -> Optional[Dict[str, List[str]]]:
    """The audio and subtitle languages of a movie: its tracks, read by
    mkvmerge, and the subtitles beside it. None when it cannot be read."""
    best = next((f for f in held if f["quality"] == quality), held[0] if held else None)
    if best is None:
        return None
    path = Path(best["path"])
    tracks = read_tracks(str(path))
    if tracks is None:
        return None
    audio = [t.language for t in tracks if t.kind == AUDIO and t.language]
    subtitles = [t.language for t in tracks if t.kind == SUBTITLES and t.language]
    try:
        beside = sorted(
            entry.name
            for entry in os.scandir(path.parent)
            if entry.name.startswith(f"{path.stem}.")
            and os.path.splitext(entry.name)[1].lower() in SUBTITLE_EXTENSIONS
        )
    except OSError:
        beside = []
    subtitles += [
        code
        for name in beside
        if (code := language_from_name(name[len(path.stem) + 1 :]))
    ]
    return {
        "audio": list(dict.fromkeys(audio)),
        "subtitles": list(dict.fromkeys(subtitles)),
    }


def _searched_name(item: Dict[str, Any], path: Path) -> str:
    """The name of an item, to look it up: its folder for a series; for a
    movie, its title and year, and the id its file or folder may say."""
    if item["media_type"] != MOVIES:
        return Path(item["folder"]).name if item["folder"] else item["title"]
    info = VideoFileOperations().extract_info_from_filename(path.name)
    title = info.get("title") or path.stem
    year = f" ({info['year']})" if info.get("year") else ""
    tags = [tag.group(0) for tag in ID_TAG.finditer(f"{path.parent.name} {path.stem}")]
    return " ".join([f"{title}{year}", *dict.fromkeys(tags)])


class _Stopped(Exception):
    """The user stopped the check."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _unread(report: LibraryReport) -> List[str]:
    """The folders a check could not read: what they hold is not gone."""
    return [
        path
        for root in report.roots
        for path in ([root.path] if not root.available else root.unreadable)
    ]


class Library:
    """The checks of the library, their last report and its fixes."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        events: EventBus,
        jobs: Jobs,
        history: History,
        folder: Optional[Path] = None,
        services: Optional[Callable[[], Any]] = None,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        """
        Args:
            folder: Where the choices and the cache of the answers are kept;
                the folder of the database by default.
            services: Gives the services to ask (ServiceLookup by default).
            now: The local time, for the night runs (the tests change it).
        """
        self._db = db
        self._settings = settings
        self._events = events
        self._jobs = jobs
        self._history = history
        self._folder = Path(folder or db.path.parent)
        self._services = services or self._default_services
        self._now = now
        self._shelves = Shelves(db)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop = False
        self._running: Optional[Dict[str, Any]] = None
        self._reader: Optional[asyncio.Task] = None
        # Goes up with each check and each fix: what a count read before is
        # then out of date.
        self._changes = 0
        self._error: Optional[str] = None
        self._published = 0.0
        # Called when a check ends with its report (server/notify.py).
        self.on_checked: Optional[Callable[[Any, str, bool], None]] = None

    def _default_services(self) -> ServiceLookup:
        language = self._settings.value("language") or "en"
        return ServiceLookup.from_media_manager(api_language(language))

    def _choices(self) -> LibraryChoices:
        return LibraryChoices(self._folder / CHOICES_FILE)

    def _cache(self) -> LookupCache:
        return LookupCache(self._folder / CACHE_FILE)

    # ------------------------------------------------------------ Folders

    def roots(self) -> Dict[str, List[str]]:
        """The destination folders of each media type."""
        folders = self._settings.folders()
        roots = {media_type: list(folders[media_type]) for media_type in MEDIA_TYPES}
        # The comics are checked with the books.
        roots["books"] += [f for f in folders[COMICS] if f not in roots["books"]]
        return roots

    def _all_roots(self) -> List[str]:
        found: List[str] = []
        for paths in self.roots().values():
            found.extend(p for p in paths if p not in found)
        return found

    # ------------------------------------------------------------- Stored

    def _option(self, key: str) -> Any:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT value FROM options WHERE key = ?", (key,)
            ).fetchone()
        return json.loads(row["value"]) if row else None

    def _set_option(self, key: str, value: Any) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO options (key, value) VALUES (?, ?)",
                (key, json.dumps(value, ensure_ascii=False)),
            )

    def _stored(self) -> Optional[Dict[str, Any]]:
        """The last check: date, finished, auto and its report (items kept)."""
        return self._option(REPORT_OPTION)

    def _report(self) -> LibraryReport:
        stored = self._stored()
        if stored is None:
            raise LibraryError("unknown_finding")
        return LibraryReport.from_dict(stored["report"])

    def _save_report(self, report: LibraryReport) -> None:
        stored = self._stored() or {"date": _now(), "finished": _now(), "auto": False}
        stored["report"] = report.to_dict(items=True)
        self._set_option(REPORT_OPTION, stored)

    # ------------------------------------------------------------ Reading

    def status(self) -> Dict[str, Any]:
        """Whether a check runs and how far, the date of the last one and of
        the next automatic one; no findings (the events send this)."""
        # A copy, taken before the report is read: the check goes on meanwhile,
        # and must not say it is past the report while the one before is sent.
        running = self._running
        running = dict(running) if running is not None else None
        stored = self._stored()
        return {
            "running": running,
            "error": self._error,
            "last": None
            if stored is None
            else {
                "date": stored["date"],
                "finished": stored["finished"],
                "auto": stored["auto"],
            },
            "next": self.next_check(stored),
            "counts": self._option(COUNTS_OPTION),
        }

    def items(self, media_type: str) -> List[Dict[str, Any]]:
        """What the library holds of a media type (server/shelves.py)."""
        return self._shelves.items(media_type)

    def listed(self, item_id: str) -> Dict[str, Any]:
        """One of them with its files, as the last count kept it.

        Raises:
            LibraryError: unknown_item.
        """
        item = self._shelves.item(item_id)
        if item is None:
            raise LibraryError("unknown_item")
        return item

    async def tmdb_id(self, item: Dict[str, Any], path: str) -> Optional[str]:
        """The TMDB id of a movie or a series of listed(), None when it is not
        sure or without a key.

        Args:
            path: The file of the movie it is for.

        Raises:
            APIError: The service refused or could not be reached.
        """
        cache = await asyncio.to_thread(self._cache)
        found = await tmdb_id_of(
            item["media_type"],
            _searched_name(item, Path(path)),
            item["folder"],
            self._services(),
            cache,
            self._choices(),
        )
        if self._running is None:
            # A check saves its own answers at its end.
            await asyncio.to_thread(cache.save)
        return found

    def item(self, item_id: str) -> Dict[str, Any]:
        """One of them with its files; for a movie, the languages of its
        best copy too, read now. Blocks: run it in a thread.

        Raises:
            LibraryError: unknown_item.
        """
        item = self.listed(item_id)
        item["languages"] = (
            languages_of(item["held"], item["quality"])
            if item["media_type"] == MOVIES
            else None
        )
        return item

    def summary(self) -> Dict[str, Any]:
        """status(), and the last report with its findings: each says whether
        "Fix" takes it as it is (ready) and whether it is left as it is."""
        result = self.status()
        stored = self._stored()
        if stored is None:
            result["report"] = None
            result["contents"] = None
            return result
        report = LibraryReport.from_dict(stored["report"])
        choices = self._choices()
        data = report.to_dict()
        items = self._shelves.items_of(report.findings)
        for finding, out, item in zip(report.findings, data["findings"], items):
            out["ready"] = is_ready(finding)
            out["left"] = choices.is_left(finding.id)
            out["item"] = item
        result["report"] = data
        # None before the first check that lists the library.
        result["contents"] = (
            self._shelves.totals()
            if self._option(CONTENTS_OPTION) and self._all_roots()
            else None
        )
        return result

    def next_check(self, stored: Optional[Dict[str, Any]] = None) -> Optional[str]:
        """When the weekly check runs next (local time, ISO), or None when it
        is off or there is no destination folder."""
        if not self._settings.value("library_weekly") or not self._all_roots():
            return None
        stored = stored if stored is not None else self._stored()
        if stored is not None:
            day = datetime.fromisoformat(stored["date"]).astimezone().date() + WEEK
        else:
            # Never checked: the first night to come, not right after the
            # setup, when the user wants to sort.
            now = self._now()
            day = now.date() + timedelta(days=int(now.hour >= NIGHT_HOUR))
        when = datetime.combine(day, day_time(NIGHT_HOUR))
        # In the past when overdue: the next tick from NIGHT_HOUR runs it.
        return when.isoformat(timespec="minutes")

    # ------------------------------------------------------------- Events

    def _publish(self) -> None:
        self._events.publish({"type": "library", **self.status()})

    def _publish_soon(self) -> None:
        """Publish from the thread of a check, at most every PROGRESS_EVERY."""
        moment = time.monotonic()
        if moment - self._published < PROGRESS_EVERY:
            return
        self._published = moment
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._publish)

    def _progress(self, **values: Any) -> None:
        if self._stop:
            raise _Stopped()
        assert self._running is not None
        self._running.update(values)
        self._publish_soon()

    # ------------------------------------------------------------ A check

    def start(self, auto: bool = False) -> None:
        """Start a check of the library, in the background.

        Args:
            auto: Started by the server (weekly), not by a click.

        Raises:
            LibraryError: already_running, scan_running, rename_running, or
                no_destination when no destination folder is set.
        """
        try:
            self._jobs.check(LIBRARY)
        except Busy as exc:
            raise LibraryError(exc.code) from exc
        if self._running is not None:  # it still reads the quality
            raise LibraryError("already_running")
        roots = self.roots()
        if not any(roots.values()):
            raise LibraryError("no_destination")
        self._loop = asyncio.get_running_loop()
        self._stop = False
        self._error = None
        self._running = {
            "started": _now(),
            "auto": auto,
            "phase": PURGE,
            "folder": None,
            "folders": 0,
            "media_type": None,
            "done": 0,
            "total": 0,
        }
        self._jobs.start(LIBRARY, self._run(roots, auto))
        self._publish()

    def stop(self) -> None:
        """Stop the running check; the report before it stays.

        Raises:
            LibraryError: not_running.
        """
        if self._running is None:
            raise LibraryError("not_running")
        self._stop = True

    async def close(self) -> None:
        """The server stops: no thread goes on reading the files."""
        self._stop = True
        if self._reader is not None:
            await asyncio.wait({self._reader})

    async def _run(self, roots: Dict[str, List[str]], auto: bool) -> None:
        assert self._running is not None
        started = self._running["started"]
        self._changes += 1
        unread: List[Tuple[Content, HeldFile]] = []
        try:
            await asyncio.to_thread(self._purge)
            self._progress(phase=READ)
            folders = 0

            def read(folder: Path) -> None:
                nonlocal folders
                folders += 1
                self._progress(folder=str(folder), folders=folders)

            flac = (
                checker(
                    self._folder,
                    lambda done, total: self._progress(
                        phase=FLAC, folder=None, done=done, total=total
                    ),
                )
                if self._settings.value("find_suspect_flac")
                else None
            )
            contents: List[Content] = []
            report = await asyncio.to_thread(
                check_library,
                roots,
                self._settings.values(),
                read,
                flac,
                self._lister(contents),
            )
            self._progress(phase=ONLINE, folder=None)
            await check_online(
                report,
                self._services(),
                self._cache(),
                self._choices(),
                progress=lambda media_type, done, total: self._progress(
                    media_type=media_type, done=done, total=total
                ),
                contents=contents,
            )
            to_read = await asyncio.to_thread(self._shelves.fill_quality, contents)
            await asyncio.to_thread(self._shelves.save, contents, _unread(report))
            if report.complete_folders:
                await asyncio.to_thread(self._shelves.forget_quality, contents)
            self._set_option(CONTENTS_OPTION, _now())
            self._set_option(
                REPORT_OPTION,
                {
                    "date": started,
                    "finished": _now(),
                    "auto": auto,
                    "report": report.to_dict(items=True),
                },
            )
            # The check counted the library too.
            self._set_option(COUNTS_OPTION, counts_of(report, self._mark()))
            if self.on_checked is not None:
                self.on_checked(report, started, auto)
            unread = to_read
        except _Stopped:
            logger.info("Library check stopped")
        except Exception as exc:  # noqa: BLE001 - the check must end
            logger.exception("Library check failed", exc_info=exc)
            self._error = "failed"
        finally:
            if unread and not self._stop:
                # Long the first time, and out of the slot: one can sort, and
                # fix the report, meanwhile.
                self._running.update(
                    phase=QUALITY,
                    folder=None,
                    media_type=None,
                    done=0,
                    total=len(unread),
                )
                self._reader = asyncio.create_task(self._read_quality(unread))
            else:
                self._running = None
            self._publish()

    # ----------------------------------------------------------- Contents

    def _lister(self, contents: List[Content]) -> Callable[..., None]:
        """The callback of check_library() that lists what the library holds."""

        def held(files: Any) -> None:
            before = names_before(self._history.operations())
            contents.extend(list_contents(files, before))

        return held

    async def _read_quality(self, unread: List[Tuple[Content, HeldFile]]) -> None:
        """Read the quality the names do not tell, then keep it, even when
        the user stops there."""
        try:
            await asyncio.to_thread(
                self._shelves.read_quality,
                unread,
                lambda done, total: self._progress(done=done, total=total),
            )
        except _Stopped:
            logger.info("Reading the quality of the library stopped")
        except Exception as exc:  # noqa: BLE001 - the report is there
            logger.exception("Reading the quality failed", exc_info=exc)
        finally:
            try:
                await asyncio.to_thread(self._shelves.apply_quality)
            finally:
                self._running = None
                self._publish()

    async def _refresh(
        self, contents: List[Content], gone: List[str], changes: int
    ) -> None:
        """Keep the contents of a count: the files sorted since the last
        check get their poster and quality, nothing else is read again.

        Args:
            changes: self._changes before the count: when a check or a fix
                came since, theirs are newer. A fix makes a count due again.
        """
        known = await asyncio.to_thread(self._shelves.paths)
        unread = await asyncio.to_thread(self._shelves.fill_quality, contents)
        new = [(c, f) for c, f in unread if f.path not in known]
        if new:
            await asyncio.to_thread(self._shelves.read_quality, new)
        fresh = [c for c in contents if not any(f.path in known for f in c.files)]
        if fresh:
            await add_posters(fresh, self._services(), self._cache())
        if self._changes == changes:
            await asyncio.to_thread(self._shelves.save, contents, gone)

    # ------------------------------------------------------------- Counts

    def _mark(self) -> str:
        return history_mark(self._history.operations())

    def counts_due(self) -> bool:
        """Whether to count the library again: never counted, or the history
        changed since (a rename, an undo, a fix)."""
        if not self._all_roots():
            return False
        stored = self._option(COUNTS_OPTION)
        return stored is None or stored.get("mark") != self._mark()

    async def count(self) -> None:
        """Count the library (names and sizes only) and tell the pages."""
        roots = self.roots()
        if not any(roots.values()):
            return
        contents: List[Content] = []
        listed = self._option(CONTENTS_OPTION) is not None
        changes, mark = self._changes, self._mark()
        report = await asyncio.to_thread(
            check_library, roots, {}, held=self._lister(contents) if listed else None
        )
        self._set_option(COUNTS_OPTION, counts_of(report, mark))
        if listed:
            await self._refresh(contents, _unread(report), changes)
        self._publish()

    async def count_if_due(self) -> None:
        """Count when due and no check reads the library meanwhile."""
        if not self._jobs.running(LIBRARY) and self.counts_due():
            await self.count()

    # ------------------------------------------------------------ Trash

    def _purge(self) -> None:
        """Empty the days of the trash older than the delay of the settings."""
        days = int(self._settings.value("library_trash_days"))
        # The sources hold a trash too: the new copies the user did not keep.
        roots = self._all_roots()
        roots += [s for s in self._settings.sources() if s not in roots]
        result = purge_trash(roots, days, self._history, self._now().date())
        self._set_option(PURGED_OPTION, self._now().date().isoformat())
        if result.days:
            logger.info(
                "Trash emptied: %d files, %d bytes (%s)",
                result.files,
                result.size,
                ", ".join(result.days),
            )

    # ------------------------------------------------------------ Night

    async def run(self) -> None:
        """Purge the trash each night, and check the library each week when
        library_weekly is on (the task of the server)."""
        # The count of the home page, at start: the last one shows meanwhile.
        try:
            await self.count_if_due()
        except Exception as exc:  # noqa: BLE001 - the task must go on
            logger.exception("Counting the library failed", exc_info=exc)
        while True:
            # First wait: the server starts free for the user.
            await asyncio.sleep(TICK)
            try:
                await self.count_if_due()
                await self.tick()
            except Exception as exc:  # noqa: BLE001 - the task must go on
                logger.exception("Night work of the library failed", exc_info=exc)

    async def tick(self) -> None:
        """Do the night work that is due, if the slot is free."""
        now = self._now()
        if now.hour < NIGHT_HOUR or self._jobs.running() or not self._all_roots():
            return
        if self._running is not None:  # it still reads the quality
            return
        when = self.next_check()
        if when is not None and datetime.fromisoformat(when) <= now:
            # The check purges first.
            self.start(auto=True)
            return
        if self._option(PURGED_OPTION) != now.date().isoformat():
            # In the slot: a rename must not fill the trash meanwhile.
            await self._jobs.run(LIBRARY, asyncio.to_thread(self._purge))

    # --------------------------------------------------------- Changes

    async def fix(
        self, ids: List[str], keep: Optional[Dict[str, int]] = None
    ) -> Dict[str, Any]:
        """Fix findings of the last report, as one operation of the history.

        The findings left as they are, and those "Fix" does not know what to
        do with, are left (with why); the fixed ones leave the report.

        Raises:
            LibraryError: already_running, scan_running, rename_running.
        """
        try:
            self._jobs.check(LIBRARY)
        except Busy as exc:
            raise LibraryError(exc.code) from exc
        report = self._report()
        choices = self._choices()
        wanted = [
            finding
            for finding in report.findings
            if finding.id in ids and not choices.is_left(finding.id)
        ]
        roots = self._all_roots()
        today = self._now().date()

        self._changes += 1
        result = await self._jobs.run(
            LIBRARY,
            asyncio.to_thread(fix_findings, wanted, roots, keep, self._history, today),
        )
        fixed = set(result.fixed)
        operation = next(
            (o for o in self._history.operations() if o.id == result.operation_id), None
        )
        if operation is not None:
            self._shelves.moved((m.source, m.target) for m in operation.moves)
            self._changes += 1
        report.findings = [f for f in report.findings if f.id not in fixed]
        self._save_report(report)
        self._publish()
        unknown = [i for i in ids if i not in {f.id for f in wanted}]
        return {
            "fixed": result.fixed,
            "left": {**{i: "unknown" for i in unknown}, **result.left},
            "operation": result.operation_id,
        }

    def _renamable(self, item_id: str) -> Dict[str, Any]:
        item = self.listed(item_id)
        if item["media_type"] not in (MOVIES, TV):
            raise LibraryError("not_renamable")
        return item

    def names(self, item_id: str) -> Dict[str, Any]:
        """The files of a movie or a series, to rename them by hand: the
        season of each one (the one of its folder when its name tells none),
        and how many files take its name with it. Blocks: run it in a thread.

        Raises:
            LibraryError: unknown_item, not_renamable.
        """
        item = self._renamable(item_id)
        by_folder: Dict[Path, List[Path]] = {}
        for file in item["held"]:
            path = Path(file["path"])
            by_folder.setdefault(path.parent, []).append(path)
        files = []
        for file in item["held"]:
            path = Path(file["path"])
            season = file["season"]
            if item["media_type"] == TV and season is None:
                folder = SEASON_FOLDER.match(path.parent.name)
                season = int(folder.group(1)) if folder else None
            files.append(
                {
                    "path": str(path),
                    "season": season,
                    "follow": len(followers(path, by_folder[path.parent])),
                }
            )
        return {
            "id": item["id"],
            "media_type": item["media_type"],
            "title": item["title"],
            "poster": item["poster"],
            "files": files,
        }

    async def rename(self, item_id: str, names: Dict[str, str]) -> Dict[str, Any]:
        """Give files of a movie or a series the names the user wrote, as one
        operation of the history. These names are then left as they are by
        the checks, even when they do not follow the format.

        Args:
            names: The new names, without the extension, by path.

        Returns:
            How many files were renamed, the problem of each name that
            cannot be given (then nothing was renamed, but for "failed") and
            the operation.

        Raises:
            LibraryError: unknown_item, not_renamable, unknown_file,
                already_running, scan_running, rename_running.
        """
        try:
            self._jobs.check(LIBRARY)
        except Busy as exc:
            raise LibraryError(exc.code) from exc
        item = self._renamable(item_id)
        held = [file["path"] for file in item["held"]]
        if not set(names) <= set(held):
            raise LibraryError("unknown_file")

        self._changes += 1
        result = await self._jobs.run(
            LIBRARY, asyncio.to_thread(rename_by_hand, names, held, self._history)
        )
        if result.renamed:
            # In two steps: files may have exchanged their names.
            self._shelves.moved(
                [(old, f"{old}\0") for old in result.renamed]
                + [(f"{old}\0", new) for old, new in result.renamed.items()]
            )
            self._changes += 1
            self._keep_names(item["media_type"], result.renamed)
            self._publish()
        return {
            "renamed": len(result.renamed),
            "problems": result.problems,
            "operation": result.operation_id,
        }

    def _keep_names(self, media_type: str, renamed: Dict[str, str]) -> None:
        """Leave the names given by hand as they are, and drop from the report
        what it said of the old ones: the next check reads them again."""

        def ids(path: str) -> List[str]:
            files = [FileInfo(path, 0, 0)]
            return [
                Finding(kind, media_type, "", files=files).id
                for kind in (NAME_FORMAT, WRONG_SEASON_FOLDER)
            ]

        choices = self._choices()
        for old in renamed:
            for finding_id in ids(old):
                choices.show_again(finding_id)
        for new in renamed.values():
            for finding_id in ids(new):
                choices.leave(finding_id, os.path.basename(new))
        choices.save()
        if self._stored() is None:
            return
        report = self._report()
        about = (NAME_FORMAT, WRONG_SEASON_FOLDER, DUPLICATE)
        report.findings = [
            finding
            for finding in report.findings
            if finding.kind not in about
            or not any(file.path in renamed for file in finding.files)
        ]
        self._save_report(report)

    def leave(self, finding_ids: List[str], left: bool = True) -> None:
        """Leave findings as they are (or show them again): the next checks
        keep them out. All of them, or none.

        Raises:
            LibraryError: unknown_finding (to leave one; showing one again
                works even when the last report no longer has it).
        """
        choices = self._choices()
        if left:
            titles = {f.id: f.title for f in self._report().findings}
            if any(finding_id not in titles for finding_id in finding_ids):
                raise LibraryError("unknown_finding")
            for finding_id in finding_ids:
                choices.leave(finding_id, titles[finding_id])
        else:
            for finding_id in finding_ids:
                choices.show_again(finding_id)
        choices.save()

    async def search(
        self, finding_id: str, title: str = "", artist: str = "", album: str = ""
    ) -> str:
        """Search by hand the series (title) or the album (artist, album) of
        an unidentified finding; the results go to details["searched"].

        Returns:
            ONLINE_DONE, or why the search did not happen (no_key, quota,
            offline, error).

        Raises:
            LibraryError: unknown_finding, not_unidentified, empty_search.
        """
        report = self._report()
        finding = report.finding(finding_id)
        if finding is None:
            raise LibraryError("unknown_finding")
        if finding.kind != UNIDENTIFIED:
            raise LibraryError("not_unidentified")
        try:
            state = await search_candidates(
                finding, self._services(), title=title, artist=artist, album=album
            )
        except ValueError:
            raise LibraryError("empty_search") from None
        self._save_report(report)
        self._publish()
        return state

    async def choose(
        self, finding_id: str, candidate: Optional[int], searched: bool = False
    ) -> str:
        """Keep which series or album an unidentified finding is, then look
        it up at once.

        Args:
            candidate: Its index in details["candidates"] (details["searched"]
                when searched), or None for "none of these".

        Returns:
            ONLINE_DONE, or why the lookup did not happen (no_key, quota,
            offline, error): the choice is kept all the same.

        Raises:
            LibraryError: unknown_finding, not_unidentified,
                unknown_candidate.
        """
        report = self._report()
        finding = report.finding(finding_id)
        if finding is None:
            raise LibraryError("unknown_finding")
        if finding.kind != UNIDENTIFIED:
            raise LibraryError("not_unidentified")
        try:
            picked = candidate_of(finding, candidate, searched)
        except IndexError:
            raise LibraryError("unknown_candidate") from None
        item = self._shelves.items_of([finding])[0]
        choices = self._choices()
        remember_choice(finding, picked, choices)
        state = await check_item(
            report, finding_id, self._services(), self._cache(), choices
        )
        if picked is not None and item is not None:
            known = None
            if finding.media_type == TV and state == ONLINE_DONE:
                known = not any(
                    f.details.get("not_compared")
                    for f in report.findings
                    if (f.title, f.folder) == (finding.title, finding.folder)
                )
            self._shelves.identified(item, picked.get("poster"), known)
        self._save_report(report)
        self._publish()
        return state


__all__ = ["Library", "LibraryError"]
