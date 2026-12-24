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
"""The settings of S.O.K Server.

The settings shared with the desktop app (formats, file mode, behavior,
language, API keys) stay in config.json through the ConfigManager, where
the core reads them. The folders and the settings only the server has
(SERVER_SETTINGS) are in the database. A key never leaves the server: the settings only say whether it
is set, and whether an environment variable locks it.
"""

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from cryptography.fernet import InvalidToken

from sok.config.api_registry import get_all_services, get_services_by_media_type
from sok.config.config_manager import ConfigManager
from sok.core.history import FILE_MODES, LINK, MOVE
from sok.core.utils import natural_key
from sok.file_operations.base_operations import can_hard_link
from sok.file_operations.subtitle_language import WORD_LANGUAGES
from sok.server.db import Database

# The settings the server shows and changes, with their type.
BOOL_SETTINGS = (
    "create_folders",
    "skip_duplicates",
    "backup_before_rename",
    "subtitles_follow_video",
    "download_posters",
)
FORMAT_SETTINGS = (
    "movie_format",
    "video_format",
    "music_format",
    "book_format",
    "comic_format",
    "game_format",
)
# The service searched for each media type of the registry.
PREFERRED_API_SETTINGS = {
    "preferred_api_video": "video",
    "preferred_api_music": "music",
    "preferred_api_books": "books",
    "preferred_api_games": "games",
}
# The settings of the server only, with their default value: the automatic
# sorting of the source folders, and the minutes between two checks.
SERVER_SETTINGS: Dict[str, Any] = {
    "auto_sort": False,
    "auto_sort_minutes": 5,
    # The room a rename leaves free on each disk it copies to, in GB.
    "free_space_margin_gb": 1,
    # Convert the MP4, M4V, MOV, TS and AVI videos to MKV while renaming
    # them, in copy or move mode only (file_operations/remux.py).
    "convert_to_mkv": False,
    # Write the languages S.O.K is sure of into the audio and subtitle
    # tracks without one, in copy or move mode only
    # (file_operations/track_languages.py).
    "fill_track_languages": False,
    # Write the information of the movie or episode (title, year, director,
    # genres, summary, poster) into the MKV and MP4 videos, in copy or move
    # mode only (file_operations/file_metadata.py).
    "write_metadata": False,
    # When a track has no language S.O.K is sure of: "sort" anyway, or the
    # row waits for a choice ("wait_audio": for an audio track, "wait_all":
    # for an audio or subtitle track). See tracks.unsure.
    "unsure_languages": "sort",
    # Check the library each week, at night (server/library.py).
    "library_weekly": True,
    # The days a file stays in the S.O.K trash of the library check.
    "library_trash_days": 30,
    # A movie or an episode the library has in a lower quality, when that is
    # sure: replaced without asking, the old copy to the S.O.K trash
    # (server/copies.py). Off, it waits for Replace.
    "auto_replace": False,
    # Music: a track in a lossless format (FLAC) replaces the same track in
    # a lossy one (MP3) the library has, as a better version; off, both stay.
    "music_better_version": False,
    # Music: read the sound of each FLAC, WAV and AIFF with trueflac
    # (library/flac_check.py), at the analysis and at the library check; a
    # suspect one (likely made from a lossy file) is flagged, never a better
    # version.
    "find_suspect_flac": True,
    # Write the artist, album, title, numbers, year, genre, cover and
    # MusicBrainz ids of the album found into the music tracks, in copy or
    # move mode only (file_operations/album_tags.py): the empty fields, or
    # all of them with music_replace_tags.
    "music_write_tags": False,
    "music_replace_tags": False,
    # Write the series and the number of a book or a comic into the file,
    # ComicInfo.xml of a CBZ or the package of an EPUB, in copy or move mode
    # only (file_operations/book_sheets.py): the empty fields, or all of
    # them with book_replace_series.
    "book_write_series": False,
    "book_replace_series": False,
    # The address of S.O.K Server seen from outside (https://sok.example),
    # for the links of the notifications; empty: no links.
    "public_url": "",
    # The address of the relay that passes the notifications on to Apple and
    # Google, for the linked phones (server/push.py): the one of Opale, until
    # the user gives another. Emptied, it stays empty and none is sent.
    "push_relay_url": "https://push.opalehq.dev",
    # Tell when a disk of the folders has less free room than this, in GB;
    # 0: never (server/notify.py).
    "low_disk_gb": 50,
}
# The addresses among them: http:// or https://, or empty.
URL_SETTINGS = ("public_url", "push_relay_url")
UNSURE_LANGUAGES = ("sort", "wait_audio", "wait_all")

# The seedbox (server/seedbox.py), kept as one JSON object in the options
# table. The password and the key are encrypted with the key of the server
# (ConfigManager.fernet) and never sent back. The data model allows several
# seedboxes; the settings show one, "main".
SEEDBOX_OPTION = "seedbox"
SEEDBOX_PROTOCOLS = ("sftp", "ftps", "ftp")
SEEDBOX_SECRETS = ("password", "key")
SEEDBOX_DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "protocol": "sftp",
    "host": "",
    "port": None,
    "username": "",
    # "password", or "key" (SFTP only).
    "auth": "password",
    "password": "",
    "key": "",
    "key_type": "",
    "remote_folder": "",
    "arrival": "",
    # MB/s; None for no limit.
    "rate_mb": None,
    # Minutes between two passes, apart from the automatic sorting.
    "minutes": 5,
}
SEEDBOX_RATE_MB = (0, 10_000)

# The missing subtitles (server/subtitles.py), one JSON object in the options
# table; the password of the OpenSubtitles account is encrypted like the one
# of the seedbox and never sent back.
SUBTITLES_OPTION = "subtitles"
# Where the subtitles of the sorted videos go: next to them, or into the MKV.
BESIDE = "beside"
IN_MKV = "mkv"
SUBTITLES_DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    # Also for those that came with the videos, downloads on or off.
    "place": BESIDE,
    # The languages wanted, codes of subtitle_language ("fr", "pt-BR").
    "languages": [],
    "username": "",
    "password": "",
}
AUTO_SORT_MINUTES = (1, 1440)
FREE_SPACE_MARGIN_GB = (0, 10_000)
LIBRARY_TRASH_DAYS = (1, 365)
LOW_DISK_GB = (0, 100_000)

# How each target of the notifications is told (server/notify.py), kept as
# one JSON object in the options table: per target, the events it gets
# (the boxes of the settings), the media types, the detail, the delivery
# (now, hourly or a daily summary at daily_at), the quiet hours (only the
# problems pass) and, for Discord, a mention on the problems. Not under
# "notify_": those options are the fields of the targets.
NOTIFY_PREFS_OPTION = "notification_prefs"
NOTIFY_EVENTS = (
    "renamed",
    "blocked",
    "seedbox",
    "library_checked",
    "better_version",
    "low_disk",
)
NOTIFY_TARGETS = (
    "discord",
    "ntfy",
    "gotify",
    "telegram",
    "email",
    "apprise",
    "jellyfin",
    "plex",
    "webhook",
    "script",
)
# Jellyfin and Plex refresh their libraries after a rename: nothing else.
REFRESH_TARGETS = ("jellyfin", "plex")
NOTIFY_DETAILS = ("long", "short")
NOTIFY_DELIVERIES = ("now", "hourly", "daily")
NOTIFY_PREF_DEFAULTS: Dict[str, Any] = {
    "events": list(NOTIFY_EVENTS),
    "media": ["movies", "tv", "music", "books", "games"],
    "detail": "long",
    "delivery": "now",
    "daily_at": "20:00",
    "quiet": False,
    "quiet_from": "23:00",
    "quiet_to": "08:00",
    "mention": "",
}
# The webhook and the script get the new events only once chosen: their
# readers expect the JSON of a rename or of a problem of the sorting.
NOTIFY_FIRST_EVENTS = {
    "webhook": ["renamed", "blocked"],
    "script": ["renamed", "blocked"],
    "jellyfin": ["renamed"],
    "plex": ["renamed"],
}
CLOCK = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

# Where the server tells that files were renamed (see notify.py), kept in
# the options table as notify_<field>. The secret ones are never sent back:
# the settings only say whether they are set. An empty value removes one.
NOTIFY_FIELDS = {
    "discord_url": True,
    "webhook_url": True,
    "jellyfin_url": False,
    "jellyfin_key": True,
    "plex_url": False,
    "plex_token": True,
    # ntfy: its server (https://ntfy.sh when empty), a topic, an optional
    # token, and the priority of the problems (high or urgent).
    "ntfy_url": False,
    "ntfy_topic": False,
    "ntfy_token": True,
    "ntfy_priority": False,
    "gotify_url": False,
    "gotify_token": True,
    # Telegram: the token of a bot, and the chat it writes to.
    "telegram_token": True,
    "telegram_chat": False,
    # E-mail: an SMTP server, its security (ssl, starttls or none), a login
    # and who sends and gets the mails.
    "smtp_host": False,
    "smtp_port": False,
    "smtp_security": False,
    "smtp_user": False,
    "smtp_password": True,
    "smtp_from": False,
    "smtp_to": False,
    # Apprise: an address of any service it knows (pover://, matrix://…).
    "apprise_url": True,
}
# Encrypted like those of the seedbox (ConfigManager.fernet).
NOTIFY_SECRETS = tuple(field for field, secret in NOTIFY_FIELDS.items() if secret)
# In the options table while old secrets, now encrypted, may still be in
# the file as they were typed.
COMPACT_OPTION = "compact_pending"
NOTIFY_URLS = (
    "discord_url",
    "webhook_url",
    "jellyfin_url",
    "plex_url",
    "ntfy_url",
    "gotify_url",
)
SMTP_SECURITY = ("ssl", "starttls", "none")
NTFY_PRIORITIES = ("high", "urgent")
# The command run after each rename; only an environment variable sets it:
# a command typed in a web page would run anything on the server.
SCRIPT_VARIABLE = "SOK_AFTER_RENAME"
SETTINGS = (
    ("language", "file_mode")
    + BOOL_SETTINGS
    + FORMAT_SETTINGS
    + tuple(PREFERRED_API_SETTINGS)
    + tuple(SERVER_SETTINGS)
)

# The tabs of the interface, each with its destination folders.
MEDIA_TYPES = ("movies", "tv", "music", "books", "games")
SOURCES = "sources"
# The destination of the comics and manga, which live in the Books tab: empty,
# they go with the books.
COMICS = "comics"
FOLDER_ROLES = (SOURCES,) + MEDIA_TYPES + (COMICS,)

# Why a hard link fails between two folders (LinkCheck.problem).
DIFFERENT_DRIVES = "different_drives"
NO_HARD_LINKS = "no_hard_links"
MISSING_FOLDER = "missing_folder"

# Files looked at to find one to link, in a source with many folders.
MAX_SCANNED = 1000

# Folders listed at most by the folder browser, in one folder.
MAX_LISTED = 1000


class InvalidSetting(ValueError):
    """A setting, key or folder that cannot be saved: code and what it is."""

    def __init__(self, code: str, item: str) -> None:
        super().__init__(f"{code}: {item}")
        self.code = code
        self.item = item


@dataclass
class LinkCheck:
    """Whether a hard link works from a source to a destination."""

    source: str
    destination: str
    problem: Optional[str] = None
    # False when the source holds no file to link: only the drives were
    # compared.
    tested: bool = True

    @property
    def ok(self) -> bool:
        return self.problem is None


def _first_file(folder: str) -> Optional[str]:
    """A file of the folder or of its subfolders, if there is one."""
    seen = 0
    for root, _dirs, files in os.walk(folder):
        for name in files:
            return os.path.join(root, name)
        seen += 1
        if seen >= MAX_SCANNED:
            break
    return None


def check_link(source: str, destination: str) -> LinkCheck:
    """Check that a hard link works from a source folder to a destination.

    The two folders must be on the same device, which two Docker mounts are
    not, even on one disk; then a test link of a file of the source must
    work (FAT, exFAT and most network shares have no hard links).
    """
    check = LinkCheck(source, destination)
    try:
        same_device = os.stat(source).st_dev == os.stat(destination).st_dev
    except OSError:
        check.problem = MISSING_FOLDER
        return check
    if not same_device:
        check.problem = DIFFERENT_DRIVES
        return check
    file = _first_file(source)
    if file is None:
        check.tested = False
    elif not can_hard_link(file, destination):
        check.problem = NO_HARD_LINKS
    return check


class Settings:
    """Read and change the settings of the server."""

    def __init__(self, db: Database, config: ConfigManager) -> None:
        self._db = db
        self._config = config
        self._encrypt_old_secrets()

    # ------------------------------------------------------------ Folders

    def folders(self) -> Dict[str, List[str]]:
        """The source folders, and the destination folders of each type."""
        result: Dict[str, List[str]] = {role: [] for role in FOLDER_ROLES}
        with self._db.transaction() as db:
            rows = db.execute(
                "SELECT role, path FROM folders ORDER BY role, position"
            ).fetchall()
        for row in rows:
            if row["role"] in result:
                result[row["role"]].append(row["path"])
        return result

    def _clean_folders(self, folders: Dict[str, List[str]]) -> Dict[str, List[str]]:
        """The folders of the roles given, checked and without duplicates.

        Raises:
            InvalidSetting: An unknown role, or a path that is not an
                existing folder (an absolute path, as seen by the server).
        """
        cleaned: Dict[str, List[str]] = {}
        for role, paths in folders.items():
            if role not in FOLDER_ROLES:
                raise InvalidSetting("unknown_folder_role", role)
            kept: List[str] = []
            for path in paths:
                path = path.strip()
                if not os.path.isabs(path) or not os.path.isdir(path):
                    raise InvalidSetting("invalid_folder", path)
                path = os.path.normpath(path)
                if path not in kept:
                    kept.append(path)
            cleaned[role] = kept
        return cleaned

    def _write_folders(self, folders: Dict[str, List[str]]) -> None:
        with self._db.transaction() as db:
            for role, paths in folders.items():
                db.execute("DELETE FROM folders WHERE role = ?", (role,))
                db.executemany(
                    "INSERT INTO folders (role, position, path) VALUES (?, ?, ?)",
                    [(role, i, path) for i, path in enumerate(paths)],
                )

    def link_checks(self) -> List[LinkCheck]:
        """A check of every source with every destination folder."""
        folders = self.folders()
        destinations = []
        for media_type in MEDIA_TYPES + (COMICS,):
            for path in folders[media_type]:
                if path not in destinations:
                    destinations.append(path)
        return [
            check_link(source, destination)
            for source in self.sources()
            for destination in destinations
        ]

    # ---------------------------------------------------------- Settings

    def values(self) -> Dict[str, Any]:
        with self._db.transaction() as db:
            stored = {
                row["key"]: json.loads(row["value"])
                for row in db.execute("SELECT key, value FROM options")
            }
        return {
            key: stored.get(key, SERVER_SETTINGS[key])
            if key in SERVER_SETTINGS
            else self._config.get(key)
            for key in SETTINGS
        }

    def value(self, key: str) -> Any:
        """One setting, as values() gives it."""
        return self.values()[key]

    def to_mkv(self) -> bool:
        """Whether the renames convert the videos to MKV: the setting is on
        and the file mode makes new files (never a hard link)."""
        return bool(self.value("convert_to_mkv")) and (
            self._config.get("file_mode", MOVE) != LINK
        )

    def writes_tracks(self) -> bool:
        """Whether a rename may write the languages of the tracks: never
        with hard links, the file of the torrent."""
        return self._config.get("file_mode", MOVE) != LINK

    def fill_languages(self) -> bool:
        """Whether the renames write the missing track languages: the
        setting is on and the file mode is not a hard link (the file of the
        torrent)."""
        return bool(self.value("fill_track_languages")) and (
            self._config.get("file_mode", MOVE) != LINK
        )

    def writes_metadata(self) -> bool:
        """Whether the renames write the information of the movies and
        episodes into the videos: the setting is on and the file mode is not
        a hard link (the file of the torrent)."""
        return bool(self.value("write_metadata")) and (
            self._config.get("file_mode", MOVE) != LINK
        )

    def writes_tags(self) -> bool:
        """Whether the renames write the tags of the album into the music
        tracks: the setting is on and the file mode is not a hard link."""
        return bool(self.value("music_write_tags")) and (
            self._config.get("file_mode", MOVE) != LINK
        )

    def writes_series(self) -> bool:
        """Whether the renames write the series into the books and comics:
        the setting is on and the file mode is not a hard link."""
        return bool(self.value("book_write_series")) and (
            self._config.get("file_mode", MOVE) != LINK
        )

    # ------------------------------------------------------ Notifications

    def notify_values(self) -> Dict[str, str]:
        """The notification fields that are set, secrets decrypted (for the
        server only). A secret that cannot be read is not set."""
        with self._db.transaction() as db:
            values = {
                row["key"][len("notify_") :]: json.loads(row["value"])
                for row in db.execute(
                    "SELECT key, value FROM options WHERE substr(key, 1, 7) = 'notify_'"
                )
            }
        for field in NOTIFY_SECRETS:
            if field in values:
                values[field] = self.decrypt(values[field])
                if not values[field]:
                    del values[field]
        return values

    def _encrypt_old_secrets(self) -> None:
        """Encrypt the notification secrets that S.O.K Server 1.7 and before
        kept as they were typed, and take them out of the file: at the next
        start when it cannot be done now."""
        with self._db.transaction() as db:
            old = [
                (field, value)
                for field in NOTIFY_SECRETS
                for row in db.execute(
                    "SELECT value FROM options WHERE key = ?", (f"notify_{field}",)
                )
                if not (value := json.loads(row["value"])).startswith("ENC:")
            ]
            for field, value in old:
                db.execute(
                    "UPDATE options SET value = ? WHERE key = ?",
                    (json.dumps(self.encrypt(value)), f"notify_{field}"),
                )
            if old:
                db.execute(
                    "INSERT OR REPLACE INTO options (key, value) VALUES (?, 'true')",
                    (COMPACT_OPTION,),
                )
            pending = db.execute(
                "SELECT 1 FROM options WHERE key = ?", (COMPACT_OPTION,)
            ).fetchone()
        if pending and self._db.compact():
            with self._db.transaction() as db:
                db.execute("DELETE FROM options WHERE key = ?", (COMPACT_OPTION,))

    def notifications(self) -> Dict[str, Any]:
        """What the settings show of the notifications: the addresses, and
        whether each secret and the script are set."""
        values = self.notify_values()
        return {
            "discord": {"set": "discord_url" in values},
            "webhook": {"set": "webhook_url" in values},
            "jellyfin": {
                "url": values.get("jellyfin_url", ""),
                "set": "jellyfin_key" in values,
            },
            "plex": {"url": values.get("plex_url", ""), "set": "plex_token" in values},
            "ntfy": {
                "url": values.get("ntfy_url", ""),
                "topic": values.get("ntfy_topic", ""),
                "priority": values.get("ntfy_priority", "high"),
                "token_set": "ntfy_token" in values,
                "set": "ntfy_topic" in values,
            },
            "gotify": {
                "url": values.get("gotify_url", ""),
                "set": "gotify_url" in values and "gotify_token" in values,
            },
            "telegram": {
                "chat": values.get("telegram_chat", ""),
                "token_set": "telegram_token" in values,
                "set": "telegram_token" in values and "telegram_chat" in values,
            },
            "email": {
                "host": values.get("smtp_host", ""),
                "port": values.get("smtp_port", ""),
                "security": values.get("smtp_security", "ssl"),
                "user": values.get("smtp_user", ""),
                "from": values.get("smtp_from", ""),
                "to": values.get("smtp_to", ""),
                "password_set": "smtp_password" in values,
                "set": "smtp_host" in values and "smtp_to" in values,
            },
            "apprise": {"set": "apprise_url" in values},
            "script": bool(os.environ.get(SCRIPT_VARIABLE, "").strip()),
        }

    def notify_prefs(self) -> Dict[str, Dict[str, Any]]:
        """How each target is told: NOTIFY_PREF_DEFAULTS, the first events
        of the webhook, the script, Jellyfin and Plex, then what was saved.
        Jellyfin and Plex get the renames only."""
        with self._db.transaction() as db:
            row = db.execute(
                "SELECT value FROM options WHERE key = ?", (NOTIFY_PREFS_OPTION,)
            ).fetchone()
        saved = json.loads(row["value"]) if row else {}
        prefs = {}
        for target in NOTIFY_TARGETS:
            pref = {**NOTIFY_PREF_DEFAULTS, "events": list(NOTIFY_EVENTS)}
            if target in NOTIFY_FIRST_EVENTS:
                pref["events"] = list(NOTIFY_FIRST_EVENTS[target])
            pref.update(saved.get(target, {}))
            if target in REFRESH_TARGETS:
                pref["events"] = ["renamed"]
            prefs[target] = pref
        return prefs

    @staticmethod
    def _check_notify_prefs(changes: Dict[str, Any]) -> None:
        """Raises InvalidSetting for an unknown target, field or value."""
        for target, fields in changes.items():
            if target not in NOTIFY_TARGETS or not isinstance(fields, dict):
                raise InvalidSetting("unknown_setting", str(target))
            for key, value in fields.items():
                item = f"{target}.{key}"
                if key not in NOTIFY_PREF_DEFAULTS:
                    raise InvalidSetting("unknown_setting", item)
                valid = (
                    (
                        key == "events"
                        and isinstance(value, list)
                        and all(v in NOTIFY_EVENTS for v in value)
                        and target not in REFRESH_TARGETS
                    )
                    or (
                        key == "media"
                        and isinstance(value, list)
                        and all(v in MEDIA_TYPES for v in value)
                    )
                    or (key == "detail" and value in NOTIFY_DETAILS)
                    or (key == "delivery" and value in NOTIFY_DELIVERIES)
                    or (
                        key in ("daily_at", "quiet_from", "quiet_to")
                        and isinstance(value, str)
                        and CLOCK.match(value) is not None
                    )
                    or (key == "quiet" and isinstance(value, bool))
                    or (
                        key == "mention"
                        and isinstance(value, str)
                        and len(value) <= 100
                        and target == "discord"
                    )
                )
                if not valid:
                    raise InvalidSetting("invalid_value", item)

    @staticmethod
    def _check_notifications(fields: Dict[str, str]) -> None:
        """Raises InvalidSetting for an unknown field or a wrong address."""
        for key, value in fields.items():
            if key not in NOTIFY_FIELDS:
                raise InvalidSetting("unknown_setting", key)
            if not isinstance(value, str):
                raise InvalidSetting("invalid_value", key)
            value = value.strip()
            if (
                value
                and key in NOTIFY_URLS
                and not value.lower().startswith(("http://", "https://"))
            ):
                raise InvalidSetting("invalid_url", key)
            if value and not (
                (key != "smtp_port" or (value.isdigit() and 0 < int(value) < 65536))
                and (key != "smtp_security" or value in SMTP_SECURITY)
                and (key != "ntfy_priority" or value in NTFY_PRIORITIES)
                and (key not in ("smtp_from", "smtp_to") or "@" in value)
                and (
                    key != "telegram_chat"
                    or re.fullmatch(r"-?\d+|@\w{4,}", value) is not None
                )
                and (key != "apprise_url" or "://" in value)
            ):
                raise InvalidSetting("invalid_value", key)

    def _check_values(self, values: Dict[str, Any]) -> None:
        """Raises InvalidSetting for an unknown setting or a wrong value."""
        languages = self._config.get_available_languages()
        for key, value in values.items():
            if key not in SETTINGS:
                raise InvalidSetting("unknown_setting", key)
            valid = (
                (
                    key
                    in BOOL_SETTINGS
                    + (
                        "auto_sort",
                        "convert_to_mkv",
                        "fill_track_languages",
                        "write_metadata",
                        "library_weekly",
                        "auto_replace",
                        "music_better_version",
                        "find_suspect_flac",
                        "music_write_tags",
                        "music_replace_tags",
                        "book_write_series",
                        "book_replace_series",
                    )
                    and isinstance(value, bool)
                )
                or (
                    key == "library_trash_days"
                    and isinstance(value, int)
                    and not isinstance(value, bool)
                    and LIBRARY_TRASH_DAYS[0] <= value <= LIBRARY_TRASH_DAYS[1]
                )
                or (
                    key == "auto_sort_minutes"
                    and isinstance(value, int)
                    and not isinstance(value, bool)
                    and AUTO_SORT_MINUTES[0] <= value <= AUTO_SORT_MINUTES[1]
                )
                or (
                    key == "low_disk_gb"
                    and isinstance(value, int)
                    and not isinstance(value, bool)
                    and LOW_DISK_GB[0] <= value <= LOW_DISK_GB[1]
                )
                or (
                    key in URL_SETTINGS
                    and isinstance(value, str)
                    and (
                        not value.strip()
                        or value.strip().lower().startswith(("http://", "https://"))
                    )
                )
                or (
                    key == "free_space_margin_gb"
                    and isinstance(value, int)
                    and not isinstance(value, bool)
                    and FREE_SPACE_MARGIN_GB[0] <= value <= FREE_SPACE_MARGIN_GB[1]
                )
                or (key in FORMAT_SETTINGS and isinstance(value, str) and value.strip())
                or (key == "file_mode" and value in FILE_MODES)
                or (key == "unsure_languages" and value in UNSURE_LANGUAGES)
                or (key == "language" and value in languages)
                or (
                    key in PREFERRED_API_SETTINGS
                    and value
                    in [
                        s.id
                        for s in get_services_by_media_type(PREFERRED_API_SETTINGS[key])
                    ]
                )
            )
            if not valid:
                raise InvalidSetting("invalid_value", key)

    # --------------------------------------------------------------- Keys

    def _key_fields(self) -> Iterator[tuple]:
        """(service, config key) of every key a service takes."""
        fields = vars(self._config.config)
        for service in get_all_services():
            keys = [service.config_key]
            if service.requires_secret:
                keys.append(service.secret_config_key)
            for key in keys:
                # Only the keys the settings can save.
                if key and key in fields:
                    yield service, key

    @staticmethod
    def services() -> Dict[str, List[Dict[str, str]]]:
        """The services a preferred_api_* setting can pick, per media type,
        and the comic services (AniList always, Comic Vine with a key: no
        setting picks them)."""
        return {
            media_type: [
                {"id": s.id, "name": s.name}
                for s in get_services_by_media_type(media_type)
            ]
            for media_type in (*PREFERRED_API_SETTINGS.values(), "comics")
        }

    def keys(self) -> List[Dict[str, Any]]:
        """The services and their keys: set or not, locked or not; no value."""
        services: Dict[str, Dict[str, Any]] = {}
        for service, key in self._key_fields():
            entry = services.setdefault(
                service.id,
                {
                    "service": service.id,
                    "name": service.name,
                    "media_type": service.media_type,
                    "url": service.api_key_url,
                    "keys": [],
                },
            )
            entry["keys"].append(
                {
                    "key": key,
                    "set": bool(self._config.get_user_value(key))
                    or self._config.from_env(key),
                    "locked": self._config.env_locked(key),
                }
            )
        return list(services.values())

    def _check_keys(self, keys: Dict[str, str]) -> None:
        """Raises InvalidSetting for an unknown key, or one an environment
        variable locks."""
        known = {key for _service, key in self._key_fields()}
        for key in keys:
            if key not in known:
                raise InvalidSetting("unknown_key", key)
            if self._config.env_locked(key):
                raise InvalidSetting("key_locked", key)

    # ------------------------------------------------------------- Update

    def update(
        self,
        values: Optional[Dict[str, Any]] = None,
        keys: Optional[Dict[str, str]] = None,
        folders: Optional[Dict[str, List[str]]] = None,
        notifications: Optional[Dict[str, str]] = None,
        notify_prefs: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> None:
        """Change settings, keys (an empty value removes one), folders,
        notification fields (an empty value removes one) and how the
        targets are told (only the fields given change).

        Everything is checked first: all of it is saved, or nothing.

        Raises:
            InvalidSetting: The first thing that cannot be saved.
        """
        values, keys, notifications = values or {}, keys or {}, notifications or {}
        self._check_values(values)
        self._check_keys(keys)
        self._check_notifications(notifications)
        self._check_notify_prefs(notify_prefs or {})
        cleaned = self._clean_folders(folders or {})
        for key, value in values.items():
            if key in SERVER_SETTINGS:
                if key in URL_SETTINGS:
                    value = value.strip().rstrip("/")
                with self._db.transaction() as db:
                    db.execute(
                        "INSERT OR REPLACE INTO options (key, value) VALUES (?, ?)",
                        (key, json.dumps(value)),
                    )
                continue
            self._config.set(key, value.strip() if isinstance(value, str) else value)
        for key, value in keys.items():
            self._config.set(key, value.strip())
        self._write_folders(cleaned)
        if notify_prefs:
            with self._db.transaction() as db:
                row = db.execute(
                    "SELECT value FROM options WHERE key = ?", (NOTIFY_PREFS_OPTION,)
                ).fetchone()
                saved = json.loads(row["value"]) if row else {}
                for target, fields in notify_prefs.items():
                    saved[target] = {**saved.get(target, {}), **fields}
                db.execute(
                    "INSERT OR REPLACE INTO options (key, value) VALUES (?, ?)",
                    (NOTIFY_PREFS_OPTION, json.dumps(saved)),
                )
        with self._db.transaction() as db:
            for key, value in notifications.items():
                value = (
                    value.strip().rstrip("/") if key in NOTIFY_URLS else value.strip()
                )
                if value:
                    if key in NOTIFY_SECRETS:
                        value = self.encrypt(value)
                    db.execute(
                        "INSERT OR REPLACE INTO options (key, value) VALUES (?, ?)",
                        (f"notify_{key}", json.dumps(value)),
                    )
                else:
                    db.execute("DELETE FROM options WHERE key = ?", (f"notify_{key}",))

    # ---------------------------------------------------------- Subtitles

    def _subtitles_raw(self) -> Dict[str, Any]:
        with self._db.transaction() as db:
            row = db.execute(
                "SELECT value FROM options WHERE key = ?", (SUBTITLES_OPTION,)
            ).fetchone()
        return {**SUBTITLES_DEFAULTS, **(json.loads(row["value"]) if row else {})}

    def subtitles(self) -> Dict[str, Any]:
        """What the settings show of the missing subtitles: no password, only
        whether it is set."""
        raw = self._subtitles_raw()
        shown = {k: v for k, v in raw.items() if k != "password"}
        shown["password_set"] = bool(raw["password"])
        return shown

    def embeds_subtitles(self) -> bool:
        """Whether the subtitles go into the MKV of their video: the setting
        says so and the file mode is not a hard link (the file of the
        torrent)."""
        return self._subtitles_raw()["place"] == IN_MKV and (
            self._config.get("file_mode", MOVE) != LINK
        )

    def subtitles_account(
        self, fields: Optional[Dict[str, Any]] = None
    ) -> Tuple[str, str]:
        """The name and password of the OpenSubtitles account, with unsaved
        fields over the saved ones; ("", "") without an account.

        Raises:
            InvalidSetting: A field that cannot be saved.
        """
        merged = self._check_subtitles(fields or {})
        password = self.decrypt(merged["password"])
        if not merged["username"] or not password:
            return "", ""
        return merged["username"], password

    def _check_subtitles(self, fields: Dict[str, Any]) -> Dict[str, Any]:
        """The stored values with these fields over them, checked; a password
        given is encrypted, one given empty removed."""
        merged = self._subtitles_raw()
        for key, value in fields.items():
            if key not in SUBTITLES_DEFAULTS:
                raise InvalidSetting("unknown_setting", key)
            if key == "languages":
                if not isinstance(value, list) or not all(
                    isinstance(code, str) and code in WORD_LANGUAGES.values()
                    for code in value
                ):
                    raise InvalidSetting("invalid_value", key)
                value = list(dict.fromkeys(value))
            elif key == "enabled":
                if not isinstance(value, bool):
                    raise InvalidSetting("invalid_value", key)
            elif not isinstance(value, str):
                raise InvalidSetting("invalid_value", key)
            elif key == "place":
                if value not in (BESIDE, IN_MKV):
                    raise InvalidSetting("invalid_value", key)
            elif key == "password":
                value = self.encrypt(value)
            else:
                value = value.strip()
            merged[key] = value
        if merged["enabled"] and not merged["languages"]:
            raise InvalidSetting("invalid_value", "languages")
        return merged

    def update_subtitles(self, fields: Dict[str, Any]) -> None:
        """Change the missing subtitles; a password left out is kept.

        Raises:
            InvalidSetting: A field that cannot be saved; nothing is saved.
        """
        merged = self._check_subtitles(fields)
        with self._db.transaction() as db:
            db.execute(
                "INSERT OR REPLACE INTO options (key, value) VALUES (?, ?)",
                (SUBTITLES_OPTION, json.dumps(merged)),
            )

    # ------------------------------------------------------------ Seedbox

    def _seedbox_raw(self) -> Dict[str, Any]:
        """The stored seedbox, secrets still encrypted."""
        with self._db.transaction() as db:
            row = db.execute(
                "SELECT value FROM options WHERE key = ?", (SEEDBOX_OPTION,)
            ).fetchone()
        stored = json.loads(row["value"]) if row else {}
        return {**SEEDBOX_DEFAULTS, **stored}

    def seedbox(self) -> Dict[str, Any]:
        """What the settings show of the seedbox: no password, no key; only
        whether they are set, and the type of the key."""
        raw = self._seedbox_raw()
        shown = {k: v for k, v in raw.items() if k not in SEEDBOX_SECRETS}
        shown["password_set"] = bool(raw["password"])
        shown["key_set"] = bool(raw["key"])
        return shown

    def seedbox_box(self) -> Optional[Any]:
        """The seedbox to fetch from, secrets decrypted; None when it is off
        or not complete."""
        from sok.server.seedbox import Seedbox

        raw = self._seedbox_raw()
        if not raw["enabled"] or not raw["host"] or not raw["arrival"]:
            return None
        return Seedbox(
            host=raw["host"],
            remote_folder=raw["remote_folder"] or "/",
            arrival=Path(raw["arrival"]),
            protocol=raw["protocol"],
            port=raw["port"],
            username=raw["username"],
            password=self.decrypt(raw["password"]) if raw["auth"] == "password" else "",
            key=self.decrypt(raw["key"]) if raw["auth"] == "key" else "",
            rate_mb=raw["rate_mb"],
        )

    def seedbox_with(self, fields: Dict[str, Any]) -> Any:
        """The seedbox as these unsaved fields would make it (the Test key).

        Raises:
            InvalidSetting: A field that cannot be saved.
        """
        merged = self._check_seedbox(fields)
        merged["enabled"] = True
        saved = self._seedbox_raw()
        for secret in SEEDBOX_SECRETS:
            if secret in fields:
                merged[secret] = self.encrypt(fields[secret].strip())
            else:
                merged[secret] = saved[secret]
        from sok.server.seedbox import Seedbox

        if not merged["host"]:
            raise InvalidSetting("invalid_value", "host")
        return Seedbox(
            host=merged["host"],
            remote_folder=merged["remote_folder"] or "/",
            arrival=Path(merged["arrival"] or "."),
            protocol=merged["protocol"],
            port=merged["port"],
            username=merged["username"],
            password=self.decrypt(merged["password"])
            if merged["auth"] == "password"
            else "",
            key=self.decrypt(merged["key"]) if merged["auth"] == "key" else "",
            rate_mb=merged["rate_mb"],
        )

    def encrypt(self, value: str) -> str:
        """A secret as the database keeps it; "" stays empty."""
        if not value:
            return ""
        return "ENC:" + self._config.fernet.encrypt(value.encode()).decode()

    def decrypt(self, value: str) -> str:
        """A secret the database keeps, or "" when it cannot be read."""
        if not value.startswith("ENC:"):
            return value
        try:
            return self._config.fernet.decrypt(value[4:].encode()).decode()
        except (InvalidToken, ValueError):
            # Another server's key (a database moved): set it again.
            return ""

    def _check_seedbox(self, fields: Dict[str, Any]) -> Dict[str, Any]:
        """The stored seedbox with these fields over it, checked.

        Raises:
            InvalidSetting: An unknown field or a wrong value.
        """
        merged = self._seedbox_raw()
        for key, value in fields.items():
            if key not in SEEDBOX_DEFAULTS or key == "key_type":
                raise InvalidSetting("unknown_setting", key)
            if key in SEEDBOX_SECRETS:
                if not isinstance(value, str):
                    raise InvalidSetting("invalid_value", key)
                if key == "key" and value.strip():
                    _check_key(value)
                continue
            if isinstance(value, str):
                value = value.strip()
            valid = {
                "enabled": isinstance(value, bool),
                "protocol": value in SEEDBOX_PROTOCOLS,
                "auth": value in ("password", "key"),
                "host": isinstance(value, str)
                and " " not in value
                and "/" not in value,
                "port": value is None or (type(value) is int and 1 <= value <= 65535),
                "username": isinstance(value, str),
                "remote_folder": isinstance(value, str)
                and (not value or value.startswith("/")),
                "arrival": isinstance(value, str)
                and (not value or Path(value).is_absolute()),
                "rate_mb": value is None
                or (
                    type(value) in (int, float)
                    and SEEDBOX_RATE_MB[0] < value <= SEEDBOX_RATE_MB[1]
                ),
                "minutes": type(value) is int
                and AUTO_SORT_MINUTES[0] <= value <= AUTO_SORT_MINUTES[1],
            }[key]
            if not valid:
                raise InvalidSetting("invalid_value", key)
            merged[key] = value
        if merged["protocol"] != "sftp":
            merged["auth"] = "password"
        if merged["enabled"]:
            for key in ("host", "arrival"):
                if not merged[key]:
                    raise InvalidSetting("invalid_value", key)
        return merged

    def update_seedbox(self, fields: Dict[str, Any]) -> bool:
        """Change the seedbox; a secret given empty is removed, one left out
        is kept.

        Returns:
            Whether the place changed (protocol, host or port): its key is
            then trusted again.

        Raises:
            InvalidSetting: A field that cannot be saved; nothing is saved.
        """
        before = self._seedbox_raw()
        merged = self._check_seedbox(fields)
        for secret in SEEDBOX_SECRETS:
            if secret in fields:
                merged[secret] = self.encrypt(fields[secret].strip())
        if "key" in fields:
            merged["key_type"] = (
                _key_type(fields["key"]) if fields["key"].strip() else ""
            )
        if merged["arrival"]:
            try:
                Path(merged["arrival"]).mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise InvalidSetting("invalid_folder", "arrival") from exc
        with self._db.transaction() as db:
            db.execute(
                "INSERT OR REPLACE INTO options (key, value) VALUES (?, ?)",
                (SEEDBOX_OPTION, json.dumps(merged)),
            )
        return any(before[k] != merged[k] for k in ("protocol", "host", "port"))

    def sources(self) -> List[str]:
        """The source folders, and the arrival of the seedbox when it is on."""
        sources = list(self.folders()[SOURCES])
        arrival = self.seedbox_arrival()
        if arrival and arrival not in sources:
            sources.append(arrival)
        return sources

    def seedbox_arrival(self) -> Optional[str]:
        """The arrival folder of the seedbox, when it is on."""
        raw = self._seedbox_raw()
        return raw["arrival"] if raw["enabled"] and raw["arrival"] else None


def _check_key(text: str) -> None:
    """Raises InvalidSetting when the text is not a private key S.O.K can
    use (one with a passphrase cannot)."""
    try:
        import asyncssh

        asyncssh.import_private_key(text.strip())
    except Exception as exc:  # noqa: BLE001 - any refusal of the key
        raise InvalidSetting("invalid_key", "key") from exc


def _key_type(text: str) -> str:
    import asyncssh

    return asyncssh.import_private_key(text.strip()).get_algorithm()


class UnreadableFolder(OSError):
    """A folder that is missing, or that the server cannot read."""


def browse(path: Optional[str] = None) -> Dict[str, Any]:
    """The subfolders of a folder of the server, for the folder browser of
    the settings: the browser cannot see the disks of the server.

    Args:
        path: An absolute path; the root of the file system when empty.

    Returns:
        {"path", "parent" (None at the root), "folders": [{"name", "path"}]},
        hidden folders left out, sorted by name, at most MAX_LISTED.

    Raises:
        UnreadableFolder: The path is not an absolute folder, or cannot be
            read.
    """
    folder = Path(path) if path else Path(Path.cwd().anchor)
    if not folder.is_absolute() or not folder.is_dir():
        raise UnreadableFolder(str(folder))
    folder = Path(os.path.normpath(folder))
    folders: List[Dict[str, str]] = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_dir():
                        folders.append({"name": entry.name, "path": entry.path})
                except OSError:
                    continue
    except OSError as exc:
        raise UnreadableFolder(str(folder)) from exc
    folders.sort(key=lambda f: natural_key(Path(f["name"])))
    parent = folder.parent
    return {
        "path": str(folder),
        "parent": None if parent == folder else str(parent),
        "folders": folders[:MAX_LISTED],
    }


def as_dict(check: LinkCheck) -> Dict[str, Any]:
    return {
        "source": check.source,
        "destination": check.destination,
        "ok": check.ok,
        "problem": check.problem,
        "tested": check.tested,
    }
