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
import os
import shutil
import time

import pytest
from fastapi.testclient import TestClient

import sok.server.watcher as watching
from sok.server.app import create_app
from sok.server.watcher import Watcher, snapshot


@pytest.fixture
def downloads(tmp_path):
    folder = tmp_path / "downloads"
    for name in [
        "Dune.2021.1080p.mkv",
        "Dune.mkv",
        "Severance/Season 1/Severance.S01E01.mkv",
        "Severance/Season 1/Severance.S01E02.mkv",
    ]:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
    return folder


@pytest.fixture
def folders(tmp_path):
    names = ("movies", "tv")
    for name in names:
        (tmp_path / name).mkdir()
    return {name: tmp_path / name for name in names}


@pytest.fixture
def client(tmp_path, downloads, folders):
    with TestClient(create_app(tmp_path)) as client:
        client.post(
            "/api/setup", json={"username": "william", "password": "correct horse"}
        )
        client.patch(
            "/api/settings",
            json={
                "settings": {"language": "en", "auto_sort": True},
                "folders": {
                    "sources": [str(downloads)],
                    **{name: [str(path)] for name, path in folders.items()},
                },
            },
        )
        yield client


def check(client):
    """One pass of the watcher of the server, as its task runs it."""
    return client.portal.call(client.app.state.watcher.check)


def test_the_new_files_are_sorted_once_finished(client, downloads, folders):
    # The first check only learns the files: none is known as finished.
    assert check(client) is False
    assert client.get("/api/scans/current").json()["scan"] is None

    assert check(client) is True

    scan = client.get("/api/scans/current").json()["scan"]
    assert (scan["status"], scan["auto"]) == ("done", True)
    movie = folders["movies"] / "Dune (2021).mkv"
    assert os.path.samefile(movie, downloads / "Dune.2021.1080p.mkv")
    assert (folders["tv"] / "Severance" / "Season 1").is_dir()
    # The movie to pick waits in its tab.
    movies = client.get("/api/rows?type=movies").json()["rows"]
    assert [r["files"][0]["name"] for r in movies] == ["Dune.mkv"]
    assert client.get("/api/renames/current").json()["rename"]["auto"] is True
    run = client.get("/api/watch").json()["last_run"]
    assert (run["renamed"], run["errors"]) == (3, [])


def test_the_history_tells_an_automatic_rename(client, downloads, folders):
    check(client)
    check(client)

    operations = client.get("/api/history").json()["operations"]

    assert operations and all(op["auto"] for op in operations)


def test_nothing_new_starts_no_analysis(client):
    check(client)
    check(client)
    first = client.get("/api/scans/current").json()["scan"]["id"]

    assert check(client) is False

    assert client.get("/api/scans/current").json()["scan"]["id"] == first


def test_a_file_being_written_waits(client, downloads, folders):
    check(client)
    check(client)
    growing = downloads / "The.Matrix.1999.mkv"
    growing.write_text("part")
    check(client)
    growing.write_text("part and more")

    # Its size changed since the check before: not finished yet.
    assert check(client) is False
    assert not (folders["movies"] / "The Matrix (1999).mkv").exists()

    assert check(client) is True
    assert (folders["movies"] / "The Matrix (1999).mkv").exists()


def test_a_missing_destination_is_reported(client, downloads, folders):
    client.patch("/api/settings", json={"folders": {"tv": []}})
    check(client)

    check(client)

    errors = client.get("/api/watch").json()["last_run"]["errors"]
    assert errors == [{"media_type": "tv", "code": "no_destination"}]
    assert (folders["movies"] / "Dune (2021).mkv").exists()


def test_the_settings_of_the_sorting(client):
    status = client.get("/api/watch").json()
    assert (status["enabled"], status["minutes"]) == (True, 5)

    for wrong in (0, 1441, "5", True):
        answer = client.patch(
            "/api/settings", json={"settings": {"auto_sort_minutes": wrong}}
        )
        assert answer.status_code == 422
    client.patch("/api/settings", json={"settings": {"auto_sort_minutes": 30}})

    assert client.get("/api/settings").json()["settings"]["auto_sort_minutes"] == 30


def test_the_sorting_is_off_by_default(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post(
            "/api/setup", json={"username": "william", "password": "correct horse"}
        )
        assert client.get("/api/watch").json()["enabled"] is False


def test_the_pace_of_the_checks(client):
    now = [1000.0]
    app = client.app.state
    watcher = Watcher(
        app.db,
        app.settings,
        app.scans,
        app.renamer,
        app.jobs,
        app.events,
        clock=lambda: now[0],
    )
    assert watcher._due()
    client.portal.call(watcher.check)

    now[0] += 299
    assert not watcher._due()
    now[0] += 1
    assert watcher._due()
    client.patch("/api/settings", json={"settings": {"auto_sort": False}})
    assert not watcher._due()


def test_downloads_in_progress_and_hidden_files_are_left_out(tmp_path):
    for name in [
        "Dune.mkv",
        "Dune.mkv.part",
        "Big.mkv.!qB",
        ".hidden.mkv",
        "A.mkv.fret",
    ]:
        (tmp_path / name).write_text(name)
    (tmp_path / ".trash").mkdir()
    (tmp_path / ".trash" / "Old.mkv").write_text("old")

    assert list(snapshot([str(tmp_path)])) == [str(tmp_path / "Dune.mkv")]


def test_the_watch_needs_a_login(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        assert client.get("/api/watch").status_code == 401


# ------------------------------------------------------------ Rows released


def the_movie_to_pick(client):
    rows = client.get("/api/rows?type=movies").json()["rows"]
    return next(r for r in rows if r["files"][0]["name"] == "Dune.mkv")


def test_a_row_made_ready_by_hand_is_sorted_at_the_next_check(client, folders):
    check(client)
    check(client)
    scan = client.get("/api/scans/current").json()["scan"]["id"]
    row = the_movie_to_pick(client)

    # Dune (1984): Dune (2021) is already in the movies.
    client.patch(f"/api/rows/{row['id']}", json={"selected": 1})

    assert check(client) is True
    # No new file: no analysis, the row released is renamed alone.
    assert client.get("/api/scans/current").json()["scan"]["id"] == scan
    assert client.get("/api/rows?type=movies").json()["rows"] == []
    run = client.get("/api/watch").json()["last_run"]
    assert (run["scan"], run["renamed"], run["errors"]) == (None, 1, [])
    assert check(client) is False


def test_a_ready_row_nobody_released_is_not_sorted_again(client):
    check(client)
    check(client)
    operation = client.get("/api/history").json()["operations"][0]["id"]
    client.post(f"/api/history/{operation}/undo", json={})
    # An analysis by hand finds the files undone: Ready, but not released.
    client.post("/api/scans")
    for _ in range(100):
        if client.get("/api/scans/current").json()["scan"]["status"] != "running":
            break

    assert check(client) is False


def test_a_released_row_is_tried_once(client, folders):
    check(client)
    check(client)
    row = the_movie_to_pick(client)
    client.patch(f"/api/rows/{row['id']}", json={"selected": 1})
    shutil.rmtree(folders["movies"])

    assert check(client) is True
    assert client.get("/api/watch").json()["last_run"]["errors"]

    assert check(client) is False


# ------------------------------------------------------------ Said finished


@pytest.fixture
def key(client, monkeypatch):
    monkeypatch.setattr(watching, "SETTLE", 0.2)
    return client.post("/api/sort-key").json()["key"]


def tell(client, key, name):
    return client.post("/api/sort-now", json={"name": name}, headers={"X-Api-Key": key})


def until(found, seconds=10):
    end = time.monotonic() + seconds
    while not found() and time.monotonic() < end:
        time.sleep(0.05)
    return found()


@pytest.mark.parametrize(
    "name",
    [
        "Dune.2021.1080p.mkv",
        "/data/done/Dune.2021.1080p.mkv",
        "D:\\Dune.2021.1080p.mkv",
    ],
)
def test_a_download_said_finished_is_sorted_alone(client, key, folders, name):
    answer = tell(client, key, name)

    assert (answer.status_code, answer.json()) == (202, {"accepted": True})
    assert until((folders["movies"] / "Dune (2021).mkv").exists)
    assert until(lambda: client.get("/api/watch").json()["last_run"])
    assert client.get("/api/watch").json()["last_run"]["renamed"] == 1
    # The episodes, not said finished, wait for the checks.
    assert not (folders["tv"] / "Severance").exists()


def test_a_folder_said_finished_is_sorted_whole(client, key, folders):
    assert tell(client, key, "Severance").status_code == 202

    season = folders["tv"] / "Severance" / "Season 1"
    assert until(lambda: season.is_dir() and len(list(season.iterdir())) == 2)
    assert not (folders["movies"] / "Dune (2021).mkv").exists()


def test_a_download_said_finished_too_early_waits(client, key, downloads, folders):
    growing = downloads / "The.Matrix.1999.mkv"
    growing.write_text("part")
    tell(client, key, growing.name)

    movie = folders["movies"] / "The Matrix (1999).mkv"
    for step in range(12):
        growing.write_text("part" * (step + 2))
        time.sleep(0.05)
        assert not movie.exists()
    assert until(movie.exists)
    assert movie.read_text() == "part" * 13


def test_another_call_does_not_shorten_the_wait(client, downloads):
    now = [0.0]
    app = client.app.state
    parts = (app.db, app.settings, app.scans, app.renamer, app.jobs, app.events)
    watcher = Watcher(*parts, clock=lambda: now[0])
    client.portal.call(watcher.sort_now, "Dune.mkv")
    client.portal.call(watcher._sort_told)
    # Woken by another download: too early to say that the first one settled.
    client.portal.call(watcher.sort_now, "Severance")
    now[0] = watching.SETTLE - 0.1
    client.portal.call(watcher._sort_told)
    assert set(watcher._told) == {"Dune.mkv", "Severance"}

    now[0] = watching.SETTLE
    client.portal.call(watcher._sort_told)
    assert set(watcher._told) == {"Severance"}


def test_a_row_said_finished_in_part_is_taken_by_the_checks(
    client, key, downloads, folders
):
    """Two episodes of one row, told one by one: each alone is not enough."""
    # Nothing else is new, which would sort them too.
    for movie in downloads.glob("*.mkv"):
        movie.unlink()
    season = folders["tv"] / "Severance" / "Season 1"
    for number in (1, 2):
        tell(client, key, f"Severance.S01E0{number}.mkv")
        assert until(lambda: not client.app.state.watcher._told)
        client.portal.call(client.app.state.jobs.wait)
    assert not season.exists()

    check(client)
    check(client)
    assert len(list(season.iterdir())) == 2


def test_a_download_that_never_settles_is_left_to_the_checks(client, monkeypatch):
    now = [0.0]
    app = client.app.state
    parts = (app.db, app.settings, app.scans, app.renamer, app.jobs, app.events)
    watcher = Watcher(*parts, clock=lambda: now[0])
    client.portal.call(watcher.sort_now, "Severance")
    client.portal.call(watcher._sort_told)
    assert watcher._told
    monkeypatch.setattr(watching, "_files_of", lambda roots: {"x": (1, 1)})
    now[0] = watching.GIVE_UP
    client.portal.call(watcher._sort_told)

    assert watcher._told == {}
    assert client.get("/api/scans/current").json()["scan"] is None


def test_what_sort_now_refuses(client, key):
    assert tell(client, key, "Nothing.mkv").json()["detail"] == "not_found"
    for name in ("", "/", "..", "Dune.mkv.part"):
        assert tell(client, key, name).status_code == 404
    client.patch("/api/settings", json={"settings": {"auto_sort": False}})
    off = tell(client, key, "Dune.mkv")
    assert (off.status_code, off.json()["detail"]) == (409, "auto_sort_off")


def test_a_form_takes_any_name(client, key, downloads, folders):
    """What curl --data-urlencode sends."""
    name = 'L\'été "Dune" & co.2021.mkv'
    (downloads / name).write_text("film")
    (downloads / "Dune.2021.1080p.mkv").unlink()
    header = {"X-Api-Key": key}

    form = {"name": f"/data/{name}"}
    assert client.post("/api/sort-now", data=form, headers=header).status_code == 202
    for wrong in ({"data": {"other": "x"}}, {"content": b""}, {"json": ["x"]}):
        answer = client.post("/api/sort-now", headers=header, **wrong)
        assert (answer.status_code, answer.json()["detail"]) == (422, "no_name")


def test_the_sort_key_opens_only_sort_now(client, key):
    name = {"name": "Nothing.mkv"}
    bearer = {"Authorization": f"Bearer {key}"}
    assert client.post("/api/sort-now", json=name, headers=bearer).status_code == 404
    # A session is not enough, nor a wrong key.
    assert client.post("/api/sort-now", json=name).status_code == 401
    assert tell(client, "wrong", "Dune.mkv").json()["detail"] == "wrong_key"
    # The key is never given again, nor told by the settings.
    kept = client.get("/api/sort-key").json()
    assert list(kept) == ["created"] and kept["created"]
    assert key not in client.get("/api/settings").text

    client.cookies.clear()
    for path in ("/api/settings", "/api/sort-key", "/api/watch"):
        assert client.get(path, headers=bearer).status_code == 401
    assert client.post("/api/sort-key", headers=bearer).status_code == 401


def test_a_new_or_removed_key_ends_the_one_before(client, key):
    new = client.post("/api/sort-key").json()["key"]
    assert tell(client, key, "Nothing.mkv").status_code == 401
    assert tell(client, new, "Nothing.mkv").status_code == 404

    assert client.delete("/api/sort-key").json() == {"created": None}
    assert tell(client, new, "Nothing.mkv").status_code == 401
    assert client.get("/api/sort-key").json() == {"created": None}
