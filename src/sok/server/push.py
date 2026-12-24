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
"""The notifications of the linked phones, through the relay of Opale.

Apple and Google only take what the publisher of the app signs: the relay
(the push_relay_url setting; emptied, nothing is sent) holds the keys. It gets
the address of the phone, an event and numbers, and writes the sentence
itself: no title, file name or folder ever leaves the server.

The app gives its push address, its language and its topics (TOPICS). They
are kept in phones.push, the address encrypted (Settings.encrypt) and never
given back. It is forgotten with the phone, or when the relay says that the
phone is gone.

Only what happened without the user is told:

- sorted: the files of the automatic sortings, those of GROUP_SECONDS
  together;
- to_check and better_version: what an automatic pass (Watcher) left for the
  user and was not waiting before it. An item that only waits for its better
  copy is told as better_version, any other as to_check, whose number is all
  that waits. During a group, to_check goes with sorted, as "waiting";
- the problems, the seedbox, and the weekly check of the library.

Each phone has an outbox, sent in the background in turn. What waits there
(the relay asked to slow down) is replaced by a newer event of its kind, or
added to it when it counts files. A notification that does not go is lost.
"""

import asyncio
import json
import logging
from dataclasses import asdict, dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Literal, Optional, Set, Tuple

import aiohttp

from sok.core.batch import STATUS_AMBIGUOUS, STATUS_MISSING
from sok.library.copies import BETTER, UNSURE, checking
from sok.server.copies import verdicts
from sok.server.db import Database
from sok.server.settings import Settings

logger = logging.getLogger(__name__)

# apple_sandbox: an app built for development.
Platform = Literal["apple", "apple_sandbox", "google"]

# What the user chooses in the app, and the events of each.
TOPICS = {
    "sorted": ("sorted",),
    "to_check": ("to_check", "better_version"),
    "problems": (
        "no_space",
        "low_disk",
        "seedbox_problem",
        "seedbox_back",
        "seedbox_no_room",
    ),
    "library": ("library_checked",),
}
TOPIC_OF = {event: topic for topic, events in TOPICS.items() for event in events}

# The events of server/notify.py that are told as they are.
PROBLEMS = {
    "not_enough_space": "no_space",
    "low_disk": "low_disk",
    "seedbox_problem": "seedbox_problem",
    "seedbox_back": "seedbox_back",
}
# The kind of an event in an outbox, when it is not its name: the seedbox
# that is back takes the place of its problem.
KINDS = {"seedbox_problem": "seedbox", "seedbox_back": "seedbox"}
# Those that count files: one that waits is added to the next.
ADDED = ("sorted", "better_version")

# The refusals of the relay: code -> status.
REFUSALS = {
    # The address of the relay starts with http://, and it wants https://.
    "https_only": 403,
    "phone_gone": 410,
    "too_large": 413,
    "invalid": 422,
    "too_many": 429,
    "platform_off": 501,
    "unavailable": 503,
}

TIMEOUT = 30
GROUP_SECONDS = 60
# When the relay does not say how long to wait, and the longest wait.
RETRY_SECONDS = 60
MAX_RETRY_SECONDS = 3600


class PushRefused(Exception):
    """A notification that did not go: a code of the relay (REFUSALS),
    push_off (no relay) or no_push_address (the phone gave none)."""

    def __init__(self, code: str, retry_after: int = 0) -> None:
        self.code = code
        self.status = REFUSALS.get(code, 409)
        self.retry_after = retry_after
        super().__init__(code)


@dataclass(frozen=True)
class Address:
    """Where to notify a phone, in which language, and of what."""

    platform: str
    token: str = field(repr=False)
    language: str
    topics: List[str]


@dataclass
class _Group:
    """The files sorted lately, told together."""

    count: int = 0
    media: Set[str] = field(default_factory=set)
    # Whether new items wait for the user too.
    to_check: bool = False


@dataclass
class _Waiting:
    """What waits for the user, each item by its key."""

    # For an answer (a match, a folder, a language, a type…).
    asks: Set[str] = field(default_factory=set)
    # Only for the choice of a better copy: the number of these files.
    copies: Dict[str, int] = field(default_factory=dict)
    # Those whose sound is still to be read: nothing is said of them yet.
    reading: Set[str] = field(default_factory=set)

    @property
    def keys(self) -> Set[str]:
        return self.asks | set(self.copies) | self.reading


def _seconds(value: Optional[str]) -> int:
    """A Retry-After header, in seconds."""
    try:
        seconds = int(value or "")
    except ValueError:
        return RETRY_SECONDS
    return min(max(seconds, 1), MAX_RETRY_SECONDS)


async def post(url: str, body: Dict[str, Any]) -> None:
    """Send one notification to the relay.

    Raises:
        PushRefused: The relay refused it, or is not one.
        aiohttp.ClientError: It cannot be reached.
        asyncio.TimeoutError: No answer: it may have gone.
    """
    timeout = aiohttp.ClientTimeout(total=TIMEOUT)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        # A redirection would give the address of the phone to someone else.
        async with session.post(url, json=body, allow_redirects=False) as answer:
            if answer.status == 204:
                return
            try:
                code = json.loads(await answer.content.read(4096))["detail"]
            except (ValueError, KeyError, TypeError):
                code = None
            if not isinstance(code, str) or REFUSALS.get(code) != answer.status:
                logger.warning("The relay answered HTTP %s", answer.status)
                code = "unavailable"
            wait = 0
            if code in ("too_many", "unavailable"):
                wait = _seconds(answer.headers.get("Retry-After"))
            raise PushRefused(code, wait)


class PhonePush:
    """Notify the linked phones. Called on the loop of the server."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        send: Callable[[str, Dict[str, Any]], Awaitable[None]] = post,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._db = db
        self._settings = settings
        self._send = send
        self._sleep = sleep
        self._group: Optional[_Group] = None
        # The items an automatic pass left while their sound was read.
        self._reading: Set[str] = set()
        # For each phone, what is still to send, by kind.
        self._outboxes: Dict[int, Dict[str, Dict[str, Any]]] = {}
        self._tasks: Set["asyncio.Task[None]"] = set()

    async def stop(self) -> None:
        """Drop what is still to send (the server stops)."""
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _start(self, work: Any) -> None:
        task: "asyncio.Task[None]" = asyncio.get_running_loop().create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # ------------------------------------------------------------ Addresses

    @property
    def on(self) -> bool:
        """Whether a relay is set."""
        return bool(self._settings.value("push_relay_url"))

    def keep(self, phone_id: int, address: Address) -> None:
        """Keep or replace the address of a phone. Another phone that had the
        same one was this one, linked before: it no longer has it."""
        fields = asdict(address)
        fields["topics"] = [topic for topic in TOPICS if topic in address.topics]
        fields["token"] = self._settings.encrypt(address.token)
        same = [
            other
            for other, (found, _) in self._addresses().items()
            if other != phone_id and found.token == address.token
        ]
        with self._db.transaction() as db:
            db.executemany(
                "UPDATE phones SET push = NULL WHERE id = ?", [(i,) for i in same]
            )
            db.execute(
                "UPDATE phones SET push = ? WHERE id = ?",
                (json.dumps(fields), phone_id),
            )

    def forget(self, phone_id: int, kept: Optional[str] = None) -> None:
        """Forget the address of a phone; with kept, only if it is still that
        one: the app may have given a new one meanwhile."""
        with self._db.transaction() as db:
            db.execute(
                "UPDATE phones SET push = NULL WHERE id = ? AND push = ?"
                if kept is not None
                else "UPDATE phones SET push = NULL WHERE id = ?",
                (phone_id, kept) if kept is not None else (phone_id,),
            )

    def _addresses(self) -> Dict[int, Tuple[Address, str]]:
        """The address of each phone that has one, and how it is kept."""
        with self._db.transaction() as db:
            rows = db.execute(
                "SELECT id, push FROM phones WHERE push IS NOT NULL ORDER BY id"
            ).fetchall()
        found = {}
        for row in rows:
            fields = json.loads(row["push"])
            fields["token"] = self._settings.decrypt(fields["token"])
            # Not readable: the database of another server.
            if fields["token"]:
                found[row["id"]] = (Address(**fields), row["push"])
        return found

    # --------------------------------------------------------------- Events

    def event(self, event: Dict[str, Any]) -> None:
        """Tell an event of server/notify.py, when phones are told of it."""
        code = event["event"]
        if code in PROBLEMS:
            self._tell({"event": PROBLEMS[code]})
        elif code == "renamed" and event["auto"] and event["renamed"]:
            self._sorted(event["renamed"], event["media_type"])
        elif code == "library_checked" and event["auto"]:
            self._tell({"event": code, "count": event["points"]})

    def no_room(self, count: int) -> None:
        """Tell how many downloads of the seedbox wait for room."""
        self._tell({"event": "seedbox_no_room", "count": count})

    def _sorted(self, count: int, media_type: str) -> None:
        if not self.on:
            return
        if self._group is None:
            self._group = _Group()
            self._start(self._close_group())
        self._group.count += count
        self._group.media.add(media_type)

    async def _close_group(self) -> None:
        await self._sleep(GROUP_SECONDS)
        group, self._group = self._group, None
        if group is None:
            return
        message: Dict[str, Any] = {"event": "sorted", "count": group.count}
        if len(group.media) == 1:
            message["media"] = next(iter(group.media))
        # Counted now: the user may have answered meanwhile.
        total = len(self._look().keys) if group.to_check else 0
        for phone_id, (address, _) in self._addresses().items():
            asked = total if "to_check" in address.topics else 0
            if "sorted" in address.topics:
                self._put(
                    phone_id, {**message, "waiting": asked} if asked else dict(message)
                )
            elif asked:
                self._put(phone_id, {"event": "to_check", "count": asked})

    # --------------------------------------------------------- What waits

    def _look(self) -> _Waiting:
        """What waits for the user, as counted on the page To sort."""
        found = _Waiting()
        with self._db.transaction() as db:
            rows = db.execute(
                "SELECT key, files, copies, copies_pending,"
                " folder_pending OR language_pending OR kind_pending"
                " OR status IN (?, ?) AS asks FROM rows WHERE NOT copies_left",
                (STATUS_AMBIGUOUS, STATUS_MISSING),
            ).fetchall()
            files = db.execute("SELECT path FROM to_check").fetchall()
        found.asks.update(f"file:{row['path']}" for row in files)
        for row in rows:
            key = f"row:{row['key']}"
            if row["asks"]:
                found.asks.add(key)
            elif row["copies_pending"]:
                known = verdicts(row)
                if checking(known):
                    found.reading.add(key)
                else:
                    found.copies[key] = sum(
                        1 for v in known or [] if v and v.verdict in (BETTER, UNSURE)
                    )
        return found

    def waiting(self) -> Set[str]:
        """What waits before an automatic pass, to give to passed()."""
        return self._look().keys if self.on else set()

    def passed(self, before: Set[str]) -> None:
        """Tell what an automatic pass left for the user."""
        if not self.on:
            return
        now = self._look()
        self._reading |= now.reading - before
        self._tell_copies(now, set(now.copies) - before)
        if not now.asks - before:
            return
        if self._group is not None:
            self._group.to_check = True
        else:
            self._tell({"event": "to_check", "count": len(now.keys)})

    def sound_read(self) -> None:
        """Tell the better copies that waited for the sound of their tracks
        to be read (FlacReader.on_read)."""
        if not self._reading:
            return
        now = self._look()
        read = self._reading - now.reading
        self._reading &= now.reading
        self._tell_copies(now, set(now.copies) & read)

    def _tell_copies(self, now: _Waiting, new: Set[str]) -> None:
        count = sum(now.copies[key] for key in new)
        if count:
            self._tell({"event": "better_version", "count": count})

    # -------------------------------------------------------------- Sending

    def _tell(self, message: Dict[str, Any]) -> None:
        """Send an event to the phones that follow its topic."""
        if not self.on:
            return
        for phone_id, (address, _) in self._addresses().items():
            if TOPIC_OF[message["event"]] in address.topics:
                self._put(phone_id, dict(message))

    def _put(self, phone_id: int, message: Dict[str, Any]) -> None:
        idle = phone_id not in self._outboxes
        outbox = self._outboxes.setdefault(phone_id, {})
        kind = KINDS.get(message["event"], message["event"])
        older = outbox.pop(kind, None)
        outbox[kind] = _merged(older, message) if older else message
        if idle:
            self._start(self._empty(phone_id, outbox))

    async def _empty(self, phone_id: int, outbox: Dict[str, Dict[str, Any]]) -> None:
        """Send what an outbox holds, then remove it."""
        tried: Set[str] = set()
        try:
            while outbox:
                kind = next(iter(outbox))
                message = outbox.pop(kind)
                try:
                    await self._deliver(phone_id, message)
                    tried.discard(kind)
                    continue
                except PushRefused as exc:
                    code, wait = exc.code, exc.retry_after
                except asyncio.TimeoutError:
                    # Not sent again: it may have gone.
                    code, wait = "no answer", 0
                except aiohttp.ClientError as exc:
                    logger.warning("No relay: %s", type(exc).__name__)
                    code, wait = "unavailable", RETRY_SECONDS
                if code == "too_many" or (code == "unavailable" and kind not in tried):
                    if code == "unavailable":
                        tried.add(kind)
                    # Put back first: what comes during the wait joins it.
                    outbox[kind] = message
                    await self._sleep(wait)
                    self._refresh(outbox)
                    continue
                tried.discard(kind)
                if code not in ("push_off", "no_push_address"):
                    logger.warning(
                        "Phone %s not notified of %s: %s",
                        phone_id,
                        message["event"],
                        code,
                    )
        except Exception as exc:  # noqa: BLE001 - never a reason to stop
            # Not its text: it could hold the address of the phone.
            logger.error("Phone %s not notified: %s", phone_id, type(exc).__name__)
        finally:
            self._outboxes.pop(phone_id, None)

    def _refresh(self, outbox: Dict[str, Dict[str, Any]]) -> None:
        """Count again what waits, after a wait: the user may have answered."""
        total = len(self._look().keys)
        if "to_check" in outbox:
            outbox["to_check"]["count"] = total
            if not total:
                del outbox["to_check"]
        if "waiting" in outbox.get("sorted", {}):
            outbox["sorted"]["waiting"] = total
            if not total:
                del outbox["sorted"]["waiting"]

    async def _deliver(self, phone_id: int, message: Dict[str, Any]) -> None:
        """Send a message to the address the phone has now.

        Raises:
            PushRefused, and what post() raises.
        """
        relay = self._settings.value("push_relay_url")
        if not relay:
            raise PushRefused("push_off")
        address, kept = self._addresses().get(phone_id, (None, None))
        if address is None:
            raise PushRefused("no_push_address")
        body = {
            "platform": address.platform,
            "token": address.token,
            "language": address.language,
            **message,
        }
        try:
            await self._send(f"{relay}/v1/push", body)
        except PushRefused as exc:
            if exc.code == "phone_gone":
                self.forget(phone_id, kept)
            raise

    async def test(self, phone_id: int) -> None:
        """Notify a phone now, whatever its topics.

        Raises:
            PushRefused: It did not go.
        """
        try:
            await self._deliver(phone_id, {"event": "test"})
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            logger.warning("No relay: %s", type(exc).__name__)
            raise PushRefused("unavailable", RETRY_SECONDS) from exc


def _merged(older: Dict[str, Any], newer: Dict[str, Any]) -> Dict[str, Any]:
    """A message that did not go yet, and the next one of its kind."""
    if newer["event"] not in ADDED:
        return newer
    merged = {**older, **newer, "count": older["count"] + newer["count"]}
    if older.get("media") != newer.get("media"):
        merged.pop("media", None)
    return merged
