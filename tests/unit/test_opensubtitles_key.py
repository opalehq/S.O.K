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
"""The OpenSubtitles key and the account go to that service only."""

import asyncio
import logging

import pytest
from aiohttp import web

from sok.apis.video.opensubtitles_api import OpenSubtitlesApi
from sok.core.exceptions import APIConnectionError, APIError

KEY = "the-key-of-sok"


async def _serve(answer):
    """A local server: its runner and its address."""
    app = web.Application()
    app.router.add_route("*", "/{path:.*}", answer)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    return runner, f"http://127.0.0.1:{runner.addresses[0][1]}/"


def _redirected(call, status, same_site=False):
    """What another site receives when the service redirects a call."""
    received = []

    async def run():
        async def elsewhere(request):
            received.append((dict(request.headers), await request.text()))
            return web.json_response({"data": [], "token": "t"})

        async def service(request):
            if request.path == "/moved":
                return await elsewhere(request)
            to = "/moved" if same_site else other
            return web.Response(status=status, headers={"Location": to})

        away, other = await _serve(elsewhere)
        home, address = await _serve(service)
        api = OpenSubtitlesApi(KEY)
        api.base_url, api.token = address, "the-token"
        try:
            return await call(api)
        finally:
            await api.close()
            await home.cleanup()
            await away.cleanup()

    return run, received


@pytest.mark.parametrize("status", [301, 302, 307, 308])
@pytest.mark.parametrize(
    "call",
    [
        lambda api: api.find_subtitles(["fr"], tmdb_id="1"),
        lambda api: api.login("william", "the-password"),
        lambda api: api.download(1),
    ],
    ids=["search", "login", "download"],
)
def test_a_redirection_elsewhere_is_refused(call, status):
    run, received = _redirected(call, status)
    with pytest.raises(APIConnectionError) as refused:
        asyncio.run(run())
    assert received == []
    assert KEY not in str(refused.value)


def test_a_redirection_of_the_service_is_followed():
    run, received = _redirected(
        lambda api: api.find_subtitles(["fr"], tmdb_id="1"), 301, same_site=True
    )
    assert asyncio.run(run()) == []
    assert received[0][0]["Api-Key"] == KEY


def test_the_file_is_fetched_elsewhere_without_the_key():
    run, received = _redirected(lambda api: api.fetch(api.base_url), 302)
    assert asyncio.run(run())
    ((headers, _),) = received
    assert "Api-Key" not in headers and "Authorization" not in headers


@pytest.mark.parametrize("status", [401, 404, 406, 429, 500])
def test_an_error_never_says_the_key(caplog, status):
    caplog.set_level(logging.DEBUG)

    async def run():
        async def answer(_request):
            return web.json_response({"message": "no"}, status=status)

        runner, address = await _serve(answer)
        api = OpenSubtitlesApi(KEY)
        api.base_url = address
        try:
            await api.download(1)
        finally:
            await api.close()
            await runner.cleanup()

    with pytest.raises(APIError) as error:
        asyncio.run(run())
    assert KEY not in repr(error.value) + caplog.text
