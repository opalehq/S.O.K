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
"""The check of the library on the server: /api/library and the night work."""

import asyncio
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sok.core import name_patterns
from sok.server import shelves
from sok.server.app import create_app
from sok.server.jobs import LIBRARY, Busy


class Fake:
    """Services that know two series named The Office."""

    language = "en"

    def __init__(self):
        self.calls = []

    def has(self, media_type):
        return True

    def has_tvdb(self):
        return False

    async def find_series(self, title):
        self.calls.append("find_series")
        return [
            {"id": "2996", "name": "The Office", "original_name": "", "year": 2005},
            {"id": "2316", "name": "The Office", "original_name": "", "year": 2001},
        ]

    async def series_info(self, tmdb_id):
        self.calls.append("series_info")
        return {"status": "Ended", "poster": "/office.jpg", "seasons": {"1": 2}}

    async def season_episodes(self, tmdb_id, season):
        return [
            {"episode": n, "title": f"Episode {n}", "air_date": "2001-07-09"}
            for n in (1, 2)
        ]

    async def find_albums(self, source, artist, album):
        return []

    async def album_tracks(self, source, album_id):
        return []

    async def movie_poster(self, title, year):
        self.calls.append(f"movie_poster {title} {year}")
        return "/dune.jpg" if (title, year) == ("Dune", 2021) else None

    async def book_cover(self, author, title):
        return None


@pytest.fixture(autouse=True)
def no_user_patterns(monkeypatch):
    monkeypatch.setattr(name_patterns, "user_patterns", lambda kind: [])


@pytest.fixture
def folders(tmp_path):
    found = {}
    for name in ("movies", "tv"):
        (tmp_path / name).mkdir()
        found[name] = tmp_path / name
    (found["movies"] / "dune.2021.1080p.web.mkv").write_text("dune")
    (found["movies"] / "Old").mkdir()
    (found["movies"] / "Old" / ".DS_Store").write_text("x")
    office = found["tv"] / "The Office" / "Season 1"
    office.mkdir(parents=True)
    (office / "The Office S01E02.mkv").write_text("office")
    return found


@pytest.fixture
def fake():
    return Fake()


@pytest.fixture
def client(tmp_path, folders, fake):
    with TestClient(create_app(tmp_path)) as client:
        client.post(
            "/api/setup", json={"username": "william", "password": "correct horse"}
        )
        client.patch(
            "/api/settings",
            json={
                "settings": {"language": "en"},
                "folders": {name: [str(path)] for name, path in folders.items()},
            },
        )
        client.app.state.library._services = lambda: fake
        yield client


def check(client):
    answer = client.post("/api/library/check")
    assert answer.status_code == 202, answer.json()
    for _ in range(300):
        summary = client.get("/api/library").json()
        if summary["running"] is None:
            return summary
        time.sleep(0.02)
    raise AssertionError("the check did not end")


def by_kind(summary):
    return {f["kind"]: f for f in summary["report"]["findings"]}


def test_a_check_keeps_its_report(client, tmp_path):
    assert client.get("/api/library").json()["report"] is None

    summary = check(client)

    assert summary["error"] is None
    assert summary["last"]["auto"] is False
    found = by_kind(summary)
    assert found["name_format"]["target"].endswith("Dune (2021).mkv")
    assert found["name_format"]["ready"] is True
    assert found["empty_folder"]["ready"] is True
    assert found["unidentified"]["ready"] is False
    assert found["unidentified"]["left"] is False
    assert summary["report"]["online"] == {"tv": "done"}
    # The poster of the movie, looked up once from its proposed name.
    assert found["name_format"]["details"]["poster"] == "/dune.jpg"
    assert "poster" not in found["unidentified"]["details"]
    assert "series" not in summary["report"]


def test_fix_is_one_operation_that_undo_puts_back(client, folders):
    found = by_kind(check(client))
    ids = [found["name_format"]["id"], found["empty_folder"]["id"]]

    answer = client.post("/api/library/fix", json={"ids": ids}).json()

    assert sorted(answer["fixed"]) == sorted(ids)
    assert answer["left"] == {}
    assert (folders["movies"] / "Dune (2021).mkv").exists()
    assert not (folders["movies"] / "Old").exists()
    # The fixed findings leave the report.
    assert set(by_kind(client.get("/api/library").json())) == {"unidentified"}
    (operation,) = client.get("/api/history").json()["operations"]
    assert operation["kind"] == "library"
    assert operation["removed_folders"] == [str(folders["movies"] / "Old")]

    client.post(f"/api/history/{operation['id']}/undo", json={})

    assert (folders["movies"] / "dune.2021.1080p.web.mkv").exists()
    assert (folders["movies"] / "Old").is_dir()


def test_a_finding_left_as_is_is_not_fixed(client, folders):
    finding = by_kind(check(client))["name_format"]

    summary = client.post("/api/library/leave", json={"id": finding["id"]}).json()
    assert by_kind(summary)["name_format"]["left"] is True
    answer = client.post("/api/library/fix", json={"ids": [finding["id"]]}).json()
    assert answer["fixed"] == []
    assert answer["left"] == {finding["id"]: "unknown"}
    assert (folders["movies"] / "dune.2021.1080p.web.mkv").exists()
    # It stays left after the next check, until shown again.
    assert by_kind(check(client))["name_format"]["left"] is True
    client.post("/api/library/leave", json={"id": finding["id"], "left": False})
    assert by_kind(client.get("/api/library").json())["name_format"]["left"] is False


def test_a_chosen_series_is_compared_at_once(client, fake):
    finding = by_kind(check(client))["unidentified"]
    assert [c["id"] for c in finding["details"]["candidates"]] == ["2996", "2316"]

    answer = client.post(
        "/api/library/choose", json={"id": finding["id"], "candidate": 1}
    ).json()

    assert answer["lookup"] == "done"
    found = by_kind(answer)
    assert found["missing_episodes"]["details"]["poster"] == "/office.jpg"
    assert "unidentified" not in found
    assert [m["episode"] for m in found["missing_episodes"]["details"]["missing"]] == [
        1
    ]
    # Not asked again at the next check.
    assert "unidentified" not in by_kind(check(client))


def test_a_series_searched_by_hand_is_compared_at_once(client, fake):
    finding = by_kind(check(client))["unidentified"]

    answer = client.post(
        "/api/library/search", json={"id": finding["id"], "title": "The Office"}
    ).json()

    assert answer["search"] == "done"
    searched = by_kind(answer)["unidentified"]["details"]["searched"]
    assert [c["id"] for c in searched] == ["2996", "2316"]
    answer = client.post(
        "/api/library/choose",
        json={"id": finding["id"], "candidate": 1, "searched": True},
    ).json()
    assert answer["lookup"] == "done"
    assert "unidentified" not in by_kind(answer)
    assert "unidentified" not in by_kind(check(client))


@pytest.mark.parametrize(
    "url, body, code, detail",
    [
        ("/api/library/choose", {"id": "nope"}, 404, "unknown_finding"),
        ("/api/library/search", {"id": "nope"}, 404, "unknown_finding"),
        ("/api/library/leave", {"id": "nope"}, 404, "unknown_finding"),
        ("/api/library/stop", {}, 409, "not_running"),
    ],
)
def test_wrong_requests(client, url, body, code, detail):
    check(client)
    answer = client.post(url, json=body)
    assert answer.status_code == code
    assert answer.json()["detail"] == detail


def test_a_name_finding_cannot_be_chosen(client):
    finding = by_kind(check(client))["name_format"]
    answer = client.post("/api/library/choose", json={"id": finding["id"]})
    assert (answer.status_code, answer.json()["detail"]) == (422, "not_unidentified")


def test_no_check_without_destination_folder(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post(
            "/api/setup", json={"username": "william", "password": "correct horse"}
        )
        answer = client.post("/api/library/check")
    assert (answer.status_code, answer.json()["detail"]) == (409, "no_destination")


def test_a_check_waits_for_the_other_jobs(client):
    release = asyncio.Event()

    async def hold():
        await release.wait()

    def start():
        client.app.state.jobs.start("rename", hold())

    client.portal.call(start)
    try:
        answer = client.post("/api/library/check")
        assert (answer.status_code, answer.json()["detail"]) == (409, "rename_running")
    finally:
        client.portal.call(release.set)


def test_an_analysis_waits_for_the_check(client):
    release = asyncio.Event()

    async def hold():
        await release.wait()

    client.portal.call(lambda: client.app.state.jobs.start(LIBRARY, hold()))
    try:
        answer = client.post("/api/scans")
        assert (answer.status_code, answer.json()["detail"]) == (409, "library_running")
    finally:
        client.portal.call(release.set)


def night(client, when):
    library = client.app.state.library
    library._now = lambda: when
    client.portal.call(library.tick)
    client.portal.call(client.app.state.jobs.wait)


def test_the_trash_is_emptied_each_night(client, folders):
    old = folders["movies"] / ".sok-trash" / "2026-01-01" / "x.mkv"
    old.parent.mkdir(parents=True)
    old.write_text("x")
    recent = folders["movies"] / ".sok-trash" / "2026-11-30" / "y.mkv"
    recent.parent.mkdir(parents=True)
    recent.write_text("y")

    # Not before 4:00.
    night(client, datetime(2026, 12, 3, 2, 0))
    assert old.exists()
    night(client, datetime(2026, 12, 3, 4, 10))
    assert not old.exists()
    assert recent.exists()


def test_the_weekly_check_runs_a_week_after_the_last(client):
    library = client.app.state.library
    # Never checked: the first night to come, not at once.
    library._now = lambda: datetime(2026, 12, 3, 15, 0)
    assert library.next_check() == "2026-12-04T04:00"

    check(client)
    last = datetime.fromisoformat(client.get("/api/library").json()["last"]["date"])
    week = (last.astimezone() + timedelta(days=7)).date()
    assert library.next_check() == f"{week.isoformat()}T04:00"

    night(client, datetime.combine(week, datetime.min.time()) + timedelta(hours=3))
    assert client.get("/api/library").json()["last"]["date"] == last.isoformat()
    night(client, datetime.combine(week, datetime.min.time()) + timedelta(hours=5))
    assert client.get("/api/library").json()["last"]["auto"] is True

    client.patch("/api/settings", json={"settings": {"library_weekly": False}})
    assert library.next_check() is None


def test_the_report_stays_after_a_restart(tmp_path, client):
    first = check(client)
    client.__exit__(None, None, None)
    with TestClient(create_app(tmp_path)) as again:
        again.post(
            "/api/login", json={"username": "william", "password": "correct horse"}
        )
        summary = again.get("/api/library").json()
    assert summary["report"] == first["report"]


def test_a_stopped_check_keeps_the_report_before(client, monkeypatch):
    first = check(client)
    library = client.app.state.library

    def stopped(roots, settings, progress, *more):
        library.stop()
        progress(Path("/somewhere"))

    monkeypatch.setattr("sok.server.library.check_library", stopped)
    second = check(client)

    assert second["error"] is None
    assert (second["last"], second["report"]) == (first["last"], first["report"])


def test_the_home_count_comes_with_the_status(client, folders):
    library = client.app.state.library
    assert library.counts_due()

    asyncio.run(library.count())

    counts = client.get("/api/library").json()["counts"]
    assert counts["counts"]["movies"] == 1
    assert counts["counts"]["episodes"] == 1
    assert counts["unavailable"] == []
    assert not library.counts_due()


def test_a_fix_makes_the_count_due_again(client):
    found = by_kind(check(client))
    library = client.app.state.library
    # The check counted the library.
    assert not library.counts_due()
    client.post("/api/library/fix", json={"ids": [found["name_format"]["id"]]})
    assert library.counts_due()


def test_the_check_flags_suspect_flac_albums(client, tmp_path):
    import numpy as np
    import soundfile as sf

    album = tmp_path / "music" / "Air - Moon Safari"
    album.mkdir(parents=True)
    rate, count = 44100, 44100 * 4
    spec = np.fft.rfft(np.random.default_rng(1).standard_normal(count))
    freqs = np.fft.rfftfreq(count, 1 / rate)
    spec /= 1 + freqs / 2000
    spec[freqs > 16000] = 0
    out = np.fft.irfft(spec)
    sf.write(album / "01 - Sexy Boy.flac", 0.3 * out / np.abs(out).max(), rate)
    client.patch(
        "/api/settings", json={"folders": {"music": [str(tmp_path / "music")]}}
    )

    found = {f["kind"]: f for f in check(client)["report"]["findings"]}

    suspect = found["suspect_flac"]
    assert suspect["title"] == "Air - Moon Safari"
    assert suspect["details"]["clue"] == "cut"
    assert suspect["ready"] is False


def test_the_fake_flac_check_is_a_setting(client):
    settings = client.get("/api/settings").json()["settings"]
    assert settings["find_suspect_flac"] is True
    response = client.patch(
        "/api/settings", json={"settings": {"find_suspect_flac": False}}
    )
    assert response.status_code == 200
    assert client.get("/api/settings").json()["settings"]["find_suspect_flac"] is False


def test_a_search_needs_words_and_a_searched_candidate(client):
    finding = by_kind(check(client))["unidentified"]
    answer = client.post(
        "/api/library/search", json={"id": finding["id"], "title": " "}
    )
    assert (answer.status_code, answer.json()["detail"]) == (422, "empty_search")
    answer = client.post(
        "/api/library/choose",
        json={"id": finding["id"], "candidate": 0, "searched": True},
    )
    assert (answer.status_code, answer.json()["detail"]) == (422, "unknown_candidate")


# ------------------------------------------------------------ Contents


def items(client, media_type):
    answer = client.get(f"/api/library/items?media_type={media_type}")
    assert answer.status_code == 200, answer.json()
    return {item["title"]: item for item in answer.json()["items"]}


@pytest.fixture
def readings(monkeypatch):
    """The files opened for their quality."""
    opened = []

    def read(media_type, path):
        opened.append(Path(path).name)
        return {"resolution": "720p"}

    monkeypatch.setattr(shelves, "read_details", read)
    return opened


def test_a_check_lists_what_the_library_holds(client, readings):
    assert client.get("/api/library").json()["contents"] is None
    summary = check(client)
    assert summary["contents"]["movies"] == {"items": 1, "size": 4}
    assert summary["contents"]["tv"]["items"] == 1
    dune = items(client, "movies")["Dune"]
    assert (dune["poster"], dune["year"]) == ("/dune.jpg", 2021)
    assert dune["quality"] == {"resolution": "1080p"}
    # The name of the episode does not tell its quality: the file does.
    office = items(client, "tv")["The Office"]
    assert office["quality"] == {"resolution": "720p"}
    assert office["seasons"] == {"1": 1} and office["known"] is False
    assert readings == ["The Office S01E02.mkv"]
    # Each file is opened once.
    check(client)
    assert readings == ["The Office S01E02.mkv"]


def test_an_item_gives_its_files(client, readings):
    check(client)
    office = items(client, "tv")["The Office"]
    item = client.get(f"/api/library/items/{office['id']}").json()
    assert [(f["season"], f["numbers"]) for f in item["held"]] == [(1, [2])]
    assert item["held"][0]["path"].endswith("The Office S01E02.mkv")
    assert item["languages"] is None
    assert client.get("/api/library/items/none").status_code == 404
    assert client.get("/api/library/items?media_type=games").status_code == 422


def test_a_finding_says_which_item_it_is_about(client, readings):
    findings = by_kind(check(client))
    assert findings["name_format"]["item"] == items(client, "movies")["Dune"]["id"]
    assert findings["unidentified"]["item"] == items(client, "tv")["The Office"]["id"]
    assert findings["empty_folder"]["item"] is None


def test_a_series_identified_gets_its_poster(client, readings, fake, monkeypatch):
    async def find_series(title):
        return [
            {
                "id": "2996",
                "name": title,
                "year": 2005,
                "original_name": "",
                "poster": "/us.jpg",
            },
            {
                "id": "2316",
                "name": title,
                "year": 2001,
                "original_name": "",
                "poster": "/uk.jpg",
            },
        ]

    monkeypatch.setattr(fake, "find_series", find_series)
    finding = by_kind(check(client))["unidentified"]
    client.post("/api/library/choose", json={"id": finding["id"], "candidate": 1})
    office = items(client, "tv")["The Office"]
    assert (office["poster"], office["known"]) == ("/uk.jpg", True)


def test_a_fix_moves_the_files_of_an_item(client, folders, readings):
    finding = by_kind(check(client))["name_format"]
    client.post("/api/library/fix", json={"ids": [finding["id"]]})
    dune = items(client, "movies")["Dune"]
    item = client.get(f"/api/library/items/{dune['id']}").json()
    assert [f["path"] for f in item["held"]] == [finding["target"]]


def test_a_copy_sent_to_the_trash_leaves_its_item(client, folders, readings):
    (folders["movies"] / "Dune (2021) 2160p.mkv").write_text("better")
    finding = by_kind(check(client))["duplicate"]
    assert items(client, "movies")["Dune"]["files"] == 2
    client.post("/api/library/fix", json={"ids": [finding["id"]]})
    dune = items(client, "movies")["Dune"]
    assert (dune["files"], dune["size"]) == (1, 6)


def test_a_count_lists_the_new_files_only(client, folders, readings, fake):
    check(client)
    readings.clear()
    fake.calls.clear()
    (folders["movies"] / "Heat (1995).mkv").write_text("heat")
    library = client.app.state.library
    client.portal.call(library.count)
    assert set(items(client, "movies")) == {"Dune", "Heat"}
    assert readings == ["Heat (1995).mkv"]
    assert fake.calls == ["movie_poster Heat 1995"]
    assert items(client, "movies")["Dune"]["poster"] == "/dune.jpg"


def test_a_count_before_any_check_lists_nothing(client, readings):
    client.portal.call(client.app.state.library.count)
    assert client.get("/api/library").json()["contents"] is None
    assert readings == [] and items(client, "movies") == {}


def test_a_folder_unplugged_keeps_its_items(client, folders, readings, tmp_path):
    check(client)
    folders["tv"].rename(tmp_path / "unplugged")
    check(client)
    assert set(items(client, "tv")) == {"The Office"}
    assert set(items(client, "movies")) == {"Dune"}


def test_stopping_the_quality_step_keeps_the_report(client, monkeypatch):
    library = client.app.state.library

    def read(media_type, path):
        library._stop = True
        return {"resolution": "720p"}

    monkeypatch.setattr(shelves, "read_details", read)
    monkeypatch.setattr(shelves, "BATCH", 1)
    office = client.app.state.settings.folders()["tv"][0]
    (Path(office) / "The Office" / "Season 1" / "The Office S01E01.mkv").write_text("1")
    summary = check(client)
    assert summary["error"] is None and summary["report"] is not None
    assert set(items(client, "tv")) == {"The Office"}


def test_the_findings_of_a_series_are_left_together(client, folders, readings):
    findings = check(client)["report"]["findings"]
    ids = [f["id"] for f in findings]
    assert len(ids) > 1
    answer = client.post("/api/library/leave", json={"ids": [*ids, "none"]})
    assert answer.status_code == 404
    left = client.post("/api/library/leave", json={"ids": ids}).json()
    assert all(f["left"] for f in left["report"]["findings"])
    again = client.post("/api/library/leave", json={"ids": ids, "left": False}).json()
    assert not any(f["left"] for f in again["report"]["findings"])


def test_a_series_on_two_disks_keeps_the_files_of_the_one_unplugged(
    client, folders, readings, tmp_path
):
    other = tmp_path / "TV 2"
    season = other / "The Office" / "Season 2"
    season.mkdir(parents=True)
    (season / "The Office S02E01.mkv").write_text("two")
    folder = str(folders["tv"])
    client.patch("/api/settings", json={"folders": {"tv": [folder, str(other)]}})
    check(client)
    office = items(client, "tv")["The Office"]
    assert office["seasons"] == {"1": 1, "2": 1} and len(office["folders"]) == 2
    other.rename(tmp_path / "unplugged")
    check(client)
    assert items(client, "tv")["The Office"] == office
    client.portal.call(client.app.state.library.count)
    assert items(client, "tv")["The Office"] == office
    item = client.get(f"/api/library/items/{office['id']}").json()
    assert [f["season"] for f in item["held"]] == [1, 2]


def test_a_count_gives_way_to_a_fix(client, folders, readings, monkeypatch):
    finding = by_kind(check(client))["name_format"]
    (folders["movies"] / "Heat (1995).mkv").write_text("heat")
    library = client.app.state.library

    async def fix_meanwhile(*args):
        await library.fix([finding["id"]])

    monkeypatch.setattr("sok.server.library.add_posters", fix_meanwhile)
    client.portal.call(library.count)
    dune = items(client, "movies")["Dune"]
    item = client.get(f"/api/library/items/{dune['id']}").json()
    assert [f["path"] for f in item["held"]] == [finding["target"]]
    assert library.counts_due()


def test_one_can_fix_while_the_quality_is_read(client, folders, monkeypatch):
    go_on = threading.Event()

    def read(media_type, path):
        go_on.wait(10)
        return {"resolution": "720p"}

    monkeypatch.setattr(shelves, "read_details", read)
    client.post("/api/library/check")
    for _ in range(200):
        summary = client.get("/api/library").json()
        if (summary["running"] or {}).get("phase") == "quality":
            break
        time.sleep(0.02)
    finding = by_kind(summary)["name_format"]
    try:
        assert client.post("/api/library/check").status_code == 409
        answer = client.post("/api/library/fix", json={"ids": [finding["id"]]})
        assert answer.json()["fixed"] == [finding["id"]]
    finally:
        go_on.set()
    for _ in range(200):
        if client.get("/api/library").json()["running"] is None:
            break
        time.sleep(0.02)
    dune = items(client, "movies")["Dune"]
    item = client.get(f"/api/library/items/{dune['id']}").json()
    assert [f["path"] for f in item["held"]] == [finding["target"]]
    assert items(client, "tv")["The Office"]["quality"] == {"resolution": "720p"}


def test_the_step_told_is_never_ahead_of_the_report(client, folders, monkeypatch):
    """A check that ends while its status is read: the step of before goes
    with the report of before."""
    library = client.app.state.library
    monkeypatch.setattr(library, "_running", {"phase": "online"})

    def stored():
        library._running.update(phase="quality")
        return None

    monkeypatch.setattr(library, "_stored", stored)

    assert library.status()["running"] == {"phase": "online"}


def test_a_renamed_file_is_not_read_again(client, folders, readings):
    check(client)
    season = folders["tv"] / "The Office" / "Season 1"
    (season / "The Office S01E02.mkv").rename(season / "The Office S01E02 b.mkv")
    check(client)
    check(client)
    assert readings == ["The Office S01E02.mkv"]


# ------------------------------------------------------------- Names by hand


@pytest.fixture
def worlds(folders):
    season = folders["tv"] / "Worlds" / "Saison 8 (2018)"
    season.mkdir(parents=True)
    for name in ("KT vs TL.mkv", "KT vs TL.fr.srt", "EDG vs MAD.mkv"):
        (season / name).write_text(name)
    return season


def item_of(client, media_type, title):
    items = client.get(f"/api/library/items?media_type={media_type}").json()["items"]
    return next(item["id"] for item in items if item["title"] == title)


def test_the_files_of_a_series_are_renamed_by_hand(client, worlds, readings):
    check(client)
    url = f"/api/library/items/{item_of(client, 'tv', 'Worlds')}/names"
    kt, edg = worlds / "KT vs TL.mkv", worlds / "EDG vs MAD.mkv"

    asked = client.get(url).json()
    assert asked["title"] == "Worlds" and asked["media_type"] == "tv"
    # The season is the one of the folder: the names tell none.
    assert {(f["path"], f["season"], f["follow"]) for f in asked["files"]} == {
        (str(kt), 8, 1),
        (str(edg), 8, 0),
    }

    answer = client.post(url, json={"names": {str(kt): "KT 1-0 TL", str(edg): "EDG"}})
    assert answer.status_code == 200, answer.json()
    assert answer.json()["renamed"] == 2 and not answer.json()["problems"]
    assert {p.name for p in worlds.iterdir()} == {
        "KT 1-0 TL.mkv",
        "KT 1-0 TL.fr.srt",
        "EDG.mkv",
    }
    assert {f["path"] for f in client.get(url).json()["files"]} == {
        str(worlds / "KT 1-0 TL.mkv"),
        str(worlds / "EDG.mkv"),
    }
    operation = client.get("/api/history").json()["operations"][0]
    assert (operation["id"], operation["kind"]) == (
        answer.json()["operation"],
        "by_hand",
    )

    client.post(f"/api/history/{operation['id']}/undo", json={})
    assert {p.name for p in worlds.iterdir()} == {
        "KT vs TL.mkv",
        "KT vs TL.fr.srt",
        "EDG vs MAD.mkv",
    }


def test_two_files_of_the_library_exchange_their_names(client, worlds, readings):
    check(client)
    url = f"/api/library/items/{item_of(client, 'tv', 'Worlds')}/names"
    kt, edg = str(worlds / "KT vs TL.mkv"), str(worlds / "EDG vs MAD.mkv")
    answer = client.post(url, json={"names": {kt: "EDG vs MAD", edg: "KT vs TL"}})
    assert answer.json()["renamed"] == 2
    assert {f["path"] for f in client.get(url).json()["files"]} == {kt, edg}
    assert Path(kt).read_text() == "EDG vs MAD.mkv"


def test_a_name_given_by_hand_is_left_by_the_checks(client, folders, readings):
    summary = check(client)
    dune = str(folders["movies"] / "dune.2021.1080p.web.mkv")
    old = by_kind(summary)["name_format"]
    assert old["ready"] and not old["left"]
    url = f"/api/library/items/{item_of(client, 'movies', 'Dune')}/names"

    client.post(url, json={"names": {dune: "dune.2021.my.cut"}})

    # What the last check said of the old name is gone at once.
    assert "name_format" not in by_kind(client.get("/api/library").json())
    left = by_kind(check(client))["name_format"]
    assert left["title"] == "dune.2021.my.cut.mkv" and left["left"]
    # "Fix" does not touch it, even when asked.
    answer = client.post("/api/library/fix", json={"ids": [left["id"]]}).json()
    assert not answer["fixed"]
    assert (folders["movies"] / "dune.2021.my.cut.mkv").exists()


def test_wrong_names_by_hand(client, worlds, folders, readings):
    check(client)
    url = f"/api/library/items/{item_of(client, 'tv', 'Worlds')}/names"
    kt, edg = str(worlds / "KT vs TL.mkv"), str(worlds / "EDG vs MAD.mkv")

    answer = client.post(url, json={"names": {kt: "a/b", edg: "Good"}}).json()
    assert answer == {"renamed": 0, "problems": {kt: "forbidden"}, "operation": None}
    assert Path(edg).exists()

    # Only the files of this series.
    dune = str(folders["movies"] / "dune.2021.1080p.web.mkv")
    answer = client.post(url, json={"names": {dune: "Mine"}})
    assert (answer.status_code, answer.json()["detail"]) == (404, "unknown_file")
    assert Path(dune).exists()

    for method in ("get", "post"):
        body = {"json": {"names": {}}} if method == "post" else {}
        answer = getattr(client, method)("/api/library/items/nope/names", **body)
        assert (answer.status_code, answer.json()["detail"]) == (404, "unknown_item")


def test_names_by_hand_wait_for_the_other_jobs(client, worlds, readings, monkeypatch):
    check(client)
    url = f"/api/library/items/{item_of(client, 'tv', 'Worlds')}/names"
    monkeypatch.setattr(client.app.state.jobs, "check", _busy)
    answer = client.post(url, json={"names": {str(worlds / "KT vs TL.mkv"): "X"}})
    assert (answer.status_code, answer.json()["detail"]) == (409, "scan_running")
    assert (worlds / "KT vs TL.mkv").exists()


def _busy(kind):
    raise Busy("scan", kind)
