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
"""The missing subtitles: /api/subtitles and /api/subtitles/test.

GET gives the settings (no password: only whether it is set), the languages
that can be chosen and the status, which the events "subtitles" also carry.
PATCH changes the settings; an error gives {"code", "item"} in "detail":
unknown_setting or invalid_value.
"""

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from sok.file_operations.subtitle_language import WORD_LANGUAGES
from sok.server.api.auth import require_login
from sok.server.settings import InvalidSetting

router = APIRouter(prefix="/api/subtitles", dependencies=[Depends(require_login)])


class SubtitlesChange(BaseModel):
    fields: Dict[str, Any]


def _read(request: Request) -> dict:
    return {
        "settings": request.app.state.settings.subtitles(),
        "languages": sorted(set(WORD_LANGUAGES.values())),
        "status": request.app.state.subtitles.status(),
    }


def _invalid(exc: InvalidSetting) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT, {"code": exc.code, "item": exc.item}
    )


@router.get("")
def read_subtitles(request: Request) -> dict:
    return _read(request)


@router.patch("")
async def update_subtitles(change: SubtitlesChange, request: Request) -> dict:
    """Change the settings; a password given empty is removed, one left out is
    kept. The videos that waited are tried again at once."""
    try:
        request.app.state.settings.update_subtitles(change.fields)
    except InvalidSetting as exc:
        raise _invalid(exc)
    await request.app.state.subtitles.settings_changed()
    return _read(request)


@router.post("/test")
async def test_account(change: SubtitlesChange, request: Request) -> dict:
    """Try the account with these fields over the saved ones, not saved."""
    try:
        return await request.app.state.subtitles.check_account(change.fields)
    except InvalidSetting as exc:
        raise _invalid(exc)
