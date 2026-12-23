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
"""What a notification says, then how each service shows it.

message() turns an event of the notifier (server/notify.py) into a Message,
in the language of the settings: a title, a sentence, fields, names, the
posters and the link to the page of S.O.K Server. Each service then shows
it at its best: a Discord embed, a Telegram photo with link buttons, an
ntfy or Gotify notification with its picture, an e-mail page, a Markdown
text for Apprise. "short" keeps one line: the title and the sentence.

The links only open S.O.K: no button acts on the server from outside.
"""

import html
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

# The colors of the Discord embeds and of the e-mail band: the accent of
# S.O.K, and the caution of a problem.
ACCENT = 0xFB6048
CAUTION = 0xFFB86C

# The names a message lists at most, and the posters of an e-mail.
MAX_LISTED = 10
MAX_POSTERS = 6

# The tabs, as the interface names them (key, English).
TAB_NAMES = {
    "movies": ("movies", "Movies"),
    "tv": ("tv_shows", "TV Shows"),
    "music": ("music", "Music"),
    "books": ("books", "Books"),
    "games": ("games", "Games"),
}

# The kinds of finding of a library check (library/report.py).
KIND_NAMES = {
    "duplicate": "Duplicates",
    "formats": "Several formats",
    "name_format": "Names to fix",
    "wrong_season_folder": "Wrong season folders",
    "empty_folder": "Empty folders",
    "no_media_folder": "Folders without media",
    "missing_episodes": "Missing episodes",
    "missing_tracks": "Missing tracks",
    "missing_volumes": "Missing volumes",
    "suspect_flac": "Suspect FLAC",
    "unidentified": "Not identified",
    "not_compared": "Not compared",
}

# Why the seedbox stopped (server/seedbox.py), {host} in the text.
SEEDBOX_ERRORS = {
    "unreachable": "Nothing answers at {host}.",
    "sftp_port": "{host} speaks SFTP on this port, not FTP: choose SFTP in the settings.",
    "refused": "{host} refused the login.",
    "host_key_changed": "The key of {host} changed: check it in the settings.",
    "certificate": "The certificate of {host} is not valid.",
    "no_folder": "The folder on the seedbox is missing.",
    "arrival": "The arrival folder on the server cannot be written.",
    "cut": "The connection to {host} was cut.",
}

PROBLEMS = ("not_enough_space", "seedbox_problem", "seedbox_no_room", "low_disk")

Translate = Callable[..., str]


LINE_FORMAT = "{label}: {value}"


@dataclass
class Message:
    """What a notification says, before a service shows it."""

    title: str
    text: str = ""
    fields: List[Tuple[str, str]] = field(default_factory=list)
    names: List[str] = field(default_factory=list)
    more: str = ""
    posters: List[str] = field(default_factory=list)
    link: Optional[str] = None
    link_label: str = ""
    problem: bool = False
    lines: List[str] = field(default_factory=list)
    # A field, or a link, on one line of text: French puts a space before
    # the colon.
    line_format: str = LINE_FORMAT

    @property
    def color(self) -> int:
        return CAUTION if self.problem else ACCENT

    @property
    def line(self) -> str:
        """The message in one line ("short")."""
        return f"{self.title} · {self.text}" if self.text else self.title

    def labelled(self, label: str, value: str) -> str:
        """A label and its value on one line, in the language."""
        return self.line_format.replace("{label}", label).replace("{value}", value)

    def plain(self) -> List[str]:
        """The message as lines of text: the sentence, the fields, the
        names and the link (without the title)."""
        lines = [self.text] if self.text else []
        lines += self.lines
        lines += [self.labelled(label, value) for label, value in self.fields]
        lines += [f"• {name}" for name in self.names]
        if self.more:
            lines.append(self.more)
        return lines


def gigabytes(size: Any, t: Translate) -> str:
    """ "42.5 GB", "42,5 Go" in French: a size for a message, in the language
    (bytes, as a number or a text)."""
    number = f"{int(size) / 1000**3:.1f}".removesuffix(".0")
    number = number.replace(".", t("notify_decimal", "."))
    return t("notify_gigabytes", "{n} GB", n=number)


def _posters(event: Dict[str, Any]) -> List[str]:
    return [p for p in event.get("posters", []) if str(p).startswith("http")]


def message(event: Dict[str, Any], t: Translate) -> Message:
    """The Message of an event; t(key, English, **values) translates."""
    msg = _message(event, t)
    msg.line_format = t("notify_line", LINE_FORMAT, label="{label}", value="{value}")
    return msg


def _message(event: Dict[str, Any], t: Translate) -> Message:
    code = event["event"]
    media_type = event.get("media_type")
    tab = ""
    if media_type in TAB_NAMES:
        key, english = TAB_NAMES[media_type]
        tab = t(key, english)
    url = event.get("url")

    def names(values: List[str]) -> Tuple[List[str], str]:
        more = len(values) - MAX_LISTED
        return values[:MAX_LISTED], (
            t("notify_more", "…and {n} more", n=more) if more > 0 else ""
        )

    if code == "test":
        return Message(
            t("notify_title_test", "S.O.K Server"),
            t("notify_test", "S.O.K Server: the notifications work."),
        )
    if code == "summary":
        return _summary(event, t)
    if code == "not_enough_space":
        return Message(
            t("notify_title_blocked", "Automatic sorting blocked"),
            t(
                "notify_body_blocked",
                "Not enough room on {folder}.",
                folder=event["destination"],
            ),
            [
                (t("notify_field_tab", "Tab"), tab),
                (t("notify_field_needed", "Needed"), gigabytes(event["needed"], t)),
                (t("notify_field_free", "Free"), gigabytes(event["free"], t)),
                (t("notify_field_margin", "Kept free"), gigabytes(event["margin"], t)),
            ],
            link=url,
            link_label=t("notify_link_disks", "See your disks"),
            problem=True,
        )
    if code == "seedbox_problem":
        error = event["error"]
        reason = SEEDBOX_ERRORS.get(error, "{host}: {error}.")
        return Message(
            t("notify_title_seedbox_problem", "Seedbox stopped"),
            t(f"notify_seedbox_error_{error}", reason, host=event["host"], error=error)
            + " "
            + t(
                "notify_seedbox_retry",
                "S.O.K tries again and tells you when it is back.",
            ),
            [(t("notify_field_seedbox", "Seedbox"), event["host"])],
            link=url,
            link_label=t("notify_link_seedbox", "Open the seedbox settings"),
            problem=True,
        )
    if code == "seedbox_back":
        return Message(
            t("notify_title_seedbox_back", "Seedbox back"),
            t(
                "notify_body_seedbox_back",
                "{host} answers again after {n} min.",
                host=event["host"],
                n=event["down_minutes"],
            ),
            link=url,
            link_label=t("notify_link_sok", "Open S.O.K"),
        )
    if code == "seedbox_no_room":
        return Message(
            t("notify_title_seedbox_no_room", "Seedbox: not enough room"),
            t(
                "notify_body_seedbox_no_room",
                "{name} waits for room on the server.",
                name=event["name"],
            ),
            [
                (t("notify_field_needed", "Needed"), gigabytes(event["left"], t)),
                (t("notify_field_free", "Free"), gigabytes(event["free"], t)),
            ],
            link=url,
            link_label=t("notify_link_disks", "See your disks"),
            problem=True,
        )
    if code == "library_checked":
        kinds = sorted(event.get("kinds", {}).items(), key=lambda kv: -kv[1])
        return Message(
            t("notify_title_library_checked", "Library checked"),
            t(
                "notify_body_library_checked",
                "Points to look at: {n}",
                n=event["points"],
            ),
            [
                (t(f"notify_kind_{kind}", KIND_NAMES.get(kind, kind)), str(count))
                for kind, count in kinds[:6]
            ],
            link=url,
            link_label=t("notify_link_library", "See the points"),
        )
    if code == "better_version":
        listed, more = names(event["names"])
        n = len(event["names"])
        replaced = event["replaced"]
        return Message(
            t("notify_title_better_replaced", "Better versions replaced: {n}", n=n)
            if replaced
            else t("notify_title_better_waits", "Better versions to choose: {n}", n=n),
            t(
                "notify_body_better_replaced",
                "The old copies went to the S.O.K trash.",
            )
            if replaced
            else t(
                "notify_body_better_waits", "They wait for Replace in {tab}.", tab=tab
            ),
            names=listed,
            more=more,
            posters=_posters(event),
            link=url,
            link_label=t("notify_link_tab", "Open {tab}", tab=tab),
        )
    if code == "low_disk":
        return Message(
            t("notify_title_low_disk", "Disk almost full"),
            t(
                "notify_body_low_disk",
                "{free} free on {path}, under your threshold of {threshold}.",
                free=gigabytes(event["free"], t),
                path=event["path"],
                threshold=gigabytes(event["threshold"], t),
            ),
            [
                (
                    t("notify_field_free", "Free"),
                    f"{gigabytes(event['free'], t)} / {gigabytes(event['total'], t)}",
                ),
                (t("notify_field_folders", "Folders"), ", ".join(event["folders"])),
            ],
            link=url,
            link_label=t("notify_link_disks", "See your disks"),
            problem=True,
        )
    # renamed
    listed, more = names([Path(f["to"]).name for f in event.get("files", [])])
    lines = []
    if event.get("languages_failed"):
        lines.append(
            t(
                "notify_languages_failed",
                "Track languages not written: {n}",
                n=event["languages_failed"],
            )
        )
    if event.get("metadata_failed"):
        lines.append(
            t(
                "notify_metadata_failed",
                "Information not written: {n}",
                n=event["metadata_failed"],
            )
        )
    return Message(
        t("notify_auto_renamed", "Files sorted automatically: {n}", n=event["renamed"])
        if event.get("auto")
        else t("notify_renamed", "Files renamed: {n}", n=event["renamed"]),
        tab,
        names=listed,
        more=more,
        posters=_posters(event),
        link=url,
        link_label=t("notify_link_history", "Open the history"),
        lines=lines,
    )


def _summary(event: Dict[str, Any], t: Translate) -> Message:
    """What waited, in one message: the counts, then a line per event."""
    period = event["period"]
    title = {
        "day": t("notify_title_summary_day", "Today on S.O.K"),
        "hour": t("notify_title_summary_hour", "This hour on S.O.K"),
    }.get(period, t("notify_title_summary_quiet", "While you were away"))
    inner = [message(e, t) for e in event["events"]]
    renamed = sum(int(e.get("renamed", 0)) for e in event["events"])
    fields = []
    if renamed:
        fields.append((t("notify_field_sorted", "Sorted"), str(renamed)))
    better = sum(
        len(e["names"])
        for e in event["events"]
        if e["event"] == "better_version" and not e["replaced"]
    )
    if better:
        fields.append((t("notify_field_better", "Better versions"), str(better)))
    posters: List[str] = []
    for e in event["events"]:
        for poster in _posters(e):
            if poster not in posters:
                posters.append(poster)
    more = len(inner) - MAX_LISTED
    return Message(
        title,
        t("notify_body_summary", "Events: {n}", n=len(inner)),
        fields,
        names=[m.line for m in inner[:MAX_LISTED]],
        more=t("notify_more", "…and {n} more", n=more) if more > 0 else "",
        posters=posters[:MAX_POSTERS],
        link=event.get("url"),
        link_label=t("notify_link_sok", "Open S.O.K"),
    )


# ------------------------------------------------------------- Services


def discord(msg: Message, short: bool, mention: str = "") -> Dict[str, Any]:
    """The body of a Discord webhook: an embed, or one line."""
    lead = f"{mention} " if mention and msg.problem else ""
    if short:
        return {
            "content": f"{lead}**{msg.title}**" + (f" · {msg.text}" if msg.text else "")
        }
    description = "\n".join(
        ([msg.text] if msg.text else [])
        + msg.lines
        + [f"• {name}" for name in msg.names]
        + ([msg.more] if msg.more else [])
        + ([f"[{msg.link_label}]({msg.link})"] if msg.link else [])
    )
    embed: Dict[str, Any] = {
        "title": msg.title,
        "description": description[:4000],
        "color": msg.color,
        "fields": [
            {"name": label, "value": value[:1000] or "—", "inline": True}
            for label, value in msg.fields
        ],
        "footer": {"text": "S.O.K Server"},
    }
    if msg.link:
        embed["url"] = msg.link
    if msg.posters:
        embed["thumbnail"] = {"url": msg.posters[0]}
    body: Dict[str, Any] = {"embeds": [embed]}
    if lead:
        body["content"] = lead.strip()
    return body


def ntfy(msg: Message, short: bool, topic: str, priority: str) -> Dict[str, Any]:
    """The JSON of an ntfy publication."""
    body: Dict[str, Any] = {
        "topic": topic,
        "title": msg.title,
        "message": msg.text if short else "\n".join(msg.plain()) or msg.title,
        "priority": {"high": 4, "urgent": 5}.get(priority, 4) if msg.problem else 3,
        "tags": ["warning"] if msg.problem else ["clapper"],
    }
    if msg.link:
        body["click"] = msg.link
        if not short:
            body["actions"] = [
                {"action": "view", "label": msg.link_label, "url": msg.link}
            ]
    if msg.posters and not short:
        body["attach"] = msg.posters[0]
    return body


def gotify(msg: Message, short: bool) -> Dict[str, Any]:
    """The JSON of a Gotify message, in Markdown."""
    lines = [msg.text] if short else msg.plain()
    if msg.link and not short:
        lines.append(f"[{msg.link_label}]({msg.link})")
    extras: Dict[str, Any] = {"client::display": {"contentType": "text/markdown"}}
    notification: Dict[str, Any] = {}
    if msg.link:
        notification["click"] = {"url": msg.link}
    if msg.posters and not short:
        notification["bigImageUrl"] = msg.posters[0]
    if notification:
        extras["client::notification"] = notification
    return {
        "title": msg.title,
        "message": "\n\n".join(line for line in lines if line) or msg.title,
        "priority": 8 if msg.problem else 5,
        "extras": extras,
    }


def telegram(msg: Message, short: bool, chat: str) -> Tuple[str, Dict[str, Any]]:
    """The method of the Bot API and its JSON: a photo with its caption, or
    a message; HTML, and the link as a button."""
    e = html.escape
    if short:
        text = f"<b>{e(msg.title)}</b>" + (f" · {e(msg.text)}" if msg.text else "")
    else:
        text = "\n".join([f"<b>{e(msg.title)}</b>"] + [e(line) for line in msg.plain()])
    body: Dict[str, Any] = {"chat_id": chat, "parse_mode": "HTML"}
    if msg.link and not short:
        body["reply_markup"] = {
            "inline_keyboard": [[{"text": msg.link_label, "url": msg.link}]]
        }
    if msg.posters and not short:
        return "sendPhoto", {**body, "photo": msg.posters[0], "caption": text[:1024]}
    return "sendMessage", {**body, "text": text[:4096]}


def email(msg: Message, short: bool) -> Tuple[str, str, str]:
    """The subject, the text and the HTML of an e-mail."""
    subject = msg.title + (f" · {msg.text}" if msg.text and short else "")
    text_lines = [msg.text] if short else msg.plain()
    if msg.link:
        text_lines.append(msg.labelled(msg.link_label, msg.link))
    e = html.escape
    color = f"#{msg.color:06X}"
    parts = [
        f'<div style="height:4px;background:{color};border-radius:2px"></div>',
        f'<h2 style="margin:16px 0 6px;font-size:20px">{e(msg.title)}</h2>',
    ]
    if msg.text:
        parts.append(f'<p style="margin:0 0 12px;color:#444">{e(msg.text)}</p>')
    if not short:
        parts += [f'<p style="margin:0 0 6px">{e(line)}</p>' for line in msg.lines]
        if msg.posters:
            parts.append(
                '<div style="margin:8px 0">'
                + "".join(
                    f'<img src="{e(p)}" alt="" width="88" style="margin:0 6px 6px 0;'
                    'border-radius:4px">'
                    for p in msg.posters[:MAX_POSTERS]
                )
                + "</div>"
            )
        if msg.fields:
            parts.append(
                '<table style="border-collapse:collapse;margin:6px 0 12px">'
                + "".join(
                    f'<tr><td style="padding:3px 14px 3px 0;color:#777">{e(label)}</td>'
                    f"<td>{e(value)}</td></tr>"
                    for label, value in msg.fields
                )
                + "</table>"
            )
        if msg.names:
            parts.append(
                '<ul style="margin:0 0 12px;padding-left:18px">'
                + "".join(f"<li>{e(name)}</li>" for name in msg.names)
                + "</ul>"
            )
        if msg.more:
            parts.append(f'<p style="margin:0 0 12px;color:#777">{e(msg.more)}</p>')
    if msg.link:
        parts.append(
            f'<p><a href="{e(msg.link)}" style="display:inline-block;padding:8px 14px;'
            f"background:#FB6048;color:#1F0702;border-radius:7px;text-decoration:none;"
            f'font-weight:600">{e(msg.link_label)}</a></p>'
        )
    page = (
        '<div style="font-family:-apple-system,Segoe UI,sans-serif;font-size:15px;'
        f'max-width:560px;color:#1B1B19">{"".join(parts)}'
        '<p style="margin-top:20px;font-size:12px;color:#999">S.O.K Server</p></div>'
    )
    return subject, "\n".join(text_lines), page


def apprise_body(msg: Message, short: bool) -> Tuple[str, str]:
    """The title and the Markdown body for Apprise."""
    if short:
        return msg.title, msg.text or msg.title
    lines = msg.plain()
    if msg.link:
        lines.append(f"[{msg.link_label}]({msg.link})")
    return msg.title, "\n\n".join(line for line in lines if line) or msg.title
