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
"""The services of the notifications beyond Discord: ntfy, Gotify, Telegram,
e-mail and Apprise, each at its best (server/notify_render.py)."""

import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from sok.server.app import create_app

POSTER = "https://image.tmdb.org/t/p/w500/dune.jpg"
BETTER = {
    "event": "better_version",
    "media_type": "movies",
    "replaced": False,
    "names": ["Dune (2021)"],
    "posters": [POSTER],
}
NO_ROOM = {
    "event": "not_enough_space",
    "media_type": "movies",
    "destination": "/data/movies",
    "needed": 16_000_000_000,
    "free": 12_000_000_000,
    "margin": 1_000_000_000,
}


@pytest.fixture(autouse=True)
def no_script(monkeypatch):
    monkeypatch.delenv("SOK_AFTER_RENAME", raising=False)


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post(
            "/api/setup", json={"username": "william", "password": "correct horse"}
        )
        client.patch(
            "/api/settings",
            json={"settings": {"language": "en", "public_url": "https://sok.example"}},
        )
        notifier = client.app.state.notifier
        notifier._now = lambda: datetime(2026, 12, 7, 12).astimezone()
        yield client


@pytest.fixture
def calls(client):
    """The HTTP requests of the notifier; a host in `refuse` answers 400."""
    sent = Calls()

    async def request(method, url, headers, body):
        sent.append({"method": method, "url": url, "headers": headers, "body": body})
        return 400 if any(part in url for part in sent.refuse) else 200

    client.app.state.notifier._request = request
    return sent


class Calls(list):
    refuse: tuple = ()


def notify(client, **fields):
    answer = client.patch("/api/settings", json={"notifications": fields})
    assert answer.status_code == 200, answer.json()
    return answer.json()["notifications"]


def send(client, event):
    return client.portal.call(client.app.state.notifier.send, event)


def test_the_new_targets_never_send_their_secrets_back(client):
    shown = notify(
        client,
        ntfy_topic="sok-william-7f3k",
        ntfy_token="tk_secret",
        gotify_url="https://gotify.example/",
        gotify_token="gotify-secret",
        telegram_token="123:bot-secret",
        telegram_chat="-100200300",
        smtp_host="smtp.example",
        smtp_security="starttls",
        smtp_user="me@example.org",
        smtp_password="mail-secret",
        smtp_to="me@example.org",
        apprise_url="pover://user@token",
    )

    assert shown["ntfy"] == {
        "url": "",
        "topic": "sok-william-7f3k",
        "priority": "high",
        "token_set": True,
        "set": True,
    }
    assert shown["gotify"] == {"url": "https://gotify.example", "set": True}
    assert shown["telegram"] == {"chat": "-100200300", "token_set": True, "set": True}
    assert shown["email"]["set"] is True
    assert shown["email"]["password_set"] is True
    assert shown["apprise"] == {"set": True}
    text = json.dumps(client.get("/api/settings").json())
    for secret in ("tk_secret", "gotify-secret", "bot-secret", "mail-secret", "pover"):
        assert secret not in text


@pytest.mark.parametrize(
    "fields",
    [
        {"smtp_port": "smtp"},
        {"smtp_security": "tls"},
        {"smtp_to": "william"},
        {"telegram_chat": "my chat"},
        {"ntfy_priority": "low"},
        {"apprise_url": "pushover"},
        {"gotify_url": "gotify.example"},
    ],
)
def test_wrong_fields_of_the_new_targets(client, fields):
    answer = client.patch("/api/settings", json={"notifications": fields})

    assert answer.status_code == 422


def test_ntfy_gets_the_poster_the_link_and_its_priority(client, calls):
    notify(client, ntfy_topic="sok-william", ntfy_token="tk_1")

    send(client, BETTER)
    send(client, NO_ROOM)

    better, problem = (c for c in calls if "ntfy.sh" in c["url"])
    assert better["url"] == "https://ntfy.sh"
    assert better["headers"] == {"Authorization": "Bearer tk_1"}
    assert better["body"]["topic"] == "sok-william"
    assert better["body"]["title"] == "Better versions to choose: 1"
    assert better["body"]["attach"] == POSTER
    assert better["body"]["click"] == "https://sok.example/movies"
    assert better["body"]["actions"] == [
        {"action": "view", "label": "Open Movies", "url": "https://sok.example/movies"}
    ]
    assert better["body"]["priority"] == 3
    assert problem["body"]["priority"] == 4
    assert problem["body"]["tags"] == ["warning"]


def test_gotify_shows_markdown_and_a_big_picture(client, calls):
    notify(client, gotify_url="https://gotify.example", gotify_token="g-1")

    send(client, BETTER)

    (call,) = calls
    assert call["url"] == "https://gotify.example/message"
    assert call["headers"] == {"X-Gotify-Key": "g-1"}
    extras = call["body"]["extras"]
    assert extras["client::display"] == {"contentType": "text/markdown"}
    assert extras["client::notification"]["bigImageUrl"] == POSTER
    assert "[Open Movies](https://sok.example/movies)" in call["body"]["message"]


def test_telegram_sends_a_photo_with_a_link_button(client, calls):
    notify(client, telegram_token="123:abc", telegram_chat="42")

    send(client, BETTER)

    (call,) = calls
    assert call["url"] == "https://api.telegram.org/bot123:abc/sendPhoto"
    body = call["body"]
    assert body["photo"] == POSTER
    assert body["parse_mode"] == "HTML"
    assert body["caption"].startswith("<b>Better versions to choose: 1</b>\n")
    assert body["reply_markup"] == {
        "inline_keyboard": [
            [{"text": "Open Movies", "url": "https://sok.example/movies"}]
        ]
    }


def test_telegram_falls_back_to_the_text_alone(client, calls):
    notify(client, telegram_token="123:abc", telegram_chat="42")
    calls.refuse = ("sendPhoto",)

    results = send(client, BETTER)

    assert results["telegram"] is None
    assert calls[1]["url"].endswith("/sendMessage")
    assert "reply_markup" not in calls[1]["body"]
    assert calls[1]["body"]["text"].startswith("<b>Better versions to choose: 1</b>")


def test_an_email_is_a_page_and_its_text(client):
    mails = []
    client.app.state.notifier._mail = mails.append
    notify(
        client,
        smtp_host="smtp.example",
        smtp_security="starttls",
        smtp_user="me@example.org",
        smtp_password="secret",
        smtp_to="me@example.org, you@example.org",
    )

    results = send(client, BETTER)

    assert results == {"email": None}
    (mail,) = mails
    assert (mail.host, mail.port, mail.security) == ("smtp.example", 587, "starttls")
    assert mail.sender == "me@example.org"
    assert mail.receivers == ["me@example.org", "you@example.org"]
    assert mail.subject == "Better versions to choose: 1"
    assert f'<img src="{POSTER}"' in mail.page
    assert 'href="https://sok.example/movies"' in mail.page
    assert "Open Movies: https://sok.example/movies" in mail.text


@pytest.mark.parametrize(("language", "colon"), [("fr", " : "), ("en", ": ")])
def test_the_colon_of_a_line_follows_the_language(client, calls, language, colon):
    """French puts a space before the colon, in the text and in the e-mail."""
    client.patch("/api/settings", json={"settings": {"language": language}})
    mails = []
    client.app.state.notifier._mail = mails.append
    # Telegram refuses the message with its button: the text alone follows.
    calls.refuse = ("sendMessage",)
    notify(
        client,
        ntfy_topic="t",
        telegram_token="1:a",
        telegram_chat="42",
        smtp_host="smtp.example",
        smtp_to="me@example.org",
    )
    msg = client.app.state.notifier.message(NO_ROOM)
    label, value = msg.fields[0]
    line = f"{label}{colon}{value}"

    send(client, NO_ROOM)

    texts = [str(c["body"].get("message") or c["body"].get("text")) for c in calls]
    assert len(texts) == 3 and all(line in text for text in texts)
    assert line in mails[0].text
    assert f"{msg.link_label}{colon}https://sok.example" in mails[0].text


def test_apprise_gets_markdown_and_the_poster(client):
    sent = []

    def apprise(url, title, body, problem, poster):
        sent.append((url, title, body, problem, poster))
        return url.startswith("pover")

    client.app.state.notifier._apprise = apprise
    notify(client, apprise_url="pover://user@token")

    assert send(client, BETTER) == {"apprise": None}
    url, title, body, problem, poster = sent[0]
    assert (url, title, problem, poster) == (
        "pover://user@token",
        "Better versions to choose: 1",
        False,
        POSTER,
    )
    assert "• Dune (2021)" in body
    notify(client, apprise_url="matrix://room")
    assert send(client, NO_ROOM) == {"apprise": "Apprise could not send it"}
    assert sent[1][3] is True


def test_short_keeps_one_line_everywhere(client, calls):
    notify(client, ntfy_topic="t", telegram_token="1:a", telegram_chat="42")
    client.patch(
        "/api/settings",
        json={
            "notify_prefs": {
                "ntfy": {"detail": "short"},
                "telegram": {"detail": "short"},
            }
        },
    )

    send(client, BETTER)

    ntfy, telegram = calls
    assert ntfy["body"]["message"] == "They wait for Replace in Movies."
    assert "attach" not in ntfy["body"] and "actions" not in ntfy["body"]
    assert telegram["url"].endswith("/sendMessage")
    assert telegram["body"]["text"] == (
        "<b>Better versions to choose: 1</b> · They wait for Replace in Movies."
    )


def test_find_the_telegram_chat(client):
    async def get_json(url):
        assert url == "https://api.telegram.org/bot123:abc/getUpdates"
        return 200, {
            "ok": True,
            "result": [
                {"message": {"chat": {"id": 42, "first_name": "William"}}},
                {"message": {"chat": {"id": -100, "title": "Home lab"}}},
                {"message": {"chat": {"id": 42, "first_name": "William"}}},
            ],
        }

    client.app.state.notifier._get_json = get_json

    answer = client.post("/api/settings/telegram-chats", json={"token": "123:abc"})

    assert answer.json() == {
        "chats": [
            {"id": "42", "title": "William"},
            {"id": "-100", "title": "Home lab"},
        ],
        "error": None,
    }
    none = client.post("/api/settings/telegram-chats", json={})
    assert none.json() == {"chats": [], "error": "not_set"}


def test_testing_a_new_target(client, calls):
    notify(client, ntfy_topic="sok-test")

    answer = client.post("/api/settings/test-notification", json={"target": "ntfy"})

    assert answer.json() == {"ok": True, "error": None}
    assert calls[0]["body"]["message"] == "S.O.K Server: the notifications work."
    unset = client.post("/api/settings/test-notification", json={"target": "gotify"})
    assert unset.json() == {"ok": False, "error": "not_set"}


@pytest.mark.parametrize(
    ("language", "sizes"),
    [
        ("en", ["16 GB", "12.4 GB", "0 GB"]),
        ("fr", ["16 Go", "12,4 Go", "0 Go"]),
        ("de", ["16 GB", "12,4 GB", "0 GB"]),
        ("ru", ["16 ГБ", "12,4 ГБ", "0 ГБ"]),
    ],
)
def test_the_sizes_follow_the_language(client, language, sizes):
    client.patch("/api/settings", json={"settings": {"language": language}})
    event = {**NO_ROOM, "free": 12_400_000_000, "margin": 0}

    msg = client.app.state.notifier.message(event)

    assert [value for _, value in msg.fields[1:]] == sizes
