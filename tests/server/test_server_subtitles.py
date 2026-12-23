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
"""S.O.K Server downloads the subtitles the sorted videos lack."""

import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from sok.apis.video.opensubtitles_api import DownloadQuotaError
from sok.core.exceptions import (
    APIAuthenticationError,
    APIConnectionError,
    APIResponseError,
)
from sok.file_operations import missing_subtitles, track_languages
from sok.server import subtitles
from sok.server.app import create_app

SRT = b"1\n00:00:01,000 --> 00:00:02,000\nBonjour\n"
NAME = "Dune.2021.1080p.BluRay.x264-SPARKS"
EPISODE = "Severance.S01E01.1080p.WEB-DL-NTb"


class FakeApi:
    """OpenSubtitles, for the videos of the tests."""

    def __init__(self) -> None:
        self.calls = []
        self.found = {}
        self.left = 20
        self.fail = {}
        self.data = SRT
        # Called in the middle of a call, by name.
        self.during = {}

    def __call__(self, key):
        self.key = key
        return self

    async def _do(self, name, *what):
        self.calls.append((name, *what))
        if name in self.during:
            await self.during.pop(name)()
        if name in self.fail:
            raise self.fail[name]

    async def login(self, username, password):
        await self._do("login", username, password)
        return 20

    async def remaining(self):
        return self.left

    async def find_subtitles(self, languages, tmdb_id, movie_hash, season, episode):
        await self._do("find", tuple(languages), tmdb_id, season, episode)
        return self.found.get(tmdb_id, [])

    async def download(self, file_id):
        await self._do("download", file_id)
        if self.left == 0:
            raise DownloadQuotaError("used", "OpenSubtitles", tomorrow())
        self.left -= 1
        return {"link": f"l{file_id}", "remaining": self.left, "reset": tomorrow()}

    async def fetch(self, link):
        await self._do("fetch", link)
        return self.data

    async def close(self):
        pass

    def count(self, name):
        return sum(call[0] == name for call in self.calls)


def tomorrow():
    return (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()


def subtitle(file_id, language="fr", tmdb_id="438631", release=NAME, **more):
    return {
        "file_id": file_id,
        "language": language,
        "release": release,
        "hash_match": False,
        "hearing_impaired": False,
        "trusted": False,
        "downloads": 1,
        "tmdb_id": tmdb_id,
        "season": None,
        "episode": None,
        **more,
    }


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()
    fake.found["438631"] = [subtitle(1), subtitle(2, "en")]
    monkeypatch.setenv(subtitles.KEY_VARIABLE, "app-key")
    monkeypatch.setattr(subtitles.SubtitleFetcher.__init__, "__defaults__", (fake,))
    monkeypatch.setattr(track_languages, "mkvmerge_path", lambda: None)
    return fake


@pytest.fixture
def client(tmp_path, api):
    downloads = tmp_path / "downloads"
    for name in (f"{NAME}.mkv", f"{EPISODE}.mkv"):
        downloads.mkdir(exist_ok=True)
        (downloads / name).write_text(name)
    folders = {"sources": [str(downloads)]}
    for name in ("movies", "tv"):
        (tmp_path / name).mkdir()
        folders[name] = [str(tmp_path / name)]
    with TestClient(create_app(tmp_path)) as client:
        client.post(
            "/api/setup", json={"username": "william", "password": "correct horse"}
        )
        client.patch(
            "/api/settings", json={"settings": {"language": "en"}, "folders": folders}
        )
        change(client, enabled=True, languages=["fr"], username="me", password="pw")
        yield client


def change(client, **fields):
    answer = client.patch("/api/subtitles", json={"fields": fields})
    assert answer.status_code == 200, answer.text
    return answer.json()


def until(check):
    for _ in range(300):
        found = check()
        if found:
            return found
        time.sleep(0.01)
    raise AssertionError("too long")


def sort(client, media_type="movies"):
    client.post("/api/scans")
    until(lambda: idle(client, "/api/scans/current", "scan"))
    assert client.post("/api/renames", json={"type": media_type}).is_success
    until(lambda: idle(client, "/api/renames/current", "rename"))


def idle(client, url, key):
    answer = client.get(url).json()[key]
    return answer and answer["status"] != "running"


def status(client):
    return client.get("/api/subtitles").json()["status"]


def settled(client):
    """The status once the queue was looked at."""
    return until(
        lambda: (
            (found := status(client))
            and not found["working"]
            and (found["waiting"] == 0 or found["error"])
            and found
        )
    )


def last(client):
    return client.get("/api/history").json()["operations"][0]


def test_a_sorted_movie_gets_its_subtitle(client, api, tmp_path):
    sort(client)
    found = settled(client)
    assert (tmp_path / "movies/Dune (2021).fr.srt").read_bytes() == SRT
    video, added = last(client)["files"]
    assert video["subtitles"] == {"fr": "downloaded"}
    assert added["downloaded"] and added["follows"] == video["target"]
    assert (found["waiting"], found["remaining"], found["allowed"]) == (0, 19, 20)
    assert api.key == "app-key"
    assert ("find", ("fr",), "438631", None, None) in api.calls


@pytest.mark.parametrize("mode", ["move", "link", "copy"])
def test_undoing_takes_the_subtitle_along(client, tmp_path, mode):
    client.patch("/api/settings", json={"settings": {"file_mode": mode}})
    sort(client)
    settled(client)
    answer = client.post(f"/api/history/{last(client)['id']}/undo", json={}).json()
    assert answer["operation"]["undone"], answer
    assert not list((tmp_path / "movies").rglob("*"))
    # Next to its video, or gone when the video never left the downloads.
    beside = tmp_path / "downloads" / f"{NAME}.fr.srt"
    assert beside.exists() == (mode == "move")
    assert (tmp_path / "downloads" / f"{NAME}.mkv").exists()


def test_an_episode_is_searched_by_its_series(client, api, tmp_path):
    api.found["95396"] = [
        subtitle(5, tmdb_id="95396", release=EPISODE, season=1, episode=1)
    ]
    sort(client, "tv")
    settled(client)
    assert ("find", ("fr",), "95396", 1, 1) in api.calls
    assert len(list((tmp_path / "tv").rglob("*.fr.srt"))) == 1


def test_nothing_that_fits_is_said_so(client, api, tmp_path):
    api.found["438631"] = [subtitle(1, release="Dune.2021.WEB-NTb")]
    sort(client)
    settled(client)
    assert last(client)["files"][0]["subtitles"] == {"fr": "not_found"}
    # Nothing counted, not even a login.
    assert api.count("download") == api.count("login") == 0


def test_the_quota_waits_for_the_next_day(client, api, tmp_path):
    api.left = 1
    change(client, languages=["fr", "en"])
    sort(client)
    found = settled(client)
    assert (found["error"], found["waiting"], found["remaining"]) == ("quota", 1, 0)
    states = last(client)["files"][0]["subtitles"]
    assert states == {"fr": "downloaded", "en": "waiting"}
    # The next day.
    fetcher = client.app.state.subtitles
    fetcher._reset = datetime.now(timezone.utc) - timedelta(minutes=1)
    api.left = 20
    client.portal.call(fetcher.start)
    until(lambda: (tmp_path / "movies/Dune (2021).en.srt").exists())
    assert settled(client)["error"] is None
    assert last(client)["files"][0]["subtitles"] == {
        "fr": "downloaded",
        "en": "downloaded",
    }


def test_the_service_refuses_when_none_is_left(client, api):
    api.left = 0
    sort(client)
    found = settled(client)
    assert (found["error"], found["waiting"]) == ("quota", 1)


def test_a_wrong_account_waits_for_the_settings(client, api, tmp_path):
    api.fail["login"] = APIAuthenticationError("401", "OpenSubtitles")
    sort(client)
    assert settled(client)["error"] == "wrong_account"
    del api.fail["login"]
    change(client, password="right")
    until(lambda: (tmp_path / "movies/Dune (2021).fr.srt").exists())
    assert ("login", "me", "right") in api.calls


def test_without_a_network_the_queue_is_kept(client, api):
    api.fail["find"] = APIConnectionError("offline", "OpenSubtitles")
    sort(client)
    found = settled(client)
    assert (found["error"], found["waiting"]) == ("unreachable", 1)
    # Turned off: nothing waits any more.
    change(client, enabled=False)
    assert status(client)["waiting"] == 0
    assert last(client)["files"][0]["subtitles"] is None


def test_what_is_no_subtitle_is_not_kept(client, api, tmp_path):
    api.data = b"<html>error</html>"
    sort(client)
    settled(client)
    assert not list((tmp_path / "movies").rglob("*.srt"))
    assert last(client)["files"][0]["subtitles"] == {"fr": "not_found"}


def test_off_or_without_a_key_nothing_is_asked(client, api, monkeypatch):
    monkeypatch.delenv(subtitles.KEY_VARIABLE)
    assert status(client)["available"] is False
    sort(client)
    assert api.calls == [] and status(client)["waiting"] == 0


def test_the_key_is_never_shown(client, api):
    fields = {"username": "william", "password": "a-password"}
    answers = [
        client.post("/api/subtitles/test", json={"fields": fields}),
        client.get("/api/subtitles"),
        client.get("/api/settings"),
    ]
    assert api.key == "app-key"
    for answer in answers:
        assert answer.status_code == 200
        assert "app-key" not in answer.text


def test_the_settings(client, api):
    shown = client.get("/api/subtitles").json()
    assert shown["settings"] == {
        "enabled": True,
        "place": "beside",
        "languages": ["fr"],
        "username": "me",
        "password_set": True,
    }
    assert "pt-BR" in shown["languages"]
    for fields, item in (
        ({"languages": []}, "languages"),
        ({"languages": ["xx"]}, "languages"),
        ({"enabled": "yes"}, "enabled"),
        ({"other": 1}, "other"),
    ):
        answer = client.patch("/api/subtitles", json={"fields": fields})
        assert (answer.status_code, answer.json()["detail"]["item"]) == (422, item)


def test_the_account_is_tried_before_it_is_saved(client, api):
    def tried(**fields):
        return client.post("/api/subtitles/test", json={"fields": fields}).json()

    assert tried(username="you") == {
        "ok": True,
        "error": None,
        "allowed": 20,
        "remaining": 20,
    }
    assert ("login", "you", "pw") in api.calls
    api.fail["login"] = APIAuthenticationError("401", "OpenSubtitles")
    assert tried()["error"] == "wrong_account"
    assert tried(username="")["error"] == "account_needed"
    assert client.get("/api/subtitles").json()["settings"]["username"] == "me"


def test_the_hash_is_read_before_the_file_moves(client, monkeypatch):
    seen = []
    monkeypatch.setattr(subtitles, "movie_hash", lambda p: seen.append(p.exists()))
    sort(client)
    assert seen == [True]
    assert missing_subtitles.movie_hash is not subtitles.movie_hash


def test_turning_off_stops_a_pass(client, api):
    fetcher, settings = client.app.state.subtitles, client.app.state.settings
    change(client, languages=["fr", "en"])

    async def off():
        settings.update_subtitles({"enabled": False})
        await fetcher.settings_changed()

    api.during["find"] = off
    api.found["438631"] = []
    sort(client)
    until(lambda: api.count("find") and not status(client)["working"])
    assert status(client)["waiting"] == 0
    assert "waiting" not in (last(client)["files"][0]["subtitles"] or {}).values()


def test_a_new_account_during_the_login_loses_no_video(client, api, tmp_path):
    fetcher, settings = client.app.state.subtitles, client.app.state.settings

    async def another():
        settings.update_subtitles({"username": "you"})
        await fetcher.settings_changed()

    api.during["login"] = another
    sort(client)
    until(lambda: (tmp_path / "movies/Dune (2021).fr.srt").exists())
    assert settled(client)["waiting"] == 0
    assert last(client)["files"][0]["subtitles"] == {"fr": "downloaded"}


def test_an_ended_session_is_opened_again(client, api, tmp_path):
    api.fail["download"] = APIAuthenticationError("401", "OpenSubtitles")
    sort(client)
    assert settled(client)["error"] == "refused"
    del api.fail["download"]
    client.portal.call(client.app.state.subtitles.start)
    until(lambda: (tmp_path / "movies/Dune (2021).fr.srt").exists())
    assert api.count("login") == 2


def test_an_old_session_is_not_used_for_a_search(client, api):
    fetcher = client.app.state.subtitles
    closed = []

    async def close():
        closed.append(True)

    api.close = close
    fetcher._api = api
    fetcher._since = datetime.now(timezone.utc) - timedelta(hours=30)
    sort(client)
    settled(client)
    assert closed and api.count("login") == 1


@pytest.mark.parametrize("call", ["prepare", "sorted"])
def test_an_error_here_never_fails_the_sort(client, monkeypatch, tmp_path, call):
    def fail(*_args):
        raise RuntimeError("broken")

    monkeypatch.setattr(client.app.state.subtitles, call, fail)
    sort(client)
    assert client.get("/api/renames/current").json()["rename"]["status"] == "done"
    assert (tmp_path / "movies/Dune (2021).mkv").exists()


@pytest.mark.parametrize("call", ["find", "download", "fetch"])
def test_an_error_that_will_not_change_frees_the_queue(client, api, call):
    api.fail[call] = APIResponseError("400", "OpenSubtitles", 400)
    sort(client)
    found = settled(client)
    assert (found["waiting"], found["error"]) == (0, None)
    assert last(client)["files"][0]["subtitles"] == {"fr": "not_found"}


def test_a_failing_service_is_given_up_in_the_end(client, api, monkeypatch):
    monkeypatch.setattr(subtitles, "TRIES", 2)
    api.fail["find"] = APIResponseError("500", "OpenSubtitles", 500)
    sort(client)
    found = settled(client)
    assert (found["waiting"], found["error"]) == (1, "unreachable")
    client.portal.call(client.app.state.subtitles.start)
    until(lambda: status(client)["waiting"] == 0)
    assert last(client)["files"][0]["subtitles"] == {"fr": "not_found"}


def test_a_video_moved_while_it_waits_is_forgotten(client, api, tmp_path):
    api.left = 0
    sort(client)
    settled(client)
    (tmp_path / "movies/Dune (2021).mkv").unlink()
    client.portal.call(client.app.state.subtitles.start)
    until(lambda: status(client)["waiting"] == 0)
    assert last(client)["files"][0]["subtitles"] is None


def test_a_video_moved_during_the_download_gets_no_orphan(client, api, tmp_path):
    async def move():
        (tmp_path / "movies/Dune (2021).mkv").unlink()

    api.during["fetch"] = move
    sort(client)
    settled(client)
    assert not list((tmp_path / "movies").rglob("*.srt"))
    assert len(last(client)["files"]) == 1


# ------------------------------------------------------------- Into the MKV


@pytest.fixture
def mkv(client, monkeypatch, tmp_path):
    """The subtitles go into the MKV: the fake adds a line per track."""

    class Fake:
        writes = 0
        refuses = ()
        during = None

        def embeddable(self, video, found):
            good = [s for s in found if s.path.suffix not in self.refuses]
            return good, [subtitles.EmbedError("no")] * (len(found) - len(good))

        def already_in(self, video, s):
            return f"\n{s.language} {s.path.suffix}" in video.read_text()

        def embed(self, video, found, margin, guard, uids):
            self.writes += 1
            if self.during:
                self.during()
            uids.extend(700 + self.writes for _ in found)
            with guard:
                tracks = [f"\n{s.language} {s.path.suffix}" for s in found]
                video.write_text(video.read_text() + "".join(tracks))

    fake = Fake()
    monkeypatch.setattr(subtitles, "embeddable", fake.embeddable)
    monkeypatch.setattr(subtitles, "embed_subtitles", fake.embed)
    monkeypatch.setattr(subtitles, "already_in", fake.already_in)
    client.patch("/api/settings", json={"settings": {"file_mode": "move"}})
    change(client, place="mkv")
    # Came with the video.
    (tmp_path / "downloads" / f"{NAME}.en.srt").write_bytes(b"Hello")
    return fake


def embedded(client):
    """The files of the last operation, once nothing is left in the queue."""
    fetcher = client.app.state.subtitles
    until(lambda: not fetcher._queue() and not status(client)["working"])
    return last(client)["files"]


def names(folder):
    return sorted(p.name for p in folder.rglob("*") if p.is_file())


@pytest.mark.parametrize("mode", ["move", "copy"])
def test_the_subtitles_go_into_the_video_and_undo(client, mkv, tmp_path, mode):
    client.patch("/api/settings", json={"settings": {"file_mode": mode}})
    downloads = tmp_path / "downloads"
    before = names(downloads)
    sort(client)
    files = embedded(client)

    # The one that came and the one downloaded, written at once.
    assert mkv.writes == 1
    assert names(tmp_path / "movies") == ["Dune (2021).mkv"]
    text = (tmp_path / "movies/Dune (2021).mkv").read_text()
    assert text == f"{NAME}.mkv\nen .srt\nfr .srt"
    assert [f["embedded"] for f in files] == [True, True, True]
    assert files[0]["subtitles"] == {"fr": "downloaded"}
    assert len(names(tmp_path / "kept_subtitles")) == 1

    answer = client.post(f"/api/history/{last(client)['id']}/undo", json={}).json()

    assert answer["operation"]["undone"] and not answer["skipped"], answer
    assert not list((tmp_path / "movies").rglob("*"))
    assert names(downloads) == before
    assert (downloads / f"{NAME}.en.srt").read_bytes() == b"Hello"
    # A move gives the video back with them inside; a copy never touched it.
    back = (downloads / f"{NAME}.mkv").read_text()
    assert back == (text if mode == "move" else f"{NAME}.mkv")
    assert names(tmp_path / "kept_subtitles") == []
    assert all(".fr.srt" not in path for path in answer["restored"])


def test_sorted_again_after_an_undo_it_is_not_there_twice(client, mkv, tmp_path):
    change(client, enabled=False)
    # The two files of a VobSub go together.
    for ending in ("es.idx", "es.sub"):
        (tmp_path / "downloads" / f"{NAME}.{ending}").write_bytes(b"Hola")
    before = names(tmp_path / "downloads")
    for _ in range(2):
        sort(client)
        embedded(client)
        assert names(tmp_path / "movies") == ["Dune (2021).mkv"]
        text = (tmp_path / "movies/Dune (2021).mkv").read_text()
        assert text.count("en .srt") == text.count("es .idx") == 1
        assert ".sub" not in text
        client.post(f"/api/history/{last(client)['id']}/undo", json={})
        assert names(tmp_path / "downloads") == before
    assert mkv.writes == 1


def test_corrected_after_an_undo_it_goes_in(client, mkv, tmp_path):
    change(client, enabled=False)
    sort(client)
    embedded(client)
    client.post(f"/api/history/{last(client)['id']}/undo", json={})
    # As many lines, the same language: only the text tells.
    (tmp_path / "downloads" / f"{NAME}.en.srt").write_bytes(b"Hullo")
    sort(client)
    embedded(client)
    assert mkv.writes == 2
    assert names(tmp_path / "movies") == ["Dune (2021).mkv"]


def test_one_like_a_track_of_the_release_goes_in(client, mkv, tmp_path):
    change(client, enabled=False)
    source = tmp_path / "downloads" / f"{NAME}.mkv"
    source.write_text(source.read_text() + "\nen .srt")
    sort(client)
    embedded(client)
    assert mkv.writes == 1


def test_an_undo_tried_again_gives_the_subtitle_back(client, mkv, tmp_path):
    sort(client)
    embedded(client)
    place = tmp_path / "downloads" / f"{NAME}.en.srt"
    place.write_bytes(b"Another")
    url = f"/api/history/{last(client)['id']}/undo"
    answer = client.post(url, json={}).json()
    assert [s["reason"] for s in answer["skipped"]] == ["occupied"]
    assert place.read_bytes() == b"Another"

    place.unlink()
    answer = client.post(url, json={}).json()
    assert answer["operation"]["undone"], answer
    assert place.read_bytes() == b"Hello"


def test_without_a_copy_kept_nothing_is_touched(client, mkv, tmp_path, monkeypatch):
    def full(*_):
        raise OSError("No space left on device")

    monkeypatch.setattr("sok.server.history.shutil.copy2", full)
    sort(client)
    files = embedded(client)
    assert not any(f["embedded"] for f in files)
    assert names(tmp_path / "movies") == [
        "Dune (2021).en.srt",
        "Dune (2021).fr.srt",
        "Dune (2021).mkv",
    ]
    assert (tmp_path / "movies/Dune (2021).mkv").read_text() == f"{NAME}.mkv"


def test_an_undo_never_replaces_a_new_file_beside(client, mkv, tmp_path):
    values = {"backup_before_rename": True, "skip_duplicates": False}
    client.patch("/api/settings", json={"settings": values})
    beside = tmp_path / "movies" / "Dune (2021).en.srt"
    beside.write_bytes(b"Old")
    sort(client)
    embedded(client)
    backup = beside.with_name(beside.name + ".backup")
    assert backup.read_bytes() == b"Old" and not beside.exists()
    beside.write_bytes(b"New")
    client.post(f"/api/history/{last(client)['id']}/undo", json={})
    assert beside.read_bytes() == b"New" and backup.read_bytes() == b"Old"


def test_without_downloads_those_that_came_go_in(client, mkv, api, tmp_path):
    change(client, enabled=False)
    sort(client)
    embedded(client)
    assert names(tmp_path / "movies") == ["Dune (2021).mkv"]
    assert mkv.writes == 1 and api.calls == []


def test_a_hard_link_keeps_them_beside(client, mkv, tmp_path):
    client.patch("/api/settings", json={"settings": {"file_mode": "link"}})
    sort(client)
    files = embedded(client)
    assert mkv.writes == 0 and not any(f["embedded"] for f in files)
    assert "Dune (2021).fr.srt" in names(tmp_path / "movies")


def test_one_that_cannot_go_in_stays_beside(client, mkv, tmp_path):
    (tmp_path / "downloads" / f"{NAME}.de.ass").write_bytes(b"Hallo")
    mkv.refuses = (".ass",)
    sort(client)
    embedded(client)
    assert names(tmp_path / "movies") == ["Dune (2021).de.ass", "Dune (2021).mkv"]


def test_those_there_do_not_wait_for_the_quota(client, mkv, api, tmp_path):
    api.left = 0
    sort(client)
    assert settled(client)["error"] == "quota"
    until(lambda: names(tmp_path / "movies") == ["Dune (2021).mkv"])
    assert mkv.writes == 1 and status(client)["waiting"] == 1

    api.left = 5
    change(client, username="other")
    embedded(client)
    assert mkv.writes == 2
    assert (tmp_path / "movies/Dune (2021).mkv").read_text().endswith("\nfr .srt")


def test_turning_off_still_puts_in_those_there(client, mkv, api, tmp_path):
    api.left = 0
    mkv.refuses = (".srt",)
    sort(client)
    settled(client)
    client.app.state.subtitles._refused.clear()
    mkv.refuses = ()
    change(client, enabled=False)
    embedded(client)
    assert names(tmp_path / "movies") == ["Dune (2021).mkv"]
    assert last(client)["files"][0]["subtitles"] is None


def test_an_undo_during_the_writing_wins(client, mkv, tmp_path):
    history = client.app.state.history
    mkv.during = lambda: history.undo(history.operations()[0].id)
    sort(client)
    files = embedded(client)
    assert all(f["undone"] and not f["embedded"] for f in files)
    downloads = tmp_path / "downloads"
    assert (downloads / f"{NAME}.mkv").read_text() == f"{NAME}.mkv"
    assert (downloads / f"{NAME}.en.srt").read_bytes() == b"Hello"
    assert not list((tmp_path / "movies").rglob("*"))


def test_the_copies_kept_leave_with_the_history(client, mkv, tmp_path):
    sort(client)
    embedded(client)
    assert names(tmp_path / "kept_subtitles")
    client.app.state.history.clear()
    assert names(tmp_path / "kept_subtitles") == []


def test_the_place_is_checked(client):
    assert client.get("/api/subtitles").json()["settings"]["place"] == "beside"
    answer = client.patch("/api/subtitles", json={"fields": {"place": "cloud"}})
    assert answer.status_code == 422
