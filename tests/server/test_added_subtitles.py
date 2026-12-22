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
"""Subtitles added by hand to a video of the library."""

import os

import pytest
from test_server_subtitles import (  # noqa: F401 - the fixtures
    NAME,
    api,
    change,
    client,
    mkv,
    sort,
    subtitle,
    until,
)

from sok.core.exceptions import APIAuthenticationError, APIConnectionError
from sok.core.history import Move, Operation
from sok.server import subtitles

MOVIE = "movies/Dune (2021).mkv"


class Services:
    """TMDB, which knows Dune and one Severance."""

    language = "en"
    movie = "438631"
    fail = None

    def has(self, media_type):
        return True

    def has_tvdb(self):
        return False

    async def movie_id(self, title, year):
        if self.fail:
            raise self.fail
        return self.movie if (title, year) == ("Dune", 2021) else None

    async def movie_poster(self, title, year):
        return None

    async def find_series(self, title):
        return [{"id": "95396", "name": "Severance", "original_name": "", "year": 2022}]

    async def series_info(self, tmdb_id):
        return {"status": "Ended", "poster": None, "seasons": {"1": 1}}

    async def season_episodes(self, tmdb_id, season):
        return [{"episode": 1, "title": "One", "air_date": "2022-02-18"}]


@pytest.fixture
def services(client):  # noqa: F811
    fake = Services()
    client.app.state.library._services = lambda: fake
    change(client, enabled=False)
    client.patch("/api/settings", json={"settings": {"file_mode": "move"}})
    return fake


@pytest.fixture
def movie(client, services, tmp_path):  # noqa: F811
    """A sorted movie, listed by a check."""
    sort(client)
    return listed(client, "movies"), str(tmp_path / MOVIE)


def listed(client, media_type):  # noqa: F811
    assert client.post("/api/library/check").status_code == 202
    until(lambda: client.get("/api/library").json()["running"] is None)
    return client.get(f"/api/library/items?media_type={media_type}").json()["items"][0]


def search(client, item, path, language="fr"):  # noqa: F811
    return client.get(
        f"/api/library/items/{item['id']}/subtitles",
        params={"path": path, "language": language},
    )


def add(client, item, path, file_id=1, language="fr", **more):  # noqa: F811
    body = {"path": path, "language": language, "file_id": file_id, **more}
    return client.post(f"/api/library/items/{item['id']}/subtitles", json=body)


def operations(client):  # noqa: F811
    return client.get("/api/history").json()["operations"]


def undo(client, operation):  # noqa: F811
    return client.post(f"/api/history/{operation}/undo", json={}).json()


def idle(client):  # noqa: F811
    """Once the queue is empty."""
    fetcher = client.app.state.subtitles
    until(lambda: not fetcher._queue() and not fetcher.status()["working"])


def beside(tmp_path):
    return sorted(p.name for p in (tmp_path / "movies").rglob("*.srt"))


def test_the_sure_ones_come_first(client, api, movie):  # noqa: F811
    item, path = movie
    other = "Dune.2021.720p.WEB-DL-NTb"
    api.found["438631"] = [
        subtitle(5, release=other, downloads=9),
        subtitle(6, release="Dune.2021.BRRip-X", downloads=50, hearing_impaired=True),
        subtitle(1),
        subtitle(2, "en"),
        subtitle(7, tmdb_id="999", release=NAME),
    ]

    answer = search(client, item, path).json()

    # The release name comes from the history: the file is renamed.
    found = [(s["file_id"], s["sure"]) for s in answer["subtitles"]]
    assert found == [(1, True), (6, False), (5, False)]
    assert answer["subtitles"][1]["hearing_impaired"]
    assert answer["identified"] and answer["place"] == "beside"
    # A search costs no download and opens no session.
    assert api.count("login") == api.count("download") == 0


def test_an_unsure_movie_gives_no_guess(client, api, services, movie):  # noqa: F811
    services.movie = None
    answer = search(client, *movie).json()
    assert answer["subtitles"] == [] and not answer["identified"]
    assert api.count("find") == 0


def test_an_episode_is_searched_by_its_series(
    client,  # noqa: F811
    api,  # noqa: F811
    services,
    tmp_path,
):
    sort(client, "tv")
    item = listed(client, "tv")
    held = client.get(f"/api/library/items/{item['id']}").json()["held"][0]
    api.found["95396"] = [subtitle(3, tmdb_id="95396", season=1, episode=1)]

    found = search(client, item, held["path"]).json()["subtitles"]

    assert [s["file_id"] for s in found] == [3]
    assert api.calls[-1] == ("find", ("fr",), "95396", 1, 1)


def test_added_beside_then_undone(client, api, movie, tmp_path):  # noqa: F811
    item, path = movie
    answer = add(client, item, path)
    assert answer.status_code == 200, answer.text
    assert answer.json()["place"] == "beside"
    # A second one never replaces the first.
    second = add(client, item, path, hearing_impaired=False).json()
    assert beside(tmp_path) == ["Dune (2021).2.fr.srt", "Dune (2021).fr.srt"]
    first = operations(client)[1]
    assert first["kind"] == "subtitle" and first["files"][0]["downloaded"]

    assert undo(client, first["id"])["operation"]["undone"]
    assert beside(tmp_path) == ["Dune (2021).2.fr.srt"]
    assert undo(client, second["operation"])["operation"]["undone"]
    assert beside(tmp_path) == [] and os.path.exists(path)


@pytest.mark.parametrize("mode", ["move", "copy"])
def test_undoing_the_sort_takes_it_along(
    client,  # noqa: F811
    api,  # noqa: F811
    services,
    tmp_path,
    mode,
):
    client.patch("/api/settings", json={"settings": {"file_mode": mode}})
    sort(client)
    add(client, listed(client, "movies"), str(tmp_path / MOVIE))
    added, sorted_ = operations(client)[:2]

    assert undo(client, sorted_["id"])["operation"]["undone"]

    assert not list((tmp_path / "movies").rglob("*"))
    there = (tmp_path / "downloads" / f"{NAME}.fr.srt").exists()
    assert there == (mode == "move")
    if mode == "move":
        # Still its own operation, to undo where it is now.
        assert undo(client, added["id"])["operation"]["undone"]
        assert not (tmp_path / "downloads" / f"{NAME}.fr.srt").exists()
    else:
        assert operations(client)[0]["undone"]


@pytest.fixture
def inside(client, services, mkv, monkeypatch, tmp_path):  # noqa: F811
    """A movie whose MKV takes a subtitle; the fake takes out the last."""
    (tmp_path / "downloads" / f"{NAME}.en.srt").unlink()
    monkeypatch.setattr(subtitles, "mkvmerge_path", lambda: "mkvmerge")
    removed = []

    def remove(video, uid, margin, guard):
        if fail:
            raise subtitles.EmbedError("no")
        removed.append(uid)
        with guard:
            video.write_text(video.read_text().rsplit("\n", 1)[0])

    fail = []
    remove.removed, remove.fail = removed, fail
    monkeypatch.setattr(subtitles, "remove_track", remove)
    return remove


@pytest.mark.parametrize("mode", ["move", "copy"])
def test_added_into_the_mkv_then_undone(
    client,  # noqa: F811
    inside,
    tmp_path,
    mode,
):
    client.patch("/api/settings", json={"settings": {"file_mode": mode}})
    sort(client)
    video = tmp_path / MOVIE
    answer = add(client, listed(client, "movies"), str(video)).json()
    assert answer["place"] == "mkv"
    idle(client)
    assert video.read_text() == f"{NAME}.mkv\nfr .srt" and beside(tmp_path) == []

    inside.fail.append(True)
    report = undo(client, answer["operation"])
    assert report["restored"] == report["skipped"] == []
    idle(client)
    assert operations(client)[0]["files"][0]["removal"] == "failed"
    inside.fail.clear()
    assert undo(client, answer["operation"])["operation"]["files"][0]["removal"]
    idle(client)

    assert video.read_text() == f"{NAME}.mkv" and inside.removed == [701]
    assert operations(client)[0]["undone"]
    # The sort is undone as before, even when it copied.
    assert not undo(client, operations(client)[1]["id"])["skipped"]
    assert not video.exists()


def test_in_the_mkv_it_follows_an_undone_move(client, inside, tmp_path):  # noqa: F811
    sort(client)
    answer = add(client, listed(client, "movies"), str(tmp_path / MOVIE)).json()
    idle(client)
    undo(client, operations(client)[1]["id"])
    back = tmp_path / "downloads" / f"{NAME}.mkv"
    assert back.read_text().endswith("fr .srt")

    undo(client, answer["operation"])
    idle(client)

    assert back.read_text() == f"{NAME}.mkv" and operations(client)[0]["undone"]


def test_a_video_gone_is_said_so(client, inside, tmp_path):  # noqa: F811
    sort(client)
    answer = add(client, listed(client, "movies"), str(tmp_path / MOVIE)).json()
    idle(client)
    (tmp_path / MOVIE).unlink()
    undo(client, answer["operation"])
    idle(client)
    assert operations(client)[0]["files"][0]["removal"] == "missing"


def test_turning_off_keeps_a_removal(client, inside, tmp_path):  # noqa: F811
    sort(client)
    answer = add(client, listed(client, "movies"), str(tmp_path / MOVIE)).json()
    idle(client)
    fetcher = client.app.state.subtitles
    fetcher._history.set_removal(answer["operation"], "waiting")
    fetcher._enqueue(answer["operation"], str(tmp_path / MOVIE), subtitles.REMOVE)
    change(client, enabled=False, place="beside")
    idle(client)
    assert operations(client)[0]["undone"]


def test_a_hard_link_gets_it_beside(client, inside, tmp_path):  # noqa: F811
    sort(client)
    os.link(tmp_path / MOVIE, tmp_path / "torrent.mkv")
    item = listed(client, "movies")
    assert add(client, item, str(tmp_path / MOVIE)).json()["place"] == "beside"
    assert beside(tmp_path) == ["Dune (2021).fr.srt"]


def test_why_nothing_was_added(client, api, movie, monkeypatch, tmp_path):  # noqa: F811
    item, path = movie

    def refused(code, status=409, **more):
        answer = add(client, item, **{"path": path, **more})
        assert (answer.status_code, answer.json()["detail"]) == (status, code)

    refused("unknown_file", 404, path=str(tmp_path / "downloads" / "x.mkv"))
    refused("unknown_language", 422, language="xx")
    api.data = b"<html>"
    refused("not_subtitle")
    api.fail["login"] = APIAuthenticationError("no", "OpenSubtitles")
    change(client, password="new")
    refused("wrong_account")
    api.fail = {"download": APIConnectionError("no", "OpenSubtitles")}
    refused("unreachable")
    api.fail, api.left = {}, 0
    refused("quota")
    # Known from then on: the service is not asked again.
    asked = api.count("download")
    refused("quota")
    assert api.count("download") == asked
    monkeypatch.setattr(subtitles, "api_key", lambda: "")
    refused("unavailable")
    assert beside(tmp_path) == [] and len(operations(client)) == 1


def test_a_service_down_is_said_so(client, api, services, movie):  # noqa: F811
    services.fail = APIConnectionError("no", "TMDB")
    client.app.state.library._cache().path.unlink(missing_ok=True)
    assert search(client, *movie).json()["detail"] == "unreachable"
    services.fail = None
    api.fail["find"] = APIConnectionError("no", "OpenSubtitles")
    assert search(client, *movie).json()["detail"] == "unreachable"


def test_undoing_never_deletes_another_file(client, api, movie, tmp_path):  # noqa: F811
    item, path = movie
    add(client, item, path)
    mine = tmp_path / "movies" / "Dune (2021).fr.srt"
    mine.write_text("corrected by hand")
    added, sorted_ = operations(client)[:2]

    report = undo(client, added["id"])

    assert [one["reason"] for one in report["skipped"]] == ["occupied"]
    assert mine.read_text() == "corrected by hand"


def test_another_file_stays_when_a_copy_is_undone(client, api, services, tmp_path):  # noqa: F811
    client.patch("/api/settings", json={"settings": {"file_mode": "copy"}})
    sort(client)
    add(client, listed(client, "movies"), str(tmp_path / MOVIE))
    mine = tmp_path / "movies" / "Dune (2021).fr.srt"
    mine.write_text("corrected by hand")
    undo(client, operations(client)[1]["id"])
    assert mine.exists() and not (tmp_path / MOVIE).exists()


def test_after_a_refusal_another_one_goes_in(client, inside, mkv, tmp_path):  # noqa: F811
    sort(client)
    item = listed(client, "movies")
    mkv.refuses = (".srt",)
    first = add(client, item, str(tmp_path / MOVIE)).json()
    idle(client)
    assert beside(tmp_path) == ["Dune (2021).fr.srt"]
    undo(client, first["operation"])
    mkv.refuses = ()
    # The same name as the one refused.
    add(client, item, str(tmp_path / MOVIE))
    idle(client)
    assert beside(tmp_path) == [] and mkv.writes == 1


def test_a_removal_that_breaks_can_be_asked_again(
    client,  # noqa: F811
    inside,
    monkeypatch,
    tmp_path,
):
    sort(client)
    answer = add(client, listed(client, "movies"), str(tmp_path / MOVIE)).json()
    idle(client)
    working = subtitles.remove_track

    def broken(*_args, **_more):
        raise RuntimeError("no")

    monkeypatch.setattr(subtitles, "remove_track", broken)
    undo(client, answer["operation"])
    idle(client)
    assert operations(client)[0]["files"][0]["removal"] == "failed"
    monkeypatch.setattr(subtitles, "remove_track", working)
    # Even left waiting by a server stopped before it was queued.
    client.app.state.history.set_removal(answer["operation"], "waiting")
    undo(client, answer["operation"])
    idle(client)
    assert operations(client)[0]["undone"]


def test_a_copy_moved_by_a_fix_is_still_undone(client, inside, tmp_path):  # noqa: F811
    client.patch("/api/settings", json={"settings": {"file_mode": "copy"}})
    sort(client)
    history = client.app.state.history
    video, moved = tmp_path / MOVIE, tmp_path / "movies" / "Dune.mkv"
    video.rename(moved)
    history.add(
        Operation(
            "fix", "2026-12-22T10:00:00", "library", [Move(str(video), str(moved))]
        )
    )
    add(client, listed(client, "movies"), str(moved))
    idle(client)

    assert not undo(client, "fix")["skipped"]
    assert not undo(client, operations(client)[2]["id"])["skipped"]
    assert not video.exists()
