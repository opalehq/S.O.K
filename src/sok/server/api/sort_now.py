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
"""A download said finished by its client: POST /api/sort-now, and its key,
/api/sort-key.

The only route another program calls: with the sort key in the header
"Authorization: Bearer <key>" or "X-Api-Key", never a session, and never in
the address, which the logs of a proxy keep.
"""

import json
from typing import Optional
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from sok.server.api.auth import accounts, require_login
from sok.server.watcher import NotFound, SortingOff

router = APIRouter(prefix="/api")


async def _name(request: Request) -> str:
    """ "name" in the body: the file or folder of the download, or its path on
    the client. A form as well as JSON: curl --data-urlencode takes any name,
    where a quote in one would break the JSON written by a command line."""
    body = (await request.body()).decode("utf-8", "replace")
    if "json" in request.headers.get("content-type", ""):
        try:
            name = json.loads(body)["name"]
        except (ValueError, KeyError, TypeError):
            name = None
    else:
        name = parse_qs(body).get("name", [None])[0]
    if not isinstance(name, str):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "no_name")
    return name


def require_sort_key(
    request: Request,
    authorization: Optional[str] = Header(None),
    x_api_key: Optional[str] = Header(None),
) -> None:
    """Dependency of the route of the other programs."""
    scheme, _, bearer = (authorization or "").partition(" ")
    key = x_api_key or (bearer.strip() if scheme.lower() == "bearer" else "")
    if not key or not accounts(request).sort_key_valid(key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong_key")


@router.post(
    "/sort-now",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_sort_key)],
)
async def sort_now(request: Request) -> dict:
    """Sort a finished download once its files stay the same a few seconds.

    409 with auto_sort_off, 404 with not_found (nothing of this name in the
    source folders), 422 with no_name.
    """
    name = await _name(request)
    try:
        await request.app.state.watcher.sort_now(name)
    except SortingOff:
        raise HTTPException(status.HTTP_409_CONFLICT, "auto_sort_off")
    except NotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    return {"accepted": True}


@router.get("/sort-key", dependencies=[Depends(require_login)])
def read_sort_key(request: Request) -> dict:
    """When the key was made ("created"), null without one; never the key."""
    return {"created": accounts(request).sort_key_created()}


@router.post("/sort-key", dependencies=[Depends(require_login)])
def make_sort_key(request: Request) -> dict:
    """Make a key, given this once; the one before no longer works."""
    key = accounts(request).make_sort_key()
    return {"key": key, "created": accounts(request).sort_key_created()}


@router.delete("/sort-key", dependencies=[Depends(require_login)])
def remove_sort_key(request: Request) -> dict:
    accounts(request).remove_sort_key()
    return {"created": None}
