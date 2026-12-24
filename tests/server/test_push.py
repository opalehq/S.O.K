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
"""The notifications of the phones, against a fake relay that refuses what the
contract does not name."""

import asyncio
import contextlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from sok.library.better_version import BETTER, CHECKING, NOT_BETTER, Quality, Verdict
from sok.library.copies import verdict_to_dict
from sok.server import push as pushing
from sok.server.app import create_app
from sok.server.settings import SERVER_SETTINGS

# Read before conftest.py empties it for each test.
DEFAULT_RELAY = SERVER_SETTINGS["push_relay_url"]
TOKEN = "00fc13adff785122b4ad28809a3420982341241421348097878e577c991de8f0"
OTHER = "ab" * 32
ALL = ["sorted", "to_check", "problems", "library"]
# The lowest count of the events that have one.
COUNTED = {
    "sorted": 1,
    "to_check": 1,
    "seedbox_no_room": 1,
    "library_checked": 0,
    "better_version": 1,
}
UNCOUNTED = {
    "no_space",
    "low_disk",
    "seedbox_problem",
    "seedbox_back",
    "test",
}
MEDIA = {"movies", "tv", "music", "books", "games"}


def follows_the_contract(body):
    event, count = body.get("event"), body.get("count")
    if set(body) - {
        *("platform", "token", "language", "event", "media", "count", "waiting")
    }:
        return False
    if body.get("platform") not in ("apple", "apple_sandbox", "google"):
        return False
    if not body.get("token") or not body.get("language"):
        return False
    if event in UNCOUNTED:
        return not set(body) & {"count", "waiting", "media"}
    if event not in COUNTED or type(count) is not int or count < COUNTED[event]:
        return False
    if event != "sorted":
        return not set(body) & {"waiting", "media"}
    return body.get("media", "tv") in MEDIA and body.get("waiting", 1) >= 1


class FakeRelay:
    """The relay, on a port of this computer: what it received, and the
    refusals to give first (status, code, Retry-After)."""

    def __init__(self):
        self.received = []
        self.refused = []
        self.answers = []
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                body = json.loads(raw)
                status, code, wait = 204, None, None
                good = self.path == "/v1/push" and follows_the_contract(body)
                if not good or len(raw) > 4096:
                    relay.refused.append((self.path, body))
                    status, code = 422, "invalid"
                elif relay.answers:
                    status, code, wait = relay.answers.pop(0)
                relay.received.append(body)
                self.send_response(status)
                if wait is not None:
                    self.send_header("Retry-After", str(wait))
                if status == 302:
                    self.send_header("Location", "/elsewhere")
                text = json.dumps({"detail": code}).encode() if code else b""
                if status != 204:
                    self.send_header("Content-Length", str(len(text)))
                self.end_headers()
                self.wfile.write(text)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,)).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def events(self):
        """What it received, without the address of the phone."""
        hidden = ("platform", "token", "language")
        return [
            {k: v for k, v in body.items() if k not in hidden} for body in self.received
        ]


@pytest.fixture
def relay():
    relay = FakeRelay()
    yield relay
    relay.close()
    assert relay.refused == []


class Waits:
    """The waits of the notifications, which end when the test says so."""

    def __init__(self):
        self.asked = []
        self._ends = {}

    async def __call__(self, seconds):
        end = asyncio.Event()
        self.asked.append(seconds)
        self._ends[end] = seconds
        await end.wait()

    async def end(self, seconds=None):
        """End the waits; only those of so many seconds, when given."""
        for end, asked in list(self._ends.items()):
            if seconds in (None, asked):
                del self._ends[end]
                end.set()


@pytest.fixture
def client(tmp_path, relay):
    for name in ("downloads", "movies", "tv"):
        (tmp_path / name).mkdir()
    with TestClient(create_app(tmp_path)) as client:
        client.post(
            "/api/setup", json={"username": "william", "password": "correct horse"}
        )
        changed = client.patch(
            "/api/settings",
            json={
                "settings": {
                    "language": "en",
                    "auto_sort": True,
                    "push_relay_url": f"{relay.url}/",
                },
                "folders": {
                    "sources": [str(tmp_path / "downloads")],
                    "movies": [str(tmp_path / "movies")],
                    "tv": [str(tmp_path / "tv")],
                },
            },
        )
        assert changed.json()["settings"]["push_relay_url"] == relay.url
        client.app.state.push._sleep = client.waits = Waits()
        yield client


def link(client, topics=ALL, token=TOKEN, **more):
    """Link a phone that gives its push address: how to call the API as it."""
    code = client.post("/api/phones/code").json()["code"]
    answer = client.post("/api/phone/link", json={"code": code, "name": "iPhone"})
    headers = {"Authorization": f"Bearer {answer.json()['token']}"}

    def call(method, path="/api/phone/push", **options):
        return client.request(method, path, headers=headers, **options)

    if topics is not None:
        assert call("PUT", json=address(topics, token, **more)).status_code == 204
    return call


def address(topics=ALL, token=TOKEN, platform="apple", language="fr"):
    return {
        "platform": platform,
        "token": token,
        "language": language,
        "topics": topics,
    }


def settle(client):
    """Wait until nothing is on its way: all is sent, or waits for its time."""
    push, waits = client.app.state.push, client.waits
    quiet = 0
    for _ in range(500):
        time.sleep(0.01)
        quiet = quiet + 1 if len(push._tasks) == len(waits._ends) else 0
        if quiet == 3:
            return
    raise AssertionError("still sending")


def end_waits(client, seconds=None):
    client.portal.call(client.waits.end, seconds)
    settle(client)


def send(client, *events):
    async def run():
        for event in events:
            await client.app.state.notifier.send(event)

    client.portal.call(run)
    settle(client)


def sorted_files(count, media="tv", auto=True):
    return {
        "event": "renamed",
        "media_type": media,
        "auto": auto,
        "renamed": count,
        "files": [{"from": "/downloads/Secret.mkv", "to": "/tv/Secret.mkv"}],
    }


def stored(client):
    with client.app.state.db.transaction() as db:
        return [row["push"] for row in db.execute("SELECT push FROM phones")]


# -------------------------------------------------------------- The routes


def test_the_app_knows_whether_it_can_be_notified(client):
    phone = link(client, topics=None)
    assert phone("GET", "/api/phone").json()["push"] is True
    client.patch("/api/settings", json={"settings": {"push_relay_url": ""}})
    assert phone("GET", "/api/phone").json()["push"] is False


def test_the_address_is_encrypted_and_never_given_back(client, tmp_path):
    phone = link(client)
    raw = b"".join(path.read_bytes() for path in tmp_path.glob("sok.db*"))
    assert TOKEN.encode() not in raw
    for path in ("/api/phones", "/api/settings"):
        assert TOKEN not in client.get(path).text
    assert set(client.get("/api/phones").json()["phones"][0]) == {
        "id",
        "name",
        "created",
        "last_seen",
    }
    assert "apple" not in phone("GET", "/api/phone").text
    assert TOKEN not in repr(client.app.state.push._addresses())


def test_the_test_uses_the_last_address(client, relay):
    phone = link(client, topics=[])
    phone("PUT", json=address([], OTHER, "google", "pt"))
    assert phone("POST", "/api/phone/push/test").status_code == 204
    assert relay.received == [
        {"platform": "google", "token": OTHER, "language": "pt", "event": "test"}
    ]


def test_an_address_is_forgotten(client, relay):
    phone = link(client)
    for _ in range(2):
        assert phone("DELETE").status_code == 204
    answer = phone("POST", "/api/phone/push/test")
    assert (answer.status_code, answer.json()["detail"]) == (409, "no_push_address")
    assert stored(client) == [None]
    phone("PUT", json=address())
    phone("DELETE", "/api/phone")
    send(client, {"event": "low_disk"})
    assert stored(client) == [] and relay.received == []


def test_a_phone_linked_again_is_told_once(client, relay):
    link(client)
    link(client)
    send(client, {"event": "low_disk"})
    assert relay.events() == [{"event": "low_disk"}]


@pytest.mark.parametrize(
    "wrong",
    [
        {"platform": "windows"},
        {"token": ""},
        {"token": "with space"},
        {"token": "x" * 2049},
        {"language": ""},
        {"topics": "sorted"},
    ],
)
def test_a_wrong_address(client, wrong):
    phone = link(client, topics=None)
    assert phone("PUT", json={**address(), **wrong}).status_code == 422
    assert stored(client) == [None]


def test_a_topic_of_a_newer_app_is_ignored(client, relay):
    link(client, topics=["holograms", "problems"])
    send(client, {"event": "low_disk"})
    assert relay.events() == [{"event": "low_disk"}]


def test_without_a_relay_nothing_goes(client, relay):
    phone = link(client)
    client.patch("/api/settings", json={"settings": {"push_relay_url": ""}})
    answer = phone("POST", "/api/phone/push/test")
    assert (answer.status_code, answer.json()["detail"]) == (409, "push_off")
    send(client, {"event": "low_disk"}, sorted_files(1))
    assert relay.received == [] and client.waits.asked == []


@pytest.fixture
def new_server(tmp_path, monkeypatch):
    """Start a server that nobody set up, with the real default, and what it
    would send: nothing leaves this computer."""
    monkeypatch.setitem(SERVER_SETTINGS, "push_relay_url", DEFAULT_RELAY)
    sent = []

    async def record(url, body):
        sent.append((url, body["event"]))

    @contextlib.contextmanager
    def start():
        with TestClient(create_app(tmp_path)) as client:
            client.app.state.push._send = record
            client.app.state.push._sleep = client.waits = Waits()
            account = {"username": "william", "password": "correct horse"}
            if client.post("/api/setup", json=account).status_code >= 400:
                client.post("/api/login", json=account)
            yield client

    return start, sent


def relay_of(client):
    return client.get("/api/settings").json()["settings"]["push_relay_url"]


def test_the_relay_of_opale_is_the_default(new_server):
    start, sent = new_server
    with start() as client:
        assert relay_of(client) == "https://push.opalehq.dev"
        phone = link(client)
        assert phone("GET", "/api/phone").json()["push"] is True
        assert phone("POST", "/api/phone/push/test").status_code == 204
    assert sent == [("https://push.opalehq.dev/v1/push", "test")]


def test_nothing_goes_until_a_phone_asks_for_it(new_server):
    start, sent = new_server
    with start() as client:
        events = ({"event": "low_disk"}, sorted_files(1))
        send(client, *events)
        phone = link(client, topics=None)
        row(client, "new", "ambiguous")
        passed(client, set())
        send(client, *events)
        answer = phone("POST", "/api/phone/push/test")
        assert answer.json()["detail"] == "no_push_address"
        end_waits(client)
        assert sent == []
        # The same, once the phone gave its address: it goes.
        phone("PUT", json=address())
        send(client, {"event": "low_disk"})
    assert [event for _url, event in sent] == ["low_disk"]


def test_an_emptied_relay_stays_empty(new_server):
    start, sent = new_server
    with start() as client:
        link(client)
        client.patch("/api/settings", json={"settings": {"push_relay_url": " "}})
        assert relay_of(client) == ""
    with start() as client:
        assert relay_of(client) == ""
        # The phone kept its address: only the relay is missing.
        assert len(client.app.state.push._addresses()) == 1
        send(client, {"event": "low_disk"}, sorted_files(1))
        assert client.waits.asked == []
    assert sent == []


def test_a_wrong_relay_address(client):
    answer = client.patch(
        "/api/settings", json={"settings": {"push_relay_url": "relay.example"}}
    )
    assert answer.status_code == 422


@pytest.mark.parametrize(
    "status, code, wait, given",
    [
        (403, "https_only", None, None),
        (410, "phone_gone", None, None),
        (413, "too_large", None, None),
        (422, "invalid", None, None),
        (429, "too_many", 42, "42"),
        (501, "platform_off", None, None),
        (503, "unavailable", 9, "9"),
    ],
)
def test_the_test_gives_the_code_of_the_relay(client, relay, status, code, wait, given):
    phone = link(client)
    relay.answers = [(status, code, wait)]
    answer = phone("POST", "/api/phone/push/test")
    assert (answer.status_code, answer.json()["detail"]) == (status, code)
    assert answer.headers.get("Retry-After") == given
    assert (stored(client) == [None]) == (code == "phone_gone")


@pytest.mark.parametrize(
    "answer", [(200, None, None), (404, "x", None), (302, None, 0)]
)
def test_what_is_not_a_relay(client, relay, answer):
    phone = link(client)
    relay.answers = [answer]
    got = phone("POST", "/api/phone/push/test")
    assert (got.status_code, got.json()["detail"]) == (503, "unavailable")
    assert len(relay.received) == 1


def test_a_relay_that_does_not_answer(client):
    phone = link(client)
    client.patch(
        "/api/settings", json={"settings": {"push_relay_url": "http://127.0.0.1:1"}}
    )
    answer = phone("POST", "/api/phone/push/test")
    assert (answer.status_code, answer.json()["detail"]) == (503, "unavailable")


# -------------------------------------------------------------- The events


def test_the_files_of_a_minute_go_together(client, relay):
    link(client)
    send(client, sorted_files(1), sorted_files(1), sorted_files(6))
    assert relay.received == [] and client.waits.asked == [60]
    end_waits(client)
    assert relay.events() == [{"event": "sorted", "count": 8, "media": "tv"}]
    send(client, sorted_files(2))
    end_waits(client)
    assert relay.events()[1:] == [{"event": "sorted", "count": 2, "media": "tv"}]


def test_several_types_go_without_media(client, relay):
    link(client)
    send(client, sorted_files(2, "movies"), sorted_files(3, "tv"))
    end_waits(client)
    assert relay.events() == [{"event": "sorted", "count": 5}]


def test_what_the_user_did_is_not_told(client, relay):
    link(client)
    send(
        client,
        sorted_files(3, auto=False),
        {"event": "library_checked", "auto": False, "points": 2},
    )
    assert relay.received == [] and client.waits.asked == []


def test_each_topic_has_its_events(client, relay):
    by_topic = {}
    for number, topic in enumerate(ALL):
        link(client, topics=[topic], token=f"{number}" * 64)
        by_topic[f"{number}" * 64] = topic
    push = client.app.state.push
    send(
        client,
        {"event": "not_enough_space", "media_type": "movies"},
        {"event": "low_disk"},
        {"event": "seedbox_problem"},
        {"event": "library_checked", "auto": True, "points": 0},
        # A copy waits, or was replaced: told by passed() or by sorted.
        {"event": "better_version", "media_type": "tv", "replaced": True},
        {"event": "better_version", "media_type": "tv", "replaced": False},
        sorted_files(1),
    )
    client.portal.call(lambda: call_on_loop(push.no_room, 2))
    send(client, {"event": "seedbox_back"})
    end_waits(client)
    told = {topic: [] for topic in ALL}
    for body in relay.received:
        told[by_topic[body["token"]]].append(body["event"])
    assert set(told.pop("problems")) >= {
        "no_space",
        "low_disk",
        "seedbox_no_room",
        "seedbox_back",
    }
    assert told == {
        "sorted": ["sorted"],
        "to_check": [],
        "library": ["library_checked"],
    }


async def call_on_loop(call, *args):
    return call(*args)


def test_the_downloads_without_room_are_told_once(client, relay):
    link(client)
    room = [
        {"path": f"{name}/a.mkv", "left": 6, "free": 2} for name in ("Dune", "Heat")
    ]
    last = {"date": "2026-12-07T11:00:00+00:00", "error": None, "no_room": room}
    notifier = client.app.state.notifier
    for _ in range(2):
        client.portal.call(call_on_loop, notifier.seedbox_pass, "box.example", last)
        settle(client)
    assert relay.events() == [{"event": "seedbox_no_room", "count": 2}]


# ------------------------------------------------- What waits for the user


def row(client, key, status="ok", verdict=None, **columns):
    """A row of the tables, as an analysis leaves it."""
    copies = None
    files = ["/downloads/a.mkv", "/downloads/b.mkv"]
    if verdict is not None:
        result, reason = verdict
        found = Verdict(result, reason, Quality(), Quality(), "/tv/a.mkv")
        copies = json.dumps(
            {"for": "", "verdicts": [verdict_to_dict(found), verdict_to_dict(None)]}
        )
        columns.setdefault("copies_pending", 1)
    values = {
        "key": key,
        "media_type": "tv",
        "kind": "tv_show",
        "files": json.dumps(files),
        "status": status,
        "copies": copies,
        **columns,
    }
    with client.app.state.db.transaction() as db:
        db.execute(
            f"INSERT OR REPLACE INTO rows ({', '.join(values)})"
            f" VALUES ({', '.join('?' * len(values))})",
            list(values.values()),
        )


def look(client):
    return client.portal.call(call_on_loop, client.app.state.push.waiting)


def passed(client, before):
    client.portal.call(call_on_loop, client.app.state.push.passed, before)
    settle(client)


BETTER_COPY = (BETTER, "resolution")


def test_new_items_are_told_with_all_that_waits(client, relay):
    link(client, topics=["to_check"])
    row(client, "seen", "ambiguous")
    row(client, "copy", verdict=BETTER_COPY)
    before = look(client)
    row(client, "new", "missing")
    row(client, "ready")
    row(client, "left", verdict=(NOT_BETTER, "same"), copies_left=1)
    passed(client, before)
    # The better copy counts, though it was not what called.
    assert relay.events() == [{"event": "to_check", "count": 3}]
    passed(client, look(client))
    assert len(relay.received) == 1


def test_a_better_copy_is_told_on_its_own(client, relay):
    link(client, topics=["to_check"])
    link(client, topics=["sorted", "library", "problems"], token=OTHER)
    row(client, "copy", verdict=BETTER_COPY)
    passed(client, set())
    # The files that wait for the choice, not those of the row.
    assert relay.events() == [{"event": "better_version", "count": 1}]
    assert relay.received[0]["token"] == TOKEN


def test_an_item_that_waits_for_two_answers_is_told_once(client, relay):
    link(client)
    row(client, "both", verdict=BETTER_COPY, folder_pending=1)
    passed(client, set())
    assert relay.events() == [{"event": "to_check", "count": 1}]


def test_only_the_new_better_copies_are_counted(client, relay):
    link(client)
    row(client, "old", verdict=BETTER_COPY)
    before = look(client)
    row(client, "new", verdict=BETTER_COPY)
    passed(client, before)
    assert relay.events() == [{"event": "better_version", "count": 1}]


def test_a_copy_is_told_once_its_sound_is_read(client, relay):
    link(client)
    push = client.app.state.push
    row(client, "album", verdict=("unsure", CHECKING))
    row(client, "other", verdict=("unsure", CHECKING))
    passed(client, set())
    client.portal.call(call_on_loop, push.sound_read)
    settle(client)
    assert relay.received == []
    row(client, "album", verdict=BETTER_COPY)
    for _ in range(2):
        client.portal.call(call_on_loop, push.sound_read)
        settle(client)
    assert relay.events() == [{"event": "better_version", "count": 1}]


def test_what_waits_goes_with_what_was_sorted(client, relay):
    link(client, topics=["sorted", "to_check"], token="1" * 64)
    link(client, topics=["sorted"], token="2" * 64)
    link(client, topics=["to_check"], token="3" * 64)
    send(client, sorted_files(3))
    row(client, "new", "ambiguous")
    passed(client, set())
    assert relay.received == []
    end_waits(client)
    told = dict(zip([body["token"][0] for body in relay.received], relay.events()))
    assert len(relay.received) == 3
    assert told == {
        "1": {"event": "sorted", "count": 3, "media": "tv", "waiting": 1},
        "2": {"event": "sorted", "count": 3, "media": "tv"},
        "3": {"event": "to_check", "count": 1},
    }


def test_an_automatic_pass_from_start_to_end(client, relay, tmp_path):
    """The real analysis and sort: Dune.mkv has two matches."""
    link(client)
    names = ["Dune.2021.1080p.mkv", "Dune.mkv"]
    names += [f"Severance/Season 1/Severance.S01E0{n}.mkv" for n in (1, 2)]
    for name in names:
        path = tmp_path / "downloads" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
    watcher = client.app.state.watcher
    client.portal.call(watcher.check)
    assert client.portal.call(watcher.check) is True
    settle(client)
    end_waits(client)
    assert relay.events() == [{"event": "sorted", "count": 3, "waiting": 1}]


def test_an_analysis_by_hand_is_not_told_later(client, relay, tmp_path):
    link(client)
    (tmp_path / "downloads" / "Dune.mkv").write_text("dune")
    client.post("/api/scans", json={})
    client.portal.call(client.app.state.jobs.wait)
    watcher = client.app.state.watcher
    for _ in range(3):
        client.portal.call(watcher.check)
    settle(client)
    assert client.get("/api/scans/current").json()["counts"]["movies"]["ambiguous"]
    assert relay.received == []


# --------------------------------------------------- A relay that refuses


def test_the_address_is_forgotten_when_the_phone_is_gone(client, relay):
    link(client)
    relay.answers = [(410, "phone_gone", None)]
    send(client, {"event": "low_disk"})
    assert stored(client) == [None]
    send(client, {"event": "low_disk"})
    assert len(relay.received) == 1


def test_an_address_given_meanwhile_is_kept(client):
    phone = link(client)

    async def slow(_url, body):
        # The app gives its new address while the old one is refused.
        assert body["token"] == TOKEN
        push.keep(1, pushing.Address("apple", OTHER, "fr", ALL))
        raise pushing.PushRefused("phone_gone")

    push = client.app.state.push
    push._send = slow
    assert phone("POST", "/api/phone/push/test").status_code == 410
    assert push._addresses()[1][0].token == OTHER


def test_too_many_waits_then_sends_the_latest(client, relay):
    link(client)
    row(client, "a", "ambiguous")
    row(client, "b", "ambiguous")
    relay.answers = [(429, "too_many", 40)]
    passed(client, {"row:a"})
    assert client.waits.asked == [40]
    # More comes, and the user answers one, while the phone waits.
    row(client, "c", "ambiguous")
    passed(client, {"row:a", "row:b"})
    with client.app.state.db.transaction() as db:
        db.execute("DELETE FROM rows WHERE key = 'a'")
    assert len(relay.received) == 1
    end_waits(client)
    assert relay.events()[1:] == [{"event": "to_check", "count": 2}]


def test_the_files_sorted_during_a_wait_are_added(client, relay):
    link(client)
    relay.answers = [(429, "too_many", 40)]
    send(client, sorted_files(2, "movies"))
    end_waits(client)
    send(client, sorted_files(3, "tv"))
    end_waits(client, 60)
    assert len(relay.received) == 1
    end_waits(client, 40)
    assert relay.events()[1:] == [{"event": "sorted", "count": 5}]


def test_unavailable_is_tried_once_more(client, relay):
    link(client)
    relay.answers = [(503, "unavailable", 7), (503, "unavailable", 7)]
    send(client, {"event": "low_disk"})
    assert client.waits.asked == [7]
    end_waits(client)
    assert client.waits.asked == [7]
    assert len(relay.received) == 2
    send(client, {"event": "low_disk"})
    assert len(relay.received) == 3


@pytest.mark.parametrize(
    "refusal",
    [
        (501, "platform_off", None),
        (422, "invalid", None),
        (403, "https_only", None),
    ],
)
def test_other_refusals_are_not_tried_again(client, relay, refusal):
    link(client)
    relay.answers = [refusal]
    send(client, {"event": "low_disk"})
    assert client.waits.asked == [] and len(relay.received) == 1
    assert stored(client) != [None]


def test_no_answer_is_lost(client):
    link(client)
    tries = []

    async def silent(_url, body):
        tries.append(body["event"])
        raise asyncio.TimeoutError

    client.app.state.push._send = silent
    send(client, {"event": "low_disk"})
    assert tries == ["low_disk"] and client.waits.asked == []


def test_the_logs_hold_no_address(client, relay, caplog):
    link(client)
    relay.answers = [(410, "phone_gone", None)]
    with caplog.at_level("DEBUG"):
        send(client, {"event": "low_disk"})
    assert "phone_gone" in caplog.text
    assert TOKEN not in caplog.text


def test_a_failing_relay_does_not_stop_the_other_targets(client):
    sent = []

    async def request(method, url, headers, body):
        sent.append(url)
        return 204

    client.app.state.notifier._request = request
    client.patch(
        "/api/settings",
        json={"notifications": {"webhook_url": "https://hooks.example/sok"}},
    )
    link(client)
    client.patch(
        "/api/settings", json={"settings": {"push_relay_url": "http://127.0.0.1:1"}}
    )
    send(client, sorted_files(1))
    assert sent == ["https://hooks.example/sok"]


def test_the_seconds_to_wait():
    assert [pushing._seconds(v) for v in ("5", "0", None, "soon", "999999")] == [
        5,
        1,
        pushing.RETRY_SECONDS,
        pushing.RETRY_SECONDS,
        pushing.MAX_RETRY_SECONDS,
    ]
