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
"""The seedbox: /api/seedbox, /api/seedbox/items, /api/seedbox/choice,
/api/seedbox/test, /api/seedbox/pass and /api/seedbox/trust-key.

GET gives its settings (no password, no key: only whether they are set) and
its status, which the events "seedbox" also carry. PATCH changes the
settings; an error gives {"code", "item"} in "detail": unknown_setting,
invalid_value, invalid_key or invalid_folder.
"""

import json
import shutil
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from sok.server.api.auth import require_login
from sok.server.seedbox import already_fetched, check_connection, seen_files
from sok.server.settings import InvalidSetting, Settings

router = APIRouter(prefix="/api/seedbox", dependencies=[Depends(require_login)])


class SeedboxChange(BaseModel):
    fields: Dict[str, Any]


class SeedboxChoice(BaseModel):
    fetch: List[str] = []
    leave: List[str] = []


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _read(request: Request) -> dict:
    return {
        "settings": _settings(request).seedbox(),
        "status": request.app.state.seedbox.status(),
    }


def _invalid(exc: InvalidSetting) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT, {"code": exc.code, "item": exc.item}
    )


@router.get("")
def read_seedbox(request: Request) -> dict:
    return _read(request)


@router.patch("")
def update_seedbox(change: SeedboxChange, request: Request) -> dict:
    """Change the settings of the seedbox; a password or key given empty is
    removed, one left out is kept."""
    try:
        moved = _settings(request).update_seedbox(change.fields)
    except InvalidSetting as exc:
        raise _invalid(exc)
    if moved:
        # Another place: its key is trusted the first time again.
        request.app.state.seedbox.forget_host_key()
    return _read(request)


def _known_key(request: Request) -> Optional[str]:
    with request.app.state.db.transaction() as conn:
        row = conn.execute(
            "SELECT value FROM options WHERE key = 'seedbox_host_key:main'"
        ).fetchone()
    return json.loads(row["value"]) if row else None


@router.post("/test")
async def test_seedbox(change: SeedboxChange, request: Request) -> dict:
    """Connect with these fields over the saved ones, without saving them,
    and list the remote folder (the Test key).

    Returns:
        {"ok", "error" (a SeedboxError code), "detail", "remote_count",
        "to_fetch", "to_fetch_bytes", "free" (bytes free on the disk of the
        arrival, None when it is not there)}.
    """
    settings = _settings(request)
    try:
        box = settings.seedbox_with(change.fields)
    except InvalidSetting as exc:
        raise _invalid(exc)
    saved = settings.seedbox()
    same_place = all(
        saved[k] == v
        for k, v in change.fields.items()
        if k in ("protocol", "host", "port")
    )
    report = await check_connection(
        box,
        _known_key(request) if same_place else None,
        request.app.state.seedbox.connect,
    )
    # The same rule as a pass: a new date or a move is no new file.
    known = already_fetched(report.files, seen_files(request.app.state.db, box.id))
    to_fetch = [f for f in report.files if f.path not in known]
    margin = int(settings.value("free_space_margin_gb") * 1_000_000_000)
    try:
        free: Optional[int] = max(shutil.disk_usage(box.arrival).free - margin, 0)
    except OSError:
        free = None
    return {
        "ok": report.error is None,
        "error": report.error,
        "detail": report.detail,
        "remote_count": report.remote_count,
        "to_fetch": len(to_fetch),
        "to_fetch_bytes": sum(f.size for f in to_fetch),
        "free": free,
    }


@router.get("/items")
def read_items(request: Request) -> dict:
    """What can be chosen, the most recent first: all that is there while the
    first question waits, then what was left."""
    return {"items": request.app.state.seedbox.items()}


@router.post("/choice")
async def choose_items(choice: SeedboxChoice, request: Request) -> dict:
    """Say which items to fetch and which to leave on the seedbox, by name,
    then pass. An item in neither list is fetched like what arrives later.

    Async on purpose: it runs on the loop, never in the middle of the listing
    of a pass.
    """
    if not request.app.state.seedbox.choose(choice.fetch, choice.leave):
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "seedbox_off"})
    return _read(request)


@router.post("/pass", status_code=status.HTTP_202_ACCEPTED)
async def start_pass(request: Request) -> dict:
    """Pass now instead of waiting for the next one."""
    runner = request.app.state.seedbox
    if _settings(request).seedbox_box() is None:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "seedbox_off"})
    if runner.running:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "already_running"})
    runner.start_pass()
    return runner.status()


@router.post("/trust-key")
def trust_key(request: Request) -> dict:
    """Trust the new key of the seedbox (after host_key_changed)."""
    request.app.state.seedbox.forget_host_key()
    return _read(request)
