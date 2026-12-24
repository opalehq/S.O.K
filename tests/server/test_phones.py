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
"""The phones linked to S.O.K Server: the code, the access, its limits."""

import asyncio
import json
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from sok.server.api import events as events_api
from sok.server.app import create_app
from sok.server.auth import MAX_FAILURES, WAIT_SECONDS, Accounts, TooManyAttempts
from sok.server.db import MIGRATIONS, Database
from sok.server.phones import (
    APP_API,
    CODE_LENGTH,
    CODE_MINUTES,
    CODE_SIGNS,
    InvalidName,
    Phones,
    UnknownPhone,
    WrongCode,
)

ACCOUNT = {"username": "william", "password": "correct horse"}
# The migrations of S.O.K 1.8.0.
MIGRATIONS_1_8 = 19

# What the app may call: the contract of docs/server/phones.md. Changing or
# removing one of these breaks the apps installed (see APP_API).
OPEN_TO_PHONES = {
    "GET /api/events",
    "POST /api/scans",
    "GET /api/scans/current",
    "POST /api/to-check",
    "GET /api/rows",
    "GET /api/rows/{row_id}",
    "PATCH /api/rows/{row_id}",
    "POST /api/rows/{row_id}/search",
    "POST /api/renames",
    "GET /api/renames/current",
    "GET /api/history",
    "POST /api/history/{operation_id}/undo",
    "GET /api/watch",
    "GET /api/library",
    "GET /api/library/items",
    "GET /api/library/items/{item_id}",
}
# These answer without a session, or check the access themselves.
WITHOUT_LOGIN = {
    "GET /api/health",
    "GET /api/session",
    "POST /api/setup",
    "POST /api/login",
    "POST /api/logout",
    "GET /api/i18n",
    "POST /api/sort-now",
    "POST /api/phone/link",
    "GET /api/phone",
    "DELETE /api/phone",
    "PUT /api/phone/push",
    "DELETE /api/phone/push",
    "POST /api/phone/push/test",
}


class Clock:
    def __init__(self):
        self.now = 1_700_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def phones(tmp_path, clock):
    db = Database(tmp_path / "sok.db")
    yield Phones(db, clock)
    db.close()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post("/api/setup", json=ACCOUNT)
        yield client


def linked(client, name="iPhone"):
    """Link a phone through the API: its answer."""
    code = client.post("/api/phones/code").json()["code"]
    answer = client.post("/api/phone/link", json={"code": code, "name": name})
    assert answer.status_code == 201
    return answer.json()


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def phone(client):
    """Calls the API as a phone does: its token, no cookie."""
    token = linked(client)["token"]
    cookies = dict(client.cookies)
    client.cookies.clear()

    def call(method, path, **more):
        return client.request(method, path, headers=bearer(token), **more)

    call.token = token
    call.cookies = cookies
    return call


# ---------------------------------------------------------------- The code


def test_a_code_links_one_phone(phones):
    made = phones.make_code()
    assert len(made["code"]) == CODE_LENGTH and set(made["code"]) <= set(CODE_SIGNS)
    assert made["seconds"] == CODE_MINUTES * 60
    phone = phones.link(made["code"], "  iPhone  de\tWilliam ")
    assert phone["name"] == "iPhone de William"
    assert phones.of(phone["token"])["id"] == phone["id"]
    with pytest.raises(WrongCode):
        phones.link(made["code"], "Another")
    assert len(phones.all()) == 1


def test_a_code_typed_by_hand(phones):
    code = phones.make_code()["code"]
    assert phones.link(f" {code[:4].lower()}-{code[4:]} ", "Pixel")


def test_a_code_expires(phones, clock):
    code = phones.make_code()["code"]
    clock.now += CODE_MINUTES * 60
    with pytest.raises(WrongCode):
        phones.link(code, "iPhone")


def test_a_new_code_replaces_the_one_before(phones):
    old, new = phones.make_code()["code"], phones.make_code()["code"]
    with pytest.raises(WrongCode):
        phones.link(old, "iPhone")
    assert phones.link(new, "iPhone")


def test_a_code_is_forgotten_when_its_screen_closes(phones):
    code = phones.make_code()["code"]
    phones.forget_code()
    with pytest.raises(WrongCode):
        phones.link(code, "iPhone")


def test_wrong_codes_wait(phones, clock):
    code = phones.make_code()["code"]
    for _ in range(MAX_FAILURES):
        with pytest.raises(WrongCode):
            phones.link("WRONGONE", "iPhone")
    with pytest.raises(TooManyAttempts) as wait:
        phones.link(code, "iPhone")
    assert 0 < wait.value.retry_after <= WAIT_SECONDS + 1
    clock.now += WAIT_SECONDS
    assert phones.link(code, "iPhone")


@pytest.mark.parametrize("name", ["", "  ", "x" * 61, "a\x00b"])
def test_an_invalid_name_does_not_use_the_code(phones, name):
    code = phones.make_code()["code"]
    with pytest.raises(InvalidName):
        phones.link(code, name)
    assert phones.link(code, "iPhone")


def test_wrong_codes_never_block_the_login(client):
    for _ in range(MAX_FAILURES):
        answer = client.post("/api/phone/link", json={"code": "WRONG", "name": "x"})
        assert (answer.status_code, answer.json()["detail"]) == (401, "wrong_code")
    answer = client.post("/api/phone/link", json={"code": "WRONG", "name": "x"})
    assert (answer.status_code, answer.json()["detail"]) == (429, "too_many_attempts")
    assert int(answer.headers["Retry-After"]) > 0
    assert client.post("/api/login", json=ACCOUNT).status_code == 200


# -------------------------------------------------------------- The access


def test_the_database_holds_no_token(phones, tmp_path):
    token = phones.link(phones.make_code()["code"], "iPhone")["token"]
    raw = b"".join(path.read_bytes() for path in tmp_path.glob("sok.db*"))
    assert token.encode() not in raw


def test_an_access_has_no_end_date(phones, clock):
    token = phones.link(phones.make_code()["code"], "iPhone")["token"]
    clock.now += 400 * 24 * 3600
    seen = phones.of(token)
    assert seen["last_seen"] > seen["created"]
    assert phones.all()[0]["last_seen"] == seen["last_seen"]


def test_a_phone_removed_is_out(phones):
    first = phones.link(phones.make_code()["code"], "One")
    second = phones.link(phones.make_code()["code"], "Two")
    phones.remove(first["id"])
    assert phones.of(first["token"]) is None
    assert phones.of(second["token"])
    with pytest.raises(UnknownPhone):
        phones.remove(first["id"])


def test_the_app_reads_the_server_before_and_after_the_link(client):
    health = client.get("/api/health").json()
    assert health["app_api"] == APP_API
    link = linked(client, "iPhone de démo")
    about = client.get("/api/phone", headers=bearer(link["token"])).json()
    assert about == {key: value for key, value in link.items() if key != "token"}
    assert about["name"] == "iPhone de démo"
    assert about["version"] == health["version"]
    assert set(about) == {
        "name",
        "linked",
        "version",
        "app_api",
        "language",
        "file_mode",
        "push",
    }


def test_the_phone_forgets_the_server(client, phone):
    assert phone("DELETE", "/api/phone").status_code == 204
    answer = phone("GET", "/api/scans/current")
    assert (answer.status_code, answer.json()["detail"]) == (401, "unknown_phone")
    client.cookies.update(phone.cookies)
    assert client.get("/api/phones").json() == {"phones": []}


def test_the_settings_list_rename_and_remove(client):
    token = linked(client)["token"]
    (listed,) = client.get("/api/phones").json()["phones"]
    assert set(listed) == {"id", "name", "created", "last_seen"}
    path = f"/api/phones/{listed['id']}"
    renamed = client.patch(path, json={"name": "Phone of the living room"}).json()
    assert renamed["phones"][0]["name"] == "Phone of the living room"
    assert client.patch(path, json={"name": " "}).json()["detail"] == "invalid_name"
    assert client.delete(path).json() == {"phones": []}
    assert client.delete(path).status_code == 404
    assert client.patch(path, json={"name": "x"}).status_code == 404
    assert client.get("/api/phone", headers=bearer(token)).status_code == 401


# -------------------------------------------------------------- Its limits


def routes(app):
    found = []
    for route in app.routes:
        # FastAPI keeps an included router whole, older versions copied its routes.
        router = getattr(route, "original_router", None)
        found += router.routes if router else [route]
    for route in found:
        if isinstance(route, APIRoute) and route.path.startswith("/api/"):
            for method in route.methods:
                yield f"{method} {route.path}", route


def test_every_route_says_whether_phones_may_call_it(client):
    """The list of the contract is the one of the code, and a new route is
    closed to phones until it is marked."""
    marked = {
        name
        for name, route in routes(client.app)
        if getattr(route.endpoint, "for_phones", False)
    }
    assert marked == OPEN_TO_PHONES


def test_a_phone_is_refused_everywhere_else(client, phone):
    refused = 0
    for name, _route in routes(client.app):
        if name in OPEN_TO_PHONES | WITHOUT_LOGIN:
            continue
        method, path = name.split(" ")
        answer = phone(method, path.replace("{", "").replace("}", ""))
        assert (answer.status_code, answer.json()["detail"]) == (
            403,
            "not_for_phones",
        ), name
        refused += 1
    assert refused > 30


def test_a_phone_reads_its_screens(client, phone):
    for path in (
        "/api/scans/current",
        "/api/rows?type=movies",
        "/api/renames/current",
        "/api/history",
        "/api/watch",
        "/api/library",
        "/api/library/items?media_type=movies",
    ):
        assert phone("GET", path).status_code == 200, path
        assert client.get(path).status_code == 401, path


def test_the_bearer_of_a_proxy_is_not_a_phone(client):
    foreign = {"Authorization": "Bearer eyJhbGciOi"}
    assert client.get("/api/phones", headers=foreign).status_code == 200
    client.cookies.clear()
    answer = client.get("/api/phones", headers=foreign)
    assert answer.json()["detail"] == "not_logged_in"


def test_without_login_a_phone_removed_is_out_too(client, monkeypatch):
    monkeypatch.setenv("SOK_AUTH", "none")
    client.cookies.clear()
    token = linked(client)["token"]
    assert client.get("/api/watch", headers=bearer(token)).status_code == 200
    assert client.get("/api/phones", headers=bearer(token)).status_code == 403
    client.delete("/api/phone", headers=bearer(token))
    assert client.get("/api/watch", headers=bearer(token)).status_code == 401
    assert client.get("/api/watch").status_code == 200


# --------------------------------------------------------- The live events


def listen(client, token=None):
    """The stream of GET /api/events, read without a network."""

    async def connected():
        return False

    headers = bearer(token) if token else {}
    request = SimpleNamespace(
        app=client.app,
        headers={key.lower(): value for key, value in headers.items()},
        is_disconnected=connected,
    )
    return request


def types(messages):
    return [json.loads(text.split("data: ")[1])["type"] for text in messages]


def test_the_live_events_of_a_phone_end_when_it_is_removed(client):
    token = linked(client)["token"]

    async def run():
        stream = (await events_api.events(listen(client, token))).body_iterator
        bus = client.app.state.events
        got = [await anext(stream)]
        reading = asyncio.ensure_future(anext(stream))
        await asyncio.sleep(0)
        for name in ("seedbox", "subtitles", "phones", "watch"):
            bus.publish({"type": name})
        got.append(await reading)
        client.app.state.phones.remove(client.app.state.phones.all()[0]["id"])
        bus.publish({"type": "phones", "phones": []})
        bus.publish({"type": "watch"})
        with pytest.raises(StopAsyncIteration):
            await anext(stream)
        assert bus.listeners == 0
        return got

    assert types(asyncio.run(run())) == ["scan", "watch"]


def test_the_browser_still_gets_every_event(client):
    async def run():
        stream = (await events_api.events(listen(client))).body_iterator
        got = [await anext(stream) for _ in range(3)]
        await stream.aclose()
        return got

    assert types(asyncio.run(run())) == ["scan", "seedbox", "subtitles"]


# ------------------------------------------------- The password, the update


def test_a_password_reset_removes_the_phones(tmp_path, monkeypatch):
    db = Database(tmp_path / "sok.db")
    accounts, phones = Accounts(db), Phones(db)
    accounts.create(**ACCOUNT)
    token = phones.link(phones.make_code()["code"], "iPhone")["token"]
    monkeypatch.setenv("SOK_RESET_PASSWORD", "1")
    monkeypatch.setenv("SOK_PASSWORD", "another horse")
    assert accounts.reset_from_env()
    assert phones.of(token) is None and phones.all() == []
    db.close()


def test_the_database_of_1_8_0_takes_the_phones(tmp_path):
    path = tmp_path / "sok.db"
    old = sqlite3.connect(path)
    for script in MIGRATIONS[:MIGRATIONS_1_8]:
        old.executescript(script)
    old.execute(f"PRAGMA user_version = {MIGRATIONS_1_8}")
    old.execute("INSERT INTO account VALUES (1, 'william', 'hash', '2026-12-23')")
    old.execute("INSERT INTO options (key, value) VALUES ('sort_key', '{}')")
    old.commit()
    old.close()

    db = Database(path)
    assert db.version == len(MIGRATIONS) and not db.created
    assert Accounts(db).username() == "william"
    with db.transaction() as rows:
        assert rows.execute("SELECT count(*) FROM options").fetchone()[0] == 1
    phones = Phones(db)
    assert phones.of(phones.link(phones.make_code()["code"], "iPhone")["token"])
    db.close()


def test_a_wrong_token_is_refused(client):
    client.cookies.clear()
    for token in ("sokp_wrong", "sokp_"):
        answer = client.get("/api/phone", headers=bearer(token))
        assert (answer.status_code, answer.json()["detail"]) == (401, "unknown_phone")
    assert client.get("/api/phone").status_code == 401
