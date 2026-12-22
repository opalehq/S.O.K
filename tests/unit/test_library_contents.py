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
"""What the library holds: sok.library.contents."""

import subprocess
from collections import defaultdict
from types import SimpleNamespace

import pytest

from sok.core import name_patterns
from sok.file_operations import remux
from sok.library import better_version, contents
from sok.library.checks import check_library
from sok.library.contents import (
    HeldFile,
    list_contents,
    names_before,
    quality_from_name,
    quality_of,
    read_details,
)
from sok.library.inventory import LibraryFile


@pytest.fixture(autouse=True)
def no_user_patterns(monkeypatch):
    monkeypatch.setattr(name_patterns, "user_patterns", lambda kind: [])


def held(tmp_path, media_type, *names, before=None):
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
    found = []
    check_library(
        {media_type: [tmp_path]},
        {},
        held=lambda files: found.extend(list_contents(files, before)),
    )
    return {content.title: content for content in found}


def test_a_movie_is_one_content_with_its_copies_and_parts(tmp_path):
    movies = held(
        tmp_path,
        "movies",
        "The Matrix (1999)/The Matrix (1999) 2160p HDR x265.mkv",
        "Old copies/The.Matrix.1999.1080p.BluRay.x264.mkv",
        "Dogville (2003)/Dogville (2003) CD1.mkv",
        "Dogville (2003)/Dogville (2003) CD2.mkv",
        "Heat (1995)/Heat (1995).mkv",
        "Heat (1995)/Heat (1995) - Director's Cut.mkv",
        "Heat (1995)/Trailers/Heat-trailer.mkv",
    )
    assert set(movies) == {"The Matrix", "Dogville", "Heat", "Heat - Director's Cut"}
    matrix = movies["The Matrix"]
    assert matrix.year == 1999 and len(matrix.files) == 2
    assert quality_of("movies", matrix.files) == {
        "resolution": "2160p",
        "hdr": "HDR",
        "codec": "HEVC",
    }
    assert len(movies["Dogville"].files) == 2
    assert movies["Heat - Director's Cut"].name == "Heat"


def test_a_series_has_its_episodes_in_order(tmp_path):
    series = held(
        tmp_path,
        "tv",
        "Dark (2017)/Season 2/Dark S02E01 Beginnings and Endings.mkv",
        "Dark (2017)/Season 1/Dark S01E02E03.mkv",
        "Dark (2017)/Season 1/Dark S01E01 Secrets.mkv",
        "Dark (2017)/Season 1/making of.mkv",
    )
    dark = series["Dark"]
    assert (dark.year, dark.folder) == (2017, str(tmp_path / "Dark (2017)"))
    assert [(f.season, f.numbers, f.title) for f in dark.files] == [
        (1, [1], "Secrets"),
        (1, [2, 3], ""),
        (2, [1], "Beginnings and Endings"),
        (None, [], "making of"),
    ]


def test_an_album_joins_its_discs(tmp_path):
    albums = held(
        tmp_path,
        "music",
        "Pink Floyd/The Wall (1979)/CD2/01 - Hey You.flac",
        "Pink Floyd/The Wall (1979)/CD1/02 - The Thin Ice.flac",
        "Pink Floyd/The Wall (1979)/CD1/01 - In the Flesh.flac",
        "loose.mp3",
    )
    wall = albums["The Wall"]
    assert (wall.by, wall.year) == ("Pink Floyd", 1979)
    assert [(f.season, f.numbers) for f in wall.files] == [
        (1, [1]),
        (1, [2]),
        (2, [1]),
    ]
    # A track right in the destination folder is listed too.
    assert len(albums) == 2


def test_the_volumes_of_a_series_are_one_content(tmp_path):
    books = held(
        tmp_path,
        "books",
        "One Piece/One Piece T02.cbz",
        "One Piece/One Piece T01.cbz",
        "Frank Herbert/Frank Herbert - Dune (1965).epub",
        "Frank Herbert/Frank Herbert - Dune (1965).pdf",
    )
    assert set(books) == {"One Piece", "Dune"}
    assert [f.numbers for f in books["One Piece"].files] == [[1], [2]]
    dune = books["Dune"]
    assert (dune.by, dune.year) == ("Frank Herbert", 1965)
    assert quality_of("books", dune.files) == {"format": "EPUB · PDF"}


def test_the_id_stays_after_a_rename(tmp_path):
    first = held(tmp_path / "a", "movies", "heat.1995.1080p.mkv")["Heat"]
    again = held(tmp_path / "b", "movies", "Heat (1995)/Heat (1995).mkv")["Heat"]
    assert first.id == again.id


def test_a_renamed_video_tells_its_quality_by_its_old_name(tmp_path):
    new = str(tmp_path / "Heat (1995).mkv")
    move = SimpleNamespace(
        source="/in/Heat.1995.2160p.DV.x265.mkv", target=new, undone=False
    )
    undone = SimpleNamespace(source="/in/heat.720p.mkv", target=new, undone=True)
    before = names_before(
        [SimpleNamespace(moves=[undone]), SimpleNamespace(moves=[move])]
    )
    heat = held(tmp_path, "movies", "Heat (1995).mkv", before=before)["Heat"]
    assert heat.files[0].quality == {
        "resolution": "2160p",
        "hdr": "DV",
        "codec": "HEVC",
    }


def test_a_name_with_nothing_says_nothing():
    assert quality_from_name("Heat (1995).mkv") == {}


def video(monkeypatch, tmp_path, info):
    path = tmp_path / "a.mkv"
    path.write_text("x")
    monkeypatch.setattr(remux, "mkvmerge_path", lambda: "mkvmerge")
    monkeypatch.setattr(better_version, "identify", lambda *args: info)
    return read_details("movies", str(path))


def test_the_quality_read_in_a_video(monkeypatch, tmp_path):
    properties = {
        "pixel_dimensions": "3840x1600",
        "color_transfer_characteristics": 16,
        "codec_id": "V_MPEGH/ISO/HEVC",
    }
    track = {"type": "video", "codec": "HEVC/H.265", "properties": properties}
    assert video(monkeypatch, tmp_path, {"tracks": [track]}) == {
        "resolution": "2160p",
        "hdr": "HDR",
        "codec": "HEVC",
    }
    assert video(monkeypatch, tmp_path, {}) == {}


def test_a_video_not_tried_is_asked_again_later(monkeypatch, tmp_path):
    monkeypatch.setattr(remux, "mkvmerge_path", lambda: None)
    (tmp_path / "a.mkv").write_text("x")
    assert read_details("movies", str(tmp_path / "a.mkv")) is None
    assert read_details("music", str(tmp_path / "gone.flac")) is None


def test_the_quality_of_an_album_is_the_most_common():
    files = [
        HeldFile("1", 1, 0, quality={"format": "MP3", "rate": 44100, "bitrate": 200}),
        HeldFile("2", 1, 0, quality={"format": "MP3", "rate": 44100, "bitrate": 300}),
        HeldFile("3", 1, 0, quality={"format": "FLAC", "bits": 16, "rate": 44100}),
    ]
    assert quality_of("music", files) == {
        "format": "MP3",
        "rate": 44100,
        "bitrate": 250,
    }
    assert quality_of("tv", []) == {} and contents.quality_of("movies", []) == {}


def test_nothing_is_listed_without_files():
    assert list_contents(defaultdict(list)) == []


def test_two_series_of_one_title_are_two(tmp_path):
    found = []
    for name in ("Doctor Who (1963)", "Doctor Who (2005)", "Dark", "Dark (2017)"):
        path = tmp_path / name / "Season 1" / f"{name[:-7] or name} S01E01.mkv"
        path.parent.mkdir(parents=True)
        path.write_text(name)
    check_library(
        {"tv": [tmp_path]}, {}, held=lambda files: found.extend(list_contents(files))
    )
    assert sorted(
        (c.title, c.year if "Who" in c.title else 0, len(c.files)) for c in found
    ) == [
        ("Dark", 0, 2),
        ("Doctor Who", 1963, 1),
        ("Doctor Who", 2005, 1),
    ]


def test_a_name_in_an_old_encoding_is_not_listed(tmp_path):
    files = [
        LibraryFile(tmp_path / name, tmp_path, "movies", 1, 1.0, (0, 0))
        for name in ("Heat (1995).mkv", "caf\udce9.mkv")
    ]
    assert [c.title for c in list_contents({"movies": files})] == ["Heat"]


def test_a_video_too_slow_to_read_is_asked_again_later(monkeypatch, tmp_path):
    video = tmp_path / "a.mkv"
    video.write_text("a")

    def slow(*args, **kwargs):
        raise subprocess.TimeoutExpired("mkvmerge", 1)

    monkeypatch.setattr(remux, "mkvmerge_path", lambda: "mkvmerge")
    monkeypatch.setattr(better_version.subprocess, "run", slow)
    assert read_details("movies", str(video)) is None
