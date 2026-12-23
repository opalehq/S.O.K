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
"""GET /api/events: the events of the server as server-sent events.

The stream starts with the state of the analysis ("scan" event), of the
seedbox ("seedbox") and of the missing subtitles ("subtitles"), so that a page that reconnects after a cut (a tab
put to sleep) is up to date again. Then it sends each event as it happens,
and a comment every 15 seconds so that proxies keep the connection open.

A linked phone gets the events of its screens only (FOR_PHONES), until it is
removed: the stream then ends.
"""

import asyncio
import json
from typing import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from sok.server.api.auth import for_phones, phone_token, phones, require_login

router = APIRouter(prefix="/api", dependencies=[Depends(require_login)])

KEEP_ALIVE_SECONDS = 15

FOR_PHONES = {"scan", "progress", "rename", "watch", "library", "flac"}


def _message(event: dict) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"


@router.get("/events")
@for_phones
async def events(request: Request) -> StreamingResponse:
    bus = request.app.state.events
    first = {"type": "scan", **request.app.state.scans.summary()}
    seedbox = {"type": "seedbox", **request.app.state.seedbox.status()}
    subtitles = {"type": "subtitles", **request.app.state.subtitles.status()}
    token = phone_token(request)

    async def stream() -> AsyncIterator[str]:
        queue = bus.subscribe()
        try:
            yield _message(first)
            if token is None:
                yield _message(seedbox)
                yield _message(subtitles)
            while not await request.is_disconnected():
                try:
                    event = await asyncio.wait_for(queue.get(), KEEP_ALIVE_SECONDS)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if token is not None:
                    if event["type"] == "phones" and not phones(request).of(token):
                        return
                    if event["type"] not in FOR_PHONES:
                        continue
                yield _message(event)
        finally:
            bus.unsubscribe(queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
