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
"""The linked phones.

For the settings, never for a phone: /api/phones (list, rename, remove) and
/api/phones/code (the code that links one). For the app: /api/phone/link,
without login, then /api/phone with its token, in "Authorization: Bearer",
and /api/phone/push for its notifications (server/push.py).

An error gives a code in "detail": wrong_code, too_many_attempts,
invalid_name, unknown_phone; for the test of the notifications, push_off,
no_push_address, or a code of the relay. Each change of the list sends a
"phones" event.
"""

import contextlib
from typing import Annotated, List

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, StringConstraints

from sok.__version__ import __version__
from sok.core.history import MOVE
from sok.server.api.auth import phones, require_login, require_phone
from sok.server.auth import TooManyAttempts
from sok.server.phones import APP_API, InvalidName, UnknownPhone, WrongCode
from sok.server.push import Address, PhonePush, Platform, PushRefused

router = APIRouter(prefix="/api")


class Link(BaseModel):
    # As shown: the spaces, the dash and the case do not matter.
    code: str
    # The name of the phone, for the list of the settings.
    name: str


class NewName(BaseModel):
    name: str


class PushAddress(BaseModel):
    platform: Platform
    # What Apple or Google gave the app: no space, nothing to escape.
    token: Annotated[str, StringConstraints(pattern=r"^[\x21-\x7e]{1,2048}$")]
    language: Annotated[str, StringConstraints(min_length=1, max_length=35)]
    # Those this server does not know, from a newer app, are ignored.
    topics: List[str]


def _push(request: Request) -> PhonePush:
    return request.app.state.push


def _listed(request: Request) -> dict:
    return {"phones": phones(request).all()}


def _changed(request: Request) -> dict:
    answer = _listed(request)
    request.app.state.events.publish({"type": "phones", **answer})
    return answer


def _about(request: Request, phone: dict) -> dict:
    """What the app shows of its link, and the settings its screens need."""
    config = request.app.state.config
    return {
        "name": phone["name"],
        "linked": phone["created"],
        "version": __version__,
        "app_api": APP_API,
        "language": config.get("language", "en") or "en",
        "file_mode": config.get("file_mode", MOVE),
        # Whether a phone can be notified: the owner set a relay.
        "push": _push(request).on,
    }


def _invalid_name() -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_name")


# Async: the events are published from the loop of the server.


@router.get("/phones", dependencies=[Depends(require_login)])
async def list_phones(request: Request) -> dict:
    """{"phones": [{"id", "name", "created", "last_seen"}]}."""
    return _listed(request)


@router.post("/phones/code", dependencies=[Depends(require_login)])
async def make_code(request: Request, response: Response) -> dict:
    """A code that links one phone: {"code", "expires", "seconds"}."""
    response.headers["Cache-Control"] = "no-store"
    return phones(request).make_code()


@router.delete(
    "/phones/code",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_login)],
)
async def forget_code(request: Request) -> None:
    phones(request).forget_code()


@router.patch("/phones/{phone_id}", dependencies=[Depends(require_login)])
async def rename_phone(phone_id: int, change: NewName, request: Request) -> dict:
    try:
        phones(request).rename(phone_id, change.name)
    except InvalidName:
        raise _invalid_name()
    except UnknownPhone:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown_phone")
    return _changed(request)


@router.delete("/phones/{phone_id}", dependencies=[Depends(require_login)])
async def remove_phone(phone_id: int, request: Request) -> dict:
    """Its token no longer works, and its live events end."""
    try:
        phones(request).remove(phone_id)
    except UnknownPhone:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown_phone")
    return _changed(request)


@router.post("/phone/link", status_code=status.HTTP_201_CREATED)
async def link_phone(link: Link, request: Request, response: Response) -> dict:
    """Link the phone with the code shown: {"token", and what GET /api/phone
    says}. The token is given this once."""
    try:
        phone = phones(request).link(link.code, link.name)
    except InvalidName:
        raise _invalid_name()
    except TooManyAttempts as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too_many_attempts",
            headers={"Retry-After": str(exc.retry_after)},
        )
    except WrongCode:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong_code")
    _changed(request)
    response.headers["Cache-Control"] = "no-store"
    return {"token": phone["token"], **_about(request, phone)}


@router.get("/phone")
async def read_phone(request: Request, phone: dict = Depends(require_phone)) -> dict:
    return _about(request, phone)


@router.delete("/phone", status_code=status.HTTP_204_NO_CONTENT)
async def forget_server(request: Request, phone: dict = Depends(require_phone)) -> None:
    """The phone removes its own access ("Forget this server")."""
    with contextlib.suppress(UnknownPhone):  # removed in the settings meanwhile
        phones(request).remove(phone["id"])
    _changed(request)


@router.put("/phone/push", status_code=status.HTTP_204_NO_CONTENT)
async def keep_push_address(
    address: PushAddress, request: Request, phone: dict = Depends(require_phone)
) -> None:
    """Where to notify the phone, and of what; it replaces the one before."""
    _push(request).keep(phone["id"], Address(**address.model_dump()))


@router.delete("/phone/push", status_code=status.HTTP_204_NO_CONTENT)
async def forget_push_address(
    request: Request, phone: dict = Depends(require_phone)
) -> None:
    _push(request).forget(phone["id"])


@router.post("/phone/push/test", status_code=status.HTTP_204_NO_CONTENT)
async def test_push(request: Request, phone: dict = Depends(require_phone)) -> None:
    """Notify the phone now; else why not, a code of the relay included."""
    try:
        await _push(request).test(phone["id"])
    except PushRefused as exc:
        raise HTTPException(
            exc.status,
            exc.code,
            headers={"Retry-After": str(exc.retry_after)} if exc.retry_after else None,
        )
