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
"""The subtitles a video lacks, their search and the one that fits."""

import asyncio
import struct
from dataclasses import replace
from pathlib import Path

import pytest

from sok.apis.video.opensubtitles_api import OpenSubtitlesApi
from sok.file_operations.missing_subtitles import (
    BY_GROUP,
    BY_HASH,
    BY_NAME,
    HASH_BLOCK,
    choose,
    movie_hash,
    same_release,
    subtitle_name,
    wanted,
)
from sok.file_operations.track_languages import Track

RELEASE = "Dune.2021.1080p.BluRay.x264-SPARKS"


def track(kind, language, name="", number=1):
    return Track(id=number, number=number, kind=kind, language=language, name=name)


def subtitle(**more):
    return {
        "file_id": 1,
        "language": "fr",
        "release": RELEASE,
        "hash_match": False,
        "hearing_impaired": False,
        "trusted": False,
        "downloads": 0,
        "tmdb_id": "438631",
        "season": None,
        "episode": None,
        **more,
    }


# ------------------------------------------------------------- what lacks


def lacks(tmp_path, tracks, *files, languages=("fr", "en")):
    video = tmp_path / "Dune (2021).mkv"
    video.touch()
    for name in files:
        (tmp_path / name).touch()
    return wanted(video, tracks, languages, (".mkv",))


def test_a_language_spoken_or_subtitled_is_not_missing(tmp_path):
    assert lacks(tmp_path, [track("audio", "eng")]) == ["fr"]
    assert lacks(tmp_path, [track("audio", "ja"), track("subtitles", "fre")]) == ["en"]
    assert lacks(tmp_path, [track("audio", "ja")], "Dune (2021).fr.srt") == ["en"]


def test_a_forced_subtitle_is_not_a_whole_one(tmp_path):
    tracks = [track("audio", "eng"), track("subtitles", "fre", "French (Forced)")]
    assert lacks(tmp_path, tracks, "Dune (2021).fr.forced.srt") == ["fr"]
    # Its flag says it when it has no name.
    tracks[1] = replace(track("subtitles", "fre"), forced=True)
    assert lacks(tmp_path, tracks) == ["fr"]


def test_brazilian_is_not_portuguese(tmp_path):
    tracks = [track("audio", "eng"), track("subtitles", "pt-BR")]
    assert lacks(tmp_path, tracks, languages=("pt", "pt-BR")) == ["pt"]


def test_tracks_not_read(tmp_path):
    assert lacks(tmp_path, None, "Dune (2021).en.srt") == ["fr"]


# ------------------------------------------------------------------- hash


def test_the_hash_of_a_file(tmp_path):
    path = tmp_path / "a.mkv"
    path.write_bytes(bytes(HASH_BLOCK * 2 - 1))
    assert movie_hash(path) is None
    size = HASH_BLOCK * 3
    data = bytearray(size)
    data[0:8] = struct.pack("<Q", 0xFFFFFFFFFFFFFFFF)  # wraps around
    data[HASH_BLOCK : HASH_BLOCK + 8] = b"ignored!"
    data[-8:] = struct.pack("<Q", 5)
    path.write_bytes(data)
    assert movie_hash(path) == f"{size + 4:016x}"
    assert movie_hash(tmp_path / "gone.mkv") is None


# --------------------------------------------------------------- releases


@pytest.mark.parametrize(
    "other, fits",
    [
        (RELEASE, BY_NAME),
        ("dune 2021 1080p bluray x264 sparks.srt", BY_NAME),
        ("Dune.2021.BluRay.x265-SPARKS", BY_GROUP),
        ("Dune.2021.1080p.REMUX.AVC-SPARKS[rarbg]", BY_GROUP),
        # Another group, source, definition or cut.
        ("Dune.2021.1080p.BluRay.x264-OTHER", None),
        ("Dune.2021.1080p.WEB-DL.x264-SPARKS", None),
        ("Dune.2021.2160p.BluRay.x265-SPARKS", None),
        ("Dune.2021.Extended.1080p.BluRay.x264-SPARKS", None),
        ("Dune.2021.PROPER.1080p.BluRay.x264-SPARKS", None),
        ("Dune (2021)", None),
        ("", None),
    ],
)
def test_the_same_release(other, fits):
    assert same_release(RELEASE + ".mkv", other) == fits


def test_a_sorted_name_is_no_release():
    assert same_release("Dune (2021).mkv", "Dune (2021)") is None


# ----------------------------------------------------------------- choice


def pick(*subtitles, languages=("fr",), names=(RELEASE + ".mkv",), **what):
    return choose(subtitles, languages, names, **{"tmdb_id": "438631", **what})


def test_the_surest_then_the_most_used():
    found = pick(
        subtitle(file_id=1, downloads=900, release="Dune.BluRay-SPARKS"),
        subtitle(file_id=2, downloads=5),
        subtitle(file_id=3, downloads=50),
        subtitle(file_id=4, downloads=999, hearing_impaired=True),
    )
    assert (found["fr"].file_id, found["fr"].fits) == (3, BY_NAME)
    found = pick(subtitle(file_id=2), subtitle(file_id=9, release="", hash_match=True))
    assert (found["fr"].file_id, found["fr"].fits) == (9, BY_HASH)


def test_none_is_better_than_one_out_of_step():
    assert pick(subtitle(release="Dune.2021.1080p.WEB-DL.x264-NTb")) == {}
    assert pick(subtitle(language="de")) == {}
    # Another movie, even with the right hash or release.
    assert pick(subtitle(tmdb_id="841", hash_match=True)) == {}


def test_a_release_field_with_several_names():
    release = "Dune.2021.720p.WEB-NTb\r\n" + RELEASE
    assert pick(subtitle(release=release))["fr"].fits == BY_NAME


def test_the_other_episodes_of_a_group():
    names = ("Show.S01E02.1080p.WEB-DL-NTb.mkv", "Show.S01.1080p.WEB-DL-NTb")
    what = {"names": names, "tmdb_id": "7", "season": 1, "episode": 2}

    def one(release, episode):
        return subtitle(release=release, tmdb_id="7", season=1, episode=episode)

    assert pick(one("Show.S01E03.1080p.WEB-DL-NTb", 3), **what) == {}
    # The service does not say which episode it is.
    assert pick(one("Show.S01E03.1080p.WEB-DL-NTb", None), **what) == {}
    assert pick(one("Show.S01.WEB-NTb", 2), **what)["fr"].fits == BY_GROUP
    assert pick(one("Show.S01E02.1080p.WEB-DL-NTb", None), **what)["fr"].fits == BY_NAME


def test_the_name_of_the_file():
    video = Path("Dune (2021).mkv")
    plain = pick(subtitle())["fr"]
    impaired = pick(subtitle(hearing_impaired=True))["fr"]
    assert subtitle_name(video, plain) == "Dune (2021).fr.srt"
    assert subtitle_name(video, impaired) == "Dune (2021).fr.sdh.srt"


# ----------------------------------------------------------------- search


def result(**attributes):
    return {
        "attributes": {
            "language": "pt-BR",
            "release": RELEASE,
            "files": [{"file_id": 7, "file_name": "x"}],
            "download_count": 12,
            "from_trusted": True,
            "moviehash_match": True,
            "feature_details": {"tmdb_id": 438631},
            **attributes,
        }
    }


def searched(monkeypatch, data, **what):
    api, calls = OpenSubtitlesApi("key"), []

    async def answer(endpoint, params=None, headers=None, **_):
        calls.append((endpoint, params, headers))
        return {"data": data}

    monkeypatch.setattr(api, "_make_request", answer)
    return asyncio.run(api.find_subtitles(**what)), calls


def test_the_search_of_a_movie(monkeypatch):
    found, calls = searched(
        monkeypatch,
        [
            result(),
            result(ai_translated=True),
            result(machine_translated=True),
            result(foreign_parts_only=True),
            result(files=[{"file_id": 1}, {"file_id": 2}]),
            {},
        ],
        languages=["pt-BR", "fr", "zh"],
        tmdb_id="438631",
        movie_hash="00ab",
    )
    assert found == [
        subtitle(
            file_id=7, language="pt-BR", hash_match=True, trusted=True, downloads=12
        )
    ]
    ((endpoint, params, headers),) = calls
    assert endpoint == "subtitles"
    assert params == {
        "ai_translated": "exclude",
        "foreign_parts_only": "exclude",
        "languages": "fr,pt-br,zh-cn,zh-tw",
        "moviehash": "00ab",
        "tmdb_id": "438631",
    }
    assert list(params) == sorted(params)
    assert headers["Api-Key"] == "key"
    assert headers["User-Agent"].startswith("SOK v")


def test_the_search_of_an_episode(monkeypatch):
    details = {
        "tmdb_id": 999,
        "parent_tmdb_id": 7,
        "season_number": 1,
        "episode_number": 2,
    }
    (found,), calls = searched(
        monkeypatch,
        [result(feature_details=details)],
        languages=["pt-BR"],
        tmdb_id="7",
        season=1,
        episode=2,
    )
    assert (found["tmdb_id"], found["season"], found["episode"]) == ("7", 1, 2)
    params = calls[0][1]
    assert params["parent_tmdb_id"] == "7" and "tmdb_id" not in params


def test_nothing_to_search_with():
    with pytest.raises(ValueError):
        asyncio.run(OpenSubtitlesApi("key").find_subtitles(["fr"]))
