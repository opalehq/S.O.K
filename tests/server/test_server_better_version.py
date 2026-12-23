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
"""S.O.K Server with a movie or an episode the library already has."""

import time
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sok.library.flac_check import check_files
from sok.server import search
from sok.server.app import create_app
from sok.server.flac import FlacReader


@pytest.fixture(autouse=True)
def no_mkvmerge(monkeypatch):
    """Qualities from the names only: the machine's MKVToolNix is not used."""
    monkeypatch.setattr(search, "mkvmerge_path", lambda: None)


@pytest.fixture
def folders(tmp_path):
    names = ("downloads", "movies", "tv")
    for name in names:
        (tmp_path / name).mkdir()
    return {name: tmp_path / name for name in names}


def put(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@contextmanager
def start(tmp_path, folders, settings=None):
    """The server, set up and with its sources analyzed."""
    with TestClient(create_app(tmp_path)) as client:
        _set_up(client, folders, settings)
        yield client


def _set_up(client, folders, settings):
    client.post("/api/setup", json={"username": "william", "password": "correct horse"})
    client.patch(
        "/api/settings",
        json={
            "settings": {"language": "en", "file_mode": "move", **(settings or {})},
            "folders": {
                "sources": [str(folders["downloads"])],
                "movies": [str(folders["movies"])],
                "tv": [str(folders["tv"])],
            },
        },
    )
    client.post("/api/scans")
    wait(client, "/api/scans/current", "scan")


def wait(client, url, key):
    for _ in range(200):
        answer = client.get(url).json()[key]
        if answer and answer["status"] != "running":
            return answer
        time.sleep(0.02)
    raise AssertionError(f"{url} did not end")


def rows(client, media_type):
    return client.get(f"/api/rows?type={media_type}").json()["rows"]


def rename(client, media_type):
    return client.post("/api/renames", json={"type": media_type})


def trash(folder):
    return [p.name for p in (folder / ".sok-trash").rglob("*") if p.is_file()]


@pytest.fixture
def better(tmp_path, folders):
    """Dune in 4K arrives; the library has it in 720p."""
    put(folders["downloads"] / "Dune.2021.2160p.WEB-DL.x265.mkv", "new")
    put(folders["movies"] / "Dune.2021.720p.WEB.x264.mkv", "old")
    with start(tmp_path, folders) as client:
        yield client


def test_a_better_version_waits_for_replace(better):
    (row,) = rows(better, "movies")

    assert row["status"] == "ok"
    assert row["copies_pending"] is True
    assert row["copies"]["state"] == "better"
    assert row["copies"]["replace"] is False
    verdict = row["copies"]["files"][0]
    assert verdict["reason"] == "resolution"
    assert (verdict["old"]["resolution"], verdict["new"]["resolution"]) == (3, 5)
    assert rename(better, "movies").status_code == 409
    summary = better.get("/api/scans/current").json()["counts"]["movies"]
    assert summary["ok"] == 0


def test_replace_sorts_it_and_sends_the_old_copy_to_the_trash(better, folders):
    (row,) = rows(better, "movies")

    answer = better.patch(f"/api/rows/{row['id']}", json={"replace": True})

    assert answer.json()["copies_pending"] is False
    assert answer.json()["copies"]["answer"] is True
    assert rename(better, "movies").status_code == 202
    assert wait(better, "/api/renames/current", "rename")["status"] == "done"
    assert (folders["movies"] / "Dune (2021).mkv").read_text() == "new"
    assert not (folders["movies"] / "Dune.2021.720p.WEB.x264.mkv").exists()
    assert trash(folders["movies"]) == ["Dune.2021.720p.WEB.x264.mkv"]


def test_keep_the_old_one_makes_it_wait_again(better):
    (row,) = rows(better, "movies")
    better.patch(f"/api/rows/{row['id']}", json={"replace": True})

    answer = better.patch(f"/api/rows/{row['id']}", json={"replace": False})

    assert answer.json()["copies_pending"] is True
    assert answer.json()["copies"]["answer"] is False


def counts(client, media_type):
    return client.get("/api/scans/current").json()["counts"][media_type]


def test_a_waiting_copy_is_to_pick_not_left(better):
    (row,) = rows(better, "movies")

    assert row["copies_left"] is False
    summary = counts(better, "movies")
    assert (summary["ambiguous"], summary["left"], summary["total"]) == (1, 0, 1)


def test_keep_the_old_one_leaves_the_row(better):
    (row,) = rows(better, "movies")

    answer = better.patch(f"/api/rows/{row['id']}", json={"replace": False})

    assert answer.json()["copies_pending"] is True
    assert answer.json()["copies_left"] is True
    summary = counts(better, "movies")
    assert (summary["ambiguous"], summary["left"], summary["total"]) == (0, 1, 0)
    assert rename(better, "movies").status_code == 409


def test_replace_after_keep_takes_the_row_again(better):
    (row,) = rows(better, "movies")
    better.patch(f"/api/rows/{row['id']}", json={"replace": False})

    answer = better.patch(f"/api/rows/{row['id']}", json={"replace": True})

    assert answer.json()["copies_left"] is False
    assert counts(better, "movies")["left"] == 0
    assert rename(better, "movies").status_code == 202


def test_an_identical_copy_is_left_without_a_question(tmp_path, folders):
    put(folders["downloads"] / "Dune.2021.2160p.UHD.BluRay.REMUX.HDR.mkv", "same bytes")
    put(folders["movies"] / "Dune.2021.720p.mkv", "same bytes")
    with start(tmp_path, folders) as client:
        (row,) = rows(client, "movies")

        assert row["copies"]["state"] == "left"
        assert row["copies"]["files"][0]["reason"] == "identical"
        assert row["copies_left"] is True
        assert counts(client, "movies")["total"] == 0


def test_a_left_row_is_never_told_as_a_better_version(tmp_path, folders):
    put(folders["downloads"] / "Dune.2021.720p.mkv", "new")
    put(folders["movies"] / "Dune.2021.2160p.mkv", "old")
    with start(tmp_path, folders) as client:
        told = _told(client)
        with client.app.state.db.transaction() as conn:
            conn.execute("UPDATE rows SET copies_pending = 0, copies_left = 0")

        client.app.state.searcher.refresh_copies()

        (row,) = rows(client, "movies")
        assert row["copies_left"] is True
        assert told == []


def test_a_left_copy_goes_to_the_trash_of_its_source_and_comes_back(tmp_path, folders):
    new = put(folders["downloads"] / "Dune.2021.720p.mkv", "new")
    put(folders["downloads"] / "Dune.2021.720p.fr.srt", "sub")
    put(folders["movies"] / "Dune.2021.2160p.mkv", "old")
    with start(tmp_path, folders) as client:
        (row,) = rows(client, "movies")

        answer = client.post(f"/api/rows/{row['id']}/discard")

        assert answer.status_code == 200
        assert not new.exists()
        assert sorted(trash(folders["downloads"])) == [
            "Dune.2021.720p.fr.srt",
            "Dune.2021.720p.mkv",
        ]
        assert rows(client, "movies") == []
        assert (folders["movies"] / "Dune.2021.2160p.mkv").read_text() == "old"
        (operation, *_) = client.get("/api/history").json()["operations"]
        assert (operation["id"], operation["kind"]) == (
            answer.json()["operation"],
            "discard",
        )

        assert (
            client.post(f"/api/history/{operation['id']}/undo", json={}).status_code
            == 200
        )

        assert new.read_text() == "new"
        assert (folders["downloads"] / "Dune.2021.720p.fr.srt").exists()


def test_a_row_that_waits_cannot_go_to_the_trash(better, folders):
    (row,) = rows(better, "movies")

    answer = better.post(f"/api/rows/{row['id']}/discard")

    assert (answer.status_code, answer.json()["detail"]) == (409, "not_left")
    assert (folders["downloads"] / "Dune.2021.2160p.WEB-DL.x265.mkv").exists()


def test_a_left_row_stays_when_no_file_can_go_to_the_trash(
    tmp_path, folders, monkeypatch
):
    from sok.server import renames

    new = put(folders["downloads"] / "Dune.2021.720p.mkv", "new")
    put(folders["movies"] / "Dune.2021.2160p.mkv", "old")
    with start(tmp_path, folders) as client:
        (row,) = rows(client, "movies")

        def refuse(*args, **kwargs):
            raise OSError("read-only")

        monkeypatch.setattr(renames, "discard_file", refuse)
        answer = client.post(f"/api/rows/{row['id']}/discard")

        assert (answer.status_code, answer.json()["detail"]) == (409, "discard_failed")
        assert new.exists()
        assert [r["id"] for r in rows(client, "movies")] == [row["id"]]


def test_an_unknown_row_cannot_go_to_the_trash(better):
    assert better.post("/api/rows/999/discard").status_code == 404


def test_the_trash_of_a_source_is_emptied_like_the_others(tmp_path, folders):
    put(folders["downloads"] / "Dune.2021.720p.mkv", "new")
    put(folders["movies"] / "Dune.2021.2160p.mkv", "old")
    with start(tmp_path, folders) as client:
        (row,) = rows(client, "movies")
        client.post(f"/api/rows/{row['id']}/discard")
        (today,) = (folders["downloads"] / ".sok-trash").iterdir()
        old_day = today.rename(today.with_name("2020-01-01"))

        client.app.state.library._purge()

        assert not old_day.exists()


def test_replace_is_refused_for_a_row_the_library_lacks(tmp_path, folders):
    put(folders["downloads"] / "Dune.2021.1080p.mkv")
    with start(tmp_path, folders) as client:
        (row,) = rows(client, "movies")
        assert row["copies"] is None

        answer = client.patch(f"/api/rows/{row['id']}", json={"replace": True})

        assert answer.status_code == 422
        assert answer.json()["detail"] == "invalid_replace"


def test_a_copy_as_good_is_left_unless_replace_anyway(tmp_path, folders):
    put(folders["downloads"] / "Dune.2021.720p.mkv", "new")
    put(folders["movies"] / "Dune.2021.2160p.mkv", "old")
    with start(tmp_path, folders) as client:
        (row,) = rows(client, "movies")
        assert row["copies"]["state"] == "left"
        assert row["copies_pending"] is True
        assert row["copies_left"] is True

        client.patch(f"/api/rows/{row['id']}", json={"replace": True})

        assert rename(client, "movies").status_code == 202
        assert wait(client, "/api/renames/current", "rename")["status"] == "done"
        assert trash(folders["movies"]) == ["Dune.2021.2160p.mkv"]


def test_auto_replace_takes_a_sure_better_version(tmp_path, folders):
    put(folders["downloads"] / "Dune.2021.2160p.mkv", "new")
    put(folders["movies"] / "Dune.2021.720p.mkv", "old")
    with start(tmp_path, folders, {"auto_replace": True}) as client:
        (row,) = rows(client, "movies")
        assert row["copies"]["replace"] is True
        assert row["copies_pending"] is False

        assert rename(client, "movies").status_code == 202
        assert wait(client, "/api/renames/current", "rename")["status"] == "done"
        assert trash(folders["movies"]) == ["Dune.2021.720p.mkv"]


def test_auto_replace_never_takes_an_unsure_copy(tmp_path, folders):
    # The new name says no resolution: unsure.
    put(folders["downloads"] / "Dune.2021.mkv", "new")
    put(folders["movies"] / "Dune.2021.720p.mkv", "old")
    with start(tmp_path, folders, {"auto_replace": True}) as client:
        (row,) = rows(client, "movies")

        assert row["copies"]["state"] == "unsure"
        assert row["copies_pending"] is True


def test_a_season_pack_sorts_only_what_the_library_lacks(tmp_path, folders):
    pack = folders["downloads"] / "Severance.S01.720p"
    put(pack / "Severance.S01E01.720p.mkv", "new 1")
    put(pack / "Severance.S01E02.720p.mkv", "new 2")
    season = folders["tv"] / "Severance" / "Season 1"
    put(season / "Severance S01E01 Episode 1 1080p.mkv", "old 1")
    with start(tmp_path, folders) as client:
        (row,) = rows(client, "tv")
        assert row["copies"]["state"] == "partial"
        assert row["copies"]["pack"] == {"not_better": 1, "new": 1}
        assert row["copies_pending"] is False

        assert rename(client, "tv").status_code == 202
        assert wait(client, "/api/renames/current", "rename")["status"] == "done"

        assert (season / "Severance S01E02 Episode 2.mkv").read_text() == "new 2"
        assert (season / "Severance S01E01 Episode 1 1080p.mkv").exists()
        # The episode already there, as good, stays in its row, unsorted.
        (left,) = rows(client, "tv")
        assert [f["name"] for f in left["files"]] == ["Severance.S01E01.720p.mkv"]
        assert left["files"][0]["error"] is None
        assert left["copies"]["state"] == "left"
        assert left["copies_pending"] is True


# ----------------------------------------------------------------- music


def _noise(cutoff_hz=None, seconds=4.0):
    """Music-like noise, its highs cut above cutoff_hz like an encoder does."""
    import numpy as np

    rate = 44100
    count = int(rate * seconds)
    spec = np.fft.rfft(np.random.default_rng(1).standard_normal(count))
    freqs = np.fft.rfftfreq(count, 1 / rate)
    spec /= 1 + freqs / 2000
    if cutoff_hz:
        spec[freqs > cutoff_hz] = 0
    out = np.fft.irfft(spec)
    return 0.3 * out / np.abs(out).max()


def _sound(path, cutoff_hz=None):
    import soundfile as sf

    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(path, _noise(cutoff_hz), 44100, subtype="PCM_16")


@contextmanager
def music(tmp_path, better_version=True, suspect_flac=False, cutoff_hz=None):
    """Discovery arrives in FLAC; the library has two of its tracks in MP3.

    Without suspect_flac, the FLAC are not real sound and are not read; with
    it, they are (cut at cutoff_hz when given)."""
    downloads, library = tmp_path / "downloads", tmp_path / "music"
    album = downloads / "Daft Punk - Discovery (2001)"
    for name in ("01 - One More Time", "02 - Aerodynamic", "03 - Digital Love"):
        if suspect_flac:
            _sound(album / f"{name}.flac", cutoff_hz)
        else:
            put(album / f"{name}.flac", "new")
    there = library / "Daft Punk - Discovery"
    put(there / "01 - One More Time.mp3", "old")
    put(there / "02 - Aerodynamic.mp3", "old")
    with TestClient(create_app(tmp_path)) as client:
        client.post(
            "/api/setup", json={"username": "william", "password": "correct horse"}
        )
        client.patch(
            "/api/settings",
            json={
                "settings": {
                    "language": "en",
                    "file_mode": "move",
                    "music_better_version": better_version,
                    "find_suspect_flac": suspect_flac,
                },
                "folders": {"sources": [str(downloads)], "music": [str(library)]},
            },
        )
        client.post("/api/scans")
        wait(client, "/api/scans/current", "scan")
        yield client, there


def test_an_album_in_flac_waits_to_replace_the_mp3(tmp_path):
    with music(tmp_path) as (client, there):
        (row,) = rows(client, "music")

        assert row["copies"]["state"] == "better"
        assert row["copies"]["pack"] == {"better": 2, "new": 1}
        assert row["copies"]["files"][0]["new"]["format"] == "flac"
        assert row["copies_pending"] is True
        assert rename(client, "music").status_code == 409

        client.patch(f"/api/rows/{row['id']}", json={"replace": True})

        assert rename(client, "music").status_code == 202
        assert wait(client, "/api/renames/current", "rename")["status"] == "done"
        assert sorted(p.name for p in there.iterdir()) == [
            "01 - One More Time.flac",
            "02 - Aerodynamic.flac",
            "03 - Digital Love.flac",
        ]
        assert sorted(trash(tmp_path / "music")) == [
            "01 - One More Time.mp3",
            "02 - Aerodynamic.mp3",
        ]


def test_off_the_flac_lands_next_to_the_mp3(tmp_path):
    with music(tmp_path, better_version=False) as (client, there):
        (row,) = rows(client, "music")
        assert row["copies"] is None
        assert row["copies_pending"] is False

        assert rename(client, "music").status_code == 202
        assert wait(client, "/api/renames/current", "rename")["status"] == "done"
        assert len(list(there.iterdir())) == 5


def test_turning_the_setting_off_forgets_the_copies(tmp_path):
    with music(tmp_path) as (client, _there):
        client.patch(
            "/api/settings", json={"settings": {"music_better_version": False}}
        )

        (row,) = rows(client, "music")

        assert row["copies"] is None
        assert row["copies_pending"] is False


def read_sound(client):
    """The music row once the sound of its FLAC is read (server/flac.py)."""
    for _ in range(600):
        (row,) = rows(client, "music")
        flac = row["flac"]
        verdicts = [v for v in (row["copies"] or {}).get("files", []) if v]
        if (
            flac is not None
            and not flac["pending"]
            and all(v["reason"] != "checking" for v in verdicts)
        ):
            return row
        time.sleep(0.05)
    raise AssertionError("the sound was not read")


def test_a_genuine_flac_is_a_better_version_once_read(tmp_path):
    with music(tmp_path, suspect_flac=True) as (client, _there):
        row = read_sound(client)

        assert row["flac"] == {"tracks": 3, "pending": 0, "suspect": []}
        assert row["copies"]["state"] == "better"
        assert row["copies"]["files"][0]["flac"] == {"status": "ok"}


def test_a_suspect_flac_never_replaces_the_mp3_on_its_own(tmp_path):
    with music(tmp_path, suspect_flac=True, cutoff_hz=16000) as (client, there):
        client.patch("/api/settings", json={"settings": {"auto_replace": True}})
        row = read_sound(client)

        assert len(row["flac"]["suspect"]) == 3
        assert row["flac"]["suspect"][0]["clue"] == "cut"
        verdict = row["copies"]["files"][0]
        assert verdict["verdict"] == "unsure"
        assert verdict["reason"] == "suspect"
        assert verdict["flac"]["status"] == "suspect"
        assert row["copies"]["replace"] is False
        assert row["copies_pending"] is True
        assert rename(client, "music").status_code == 409
        assert sorted(p.suffix for p in there.iterdir()) == [".mp3", ".mp3"]


@contextmanager
def over_a_cd(tmp_path, blown_up):
    """An album in 24 bits, 96 kHz arrives; the library has its first track,
    from the CD.
    blown_up: it was only made from the CD."""
    import numpy as np
    import soundfile as sf

    rng = np.random.default_rng(1)

    def sound(rate, top):
        spec = np.fft.rfft(rng.standard_normal(rate * 4))
        freqs = np.fft.rfftfreq(rate * 4, 1 / rate)
        spec /= 1 + freqs / 2000
        spec[freqs > top] = 0
        out = np.fft.irfft(spec)
        return 0.3 * out / np.abs(out).max()

    downloads, library = tmp_path / "downloads", tmp_path / "music"
    album = downloads / "Daft Punk - Discovery (2001)"
    old = library / "Daft Punk - Discovery" / "01 - One More Time.flac"
    for folder in (album, old.parent):
        folder.mkdir(parents=True)
    top = 21500 if blown_up else 48000
    for name in ("01 - One More Time", "02 - Aerodynamic", "03 - Digital Love"):
        sf.write(album / f"{name}.flac", sound(96000, top), 96000, subtype="PCM_24")
    sf.write(old, sound(44100, 21500), 44100, subtype="PCM_16")
    with TestClient(create_app(tmp_path)) as client:
        client.post(
            "/api/setup", json={"username": "william", "password": "correct horse"}
        )
        client.patch(
            "/api/settings",
            json={
                "settings": {
                    "language": "en",
                    "file_mode": "move",
                    "music_better_version": True,
                },
                "folders": {"sources": [str(downloads)], "music": [str(library)]},
            },
        )
        client.post("/api/scans")
        wait(client, "/api/scans/current", "scan")
        yield client, old


def test_a_flac_of_a_higher_real_resolution_replaces_the_cd(tmp_path):
    import soundfile as sf

    with over_a_cd(tmp_path, blown_up=False) as (client, old):
        row = read_sound(client)
        verdict = row["copies"]["files"][0]

        assert (verdict["verdict"], verdict["reason"]) == ("better", "real")
        assert (verdict["new"]["real_bits"], verdict["new"]["real_rate"]) == (24, 96000)
        assert verdict["old_flac"] == {"status": "ok"}
        assert row["copies_pending"] is True

        client.patch(f"/api/rows/{row['id']}", json={"replace": True})
        sort_music(client)

        assert sf.info(str(old)).samplerate == 96000
        assert trash(tmp_path / "music") == ["01 - One More Time.flac"]


def test_a_cd_blown_up_to_96_khz_is_left(tmp_path):
    with over_a_cd(tmp_path, blown_up=True) as (client, _old):
        row = read_sound(client)
        verdict = row["copies"]["files"][0]

        assert (verdict["verdict"], verdict["reason"]) == ("not_better", "same")
        assert (verdict["new"]["bits"], verdict["new"]["sample_rate"]) == (24, 96000)
        assert verdict["new"]["real_rate"] == 44100
        # The two tracks the library lacks go, this one stays.
        assert row["copies"]["state"] == "partial"


def sorted_flac(client):
    """What the History says of the tracks of the last sort, once read."""
    for _ in range(600):
        operation = client.get("/api/history").json()["operations"][0]
        found = {Path(file["source"]).name: file["flac"] for file in operation["files"]}
        if all((flac or {}).get("status") != "pending" for flac in found.values()):
            return found
        time.sleep(0.05)
    raise AssertionError("the sorted tracks were not read")


def sort_music(client):
    assert rename(client, "music").status_code == 202
    assert wait(client, "/api/renames/current", "rename")["status"] == "done"


def test_the_history_keeps_which_sorted_flac_are_suspect(tmp_path):
    with music(tmp_path, suspect_flac=True, cutoff_hz=16000) as (client, there):
        row = read_sound(client)
        client.patch(f"/api/rows/{row['id']}", json={"replace": True})
        sort_music(client)

        found = sorted_flac(client)

        for name in ("01 - One More Time", "02 - Aerodynamic", "03 - Digital Love"):
            flac = found[f"{name}.flac"]
            assert (flac["status"], flac["clue"]) == ("suspect", "cut")
            assert 15000 < flac["cutoff_hz"] < 17000
        # The MP3 sent to the trash are not tracks of the sort.
        assert found["01 - One More Time.mp3"] is None


def test_a_flac_sorted_before_it_is_read_is_read_at_its_new_place(
    tmp_path, monkeypatch
):
    # The reading of the new files never starts before the sort.
    start = FlacReader.start
    monkeypatch.setattr(FlacReader, "start", lambda self: None)
    with music(tmp_path, better_version=False, suspect_flac=True, cutoff_hz=16000) as (
        client,
        _there,
    ):
        sort_music(client)
        operation = client.get("/api/history").json()["operations"][0]
        assert {f["flac"]["status"] for f in operation["files"]} == {"pending"}

        # As after a restart.
        monkeypatch.setattr(FlacReader, "start", start)
        client.app.state.flac.start()

        assert {f["status"] for f in sorted_flac(client).values()} == {"suspect"}


def test_a_sort_starts_the_reading_of_its_tracks(tmp_path):
    with music(tmp_path, better_version=False, suspect_flac=True) as (client, _there):
        sort_music(client)

        assert {f["status"] for f in sorted_flac(client).values()} == {"ok"}


def test_a_sort_that_fails_midway_keeps_what_the_sound_said(tmp_path, monkeypatch):
    with music(tmp_path, better_version=False, suspect_flac=True, cutoff_hz=16000) as (
        client,
        _there,
    ):
        read_sound(client)

        def refuse(*_args, **_kwargs):
            raise RuntimeError("no poster")

        client.patch("/api/settings", json={"settings": {"download_posters": True}})
        monkeypatch.setattr("sok.server.renames.save_artwork", refuse)
        assert rename(client, "music").status_code == 202
        assert wait(client, "/api/renames/current", "rename")["status"] == "failed"

        assert {f["status"] for f in sorted_flac(client).values()} == {"suspect"}


def test_the_page_hears_of_tracks_the_library_check_read(tmp_path, monkeypatch):
    start = FlacReader.start
    monkeypatch.setattr(FlacReader, "start", lambda self: None)
    with music(tmp_path, better_version=False, suspect_flac=True) as (client, _there):
        sort_music(client)
        app = client.app.state
        check_files(map(Path, app.history.flac_to_read()), app.searcher.flac_checks())
        told = []
        monkeypatch.setattr(app.events, "publish", told.append)

        monkeypatch.setattr(FlacReader, "start", start)
        app.flac.start()

        assert {f["status"] for f in sorted_flac(client).values()} == {"ok"}
        client.portal.call(app.flac.wait)
        assert told == [{"type": "flac", "running": False}]


def test_an_undone_track_is_no_longer_read_for_the_history(tmp_path, monkeypatch):
    monkeypatch.setattr(FlacReader, "start", lambda self: None)
    with music(tmp_path, better_version=False, suspect_flac=True) as (client, _there):
        sort_music(client)
        history = client.app.state.history
        assert len(history.flac_to_read()) == 3
        operation = history.operations()[0]
        client.post(f"/api/history/{operation.id}/undo", json={"index": 0})

        assert len(history.flac_to_read()) == 2


def test_without_the_check_the_history_says_nothing(tmp_path):
    with music(tmp_path, better_version=False) as (client, _there):
        sort_music(client)

        assert set(sorted_flac(client).values()) == {None}


def test_without_the_check_the_flac_is_not_read(tmp_path):
    with music(tmp_path) as (client, _there):
        (row,) = rows(client, "music")

        assert row["flac"] is None
        assert row["copies"]["state"] == "better"


def _told(client):
    """The better versions given to the notifier: (tab, names, replaced)."""
    told = []
    client.app.state.notifier.better_version = (
        lambda media_type, names, replaced, posters=None: told.append(
            (media_type, names, replaced)
        )
    )
    return told


def test_a_better_version_that_still_waits_is_not_told_again(tmp_path, folders):
    put(folders["downloads"] / "Dune.2021.2160p.mkv", "new")
    put(folders["movies"] / "Dune.2021.720p.mkv", "old")
    with start(tmp_path, folders, {"language": "en"}) as client:
        told = _told(client)
        (row,) = rows(client, "movies")
        assert row["copies_pending"] is True
        # Told once, when it starts to wait: a second comparison is quiet.
        client.app.state.searcher.on_better = lambda m, n, p: told.append((m, n, False))
        client.app.state.searcher.refresh_copies()
        assert told == []


def test_auto_replace_is_told(tmp_path, folders):
    put(folders["downloads"] / "Dune.2021.2160p.mkv", "new")
    put(folders["movies"] / "Dune.2021.720p.mkv", "old")
    with start(tmp_path, folders, {"auto_replace": True}) as client:
        told = _told(client)

        assert rename(client, "movies").status_code == 202
        assert wait(client, "/api/renames/current", "rename")["status"] == "done"

        ((media_type, names, replaced),) = told
        assert (media_type, replaced) == ("movies", True)
        assert len(names) == 1 and "Dune" in names[0]


def test_replace_is_refused_until_the_sound_is_read(tmp_path, monkeypatch):
    """An answer given too early would become "Replace anyway"."""
    monkeypatch.setattr(FlacReader, "start", lambda self: None)
    with over_a_cd(tmp_path, blown_up=True) as (client, old):
        (row,) = rows(client, "music")
        assert row["copies"]["files"][0]["reason"] == "checking"

        refused = client.patch(f"/api/rows/{row['id']}", json={"replace": True})
        kept = client.patch(f"/api/rows/{row['id']}", json={"replace": False})

        assert refused.status_code == 422
        assert kept.status_code == 200
        assert old.exists()


def test_a_better_version_is_told_once_its_sound_is_read(tmp_path, monkeypatch):
    """Nothing is told while the sound is read, nor of a copy left after."""
    told = []
    start = FlacReader.start
    monkeypatch.setattr(FlacReader, "start", lambda self: None)
    for blown_up in (True, False):
        folder = tmp_path / str(blown_up)
        folder.mkdir()
        with over_a_cd(folder, blown_up) as (client, _old):
            searcher = client.app.state.searcher
            searcher.on_better = lambda _type, names, _posters: told.append(names)
            searcher.refresh_copies()
            assert told == []
            client.app.state.flac._loop.call_soon_threadsafe(
                lambda: start(client.app.state.flac)
            )
            row = read_sound(client)
            assert row["copies"]["state"] == ("partial" if blown_up else "better")
            assert len(told) == (0 if blown_up else 1)


def test_a_sound_read_meanwhile_does_not_leave_the_row_waiting(tmp_path, monkeypatch):
    """The library check may read the same files first."""
    start = FlacReader.start
    monkeypatch.setattr(FlacReader, "start", lambda self: None)
    with over_a_cd(tmp_path, blown_up=False) as (client, old):
        checks = client.app.state.searcher.flac_checks()
        check_files([old, *(tmp_path / "downloads").rglob("*.flac")], checks)
        client.app.state.flac._loop.call_soon_threadsafe(
            lambda: start(client.app.state.flac)
        )

        assert read_sound(client)["copies"]["state"] == "better"
