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
"""The notifications of S.O.K Server.

The events, each in a box of the settings (NOTIFY_EVENTS):

- renamed: files renamed, by hand or by the automatic sorting;
- blocked ("not_enough_space"): the automatic sorting has no room for a tab;
- seedbox ("seedbox_problem", "seedbox_back", "seedbox_no_room"): told once
  when a problem starts, once when it is over, once per item without room;
- library_checked: a check of the library ended, with its points;
- better_version: a better version waits for Replace, or was replaced;
- low_disk: a disk of the folders went under the threshold of the settings
  (low_disk_gb), told once until it is above it again.

Each target set in the settings gets the events it chose:

- Discord: an embed (color, fields, poster, link) through a webhook;
- ntfy and Gotify: a notification of the phone, with its poster and link;
- Telegram: a message of a bot, a photo with its caption, the link as a
  button;
- e-mail: an HTML page and its text, through an SMTP server;
- Apprise: a title and a Markdown body to any service it knows;
- Jellyfin and Plex: a refresh of their libraries, after a rename only;
- a webhook: the event as JSON, for Home Assistant, n8n…;
- a script: the command of SOK_AFTER_RENAME, run without a shell, with the
  JSON on its standard input and SOK_EVENT, SOK_MEDIA_TYPE, SOK_RENAMED and
  SOK_AUTO in its environment.

How a target is told (Settings.notify_prefs): its events and media types,
the detail of its messages, and when. The problems (PROBLEMS) always go at
once. The rest goes at once, or waits in the table notify_queue: for the
end of the quiet hours, for the next hour, or for the daily summary. What
waited goes as one "summary" event ({"period", "events"}), or as itself
when it is alone and not a daily summary.

With the address of the server (public_url), each event carries "url": the
page of S.O.K Server it is about. What a message says, and how each
service shows it, is in notify_render.py.

The linked phones are not a target of the settings: each one chose its own
topics in the app. send() gives each event to server/push.py too, which
keeps those a phone is told of.

A target that fails is logged and does not stop the others, nor the rename.
"""

import asyncio
import json
import logging
import os
import shlex
import smtplib
import ssl
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

import aiohttp

from sok.server import notify_render as render
from sok.config.config_manager import ConfigManager
from sok.server.db import Database
from sok.server.disks import disks
from sok.server.push import PhonePush
from sok.server.settings import (
    MEDIA_TYPES,
    NOTIFY_TARGETS,
    REFRESH_TARGETS,
    SCRIPT_VARIABLE,
    Settings,
)

logger = logging.getLogger(__name__)

TARGETS = NOTIFY_TARGETS

# The box of the settings each event code belongs to.
CATEGORY = {
    "renamed": "renamed",
    "not_enough_space": "blocked",
    "seedbox_problem": "seedbox",
    "seedbox_back": "seedbox",
    "seedbox_no_room": "seedbox",
    "library_checked": "library_checked",
    "better_version": "better_version",
    "low_disk": "low_disk",
}
# Sent at once, even in the quiet hours; Discord mentions on them.
PROBLEMS = ("not_enough_space", "seedbox_problem", "seedbox_no_room", "low_disk")

# The page of S.O.K Server of each event, under public_url.
PAGES = {
    "renamed": "/history",
    "not_enough_space": "/",
    "seedbox_problem": "/settings/seedbox",
    "seedbox_back": "/",
    "seedbox_no_room": "/",
    "library_checked": "/library",
    "low_disk": "/",
    "summary": "/history",
}

# Seconds given to a target to answer, and to the script to end.
TIMEOUT = 15
SCRIPT_TIMEOUT = 300
# Seconds between two looks at the queue, and between two looks at the disks.
TICK = 60
DISK_EVERY = 3600

# The public server of ntfy, the Bot API of Telegram, the ports of SMTP.
NTFY_SERVER = "https://ntfy.sh"
TELEGRAM_API = "https://api.telegram.org"
SMTP_PORTS = {"ssl": 465, "starttls": 587, "none": 25}

# What the notifier remembers between two starts, in the options table.
LOW_DISK_OPTION = "notify_state_low_disk"
SEEDBOX_OPTION = "notify_state_seedbox"

# (method, url, headers, json) → HTTP status.
Request = Callable[[str, str, Dict[str, str], Optional[Any]], Awaitable[int]]
# url → (HTTP status, JSON answer).
GetJson = Callable[[str], Awaitable[Tuple[int, Dict[str, Any]]]]


class NotifyError(Exception):
    """A target that did not take the notification: why, in a few words."""


@dataclass
class Mail:
    """An e-mail to send through an SMTP server."""

    host: str
    port: int
    security: str
    user: str
    password: str
    sender: str
    receivers: List[str]
    subject: str
    text: str
    page: str


def send_mail(mail: Mail) -> None:
    """Send an e-mail (blocks: run it in a thread)."""
    letter = EmailMessage()
    letter["Subject"] = mail.subject
    letter["From"] = mail.sender
    letter["To"] = ", ".join(mail.receivers)
    letter.set_content(mail.text)
    letter.add_alternative(mail.page, subtype="html")
    context = ssl.create_default_context()
    smtp: smtplib.SMTP
    if mail.security == "ssl":
        smtp = smtplib.SMTP_SSL(mail.host, mail.port, timeout=TIMEOUT, context=context)
    else:
        smtp = smtplib.SMTP(mail.host, mail.port, timeout=TIMEOUT)
    with smtp:
        if mail.security == "starttls":
            smtp.starttls(context=context)
        if mail.user:
            smtp.login(mail.user, mail.password)
        smtp.send_message(letter)


def apprise_notify(
    url: str, title: str, body: str, problem: bool, poster: Optional[str]
) -> bool:
    """Send through Apprise (blocks: run it in a thread); whether it went."""
    import apprise

    sender = apprise.Apprise()
    if not sender.add(url):
        raise NotifyError("Apprise does not know this address")
    attach = apprise.AppriseAttachment(poster) if poster else None
    return bool(
        sender.notify(
            title=title,
            body=body,
            body_format=apprise.NotifyFormat.MARKDOWN,
            notify_type=apprise.NotifyType.WARNING
            if problem
            else apprise.NotifyType.INFO,
            attach=attach,
        )
    )


def _local_now() -> datetime:
    return datetime.now().astimezone()


def _clock_of(value: str, day: datetime) -> datetime:
    """The moment "HH:MM" of the day of `day`, in its zone."""
    hours, minutes = (int(part) for part in value.split(":"))
    return day.replace(hour=hours, minute=minutes, second=0, microsecond=0)


def in_quiet_hours(pref: Dict[str, Any], now: datetime) -> bool:
    """Whether now is in the quiet hours of a target."""
    if not pref["quiet"]:
        return False
    start = _clock_of(pref["quiet_from"], now)
    end = _clock_of(pref["quiet_to"], now)
    if start <= end:
        return start <= now < end
    return now >= start or now < end


async def http_request(
    method: str, url: str, headers: Dict[str, str], body: Optional[Any]
) -> int:
    """Send a request; returns its status."""
    timeout = aiohttp.ClientTimeout(total=TIMEOUT)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.request(method, url, headers=headers, json=body) as answer:
            return answer.status


async def http_get_json(url: str) -> Tuple[int, Dict[str, Any]]:
    """GET a JSON answer; (status, JSON, {} when it is not)."""
    timeout = aiohttp.ClientTimeout(total=TIMEOUT)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url) as answer:
            try:
                return answer.status, await answer.json(content_type=None)
            except (ValueError, aiohttp.ContentTypeError):
                return answer.status, {}


class Notifier:
    """Send the events to the targets of the settings, at once or later."""

    def __init__(
        self,
        settings: Settings,
        config: ConfigManager,
        request: Request = http_request,
        db: Optional[Database] = None,
        now: Callable[[], datetime] = _local_now,
        clock: Callable[[], float] = time.monotonic,
        mail: Callable[[Mail], None] = send_mail,
        apprise: Callable[..., bool] = apprise_notify,
        get_json: GetJson = http_get_json,
        push: Optional[PhonePush] = None,
    ) -> None:
        self._settings = settings
        self._config = config
        self._request = request
        self._db = db
        self._now = now
        self._clock = clock
        self._mail = mail
        self._apprise = apprise
        self._get_json = get_json
        self._push = push
        self._disks_at: Optional[float] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        # The notifications on their way: a task needs a reference.
        self._tasks: set = set()

    # ------------------------------------------------------------- Events

    def _later(self, make: Callable[[], Awaitable[Any]]) -> None:
        """Run make() as a task of the loop of the server: from the loop, or
        from a thread (a comparison of copies runs in one)."""
        try:
            loop: Optional[asyncio.AbstractEventLoop] = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is None:
            if self._loop is None or self._loop.is_closed():
                logger.warning("Notification dropped: the server is not running")
                return
            self._loop.call_soon_threadsafe(self._later, make)
            return
        self._loop = loop
        task: asyncio.Task[Any] = loop.create_task(make())  # type: ignore[arg-type]
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def renamed_later(self, event: Dict[str, Any]) -> None:
        """Send a rename in the background (called by the Renamer)."""
        self._later(lambda: self.renamed(event))

    async def renamed(self, event: Dict[str, Any]) -> Dict[str, Optional[str]]:
        """Send a rename.

        Args:
            event: {"media_type", "auto", "renamed", "files": [{"from",
                "to"}]}, "languages_failed" (videos renamed whose track
                languages were not written) and "metadata_failed" (whose
                information was not); "event" and "date" are added.

        Returns:
            For each target that got it now, None when it worked, else why
            it failed.
        """
        return await self.send({"event": "renamed", **event})

    def problem_later(self, event: Dict[str, Any]) -> None:
        """Send a problem in the background (called by the Renamer)."""
        self._later(lambda: self.problem(event))

    async def problem(self, event: Dict[str, Any]) -> Dict[str, Optional[str]]:
        """Send a problem of the automatic sorting.

        Args:
            event: {"media_type", "auto", "code", ...the details of the
                code}; "event" (the code), "date", "renamed" (0) and "files"
                ([]) are added.
        """
        return await self.send(
            {
                "event": event["code"],
                "renamed": 0,
                "files": [],
                **{k: v for k, v in event.items() if k != "code"},
            }
        )

    def send_later(self, event: Dict[str, Any]) -> None:
        """Send any event in the background."""
        self._later(lambda: self.send(event))

    async def send(self, event: Dict[str, Any]) -> Dict[str, Optional[str]]:
        """Send an event to the targets that want it: at once, or into the
        queue (see the module).

        Returns:
            For each target that got it now, None when it worked, else why
            it failed.
        """
        event = self._complete(event)
        if self._push is not None:
            self._push.event(event)
        prefs = self._settings.notify_prefs()
        now = self._now()
        results: Dict[str, Optional[str]] = {}
        for target in self._targets():
            pref = prefs[target]
            if not self._wants(target, pref, event):
                continue
            if self._at_once(pref, event, now):
                results[target] = await self._send(target, event, pref)
            else:
                self._queue(target, event)
        return results

    def _complete(self, event: Dict[str, Any]) -> Dict[str, Any]:
        event = {
            "date": self._now().astimezone(timezone.utc).isoformat(timespec="seconds"),
            "media_type": None,
            "auto": True,
            "renamed": 0,
            **event,
        }
        base = str(self._settings.value("public_url") or "")
        if base and "url" not in event:
            page = PAGES.get(event["event"])
            if event["event"] == "better_version" and event.get("media_type"):
                page = f"/{event['media_type']}"
            if page:
                event["url"] = base + page
        return event

    @staticmethod
    def _wants(target: str, pref: Dict[str, Any], event: Dict[str, Any]) -> bool:
        code = event["event"]
        if target in REFRESH_TARGETS:
            return code == "renamed"
        if code == "summary":
            return True
        if CATEGORY.get(code) not in pref["events"]:
            return False
        media_type = event.get("media_type")
        return media_type is None or media_type in pref["media"]

    @staticmethod
    def _at_once(pref: Dict[str, Any], event: Dict[str, Any], now: datetime) -> bool:
        if event["event"] in PROBLEMS:
            return True
        return pref["delivery"] == "now" and not in_quiet_hours(pref, now)

    # ------------------------------------------------------- Seedbox, check

    def seedbox_pass(self, host: str, last: Dict[str, Any]) -> None:
        """After a pass of the seedbox (SeedboxRunner.on_pass): tell when a
        problem starts, when it is over and each item without room, once."""
        state: Dict[str, Any] = self._option(SEEDBOX_OPTION) or {
            "problem": None,
            "no_room": [],
        }
        events: List[Dict[str, Any]] = []
        if last.get("error"):
            if not state["problem"]:
                state["problem"] = {"error": last["error"], "since": last["date"]}
                events.append(
                    {
                        "event": "seedbox_problem",
                        "host": host,
                        "error": last["error"],
                        "detail": last.get("detail", ""),
                        "since": last["date"],
                    }
                )
        else:
            if state["problem"]:
                since = datetime.fromisoformat(state["problem"]["since"])
                down = datetime.fromisoformat(last["date"]) - since
                events.append(
                    {
                        "event": "seedbox_back",
                        "host": host,
                        "down_minutes": max(1, round(down.total_seconds() / 60)),
                        "fetched": len(last.get("fetched", [])),
                    }
                )
                state["problem"] = None
            items: Dict[str, Dict[str, Any]] = {}
            for wait in last.get("no_room", []):
                item = wait["path"].split("/")[0]
                if item not in items:
                    items[item] = {"left": 0, "free": wait["free"]}
                items[item]["left"] += wait["left"]
            told: List[str] = list(state.get("no_room") or [])
            if self._push is not None and any(item not in told for item in items):
                # A phone is told once, of all that wait.
                self._push.no_room(len(items))
            for item, wait in items.items():
                if item not in told:
                    events.append(
                        {"event": "seedbox_no_room", "host": host, "name": item, **wait}
                    )
            state["no_room"] = list(items)
        self._set_option(SEEDBOX_OPTION, state)
        for event in events:
            self.send_later(event)

    def library_checked(self, report: Any, started: str, auto: bool) -> None:
        """After a check of the library that ended (Library.on_checked)."""
        kinds: Dict[str, int] = {}
        for finding in report.findings:
            kinds[finding.kind] = kinds.get(finding.kind, 0) + 1
        seconds = (
            datetime.now(timezone.utc) - datetime.fromisoformat(started)
        ).total_seconds()
        self.send_later(
            {
                "event": "library_checked",
                "auto": auto,
                "points": len(report.findings),
                "kinds": kinds,
                "seconds": max(0, round(seconds)),
            }
        )

    def better_version(
        self,
        media_type: str,
        names: List[str],
        replaced: bool,
        posters: Optional[List[str]] = None,
    ) -> None:
        """Better versions that wait for Replace (Searcher.on_better), or
        that a rename replaced on its own; one event per tab."""
        if names:
            self.send_later(
                {
                    "event": "better_version",
                    "media_type": media_type,
                    "replaced": replaced,
                    "names": names,
                    "posters": [p for p in posters or [] if p][: render.MAX_POSTERS],
                }
            )

    # ---------------------------------------------------------- The task

    async def run(self) -> None:
        """Look at the queue and the disks forever, from a minute after the
        start (a task of the server)."""
        self._loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(TICK)
            try:
                await self.tick()
            except Exception as exc:  # noqa: BLE001 - the task must go on
                logger.exception("Notifications failed", exc_info=exc)

    async def tick(self) -> None:
        """Send what is due in the queue; look at the disks once an hour."""
        await self.flush()
        if self._disks_at is None or self._clock() - self._disks_at >= DISK_EVERY:
            self._disks_at = self._clock()
            await self.check_disks()

    async def flush(self) -> None:
        """Send what waited, for each target whose moment came."""
        if self._db is None:
            return
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT id, target, event, date FROM notify_queue ORDER BY id"
            ).fetchall()
        if not rows:
            return
        targets = self._targets()
        prefs = self._settings.notify_prefs()
        now = self._now()
        by_target: Dict[str, List[Any]] = {}
        for row in rows:
            by_target.setdefault(row["target"], []).append(row)
        for target, queued in by_target.items():
            if target not in targets:
                self._unqueue([row["id"] for row in queued])
                continue
            pref = prefs[target]
            period = self._due(pref, datetime.fromisoformat(queued[0]["date"]), now)
            if period is None:
                continue
            events = [json.loads(row["event"]) for row in queued]
            self._unqueue([row["id"] for row in queued])
            event = (
                events[0]
                if len(events) == 1 and period != "day"
                else self._complete(
                    {"event": "summary", "period": period, "events": events}
                )
            )
            await self._send(target, event, pref)

    @staticmethod
    def _due(pref: Dict[str, Any], oldest: datetime, now: datetime) -> Optional[str]:
        """The period of the summary due now ("quiet", "hour" or "day"), or
        None when the queue of a target waits."""
        if in_quiet_hours(pref, now):
            return None
        if pref["delivery"] == "hourly":
            hour = now.replace(minute=0, second=0, microsecond=0)
            return "hour" if oldest < hour else None
        if pref["delivery"] == "daily":
            at = _clock_of(pref["daily_at"], now)
            if now < at:
                at -= timedelta(days=1)
            return "day" if oldest < at else None
        return "quiet"

    def _queue(self, target: str, event: Dict[str, Any]) -> None:
        if self._db is None:
            return
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO notify_queue (target, event, date) VALUES (?, ?, ?)",
                (target, json.dumps(event), event["date"]),
            )

    def _unqueue(self, ids: List[int]) -> None:
        assert self._db is not None
        with self._db.transaction() as conn:
            conn.executemany(
                "DELETE FROM notify_queue WHERE id = ?", [(i,) for i in ids]
            )

    async def check_disks(self) -> None:
        """Tell each disk of the folders that went under low_disk_gb, once
        until it is above it again."""
        threshold = int(self._settings.value("low_disk_gb")) * 1_000_000_000
        folders = self._settings.folders()
        ordered = [path for media_type in MEDIA_TYPES for path in folders[media_type]]
        found = await asyncio.to_thread(disks, ordered + self._settings.sources())
        told = set(self._option(LOW_DISK_OPTION) or [])
        low = set()
        for disk in found:
            if not threshold or disk["free"] >= threshold:
                continue
            low.add(disk["path"])
            if disk["path"] not in told:
                await self.send(
                    {
                        "event": "low_disk",
                        "path": disk["path"],
                        "folders": disk["folders"],
                        "free": disk["free"],
                        "total": disk["total"],
                        "threshold": threshold,
                    }
                )
        self._set_option(LOW_DISK_OPTION, sorted(low))

    def _option(self, key: str) -> Any:
        if self._db is None:
            return None
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT value FROM options WHERE key = ?", (key,)
            ).fetchone()
        return json.loads(row["value"]) if row else None

    def _set_option(self, key: str, value: Any) -> None:
        if self._db is None:
            return
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO options (key, value) VALUES (?, ?)",
                (key, json.dumps(value)),
            )

    # ------------------------------------------------------------ Sending

    async def test(self, target: str) -> Optional[str]:
        """Send a test to one target; None when it worked, else why not.

        Raises:
            ValueError: An unknown target.
        """
        if target not in TARGETS:
            raise ValueError(target)
        if target not in self._targets():
            return "not_set"
        event = self._complete({"event": "test", "auto": False})
        event["files"] = []
        return await self._send(target, event, self._settings.notify_prefs()[target])

    def _targets(self) -> List[str]:
        values = self._settings.notify_values()
        targets = []
        if "discord_url" in values:
            targets.append("discord")
        if "ntfy_topic" in values:
            targets.append("ntfy")
        if "gotify_url" in values and "gotify_token" in values:
            targets.append("gotify")
        if "telegram_token" in values and "telegram_chat" in values:
            targets.append("telegram")
        if "smtp_host" in values and "smtp_to" in values:
            targets.append("email")
        if "apprise_url" in values:
            targets.append("apprise")
        if "jellyfin_url" in values and "jellyfin_key" in values:
            targets.append("jellyfin")
        if "plex_url" in values and "plex_token" in values:
            targets.append("plex")
        if "webhook_url" in values:
            targets.append("webhook")
        if os.environ.get(SCRIPT_VARIABLE, "").strip():
            targets.append("script")
        return targets

    async def _send(
        self, target: str, event: Dict[str, Any], pref: Dict[str, Any]
    ) -> Optional[str]:
        try:
            if target == "script":
                await self._run_script(event)
            elif target == "email":
                await self._send_mail(event, pref)
            elif target == "apprise":
                await self._send_apprise(event, pref)
            else:
                await self._post(target, event, pref)
        except Exception as exc:  # noqa: BLE001 - a target must not stop others
            reason = str(exc) or type(exc).__name__
            logger.warning("Notification to %s failed: %s", target, reason)
            return reason[:300]
        return None

    def message(self, event: Dict[str, Any]) -> render.Message:
        """What an event says, in the language of the settings."""
        texts = self._config.load_language()

        def t(key: str, english: str, **values: Any) -> str:
            return (texts.get(key) or english).format(**values)

        return render.message(event, t)

    async def _post(
        self, target: str, event: Dict[str, Any], pref: Dict[str, Any]
    ) -> None:
        values = self._settings.notify_values()
        short = pref["detail"] == "short"
        calls: List[Tuple[str, str, Dict[str, str], Optional[Any]]] = []
        if target == "discord":
            body = render.discord(self.message(event), short, pref["mention"])
            calls.append(("POST", values["discord_url"], {}, body))
        elif target == "ntfy":
            server = values.get("ntfy_url") or NTFY_SERVER
            headers = (
                {"Authorization": f"Bearer {values['ntfy_token']}"}
                if "ntfy_token" in values
                else {}
            )
            body = render.ntfy(
                self.message(event),
                short,
                values["ntfy_topic"],
                values.get("ntfy_priority", "high"),
            )
            calls.append(("POST", server, headers, body))
        elif target == "gotify":
            calls.append(
                (
                    "POST",
                    f"{values['gotify_url']}/message",
                    {"X-Gotify-Key": values["gotify_token"]},
                    render.gotify(self.message(event), short),
                )
            )
        elif target == "telegram":
            msg = self.message(event)
            base = f"{TELEGRAM_API}/bot{values['telegram_token']}"
            method, body = render.telegram(msg, short, values["telegram_chat"])
            calls.append(("POST", f"{base}/{method}", {}, body))
            # Telegram refuses a photo it cannot fetch, or a button to an
            # address it does not take (localhost): then the text alone.
            if method != "sendMessage" or "reply_markup" in body:
                _, plain = render.telegram(
                    render.Message(
                        msg.title,
                        msg.text,
                        msg.fields,
                        msg.names,
                        msg.more,
                        line_format=msg.line_format,
                    ),
                    short,
                    values["telegram_chat"],
                )
                calls.append(("POST", f"{base}/sendMessage", {}, plain))
        elif target == "jellyfin":
            calls.append(
                (
                    "POST",
                    f"{values['jellyfin_url']}/Library/Refresh",
                    {"X-Emby-Token": values["jellyfin_key"]},
                    None,
                )
            )
        elif target == "plex":
            calls.append(
                (
                    "GET",
                    f"{values['plex_url']}/library/sections/all/refresh",
                    {"X-Plex-Token": values["plex_token"]},
                    None,
                )
            )
        else:
            calls.append(("POST", values["webhook_url"], {}, event))
        status = 0
        for call in calls:
            status = await self._request(*call)
            if status < 400:
                return
        raise NotifyError(f"HTTP {status}")

    async def _send_mail(self, event: Dict[str, Any], pref: Dict[str, Any]) -> None:
        values = self._settings.notify_values()
        subject, text, page = render.email(
            self.message(event), pref["detail"] == "short"
        )
        security = values.get("smtp_security", "ssl")
        port = int(values.get("smtp_port") or SMTP_PORTS[security])
        receivers = [a.strip() for a in values["smtp_to"].split(",") if a.strip()]
        await asyncio.to_thread(
            self._mail,
            Mail(
                host=values["smtp_host"],
                port=port,
                security=security,
                user=values.get("smtp_user", ""),
                password=values.get("smtp_password", ""),
                sender=values.get("smtp_from")
                or values.get("smtp_user")
                or receivers[0],
                receivers=receivers,
                subject=subject,
                text=text,
                page=page,
            ),
        )

    async def _send_apprise(self, event: Dict[str, Any], pref: Dict[str, Any]) -> None:
        msg = self.message(event)
        title, body = render.apprise_body(msg, pref["detail"] == "short")
        poster = msg.posters[0] if msg.posters and pref["detail"] != "short" else None
        sent = await asyncio.to_thread(
            self._apprise,
            self._settings.notify_values()["apprise_url"],
            title,
            body,
            msg.problem,
            poster,
        )
        if not sent:
            raise NotifyError("Apprise could not send it")

    async def telegram_chats(self, token: Optional[str] = None) -> List[Dict[str, str]]:
        """The chats that wrote to the bot lately, newest first: {"id",
        "title"}; the token typed, else the saved one.

        Raises:
            NotifyError: no token, or Telegram refused it.
        """
        token = token or self._settings.notify_values().get("telegram_token")
        if not token:
            raise NotifyError("not_set")
        status, answer = await self._get_json(f"{TELEGRAM_API}/bot{token}/getUpdates")
        if status >= 400 or not answer.get("ok"):
            raise NotifyError(f"HTTP {status}")
        chats: Dict[str, str] = {}
        for update in reversed(answer.get("result", [])):
            for key in ("message", "channel_post", "my_chat_member"):
                chat = (update.get(key) or {}).get("chat")
                if chat and str(chat["id"]) not in chats:
                    chats[str(chat["id"])] = (
                        chat.get("title")
                        or " ".join(
                            filter(
                                None, [chat.get("first_name"), chat.get("last_name")]
                            )
                        )
                        or chat.get("username", "")
                    )
        return [{"id": chat_id, "title": title} for chat_id, title in chats.items()]

    async def _run_script(self, event: Dict[str, Any]) -> None:
        command = shlex.split(os.environ.get(SCRIPT_VARIABLE, ""))
        environment = {
            **os.environ,
            "SOK_EVENT": event["event"],
            "SOK_MEDIA_TYPE": event.get("media_type") or "",
            "SOK_RENAMED": str(event.get("renamed", 0)),
            "SOK_AUTO": "1" if event.get("auto") else "0",
        }
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            env=environment,
        )
        try:
            _, errors = await asyncio.wait_for(
                process.communicate(json.dumps(event).encode()), SCRIPT_TIMEOUT
            )
        except asyncio.TimeoutError:
            process.kill()
            raise NotifyError(f"no end after {SCRIPT_TIMEOUT} s")
        if process.returncode:
            detail = errors.decode(errors="replace").strip().splitlines()
            raise NotifyError(
                f"exit code {process.returncode}"
                + (f": {detail[-1]}" if detail else "")
            )
