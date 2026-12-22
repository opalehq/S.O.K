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
"""Everything the library holds, for the Library page of S.O.K Server.

A check (checks.py) says what to look at; this module lists all the rest
too: one Content per movie, series, album and book, with its files.
list_contents() reads names only, like the check. read_details() opens a
file, for the quality its name does not tell: the caller keeps the answers.

A movie in two copies or two parts is one content; so are the volumes of a
series of books in one folder, as in the missing volumes of the check.
"""

import hashlib
import logging
import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple

from sok.core.editions import edition_key, edition_of, split_edition
from sok.core.batch import normalize_title
from sok.file_operations.book_operations import BookFileOperations
from sok.file_operations.book_series import find_volume
from sok.file_operations.detection import DISC_FOLDER_PATTERN
from sok.file_operations.music_operations import MusicFileOperations
from sok.file_operations.video_operations import VideoFileOperations
from sok.library.checks import (
    EPISODES,
    YEAR_END,
    _album_item,
    _cased,
    _episode_numbers,
    _series_key,
    _split_name,
    _words,
)
from sok.library.inventory import LibraryFile
from sok.library.quality import CODECS, DEFINITIONS, HDR, _first
from sok.library.report import BOOKS, MOVIES, MUSIC, TV

# The media types listed (the games are only checked).
LISTED = (MOVIES, TV, MUSIC, BOOKS)

RESOLUTIONS = {5: "2160p", 4: "1080p", 3: "720p", 2: "576p", 1: "480p"}
CODEC_NAMES = {3: "AV1", 2: "HEVC", 1: "H.264"}
DOLBY_VISION = re.compile(
    r"(?<![a-z0-9])(?:dv|dolby[\s._\-]?vision)(?![a-z0-9])", re.IGNORECASE
)
# The transfer functions of HDR (ITU-T H.273): PQ and HLG.
HDR_TRANSFERS = (16, 18)
logger = logging.getLogger(__name__)

# Moves of the history followed back to a name that tells the quality.
MAX_RENAMES = 5


@dataclass
class HeldFile:
    """A file of the library.

    Attributes:
        path, size, mtime: The file as it was read.
        title: Of an episode, a track or a volume, from its name; may be "".
        season: The season of an episode, the disc of a track.
        numbers: Its episodes, its track or its volume; empty when unknown.
        quality: What is known of its quality: `resolution` ("1080p"),
            `hdr` ("HDR", "DV"), `codec` ("HEVC") of a video; `format`
            ("FLAC"), `bits`, `rate` (Hz), `bitrate` (kbit/s) of a track;
            `format` of a book.
        folder: The folder of its series; a series may be on two disks.
    """

    path: str
    size: int
    mtime: float
    title: str = ""
    season: Optional[int] = None
    numbers: List[Any] = field(default_factory=list)
    quality: Dict[str, Any] = field(default_factory=dict)
    folder: Optional[str] = None


@dataclass
class Content:
    """A movie, a series, an album, a book or a series of books.

    Attributes:
        id: The same in the next check, even when its files are renamed.
        by: The artist of an album, the author of a book.
        folder: The folder of a series, an album or a series of books; None
            for the others.
        poster: A TMDB path or a URL, once looked up.
        known: A series whose episodes a service told: those it does not
            lack are complete. None: not looked up this time.
        name: The name of a series in the report (SeriesItem.name).
    """

    id: str
    media_type: str
    title: str
    year: Optional[int] = None
    by: str = ""
    folder: Optional[str] = None
    files: List[HeldFile] = field(default_factory=list)
    poster: Optional[str] = None
    known: Optional[bool] = None
    name: str = ""

    @property
    def size(self) -> int:
        return sum(file.size for file in self.files)


# ----------------------------------------------------------------- quality


def quality_from_name(name: str) -> Dict[str, Any]:
    """What a release name says of its video: {resolution, hdr, codec}, the
    known ones only."""
    found: Dict[str, Any] = {}
    resolution = _first(DEFINITIONS, name)
    if resolution:
        found["resolution"] = RESOLUTIONS[resolution]
    if DOLBY_VISION.search(name):
        found["hdr"] = "DV"
    elif HDR.search(name):
        found["hdr"] = "HDR"
    codec = _first(CODECS, name)
    if codec:
        found["codec"] = CODEC_NAMES[codec]
    return found


def names_before(operations: Iterable[Any]) -> Dict[str, str]:
    """Where each file moved by the history was before, by its new path (the
    latest move wins). `operations` come the latest first."""
    before: Dict[str, str] = {}
    for operation in operations:
        for move in operation.moves:
            if not move.undone:
                before.setdefault(move.target, move.source)
    return before


def quality_of_video(path: str, before: Mapping[str, str]) -> Dict[str, Any]:
    """The quality of a video from its name, else from the names it had
    before S.O.K renamed it: the first that gives the resolution."""
    found = quality_from_name(Path(path).name)
    current = path
    for _ in range(MAX_RENAMES):
        if "resolution" in found:
            return found
        earlier = before.get(current)
        if earlier is None or earlier == current:
            break
        current = earlier
        older = quality_from_name(Path(current).name)
        if "resolution" in older:
            return older
    return found


def _video_details(path: str) -> Optional[Dict[str, Any]]:
    from sok.file_operations.remux import RemuxError, mkvmerge_path
    from sok.library.better_version import (
        READ_TIMEOUT,
        _codec_rank,
        _resolution_rank,
        identify,
    )

    program = mkvmerge_path()
    if program is None:
        return None
    try:
        info = identify(program, Path(path), READ_TIMEOUT)
    except RemuxError as exc:
        # A disk asleep or a slow network: asked again at the next check.
        late = isinstance(exc.__cause__, (OSError, subprocess.TimeoutExpired))
        return None if late else {}
    for track in info.get("tracks") or []:
        if not isinstance(track, dict) or track.get("type") != "video":
            continue
        properties = track.get("properties") or {}
        found: Dict[str, Any] = {}
        size = re.match(r"(\d+)x(\d+)", str(properties.get("pixel_dimensions", "")))
        rank = _resolution_rank(*map(int, size.groups())) if size else 0
        if rank:
            found["resolution"] = RESOLUTIONS[rank]
        if properties.get("color_transfer_characteristics") in HDR_TRANSFERS:
            found["hdr"] = "HDR"
        codec = _codec_rank(
            f"{track.get('codec', '')} {properties.get('codec_id', '')}"
        )
        if codec:
            found["codec"] = CODEC_NAMES[codec]
        return found
    return {}


def _track_details(path: str) -> Dict[str, Any]:
    from sok.library.better_version import quality_of_audio

    read = quality_of_audio(Path(path))
    details = {"bits": read.bits, "rate": read.sample_rate, "bitrate": read.bitrate}
    return {key: value for key, value in details.items() if value}


def needs_reading(media_type: str, file: HeldFile) -> bool:
    """Whether the quality of a file is only in the file itself."""
    if media_type in (MOVIES, TV):
        return "resolution" not in file.quality
    return media_type == MUSIC


def read_details(media_type: str, path: str) -> Optional[Dict[str, Any]]:
    """The quality read in a file, to add to HeldFile.quality: {} when it
    cannot be read; None when it could not be tried (MKVToolNix missing or
    off, too slow, the file gone): to ask again later."""
    if not Path(path).is_file():
        return None
    return _video_details(path) if media_type in (MOVIES, TV) else _track_details(path)


# ---------------------------------------------------------------- contents


def content_id(media_type: str, *key: Any) -> str:
    text = "\0".join([media_type, *(str(part) for part in key)])
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def _held(file: LibraryFile, **values: Any) -> HeldFile:
    return HeldFile(str(file.path), file.size, file.mtime, **values)


class _Shelf:
    """The contents being listed, by id."""

    def __init__(self) -> None:
        self.contents: Dict[str, Content] = {}

    def add(
        self, media_type: str, key: Tuple[Any, ...], file: HeldFile, **values: Any
    ) -> Content:
        found = content_id(media_type, *key)
        content = self.contents.get(found)
        if content is None:
            content = Content(id=found, media_type=media_type, **values)
            self.contents[found] = content
        content.files.append(file)
        return content


def _list_movies(
    shelf: _Shelf, files: List[LibraryFile], before: Mapping[str, str]
) -> None:
    ops = VideoFileOperations()
    for file in files:
        info = ops.extract_info_from_filename(file.path.name)
        title = info.get("title") or file.path.stem
        year = info.get("year")
        _, written = split_edition(file.path.stem)
        edition = written or edition_of(file.path.stem)
        key = (
            normalize_title(title) or file.path.stem,
            year or "",
            edition_key(edition) or "",
        )
        shown = _cased(title)
        shelf.add(
            MOVIES,
            key,
            _held(file, quality=quality_of_video(str(file.path), before)),
            title=f"{shown} - {edition}" if edition else shown,
            year=year,
            # The title alone, to look its poster up.
            name=shown,
        )


def _list_series(
    shelf: _Shelf, files: List[LibraryFile], before: Mapping[str, str]
) -> None:
    ops = VideoFileOperations()
    named = []
    years: Dict[str, Set[int]] = {}
    for file in files:
        info = ops.extract_info_from_filename(file.path.name)
        key, name = _series_key(file, info.get("title") or "")
        title, year, _ = _split_name(name or file.path.stem)
        key = key or file.path.stem
        named.append((file, info, key, name, title, year))
        if year:
            years.setdefault(key, set()).add(year)
    for file, info, key, name, title, year in named:
        # "Dark" and "Dark (2017)" are one series, as in the report; "Doctor
        # Who (1963)" and "Doctor Who (2005)" are two.
        two = len(years.get(key, ())) > 1
        in_folder = len(file.relative.parts) > 1
        folder = str(file.root / file.relative.parts[0]) if in_folder else None
        season, episodes = _episode_numbers(
            file.path.stem, info.get("season"), info.get("episode")
        )
        code = EPISODES.search(file.path.stem)
        shelf.add(
            TV,
            (key, year or "") if two else (key,),
            _held(
                file,
                season=season,
                numbers=sorted(episodes),
                title=_words(file.path.stem[code.end() :])
                if code
                else ("" if episodes else file.path.stem),
                quality=quality_of_video(str(file.path), before),
                folder=folder,
            ),
            title=title if in_folder else _cased(title),
            year=year,
            folder=folder,
            name=name,
        )


def _list_albums(shelf: _Shelf, files: List[LibraryFile]) -> None:
    ops = MusicFileOperations()
    for file in files:
        disc = DISC_FOLDER_PATTERN.match(file.path.parent.name)
        folder = file.path.parent.parent if disc else file.path.parent
        album = _album_item(folder, file.root)
        info = ops.extract_info_from_filename(file.path.name)
        number = info.get("track_number")
        disc_number = info.get("disc_number")
        if disc:
            digits = re.search(r"\d+", file.path.parent.name)
            disc_number = int(digits.group()) if digits else disc_number
        year = YEAR_END.search(folder.name)
        shelf.add(
            MUSIC,
            (str(folder),),
            _held(
                file,
                season=disc_number,
                numbers=[number] if number is not None else [],
                title=_cased(info.get("title") or "") or file.path.stem,
                quality={"format": file.path.suffix.lstrip(".").upper()},
            ),
            title=album.album if album else folder.name,
            by=album.artist if album else "",
            year=int(year.group(1)) if album and year and year.start() > 0 else None,
            folder=str(folder),
        )


def _list_books(shelf: _Shelf, files: List[LibraryFile]) -> None:
    ops = BookFileOperations()
    for file in files:
        quality = {"format": file.path.suffix.lstrip(".").upper()}
        info = ops.extract_info_from_filename(file.path.name)
        author = info.get("author") or ""
        volume = find_volume(file.path.stem)
        if volume:
            # The volumes of a series, as the check groups them.
            name = volume[0] or file.path.parent.name
            shelf.add(
                BOOKS,
                (str(file.path.parent), normalize_title(name) or name),
                _held(file, numbers=[volume[1]], title=volume[2], quality=quality),
                title=_cased(name),
                folder=str(file.path.parent),
            )
            continue
        title = ops.clean_title(info.get("title") or file.path.stem) or file.path.stem
        shelf.add(
            BOOKS,
            ("book", normalize_title(author), normalize_title(title) or title),
            _held(file, quality=quality),
            title=_cased(title),
            by=_cased(author),
            year=info.get("year"),
        )


def file_order(file: HeldFile) -> Tuple[Any, ...]:
    return (
        file.season is None,
        file.season or 0,
        not file.numbers,
        file.numbers[0] if file.numbers else 0,
        file.path.casefold(),
    )


def _writable(path: Path) -> bool:
    """Whether the path is a text: a name in an old encoding (Linux) can go
    neither in the database nor to the pages."""
    try:
        str(path).encode("utf-8")
    except UnicodeEncodeError:
        logger.warning("Not listed, its name is not UTF-8: %a", str(path))
        return False
    return True


def list_contents(
    files: Mapping[str, List[LibraryFile]], before: Optional[Mapping[str, str]] = None
) -> List[Content]:
    """One Content for each movie, series, album and book.

    Args:
        files: The media files of the library, by media type.
        before: names_before() of the history: a renamed video tells its
            quality by the name it had.
    """
    shelf = _Shelf()
    before = before or {}
    files = {
        media_type: [file for file in listed if _writable(file.path)]
        for media_type, listed in files.items()
    }
    _list_movies(shelf, files.get(MOVIES, []), before)
    _list_series(shelf, files.get(TV, []), before)
    _list_albums(shelf, files.get(MUSIC, []))
    _list_books(shelf, files.get(BOOKS, []))
    for content in shelf.contents.values():
        content.files.sort(key=file_order)
    return list(shelf.contents.values())


# ----------------------------------------------------------------- summary


def _best_video(qualities: List[Dict[str, Any]]) -> Dict[str, Any]:
    order = {name: rank for rank, name in RESOLUTIONS.items()}
    return max(
        qualities,
        key=lambda q: (order.get(q.get("resolution", ""), 0), bool(q.get("hdr"))),
        default={},
    )


def _most_common(qualities: List[Dict[str, Any]]) -> Dict[str, Any]:
    known = [tuple(sorted(q.items())) for q in qualities if q]
    return dict(Counter(known).most_common(1)[0][0]) if known else {}


def quality_of(media_type: str, files: Iterable[HeldFile]) -> Dict[str, Any]:
    """The quality shown for a content: the best copy of a movie, the most
    common one of a series or an album, every format of a book."""
    qualities = [file.quality for file in files]
    if media_type == MOVIES:
        return _best_video(qualities)
    if media_type == BOOKS:
        formats = sorted({q["format"] for q in qualities if q.get("format")})
        return {"format": " · ".join(formats)} if formats else {}
    if media_type == MUSIC:
        # The bit rate differs from one track to the next (VBR): the one of
        # the most common format, averaged.
        common = _most_common(
            [{k: v for k, v in q.items() if k != "bitrate"} for q in qualities]
        )
        rates = [
            q["bitrate"]
            for q in qualities
            if q.get("bitrate") and q.get("format") == common.get("format")
        ]
        return (
            {**common, "bitrate": round(sum(rates) / len(rates))} if rates else common
        )
    return _most_common(qualities)


__all__ = [
    "Content",
    "HeldFile",
    "LISTED",
    "file_order",
    "list_contents",
    "names_before",
    "needs_reading",
    "quality_from_name",
    "quality_of",
    "read_details",
]
