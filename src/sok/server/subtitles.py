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
"""The missing subtitles of the sorted videos, in the background.

prepare() notes what each video is before a sort moves it: its hash and its
release name are lost afterwards. sorted() queues the videos moved, and the
task looks for what each one lacks (sok.file_operations.missing_subtitles) on
OpenSubtitles, downloads what fits and puts it next to the video. The History
keeps what became of each language, and the subtitle follows its video when
it is undone.

With the "place" setting on the MKV, the task then puts the subtitles next to
a sorted MKV into it (sok.file_operations.embed_subtitles): those it
downloaded and those that came with the video, at once, downloads on or off.
A subtitle that cannot go in stays next to the video.

A day has a number of downloads. Once it is used, the queue waits for the time
the service gives, in the database: a restart loses nothing. Without a network
it tries again every RETRY seconds; with a wrong account, once the settings
change. It runs beside the jobs of the server and never holds their slot.
"""

import asyncio
import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Optional, Set, Tuple

from sok.apis.video.opensubtitles_api import DownloadQuotaError, OpenSubtitlesApi
from sok.core.constants import Constants
from sok.core.exceptions import (
    APIAuthenticationError,
    APIError,
    APINotFoundError,
    APIRateLimitError,
    APIResponseError,
)
from sok.core.history import FAILED, MISSING
from sok.file_operations.embed_subtitles import (
    EmbedError,
    Subtitle,
    already_in,
    embed_subtitles,
    embeddable,
    remove_track,
)
from sok.file_operations.missing_subtitles import (
    Choice,
    choose,
    movie_hash,
    subtitle_name,
    wanted,
)
from sok.file_operations.remux import MKV, mkvmerge_path
from sok.file_operations.subtitle_language import (
    flags_from_name,
    language_from_name,
    language_from_text,
    name_words,
)
from sok.file_operations.track_languages import read_tracks
from sok.file_operations.video_operations import VideoFileOperations
from sok.server.db import Database
from sok.server.events import EventBus
from sok.server.history import History
from sok.server.settings import BESIDE, IN_MKV, Settings

logger = logging.getLogger(__name__)

KEY_VARIABLE = "OPENSUBTITLES_API_KEY"

# What became of a language (Move.subtitles).
WAITING = "waiting"
DOWNLOADED = "downloaded"
NOT_FOUND = "not_found"

# Why the queue waits (status()["error"]).
QUOTA = "quota"
WRONG_ACCOUNT = "wrong_account"
ACCOUNT_NEEDED = "account_needed"
REFUSED = "refused"
UNREACHABLE = "unreachable"
# This S.O.K has no key.
UNAVAILABLE = "unavailable"

RETRY = 15 * 60
# The tries of a video on which the service fails (5xx), then it is given up.
TRIES = 20
# What the queue does of a row, apart from a video to look for (an object):
# put the subtitles beside it into it, or take out one added by hand.
EMBED = json.dumps(None)
REMOVE = json.dumps("remove")
SLOW_DOWN = 60
# A session lasts 24 hours.
SESSION = timedelta(hours=23)


# Around the choice of a name and the file written under it: two subtitles added
# at once never share one.
_naming = threading.Lock()


class AddError(Exception):
    """A subtitle that cannot be looked for or added by hand; code: quota,
    wrong_account, account_needed, refused, unreachable, unavailable (no
    key), not_subtitle, not_written, unknown_file, unknown_language,
    no_episode."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _Stop(Exception):
    """The rest of the queue waits: why, and the seconds (None: until the
    settings change)."""

    def __init__(self, error: str, seconds: Optional[float]) -> None:
        super().__init__(error)
        self.error = error
        self.seconds = seconds


def api_key() -> str:
    """The key of S.O.K, from the environment or the build; "" without one."""
    return os.environ.get(KEY_VARIABLE, "").strip() or Constants.get(KEY_VARIABLE) or ""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _time(value: Any) -> Optional[datetime]:
    try:
        found = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def _final(exc: APIError) -> bool:
    """Whether asking again would give the same error."""
    status = getattr(exc, "status", None)
    return status is None or status < 500


def _write(
    video: Path, choice: Choice, data: bytes, path: Optional[Path] = None
) -> Optional[Path]:
    """Put a subtitle next to its video; None when it is no subtitle in that
    language. A file already there is never replaced."""
    path = path or video.with_name(subtitle_name(video, choice))
    if os.path.lexists(path):
        return None
    if b"-->" not in data:
        logger.warning("Not a subtitle for %s", video.name)
        return None
    partial = path.with_name(f".{path.name}.part.srt")
    try:
        partial.write_bytes(data)
        # Someone sent it under the wrong language: only when it is sure.
        said = language_from_text(partial)
        if said and said.split("-")[0] != choice.language.split("-")[0]:
            logger.warning("Subtitle in %s, not %s", said, choice.language)
            return None
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)
    return path


def _free_path(video: Path, choice: Choice) -> Path:
    """Where a subtitle added by hand goes: its name, or with a number when
    one is there already ("Dune (2021).2.fr.srt")."""
    path = video.with_name(subtitle_name(video, choice))
    ending = path.name[len(video.stem) :]
    number = 2
    while os.path.lexists(path):
        path = video.with_name(f"{video.stem}.{number}{ending}")
        number += 1
    return path


def _described(video: Path, file: str) -> Optional[Subtitle]:
    """A subtitle file next to a video, as its name tells it; None for the
    .sub of a VobSub, which goes with its .idx."""
    path = Path(file)
    if path.suffix.lower() == ".sub" and path.with_suffix(".idx").exists():
        return None
    ending = path.name[len(video.stem) :]
    flags = flags_from_name(ending)
    return Subtitle(
        path,
        language=language_from_name(ending),
        forced="forced" in flags or "forces" in name_words(ending),
        hearing_impaired=any(flag != "forced" for flag in flags),
    )


def _with_pairs(subtitles: List[Subtitle], files: List[str]) -> List[str]:
    """The files of these subtitles, the .sub of a VobSub with its .idx."""
    paths = {str(subtitle.path) for subtitle in subtitles}
    return [
        file
        for file in files
        if file in paths
        or (
            file.lower().endswith(".sub")
            and str(Path(file).with_suffix(".idx")) in paths
        )
    ]


class SubtitleFetcher:
    """Download the missing subtitles and put those of the sorted videos
    where the settings say, one video at a time."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        events: EventBus,
        history: History,
        make_api: Callable[[str], Any] = OpenSubtitlesApi,
    ) -> None:
        self._db = db
        self._settings = settings
        self._events = events
        self._history = history
        self._make_api = make_api
        self._api: Any = None
        self._since: Optional[datetime] = None
        self._wake: Optional[asyncio.Event] = None
        # Around the session: the queue and a subtitle added by hand share it.
        self._session = asyncio.Lock()
        self._extensions = VideoFileOperations().supported_extensions
        self._working = False
        # The session is to be opened again before the next video: another
        # account, or one that ended early.
        self._renew = False
        self._tries: Dict[str, int] = {}
        # The files a video did not take: not tried again at each pass.
        self._refused: Set[Tuple[str, str, FrozenSet[str]]] = set()
        self._error: Optional[str] = None
        self._remaining: Optional[int] = None
        self._allowed: Optional[int] = None
        self._reset: Optional[datetime] = None

    # -------------------------------------------------------------- Status

    def enabled(self) -> bool:
        return bool(api_key()) and bool(self._settings.subtitles()["enabled"])

    def status(self) -> Dict[str, Any]:
        """What the interface shows: available (this S.O.K has a key),
        working, waiting (videos), error, and the downloads of the day."""
        with self._db.transaction() as conn:
            waiting = conn.execute(
                "SELECT count(*) FROM subtitle_queue WHERE what NOT IN (?, ?)",
                (EMBED, REMOVE),
            ).fetchone()[0]
        return {
            "available": bool(api_key()),
            "working": self._working,
            "waiting": waiting,
            "error": self._error,
            "remaining": self._remaining,
            "allowed": self._allowed,
            "reset": self._reset.isoformat() if self._reset else None,
        }

    def _publish(self) -> None:
        self._events.publish({"type": "subtitles", **self.status()})

    # --------------------------------------------------------------- Queue

    def prepare(
        self, media_type: str, plans: Iterable[Tuple[Any, Any, str, List[Path]]]
    ) -> Dict[str, Dict[str, Any]]:
        """What each video of a sort is, by source, before it moves. Empty
        when nothing is looked for. Runs in a thread: it reads the files."""
        if media_type not in ("movies", "tv") or not self.enabled():
            return {}
        from sok.library.checks import _episode_numbers

        ops = VideoFileOperations()
        found: Dict[str, Dict[str, Any]] = {}
        for _row, item, _destination, files in plans:
            if item is None:
                continue
            for file in files:
                what: Dict[str, Any] = {
                    "hash": movie_hash(file),
                    "names": [file.name, file.parent.name],
                    "tmdb_id": self._tmdb_id(item),
                    "season": None,
                    "episode": None,
                }
                if media_type == "tv":
                    info = ops.extract_info_from_filename(file.name)
                    season, episodes = _episode_numbers(
                        file.stem, info.get("season"), info.get("episode")
                    )
                    # Two episodes in one file: no subtitle has both.
                    if season is None or len(episodes) != 1:
                        continue
                    what["season"], what["episode"] = season, min(episodes)
                found[str(file)] = what
        return found

    @staticmethod
    def _tmdb_id(item: Any) -> Optional[str]:
        """The TMDB id of a movie or series; None when another service named
        it: only its hash is searched then."""
        from sok.core.interfaces import MediaType
        from sok.server import search

        api = search.get_media_manager().get_current_api(MediaType.VIDEO)
        name = type(api).__name__.lower()
        if "tvdb" in name or "omdb" in name:
            return None
        value = str(getattr(item, "id", None) or "")
        return value if value.isdigit() else None

    def sorted(
        self, result: Dict[str, Any], prepared: Dict[str, Dict[str, Any]]
    ) -> None:
        """Queue the videos a sort moved (from the event loop): those to look
        for, and those whose subtitles go into them ("null")."""
        operation = result.get("operation")
        if not operation:
            return
        embeds = self._settings.embeds_subtitles()
        videos = [
            (operation, target, json.dumps(what))
            for target, what in (
                (str(m["to"]), prepared.get(str(m["from"]))) for m in result["moved"]
            )
            if what is not None
            or (embeds and self._history.subtitles_beside(operation, target))
        ]
        if not videos:
            return
        with self._db.transaction() as conn:
            conn.executemany(
                "INSERT INTO subtitle_queue (operation_id, target, what)"
                " VALUES (?, ?, ?)",
                videos,
            )
        self.start()

    def _queue(self) -> List[Any]:
        with self._db.transaction() as conn:
            return conn.execute("SELECT * FROM subtitle_queue ORDER BY id").fetchall()

    def _forget(self, row_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM subtitle_queue WHERE id = ?", (row_id,))

    def _again(self, row: Any) -> Any:
        """A video of the queue as it is now, None when it left it: turning
        off changes the queue."""
        with self._db.transaction() as conn:
            return conn.execute(
                "SELECT * FROM subtitle_queue WHERE id = ?", (row["id"],)
            ).fetchone()

    def _put_last(self, row: Any) -> None:
        """The other videos go before one on which the service fails."""
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM subtitle_queue WHERE id = ?", (row["id"],))
            conn.execute(
                "INSERT INTO subtitle_queue (operation_id, target, what)"
                " VALUES (?, ?, ?)",
                (row["operation_id"], row["target"], row["what"]),
            )

    # ---------------------------------------------------------------- Task

    def start(self) -> None:
        """Look at the queue now (from the event loop)."""
        if self._wake is not None:
            self._wake.set()

    async def settings_changed(self) -> None:
        """Try again with the new account; turned off, nothing is looked for
        any more: only the subtitles to put into their video stay queued.

        A pass may be waiting for the service: it changes its session itself.
        """
        self._renew = True
        self._error = None
        self._remaining = self._allowed = self._reset = None
        if not self._settings.subtitles()["enabled"]:
            for row in self._queue():
                if row["what"] not in (EMBED, REMOVE):
                    self._history.set_subtitles(
                        row["operation_id"], row["target"], None
                    )
            with self._db.transaction() as conn:
                if self._settings.embeds_subtitles():
                    conn.execute(
                        "UPDATE subtitle_queue SET what = ? WHERE what != ?",
                        (EMBED, REMOVE),
                    )
                else:
                    conn.execute(
                        "DELETE FROM subtitle_queue WHERE what != ?", (REMOVE,)
                    )
        self.start()

    async def run(self) -> None:
        """The task of the server: one pass at each start(), and later when
        the queue waits."""
        self._wake = asyncio.Event()
        try:
            while True:
                self._wake.clear()
                seconds = await self.run_once()
                try:
                    await asyncio.wait_for(self._wake.wait(), seconds)
                except asyncio.TimeoutError:
                    pass
        finally:
            await self._close()

    async def _close(self) -> None:
        self._renew = False
        self._since = None
        if self._api is not None:
            api, self._api = self._api, None
            await api.close()

    async def run_once(self) -> Optional[float]:
        """Go through the queue.

        Returns:
            The seconds before the next pass; None when only start() makes one.
        """
        enabled = self.enabled()
        rows = [
            row for row in self._queue() if enabled or row["what"] in (EMBED, REMOVE)
        ]
        if not rows:
            return None
        self._working = True
        stop: Optional[_Stop] = None
        self._publish()
        try:
            for old in rows:
                if (row := self._again(old)) is None:
                    continue
                try:
                    if row["what"] in (EMBED, REMOVE):
                        if row["what"] == REMOVE:
                            await self._remove(row)
                        else:
                            await self._embed(row)
                        self._forget(row["id"])
                        self._publish()
                        continue
                    if self._renew:
                        async with self._session:
                            await self._renewed()
                        stop = None
                    if stop is None:
                        stop = self._quota_used()
                    done = False
                    try:
                        done = await self._look(row, search=stop is None)
                    except _Stop as reason:
                        stop = reason
                    # Those there already do not wait for the others.
                    await self._embed(row)
                    if done:
                        self._forget(row["id"])
                except Exception as exc:  # noqa: BLE001 - the others go on
                    logger.exception(
                        "Subtitles of %s failed", row["target"], exc_info=exc
                    )
                    if row["what"] == REMOVE:
                        self._history.set_removal(row["operation_id"], FAILED)
                    self._forget(row["id"])
                self._publish()
        finally:
            self._working = False
        self._error = stop.error if stop else None
        self._publish()
        return stop.seconds if stop else None

    def _quota_used(self) -> Optional[_Stop]:
        if self._remaining != 0:
            return None
        reset = self._reset or _now()
        left = (reset - _now()).total_seconds()
        if left <= 0:
            self._remaining = self._reset = None
            return None
        # A minute later: the clocks may differ.
        return _Stop(QUOTA, left + 60)

    async def _look(self, row: Any, search: bool) -> bool:
        """Get what one video lacks; True when nothing is left to do for it.
        Without search, only note what it waits for."""
        operation, target = row["operation_id"], row["target"]
        what = json.loads(row["what"])
        video = Path(target)
        move = self._history.video(operation, target)
        if move is None:
            return True
        found = {
            language: state
            for language, state in (move.subtitles or {}).items()
            if state == DOWNLOADED
        }
        if not video.exists():
            # Moved or deleted since: nothing is to come.
            self._history.set_subtitles(operation, target, found or None)
            return True
        languages = self._settings.subtitles()["languages"]
        lacks = await asyncio.to_thread(self._lacks, video, languages)
        lacks = [language for language in lacks if language not in found]
        if not lacks:
            self._history.set_subtitles(operation, target, found or None)
            return True
        if not search:
            waits = {**found, **dict.fromkeys(lacks, WAITING)}
            self._history.set_subtitles(operation, target, waits)
            return False
        states = dict.fromkeys(lacks, WAITING)
        try:
            chosen = await self._choose(what, lacks)
            for language in lacks:
                choice = chosen.get(language)
                done = choice is not None and await self._download(
                    operation, video, choice
                )
                states[language] = DOWNLOADED if done else NOT_FOUND
        except (APIResponseError, APINotFoundError) as exc:
            # Only this video may be the cause: it never holds the others.
            logger.warning("OpenSubtitles, for %s: %s", video.name, exc)
            self._tries[target] = self._tries.get(target, 0) + 1
            if _final(exc) or self._tries[target] >= TRIES:
                states = {
                    language: NOT_FOUND if state == WAITING else state
                    for language, state in states.items()
                }
            else:
                self._put_last(row)
                raise _Stop(UNREACHABLE, RETRY) from exc
        except APIError as exc:
            raise self._stop_of(exc) from exc
        finally:
            if not self.enabled():
                states = {k: v for k, v in states.items() if v != WAITING}
            self._history.set_subtitles(operation, target, {**found, **states} or None)
        self._tries.pop(target, None)
        return True

    async def _embed(self, row: Any) -> None:
        """Put the subtitles next to a sorted MKV into it, if the settings say
        so; those that cannot go in stay there."""
        operation, target = row["operation_id"], row["target"]
        if not self._settings.embeds_subtitles() or not target.lower().endswith(MKV):
            return
        files = self._history.subtitles_beside(operation, target)
        if not files or (operation, target, frozenset(files)) in self._refused:
            return
        try:
            await asyncio.to_thread(self._put_in, operation, Path(target), files)
        except EmbedError as exc:
            logger.warning("Subtitles left next to %s: %s", target, exc)
        left = self._history.subtitles_beside(operation, target)
        if left:
            self._refused.add((operation, target, frozenset(left)))

    def _put_in(self, operation: str, video: Path, files: List[str]) -> None:
        found = [s for file in files if (s := _described(video, file)) is not None]
        # Undone, then sorted again: the video came back with them inside. The
        # same file as then, and a track like it still there: a subtitle
        # corrected since goes in as a new one.
        before = self._history.put_in_before(operation, str(video))
        inside = [
            s
            for s in found
            if before.issuperset(_with_pairs([s], files)) and already_in(video, s)
        ]
        if inside:
            with self._history.embedding(
                operation, str(video), _with_pairs(inside, files)
            ):
                pass
        good, refused = embeddable(video, [s for s in found if s not in inside])
        uids: List[int] = []
        for reason in refused:
            logger.warning("Subtitle left next to %s: %s", video, reason)
        if not good:
            return
        embed_subtitles(
            video,
            good,
            margin=int(self._settings.value("free_space_margin_gb")) * 1000**3,
            guard=self._history.embedding(
                operation, str(video), _with_pairs(good, files), uids
            ),
            uids=uids,
        )

    def _lacks(self, video: Path, languages: List[str]) -> List[str]:
        return wanted(video, read_tracks(str(video)), languages, self._extensions)

    async def _choose(
        self, what: Dict[str, Any], languages: List[str]
    ) -> Dict[str, Choice]:
        if not what["tmdb_id"] and not what["hash"]:
            return {}
        episode = {"season": what["season"], "episode": what["episode"]}
        async with self._session:
            api = await self._connected(login=False)
            try:
                found = await api.find_subtitles(
                    languages,
                    tmdb_id=what["tmdb_id"],
                    movie_hash=what["hash"],
                    **episode,
                )
            except APIAuthenticationError as exc:
                # The session ended early, or the key of S.O.K is refused.
                self._renew = True
                raise _Stop(REFUSED, RETRY) from exc
        return choose(
            found, languages, what["names"], tmdb_id=what["tmdb_id"], **episode
        )

    async def _renewed(self) -> None:
        """Another session, after a change of account or one that ended."""
        await self._close()
        self._remaining = self._allowed = self._reset = None

    async def _connected(self, login: bool) -> Any:
        """The service, with a session of the account when a download needs
        it: a search does not."""
        if self._since is not None and _now() - self._since > SESSION:
            await self._close()
        if self._api is None:
            self._api = self._make_api(api_key())
        api = self._api
        if login and self._since is None:
            username, password = self._settings.subtitles_account()
            if username:
                try:
                    self._allowed = await api.login(username, password)
                except APIAuthenticationError as exc:
                    raise _Stop(WRONG_ACCOUNT, None) from exc
                except (APIResponseError, APINotFoundError) as exc:
                    # Not the fault of the video.
                    raise _Stop(REFUSED, RETRY) from exc
            self._since = _now()
        return api

    async def _bytes(self, file_id: int) -> bytes:
        """Download a subtitle: it counts for the day."""
        async with self._session:
            if (used := self._quota_used()) is not None:
                raise used
            api = await self._connected(login=True)
            answer = await api.download(file_id)
            self._remaining = answer["remaining"]
            self._reset = _time(answer["reset"]) or self._midnight()
            return await api.fetch(answer["link"])

    async def _download(self, operation: str, video: Path, choice: Choice) -> bool:
        """Download a subtitle and add it to the History; False when it is of
        no use."""
        data = await self._bytes(choice.file_id)
        if not video.exists():
            # Another sort moved it meanwhile.
            return False
        path = await asyncio.to_thread(_write, video, choice, data)
        if path is None:
            return False
        if not self._history.add_subtitle(operation, str(video), str(path)):
            # The sort was undone meanwhile.
            path.unlink(missing_ok=True)
            return False
        return True

    # -------------------------------------------------------- Added by hand

    def place_of(self, video: Path) -> str:
        """Where a subtitle added to this video goes: into it (IN_MKV) when
        the settings say so and it can be written again, else BESIDE."""
        try:
            fits = (
                self._settings.embeds_subtitles()
                and video.suffix.lower() == MKV
                and mkvmerge_path() is not None
                and not video.is_symlink()
                and video.stat().st_nlink == 1
            )
        except OSError:
            fits = False
        return IN_MKV if fits else BESIDE

    async def find(self, language: str, what: Dict[str, Any]) -> List[Dict[str, Any]]:
        """The subtitles of a video in a language (find_subtitles), in a
        session of its own: a search needs no account.

        Raises:
            AddError: unavailable, refused, unreachable.
        """
        if not api_key():
            raise AddError(UNAVAILABLE)
        if not what["tmdb_id"] and not what["hash"]:
            return []
        api = self._make_api(api_key())
        try:
            return await api.find_subtitles(
                [language],
                tmdb_id=what["tmdb_id"],
                movie_hash=what["hash"],
                season=what["season"],
                episode=what["episode"],
            )
        except APIAuthenticationError as exc:
            raise AddError(REFUSED) from exc
        except APIError as exc:
            raise AddError(UNREACHABLE) from exc
        finally:
            await api.close()

    async def add(self, video: Path, choice: Choice) -> Dict[str, Any]:
        """Download a subtitle the user picked, as an operation of the
        history; the queue then puts it into the video, if it goes there.

        Returns:
            {"operation", "place"}.

        Raises:
            AddError: Nothing was added.
        """
        if not api_key():
            raise AddError(UNAVAILABLE)
        try:
            if self._renew:
                async with self._session:
                    await self._renewed()
            data = await self._bytes(choice.file_id)
        except _Stop as stop:
            raise AddError(stop.error) from stop
        except APIError as exc:
            raise AddError(self._stop_of(exc).error) from exc
        finally:
            self._publish()

        def write() -> Optional[Path]:
            if not video.is_file():
                raise AddError("unknown_file")
            with _naming:
                return _write(video, choice, data, _free_path(video, choice))

        try:
            path = await asyncio.to_thread(write)
        except OSError as exc:
            logger.warning("Subtitle of %s not written: %s", video, exc)
            raise AddError("not_written") from exc
        if path is None:
            raise AddError("not_subtitle")
        operation = await asyncio.to_thread(
            self._history.subtitle_added, str(video), str(path)
        )
        place = await asyncio.to_thread(self.place_of, video)
        if place == IN_MKV:
            self._enqueue(operation, str(video), EMBED)
            self.start()
        return {"operation": operation, "place": place}

    def _enqueue(self, operation: str, target: str, what: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO subtitle_queue (operation_id, target, what)"
                " VALUES (?, ?, ?)",
                (operation, target, what),
            )

    def remove(self, operation: str) -> bool:
        """Undo a subtitle added by hand that is in its video: the queue
        takes its track out, once started. False when it is not one. Waits
        for the history: run it in a thread."""
        move = self._history.added(operation)
        if move is None or not move.embedded or not move.follows:
            return False
        self._history.set_removal(operation, WAITING)
        if not any(
            row["operation_id"] == operation and row["what"] == REMOVE
            for row in self._queue()
        ):
            self._enqueue(operation, move.follows, REMOVE)
        return True

    async def _remove(self, row: Any) -> None:
        operation = row["operation_id"]
        move = self._history.added(operation)
        if move is None or not move.embedded:
            return
        # Where the video is now: undoing its sort may have moved it.
        video = Path(move.follows or row["target"])
        if not video.exists():
            self._history.set_removal(operation, MISSING)
            return
        try:
            if move.track is None:
                raise EmbedError("its track is not known")
            await asyncio.to_thread(
                remove_track,
                video,
                move.track,
                margin=int(self._settings.value("free_space_margin_gb")) * 1000**3,
                guard=self._history.removing(operation),
            )
        except EmbedError as exc:
            logger.warning("Subtitle left in %s: %s", video, exc)
            self._history.set_removal(operation, FAILED)

    @staticmethod
    def _midnight() -> datetime:
        tomorrow = _now() + timedelta(days=1)
        return tomorrow.replace(hour=0, minute=0, second=0, microsecond=0)

    def _stop_of(self, exc: APIError) -> _Stop:
        """What an error of the service means for the rest of the queue."""
        if isinstance(exc, DownloadQuotaError):
            self._remaining = 0
            self._reset = _time(exc.reset) or self._midnight()
            return self._quota_used() or _Stop(QUOTA, SLOW_DOWN)
        if isinstance(exc, APIRateLimitError):
            return _Stop(UNREACHABLE, max(exc.retry_after, SLOW_DOWN))
        if isinstance(exc, APIAuthenticationError):
            # The session ended early, or no download without an account.
            self._renew = True
            if not self._settings.subtitles_account()[0]:
                return _Stop(ACCOUNT_NEEDED, None)
            return _Stop(REFUSED, RETRY)
        return _Stop(UNREACHABLE, RETRY)

    async def check_account(self, fields: Dict[str, Any]) -> Dict[str, Any]:
        """Open a session with unsaved fields (the Test key).

        Returns:
            {"ok", "error" (or None), "allowed", "remaining"}.

        Raises:
            InvalidSetting: A field that cannot be saved.
        """
        username, password = self._settings.subtitles_account(fields)
        report = {"ok": False, "error": None, "allowed": None, "remaining": None}
        if not username:
            return {**report, "error": ACCOUNT_NEEDED}
        api = self._make_api(api_key())
        try:
            allowed = await api.login(username, password)
            left = await api.remaining()
        except APIAuthenticationError:
            return {**report, "error": WRONG_ACCOUNT}
        except APIError:
            return {**report, "error": UNREACHABLE}
        finally:
            await api.close()
        return {"ok": True, "error": None, "allowed": allowed, "remaining": left}
