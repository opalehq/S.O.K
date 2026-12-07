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
"""The events of the notifications, how each target chose to get them, the
queue (quiet hours, hourly, daily summary) and what is told once."""

import json
import threading
import time
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from sok.server.app import create_app

DISCORD = "https://discord.com/api/webhooks/1/abc"
WEBHOOK = "https://hooks.example/sok"


@pytest.fixture(autouse=True)
def no_script(monkeypatch):
    monkeypatch.delenv("SOK_AFTER_RENAME", raising=False)


@pytest.fixture
def client(tmp_path):
    (tmp_path / "movies").mkdir()
    with TestClient(create_app(tmp_path)) as client:
        client.post(
            "/api/setup", json={"username": "william", "password": "correct horse"}
        )
        client.patch(
            "/api/settings",
            json={
                "settings": {"language": "en"},
                "folders": {"movies": [str(tmp_path / "movies")]},
                "notifications": {"discord_url": DISCORD, "webhook_url": WEBHOOK},
            },
        )
        yield client


@pytest.fixture
def sent(client):
    """What the notifier sent, by host: discord.com or hooks.example."""
    calls = []

    async def request(method, url, headers, body):
        calls.append((url.split("/")[2], body))
        return 204

    client.app.state.notifier._request = request
    return calls


def at(client, hour, minute=0, day=7):
    """Set the clock of the notifier (local time)."""
    client.app.state.notifier._now = lambda: datetime(
        2026, 12, day, hour, minute
    ).astimezone()


def prefs(client, **targets):
    answer = client.patch("/api/settings", json={"notify_prefs": targets})
    assert answer.status_code == 200, answer.json()
    return answer.json()["notify_prefs"]


def send(client, event):
    return client.portal.call(client.app.state.notifier.send, event)


def flush(client):
    client.portal.call(client.app.state.notifier.flush)


def lines(body):
    """A Discord message as lines: the embed (title, description, fields),
    or the text of a short one."""
    if "embeds" in body:
        embed = body["embeds"][0]
        return [
            embed["title"],
            *embed["description"].splitlines(),
            *[f"{f['name']}: {f['value']}" for f in embed["fields"]],
        ]
    return body["content"].splitlines()


def wait_for(calls, count):
    for _ in range(200):
        if len(calls) >= count:
            return
        time.sleep(0.02)
    raise AssertionError(f"{len(calls)} sent, not {count}")


CHECKED = {"event": "library_checked", "points": 4, "kinds": {}, "seconds": 60}
RENAMED = {"event": "renamed", "media_type": "movies", "renamed": 1, "files": []}
NO_ROOM = {
    "event": "not_enough_space",
    "media_type": "movies",
    "destination": "/data/movies",
    "needed": 16_000_000_000,
    "free": 12_000_000_000,
    "margin": 1_000_000_000,
}


def test_the_first_choices_of_each_target(client):
    shown = client.get("/api/settings").json()["notify_prefs"]

    assert shown["discord"]["events"] == [
        "renamed",
        "blocked",
        "seedbox",
        "library_checked",
        "better_version",
        "low_disk",
    ]
    # The readers of the webhook and of the script expect a rename or a
    # problem of the sorting: the new events wait to be chosen.
    assert shown["webhook"]["events"] == ["renamed", "blocked"]
    assert shown["script"]["events"] == ["renamed", "blocked"]
    assert shown["jellyfin"]["events"] == ["renamed"]
    assert shown["discord"]["delivery"] == "now"
    assert shown["discord"]["detail"] == "long"


def test_a_change_keeps_the_other_fields(client):
    prefs(client, discord={"delivery": "daily", "daily_at": "21:30"})

    shown = prefs(client, discord={"quiet": True})

    assert shown["discord"]["delivery"] == "daily"
    assert shown["discord"]["daily_at"] == "21:30"
    assert shown["discord"]["quiet"] is True


@pytest.mark.parametrize(
    "change",
    [
        {"discord": {"delivery": "weekly"}},
        {"discord": {"daily_at": "25:00"}},
        {"discord": {"events": ["renamed", "coffee"]}},
        {"discord": {"media": ["films"]}},
        {"discord": {"colour": "red"}},
        {"slack": {"detail": "long"}},
        {"webhook": {"mention": "@here"}},
        {"jellyfin": {"events": ["renamed", "low_disk"]}},
    ],
)
def test_wrong_choices(client, change):
    answer = client.patch("/api/settings", json={"notify_prefs": change})

    assert answer.status_code == 422
    assert answer.json()["detail"]["code"] in ("invalid_value", "unknown_setting")


def test_each_target_gets_the_events_it_chose(client, sent):
    at(client, 12)

    send(client, CHECKED)

    assert [host for host, _ in sent] == ["discord.com"]


def test_the_media_types_of_a_target(client, sent):
    at(client, 12)
    prefs(client, discord={"media": ["tv"]})

    send(client, RENAMED)

    assert [host for host, _ in sent] == ["hooks.example"]


def test_quiet_hours_hold_all_but_the_problems(client, sent):
    prefs(client, discord={"quiet": True}, webhook={"quiet": True})
    at(client, 23, 30)

    send(client, CHECKED)
    send(client, NO_ROOM)

    # The problem goes at once; the check waits for the morning.
    assert [(host, body.get("event")) for host, body in sent] == [
        ("discord.com", None),
        ("hooks.example", "not_enough_space"),
    ]
    flush(client)
    assert len(sent) == 2
    at(client, 8, 1, day=8)
    flush(client)
    # Alone, it goes as itself.
    assert sent[2][0] == "discord.com"
    assert lines(sent[2][1]) == ["Library checked", "Points to look at: 4"]
    flush(client)
    assert len(sent) == 3


def test_the_daily_summary(client, sent):
    prefs(client, webhook={"delivery": "daily", "daily_at": "20:00"})
    at(client, 9)
    send(client, RENAMED)
    at(client, 14)
    send(client, {**RENAMED, "media_type": "tv"})
    assert [host for host, _ in sent] == ["discord.com", "discord.com"]

    at(client, 19, 59)
    flush(client)
    assert len(sent) == 2
    at(client, 20, 1)
    flush(client)

    host, summary = sent[2]
    assert host == "hooks.example"
    assert summary["event"] == "summary"
    assert summary["period"] == "day"
    assert [e["media_type"] for e in summary["events"]] == ["movies", "tv"]


def test_the_hourly_summary_of_discord(client, sent):
    prefs(client, discord={"delivery": "hourly"})
    at(client, 10, 10)
    send(client, RENAMED)
    send(client, CHECKED)
    sent.clear()

    at(client, 10, 50)
    flush(client)
    assert sent == []
    at(client, 11, 0)
    flush(client)

    assert lines(sent[0][1]) == [
        "This hour on S.O.K",
        "Events: 2",
        "• Files sorted automatically: 1 · Movies",
        "• Library checked · Points to look at: 4",
        "Sorted: 1",
    ]


def test_short_messages_and_the_mention(client, sent):
    prefs(client, discord={"detail": "short", "mention": "@here"})
    at(client, 12)

    send(client, NO_ROOM)
    send(client, {**RENAMED, "files": [{"from": "/d/a.mkv", "to": "/m/A.mkv"}]})

    assert sent[0][1] == {
        "content": "@here **Automatic sorting blocked** · Not enough room on"
        " /data/movies."
    }
    assert sent[2][1] == {"content": "**Files sorted automatically: 1** · Movies"}


def test_the_links_need_the_address_of_the_server(client, sent):
    at(client, 12)
    send(client, CHECKED)
    assert "http" not in json.dumps(sent[0][1])

    answer = client.patch(
        "/api/settings", json={"settings": {"public_url": "https://sok.example/"}}
    )
    assert answer.json()["settings"]["public_url"] == "https://sok.example"
    send(client, CHECKED)

    assert lines(sent[1][1])[2] == "[See the points](https://sok.example/library)"
    assert sent[1][1]["embeds"][0]["url"] == "https://sok.example/library"
    wrong = client.patch("/api/settings", json={"settings": {"public_url": "sok"}})
    assert wrong.status_code == 422


def test_the_seedbox_is_told_once_per_problem(client, sent):
    notifier = client.app.state.notifier
    at(client, 12)
    up = {"date": "2026-12-07T11:00:00+00:00", "error": None, "no_room": []}
    down = {**up, "date": "2026-12-07T11:20:00+00:00", "error": "unreachable"}

    def run_pass(last):
        client.portal.call(_run_pass, notifier, last)

    run_pass(up)
    run_pass(down)
    run_pass({**down, "date": "2026-12-07T11:25:00+00:00"})
    run_pass({**up, "date": "2026-12-07T11:45:00+00:00"})
    wait_for(sent, 2)
    time.sleep(0.1)

    # Only Discord: the webhook did not choose the seedbox.
    assert [host for host, _ in sent] == ["discord.com", "discord.com"]
    assert [lines(body)[:2] for _, body in sent] == [
        [
            "Seedbox stopped",
            "Nothing answers at box.example. S.O.K tries again and tells you"
            " when it is back.",
        ],
        ["Seedbox back", "box.example answers again after 25 min."],
    ]
    # A problem is in the color of caution, the rest in the accent.
    assert [body["embeds"][0]["color"] for _, body in sent] == [0xFFB86C, 0xFB6048]


def test_an_item_without_room_is_told_once(client, sent):
    notifier = client.app.state.notifier
    at(client, 12)
    room = [
        {"path": "Dune/a.mkv", "left": 6_000_000_000, "free": 2_000_000_000},
        {"path": "Dune/b.mkv", "left": 4_000_000_000, "free": 2_000_000_000},
    ]
    last = {"date": "2026-12-07T11:00:00+00:00", "error": None, "no_room": room}

    client.portal.call(_run_pass, notifier, last)
    client.portal.call(_run_pass, notifier, last)
    wait_for(sent, 1)
    time.sleep(0.1)

    assert len(sent) == 1
    assert lines(sent[0][1]) == [
        "Seedbox: not enough room",
        "Dune waits for room on the server.",
        "Needed: 10.0 GB",
        "Free: 2.0 GB",
    ]


async def _run_pass(notifier, last):
    notifier.seedbox_pass("box.example", last)


def test_a_low_disk_is_told_once(client, sent):
    at(client, 12)
    client.patch("/api/settings", json={"settings": {"low_disk_gb": 100_000}})
    notifier = client.app.state.notifier

    client.portal.call(notifier.check_disks)
    client.portal.call(notifier.check_disks)

    assert len(sent) == 1
    assert lines(sent[0][1])[0] == "Disk almost full"
    client.patch("/api/settings", json={"settings": {"low_disk_gb": 0}})
    client.portal.call(notifier.check_disks)
    assert len(sent) == 1


def test_a_better_version_found_in_a_thread(client, sent):
    at(client, 12)
    on_better = client.app.state.searcher.on_better

    poster = "https://image.tmdb.org/t/p/w500/dune.jpg"
    thread = threading.Thread(
        target=on_better, args=("movies", ["Dune (2021)"], [poster])
    )
    thread.start()
    thread.join()
    wait_for(sent, 1)

    assert lines(sent[0][1]) == [
        "Better versions to choose: 1",
        "They wait for Replace in Movies.",
        "• Dune (2021)",
    ]
    assert sent[0][1]["embeds"][0]["thumbnail"] == {"url": poster}


def test_the_end_of_a_library_check(client, sent):
    at(client, 12)
    kinds = ("duplicate", "suspect_flac", "duplicate")
    findings = [SimpleNamespace(kind=k) for k in kinds]
    report = SimpleNamespace(findings=findings)

    client.portal.call(_checked, client.app.state.notifier, report)
    wait_for(sent, 1)

    assert lines(sent[0][1]) == [
        "Library checked",
        "Points to look at: 3",
        "Duplicates: 2",
        "Suspect FLAC: 1",
    ]


async def _checked(notifier, report):
    notifier.library_checked(report, "2026-12-07T10:00:00+00:00", False)
