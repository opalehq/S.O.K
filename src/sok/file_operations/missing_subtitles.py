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
"""The subtitles a sorted video lacks, and the one that fits it.

wanted() says which of the languages of the user are missing: a language the
video is spoken in, or already has subtitles in, is not. choose() picks a
subtitle among those a service gives, only when it was made for this very
version of the video: a subtitle of another cut or another source is out of
step with the picture, and none is better than that one.

No network here: the search is in sok.apis.video.opensubtitles_api.
"""

import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sok.file_operations.subtitle_language import (
    flags_from_name,
    language_from_name,
    name_words,
)
from sok.file_operations.subtitles import SUBTITLE_EXTENSIONS, find_subtitles
from sok.file_operations.track_languages import Track
from sok.library.better_version import track_language
from sok.library.quality import DEFINITIONS, SOURCES

HASH_BLOCK = 64 * 1024

# How a subtitle was found to fit, the surest first.
BY_HASH = "hash"
BY_NAME = "name"
BY_GROUP = "group"
# Picked by the user, whatever it was made for.
BY_USER = "user"
_FITS = (BY_HASH, BY_NAME, BY_GROUP)

# The ranks of SOURCES that have the same picture: a remux and its Blu-ray,
# "WEB" and "WEB-DL".
_SAME_SOURCE = {6: 5, 4: 3}
_EXTENSION = re.compile(
    r"\.(?:mkv|mp4|m4v|avi|mov|ts|webm|wmv|srt|ass|ssa|sub|vtt)$", re.IGNORECASE
)
# "-SPARKS" at the end, with or without the tag of a site: "-SPARKS[rarbg]".
_GROUP = re.compile(r"-([A-Za-z0-9]{2,})(?:[\s.]*\[[^\]]*\])?$")
# What makes another cut, or another file, of the same release name.
_CUTS = re.compile(
    r"(?<![a-z0-9])(extended|theatrical|uncut|unrated|imax|remastered|redux|"
    r"proper|repack|rerip|open[\s._-]?matte|(?:director'?s?|final)[\s._-]?cut)"
    r"(?![a-z0-9])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Choice:
    """The subtitle picked for a language, and why it fits (BY_HASH…)."""

    file_id: int
    language: str
    fits: str
    hearing_impaired: bool
    release: str


def movie_hash(path: Path) -> Optional[str]:
    """The hash OpenSubtitles knows a video file by: its size plus the 64-bit
    words of its first and last 64 KB. None for a file too small or not read."""
    try:
        size = path.stat().st_size
        if size < HASH_BLOCK * 2:
            return None
        total = size
        with open(path, "rb") as handle:
            for start in (0, size - HASH_BLOCK):
                handle.seek(start)
                block = handle.read(HASH_BLOCK)
                if len(block) != HASH_BLOCK:
                    return None
                total += sum(struct.unpack(f"<{HASH_BLOCK // 8}Q", block))
    except OSError:
        return None
    return f"{total & 0xFFFFFFFFFFFFFFFF:016x}"


def _forced(name: str) -> bool:
    """Whether a subtitle only has the foreign parts."""
    return "forced" in flags_from_name(name) or "forces" in name_words(name)


def wanted(
    video: Path,
    tracks: Optional[Iterable[Track]],
    languages: Sequence[str],
    video_extensions: Iterable[str],
) -> List[str]:
    """The languages of the user this video lacks, in their order.

    Args:
        video: The sorted video.
        tracks: Its tracks (read_tracks()), None when they cannot be read:
            only the files next to it count then.
        languages: The languages chosen in the settings.
        video_extensions: Extensions of the videos.
    """
    has: Set[str] = set()
    for track in tracks or ():
        if track.kind == "audio" or not (track.forced or _forced(track.name)):
            has.add(track_language(track.language))
    for path, ending in find_subtitles(video, video_extensions):
        if path.suffix.lower() in SUBTITLE_EXTENSIONS and not _forced(ending):
            has.add(language_from_name(ending) or "")
    return [language for language in dict.fromkeys(languages) if language not in has]


def _stem(name: str) -> str:
    return _EXTENSION.sub("", name.strip())


def _flat(name: str) -> str:
    return re.sub(r"[\W_]+", "", _stem(name)).casefold()


def _rank(patterns: Any, name: str) -> int:
    return next((rank for pattern, rank in patterns if pattern.search(name)), 0)


def _source(name: str) -> int:
    rank = _rank(SOURCES, name)
    return _SAME_SOURCE.get(rank, rank)


def _cuts(name: str) -> Set[str]:
    return {re.sub(r"[\W_]+", "", cut).casefold() for cut in _CUTS.findall(name)}


def same_release(one: str, other: str) -> Optional[str]:
    """BY_NAME when two release names are the same, BY_GROUP when they are of
    the same group, source and cut with no other definition, else None. A
    name that tells no source is no release: "Dune (2021)"."""
    first, second = _stem(one), _stem(other)
    if not _source(first) or _source(first) != _source(second):
        return None
    if _flat(first) == _flat(second):
        return BY_NAME
    groups = [_GROUP.search(name) for name in (first, second)]
    if not groups[0] or not groups[1]:
        return None
    if groups[0].group(1).casefold() != groups[1].group(1).casefold():
        return None
    definitions = [_rank(DEFINITIONS, name) for name in (first, second)]
    if all(definitions) and definitions[0] != definitions[1]:
        return None
    return BY_GROUP if _cuts(first) == _cuts(second) else None


def _compared(
    subtitle: Dict[str, Any],
    tmdb_id: Optional[str],
    season: Optional[int],
    episode: Optional[int],
) -> List[Tuple[Any, Any]]:
    """What the video is, each with what the subtitle says of it."""
    return [
        (ours, subtitle.get(key))
        for key, ours in (
            ("tmdb_id", tmdb_id),
            ("season", season),
            ("episode", episode),
        )
        if ours is not None
    ]


def _of_another(about: List[Tuple[Any, Any]]) -> bool:
    """Whether a subtitle is of another movie or episode."""
    return any(
        theirs is not None and str(ours) != str(theirs) for ours, theirs in about
    )


def _fits(
    subtitle: Dict[str, Any],
    names: Sequence[str],
    tmdb_id: Optional[str],
    season: Optional[int],
    episode: Optional[int],
) -> Optional[str]:
    """Why a subtitle fits the video, None when it does not surely."""
    about = _compared(subtitle, tmdb_id, season, episode)
    # Whatever its hash or release says.
    if _of_another(about):
        return None
    if subtitle.get("hash_match"):
        return BY_HASH
    releases = re.split(r"[\r\n,;|]+|\s/\s", subtitle.get("release") or "")
    found = {same_release(name, release) for name in names for release in releases}
    # A group makes the other episodes too: the service must say it is this one.
    if not about or any(theirs is None for _, theirs in about):
        found.discard(BY_GROUP)
    return next((fit for fit in _FITS if fit in found), None)


def _order(subtitle: Dict[str, Any], fits: str) -> Tuple[Any, ...]:
    """The best subtitle of a version first."""
    return (
        _FITS.index(fits),
        subtitle["hearing_impaired"],
        not subtitle["trusted"],
        -subtitle["downloads"],
    )


def ranked(
    subtitles: Iterable[Dict[str, Any]],
    language: str,
    names: Sequence[str],
    tmdb_id: Optional[str] = None,
    season: Optional[int] = None,
    episode: Optional[int] = None,
) -> List[Tuple[Dict[str, Any], bool]]:
    """The subtitles of a language the user can pick, each with whether it
    was made for this very version: those first, then the most downloaded.

    Without an id, only those known by the hash of the file are kept: the
    others may be of anything. The arguments are those of choose().
    """
    sure: List[Tuple[Any, Dict[str, Any]]] = []
    others: List[Dict[str, Any]] = []
    for subtitle in subtitles:
        if subtitle["language"] != language:
            continue
        fits = _fits(subtitle, names, tmdb_id, season, episode)
        if fits is not None:
            sure.append((_order(subtitle, fits), subtitle))
        elif tmdb_id and not _of_another(_compared(subtitle, tmdb_id, season, episode)):
            others.append(subtitle)
    sure.sort(key=lambda one: one[0])
    others.sort(key=lambda one: -one["downloads"])
    return [(one, True) for _, one in sure] + [(one, False) for one in others]


def choose(
    subtitles: Iterable[Dict[str, Any]],
    languages: Sequence[str],
    names: Sequence[str],
    tmdb_id: Optional[str] = None,
    season: Optional[int] = None,
    episode: Optional[int] = None,
) -> Dict[str, Choice]:
    """The subtitle to download for each language, by language.

    Args:
        subtitles: What OpenSubtitlesApi.find_subtitles() gave.
        languages: The languages wanted.
        names: The names the video had before it was sorted: its file and
            its folder, as they tell the release.
        tmdb_id, season, episode: What the video is.

    Returns:
        A Choice for each language that has a subtitle of this very version;
        the others are left out.
    """
    best: Dict[str, Any] = {}
    for subtitle in subtitles:
        language = subtitle["language"]
        if language not in languages:
            continue
        fits = _fits(subtitle, names, tmdb_id, season, episode)
        if fits is None:
            continue
        order = _order(subtitle, fits)
        if language not in best or order < best[language][0]:
            best[language] = (order, fits, subtitle)
    return {
        language: Choice(
            file_id=subtitle["file_id"],
            language=language,
            fits=fits,
            hearing_impaired=subtitle["hearing_impaired"],
            release=subtitle["release"],
        )
        for language, (_, fits, subtitle) in best.items()
    }


def subtitle_name(video: Path, choice: Choice) -> str:
    """The name of a downloaded subtitle: "Dune (2021).fr.srt", or
    "Dune (2021).fr.sdh.srt" for one made for the hearing impaired."""
    flag = ".sdh" if choice.hearing_impaired else ""
    return f"{video.stem}.{choice.language}{flag}.srt"
