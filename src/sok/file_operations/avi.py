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
"""Read how long the picture and the sounds of an AVI last, from its headers.

An AVI has no timestamps: its picture and its sounds each follow their own
clock, given by the header of their stream (strh). When the two do not last
the same time, the sound drifts, and an MKV would keep the drift for good.
remux.py converts only the AVI files whose streams agree.

The number of frames of the main header (avih) is not used: past 1 or 2 GB it
often counts the first part of the file only. The header of the picture, and
the total of the OpenDML extension (dmlh) when there is one, count them all.
"""

import os
import struct
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterator, List, Optional, Tuple

__all__ = ["AVI", "AviStreams", "read_avi", "sound_in_sync"]

AVI = ".avi"

# The picture and a sound may end this far apart.
SYNC_TOLERANCE_NS = 2_000_000_000
# The headers come first; a larger list is a damaged file.
MAX_HEADERS = 16 * 1024 * 1024
SECOND = 1_000_000_000


@dataclass(frozen=True)
class AviStreams:
    """The streams of an AVI: durations in nanoseconds.

    others: the streams that are neither picture nor sound (the subtitles
    of a DivX file), which mkvmerge may leave out. delayed: a stream does
    not start with the file.
    """

    video: int
    sounds: Tuple[int, ...]
    others: int = 0
    delayed: bool = False


def _chunks(data: bytes) -> Iterator[Tuple[bytes, bytes]]:
    """The (name, content) of the chunks of a list; a list inside it is named
    by its type."""
    at = 0
    while at + 8 <= len(data):
        name, size = struct.unpack_from("<4sI", data, at)
        content = data[at + 8 : at + 8 + size]
        if len(content) < size:
            raise ValueError("chunk cut short")
        if name == b"LIST":
            yield content[:4], content[4:]
        else:
            yield name, content
        at += 8 + size + size % 2


def _headers(path: str) -> bytes:
    """The content of the list of headers (hdrl)."""
    with open(path, "rb") as file:
        start = file.read(24)
        if len(start) < 24 or start[:4] != b"RIFF" or start[8:16] != b"AVI LIST":
            raise ValueError("not an AVI")
        size = struct.unpack_from("<I", start, 16)[0]
        if start[20:24] != b"hdrl" or not 4 < size <= MAX_HEADERS:
            raise ValueError("no headers")
        data = file.read(size - 4)
    if len(data) < size - 4:
        raise ValueError("headers cut short")
    return data


def _parse(data: bytes) -> AviStreams:
    videos: List[Tuple[int, int, int]] = []
    sounds: List[int] = []
    others = total_frames = 0
    delayed = False
    for name, content in _chunks(data):
        if name == b"odml":
            for inner, value in _chunks(content):
                if inner == b"dmlh" and len(value) >= 4:
                    total_frames = struct.unpack_from("<I", value)[0]
        if name != b"strl":
            continue
        header = next((c for n, c in _chunks(content) if n == b"strh"), b"")
        if len(header) < 36:
            raise ValueError("stream without a header")
        scale, rate, start, length = struct.unpack_from("<4I", header, 20)
        kind = header[:4]
        if kind not in (b"vids", b"auds"):
            others += 1
            continue
        if not scale or not rate or not length:
            raise ValueError("stream without a duration")
        delayed = delayed or start != 0
        if kind == b"vids":
            videos.append((scale, rate, length))
        else:
            sounds.append(length * scale * SECOND // rate)
    if len(videos) != 1:
        raise ValueError("not one picture")
    scale, rate, length = videos[0]
    video = max(length, total_frames) * scale * SECOND // rate
    return AviStreams(video, tuple(sounds), others, delayed)


@lru_cache(maxsize=4096)
def _read(path: str, _size: int, _mtime_ns: int) -> Optional[AviStreams]:
    try:
        return _parse(_headers(path))
    except (ValueError, struct.error):
        return None


def read_avi(path: str) -> Optional[AviStreams]:
    """The streams of an AVI, or None when its headers cannot be read. Kept
    until the file changes: a list of files asks for it often."""
    try:
        stat = os.stat(path)
        return _read(path, stat.st_size, stat.st_mtime_ns)
    except OSError:
        return None


def sound_in_sync(path: str) -> bool:
    """Whether an AVI can become an MKV: every stream is a picture or a sound,
    starts with the file, and the sounds last as long as the picture."""
    streams = read_avi(path)
    return (
        streams is not None
        and not streams.others
        and not streams.delayed
        and all(abs(s - streams.video) <= SYNC_TOLERANCE_NS for s in streams.sounds)
    )
