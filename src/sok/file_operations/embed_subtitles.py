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
"""Put subtitle files into the MKV of their video, as tracks.

mkvmerge writes a new MKV next to the video under a temporary name: the
image, the sound, the subtitles already there, the chapters and the
attachments as they are, plus the new subtitles. It takes about the time of
a copy and as much room as the video. The new file is checked, then takes
the place of the video; before that, nothing touches the video.

A subtitle that cannot be put in without a doubt is refused (EmbedError),
and its file stays as it is:

- a format mkvmerge does not read (MicroDVD ".sub");
- a text in an unknown encoding: its letters would be wrong for good;
- a last line after the end of the video: players would show a longer video.

remove_track() takes such a track out again, the same way.

Never on a file with a second hard link: the new MKV would be another file,
and take the room twice.
"""

import logging
import os
import re
import shutil
import subprocess
import threading
import uuid
from collections import Counter
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ContextManager, Dict, List, Optional, Sequence, Tuple

from sok.file_operations.remux import (
    DURATION_TOLERANCE_NS,
    MIN_SIZE_RATIO,
    MKV,
    RemuxError,
    _duration,
    _identify,
    mkvmerge_path,
)
from sok.file_operations.subtitle_language import read_text

logger = logging.getLogger(__name__)

__all__ = [
    "EmbedError",
    "Subtitle",
    "already_in",
    "embed_subtitles",
    "embeddable",
    "remove_track",
]

TEXT_EXTENSIONS = (".srt", ".ass", ".ssa", ".vtt")
# mkvmerge: 0 done, 1 done with warnings, 2 failed.
_WARNINGS = 1
# The temporary name of a new MKV: "<video>.sok-subs-1a2b3c4d".
_PARTIAL = ".sok-subs-"
# One MKV written at a time: each needs the room of its video, and deletes
# the files another left unfinished.
_writing = threading.Lock()
# The end of a line: "--> 01:02:03,456" (SRT), "--> 02:03.456" (VTT), and the
# second time of "Dialogue: 0,0:00:01.00,0:00:03.00," (ASS).
_ENDS = re.compile(
    r"(?:-->\s*|^Dialogue:[^,]*,[^,]*,\s*)(?:(\d+):)?(\d{1,2}):(\d{1,2})[.,]\d",
    re.MULTILINE,
)


class EmbedError(OSError):
    """The subtitles are not in the video, which stays as it was."""


@dataclass(frozen=True)
class Subtitle:
    """A subtitle file to put into a video. A VobSub is given by its .idx."""

    path: Path
    # A code of S.O.K ("fr", "pt-BR"), None when it is not known.
    language: Optional[str] = None
    forced: bool = False
    hearing_impaired: bool = False


def _charset(path: Path) -> str:
    """The encoding of a text subtitle, for mkvmerge (a byte order mark wins
    over it).

    Raises:
        EmbedError: It is not known.
    """
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise EmbedError(f"Cannot read {path.name}: {exc}") from exc
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "UTF-8"
    try:
        data.decode("utf-8")
        return "UTF-8"
    except UnicodeDecodeError:
        pass
    # Not UTF-8 as a whole: read_text() only takes it for Windows-1252. With
    # letters that are UTF-8 all the same, it is a damaged UTF-8 file.
    mixed = any(c > "\x7f" and c != "\ufffd" for c in data.decode("utf-8", "replace"))
    if mixed or read_text(path) is None:
        raise EmbedError(f"The encoding of {path.name} is not known")
    return "WINDOWS-1252"


def _last_line_end(path: Path) -> int:
    """When the last line of a text subtitle ends, in nanoseconds (to the
    second), 0 when it is not known."""
    data = path.read_bytes()
    wide = data.startswith((b"\xff\xfe", b"\xfe\xff"))
    text = data.decode("utf-16" if wide else "latin-1", errors="ignore")
    return max(
        (
            (int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)) * 1_000_000_000
            for hours, minutes, seconds in _ENDS.findall(text)
        ),
        default=0,
    )


def _read(program: str, path: Path) -> Dict[str, Any]:
    """What mkvmerge reads of a file it can read.

    Raises:
        EmbedError: It cannot.
    """
    try:
        info = _identify(program, str(path))
    except RemuxError as exc:
        raise EmbedError(f"Cannot read {path.name}") from exc
    container = info.get("container") or {}
    if not container.get("recognized") or not container.get("supported"):
        raise EmbedError(f"mkvmerge cannot read {path.name}")
    return info


def _options(program: str, subtitle: Subtitle) -> List[str]:
    """The arguments of mkvmerge for a subtitle file, the file last."""
    path = subtitle.path
    charset = _charset(path) if path.suffix.lower() in TEXT_EXTENSIONS else None
    tracks = _read(program, path).get("tracks") or []
    if not tracks or any(track.get("type") != "subtitles" for track in tracks):
        raise EmbedError(f"{path.name} is not a subtitle")
    options: List[str] = []
    for track in tracks:
        number = track.get("id", 0)
        if charset:
            options += ["--sub-charset", f"{number}:{charset}"]
        # Without one, a VobSub keeps the languages it says itself.
        if subtitle.language:
            options += ["--language", f"{number}:{subtitle.language}"]
        # Offered by the player, never turned on by itself.
        options += ["--default-track-flag", f"{number}:no"]
        options += [
            "--forced-display-flag",
            f"{number}:{'yes' if subtitle.forced else 'no'}",
        ]
        if subtitle.hearing_impaired:
            options += ["--hearing-impaired-flag", f"{number}:yes"]
    return [*options, str(path)]


def _kinds(info: Dict[str, Any]) -> Counter:
    """The tracks by kind, with the codec of the image and the sound."""
    return Counter(
        (
            track.get("type"),
            None if track.get("type") == "subtitles" else track.get("codec"),
        )
        for track in info.get("tracks") or []
    )


def _extras(info: Dict[str, Any]) -> tuple:
    """The number of attachments (fonts, cover) and of chapters."""
    chapters = sum(c.get("num_entries") or 0 for c in info.get("chapters") or [])
    return len(info.get("attachments") or []), chapters


def _check(
    video: Path, before: Dict[str, Any], partial: Path, after: Dict[str, Any], new: int
) -> None:
    """Raises EmbedError when the new MKV is not the video with that many
    subtitle tracks more (or fewer: -1)."""
    if (after.get("container") or {}).get("type") != "Matroska":
        raise EmbedError("The new file is not an MKV")
    wanted = _kinds(before)
    wanted["subtitles", None] += new
    if +_kinds(after) != +wanted:
        raise EmbedError("The new file does not have the right tracks")
    if _extras(after) != _extras(before):
        raise EmbedError("The new file lost chapters or attachments")
    first, last = _duration(before), _duration(after)
    if first is None or last is None or abs(first - last) > DURATION_TOLERANCE_NS:
        raise EmbedError("The new file does not have the same duration")
    if partial.stat().st_size < video.stat().st_size * MIN_SIZE_RATIO:
        raise EmbedError("The new file is too small")


def _identity(video: Path) -> tuple:
    """What tells that a file is still the same one, untouched."""
    stat = video.lstat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def already_in(video: Path, subtitle: Subtitle) -> bool:
    """Whether a video has a track like this subtitle: the same language
    and flags, and as many lines as mkvmerge counted when it wrote the track.

    The text itself is not compared: only for a file known to have been put
    into this video, to tell that it still is.

    Raises:
        EmbedError: The video cannot be read, or without mkvmerge.
    """
    program = mkvmerge_path()
    if program is None:
        raise EmbedError("mkvmerge (MKVToolNix) is not installed")
    extension = subtitle.path.suffix.lower()
    # Without the empty bytes of UTF-16, every encoding writes these alike.
    data = subtitle.path.read_bytes().replace(b"\0", b"")
    mark = {".ass": b"Dialogue:", ".ssa": b"Dialogue:", ".idx": b"timestamp:"}
    lines = data.count(mark.get(extension, b"-->"))
    language = subtitle.language
    if extension == ".idx":
        said = re.findall(rb"^id: *([A-Za-z]{2})\b", data, re.MULTILINE)
        if len(said) != 1:
            return False
        language = language or said[0].decode().lower()
    for track in _read(program, video).get("tracks") or []:
        about = track.get("properties") or {}
        if (
            track.get("type") == "subtitles"
            and bool(about.get("text_subtitles")) == (extension in TEXT_EXTENSIONS)
            and str(about.get("tag_number_of_frames")) == str(lines)
            and (about.get("language_ietf") or "und") == (language or "und")
            and bool(about.get("forced_track")) == subtitle.forced
            and bool(about.get("flag_hearing_impaired")) == subtitle.hearing_impaired
        ):
            return True
    return False


def embeddable(
    video: Path, subtitles: Sequence[Subtitle]
) -> Tuple[List[Subtitle], List[EmbedError]]:
    """The subtitles that can go into a video, and why the others cannot:
    known before the video is written again.

    Raises:
        EmbedError: None can: the video cannot be read, or without mkvmerge.
    """
    program = mkvmerge_path()
    if program is None:
        raise EmbedError("mkvmerge (MKVToolNix) is not installed")
    duration = _duration(_read(program, video))
    good: List[Subtitle] = []
    refused: List[EmbedError] = []
    for subtitle in subtitles:
        try:
            _options(program, subtitle)
            if (
                duration is not None
                and subtitle.path.suffix.lower() in TEXT_EXTENSIONS
                and _last_line_end(subtitle.path) > duration + DURATION_TOLERANCE_NS
            ):
                raise EmbedError(f"{subtitle.path.name} ends after the video")
            good.append(subtitle)
        except EmbedError as exc:
            refused.append(exc)
        except OSError as exc:
            refused.append(EmbedError(f"Cannot read {subtitle.path.name}: {exc}"))
    return good, refused


def _uids(info: Dict[str, Any]) -> List[int]:
    """The UIDs of the subtitle tracks: they stay the same when mkvmerge
    writes the file again, unlike the numbers."""
    return [
        uid
        for track in info.get("tracks") or []
        if track.get("type") == "subtitles"
        and isinstance(uid := (track.get("properties") or {}).get("uid"), int)
    ]


def _open(video: Path) -> Tuple[str, Dict[str, Any]]:
    """mkvmerge and what it reads of an MKV that can be written again.

    Raises:
        EmbedError: It cannot be.
    """
    if video.suffix.lower() != MKV:
        raise EmbedError(f"{video.name} is not an MKV")
    program = mkvmerge_path()
    if program is None:
        raise EmbedError("mkvmerge (MKVToolNix) is not installed")
    if video.is_symlink() or video.stat().st_nlink > 1:
        raise EmbedError(f"{video.name} is a link: it is not written again")
    # Left by a server stopped in the middle.
    for name in os.listdir(video.parent):
        if name.startswith(video.name + _PARTIAL):
            (video.parent / name).unlink(missing_ok=True)
    before = _read(program, video)
    if (before.get("container") or {}).get("type") != "Matroska":
        raise EmbedError(f"{video.name} is not an MKV")
    return program, before


def _rewrite(
    video: Path,
    program: str,
    before: Dict[str, Any],
    identity: tuple,
    arguments: List[str],
    new: int,
    needed: int,
    guard: Optional[ContextManager[Any]],
    uids: Optional[List[int]] = None,
) -> None:
    """Write an MKV again with these arguments of mkvmerge, check the new
    file, then put it in the place of the video.

    Args:
        identity: The _identity() of the video when it was read.
        arguments: The video and what goes with it.
        new: The subtitle tracks it gets, -1 for one it loses.
        needed: The bytes that must be free on the disk.
        guard: See embed_subtitles().
        uids: Filled with the UIDs of the new tracks, before the guard.

    Raises:
        EmbedError, OSError: The video is as it was.
    """
    partial = video.with_name(f"{video.name}{_PARTIAL}{uuid.uuid4().hex[:8]}")
    try:
        if shutil.disk_usage(video.parent).free < needed:
            raise EmbedError(f"Not enough room to write {video.name} again")
        result = subprocess.run(
            [program, "--quiet", "--output", str(partial), *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if result.returncode > _WARNINGS or not partial.exists():
            message = (result.stdout or result.stderr).strip().splitlines()
            raise EmbedError(
                message[-1] if message else f"mkvmerge stopped ({result.returncode})"
            )
        if result.returncode == _WARNINGS:
            logger.warning("mkvmerge warnings for %s: %s", video, result.stdout.strip())
        after = _read(program, partial)
        _check(video, before, partial, after, new)
        if uids is not None:
            old = set(_uids(before))
            uids.extend(uid for uid in _uids(after) if uid not in old)
        shutil.copymode(video, partial)
        # On the disk before it replaces the only copy of the video.
        with open(partial, "rb+") as handle:
            os.fsync(handle.fileno())
        with guard or nullcontext():
            # Moved, replaced or written into meanwhile: not ours to replace.
            if _identity(video) != identity:
                raise EmbedError(f"{video.name} changed meanwhile")
            os.replace(partial, video)
    finally:
        partial.unlink(missing_ok=True)


def embed_subtitles(
    video: Path,
    subtitles: Sequence[Subtitle],
    margin: int = 0,
    guard: Optional[ContextManager[Any]] = None,
    uids: Optional[List[int]] = None,
) -> None:
    """Put subtitle files into an MKV, all of them or none.

    The subtitle files are left where they are: the caller deletes them.

    Args:
        video: The MKV, in its final place.
        subtitles: The files to put in.
        margin: The bytes to leave free on the disk.
        guard: Entered around the moment the new MKV takes the place of the
            video, not while it is written; an error it raises stops it.
        uids: Filled with the UIDs of the new tracks before the guard is
            entered, for remove_track().

    Raises:
        EmbedError: The video is as it was, and no other file is left.
    """
    if not subtitles:
        return
    try:
        with _writing:
            identity = _identity(video)
            program, before = _open(video)
            options = [_options(program, subtitle) for subtitle in subtitles]
            sizes = [s.path.stat().st_size for s in subtitles]
            _rewrite(
                video,
                program,
                before,
                identity,
                [str(video), *(argument for option in options for argument in option)],
                new=sum(option.count("--default-track-flag") for option in options),
                needed=video.stat().st_size + sum(sizes) + margin,
                guard=guard,
                uids=uids,
            )
    except EmbedError:
        raise
    except OSError as exc:
        raise EmbedError(f"Cannot write {video.name} again: {exc}") from exc


def remove_track(
    video: Path,
    uid: int,
    margin: int = 0,
    guard: Optional[ContextManager[Any]] = None,
) -> None:
    """Take a subtitle track out of an MKV. A video that no longer has it is
    left as it is: the guard is entered all the same.

    Args:
        video: The MKV.
        uid: The UID embed_subtitles() gave for the track.
        margin, guard: As for embed_subtitles().

    Raises:
        EmbedError: The video is as it was, and no other file is left.
    """
    try:
        with _writing:
            identity = _identity(video)
            program, before = _open(video)
            number = next(
                (
                    track.get("id")
                    for track in before.get("tracks") or []
                    if track.get("type") == "subtitles"
                    and (track.get("properties") or {}).get("uid") == uid
                ),
                None,
            )
            if number is None:
                with guard or nullcontext():
                    return
            _rewrite(
                video,
                program,
                before,
                identity,
                ["--subtitle-tracks", f"!{number}", str(video)],
                new=-1,
                needed=video.stat().st_size + margin,
                guard=guard,
            )
    except EmbedError:
        raise
    except OSError as exc:
        raise EmbedError(f"Cannot write {video.name} again: {exc}") from exc
