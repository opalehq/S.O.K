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
"""The check of the library: /api/library and its actions.

An error gives a code in "detail": already_running, scan_running,
rename_running, no_destination, not_running (409); unknown_finding,
unknown_item (404);
not_renamable (422);
not_unidentified, unknown_candidate, empty_search (422). For a subtitle:
unknown_file (404); no_episode, unknown_language (422); unavailable, quota,
account_needed, wrong_account, refused, unreachable, not_subtitle,
not_written (409).
"""

from typing import Dict, List, Literal, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from sok.server.api.auth import for_phones, require_login
from sok.server.library import Library, LibraryError
from sok.server.subtitles import AddError

router = APIRouter(prefix="/api", dependencies=[Depends(require_login)])

STATUS_OF = {
    "unknown_item": status.HTTP_404_NOT_FOUND,
    "unknown_finding": status.HTTP_404_NOT_FOUND,
    "not_unidentified": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "unknown_candidate": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "empty_search": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "not_renamable": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "unknown_file": status.HTTP_404_NOT_FOUND,
    "no_episode": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "unknown_language": status.HTTP_422_UNPROCESSABLE_CONTENT,
}


class FixRequest(BaseModel):
    # The findings to fix, by id.
    ids: List[str]
    # The copy kept of a duplicate (its index in details["items"]), by id;
    # the best copy S.O.K found otherwise.
    keep: Optional[Dict[str, int]] = None


class LeaveRequest(BaseModel):
    # One finding, or all those of a series or a season.
    id: Optional[str] = None
    ids: List[str] = []
    # False: show it again.
    left: bool = True


class ChooseRequest(BaseModel):
    id: str
    # The index in details["candidates"] (details["searched"] when
    # searched); absent for "none of these".
    candidate: Optional[int] = None
    searched: bool = False


class SearchRequest(BaseModel):
    id: str
    # A series: its title. An album: its artist and its title.
    title: str = ""
    artist: str = ""
    album: str = ""


class SubtitleRequest(BaseModel):
    # The video: one of the files of the item.
    path: str
    language: str
    # Of the search.
    file_id: int
    hearing_impaired: bool = False


class NamesRequest(BaseModel):
    # The new names, without the extension, by path: files of the item.
    names: Dict[str, str]


def library(request: Request) -> Library:
    return request.app.state.library


def _error(exc: Union[LibraryError, AddError]) -> HTTPException:
    return HTTPException(STATUS_OF.get(exc.code, status.HTTP_409_CONFLICT), exc.code)


@router.get("/library")
@for_phones
def last_check(request: Request) -> dict:
    """The running check, the last report with its findings, the next
    automatic check."""
    return library(request).summary()


@router.get("/library/items")
@for_phones
def items(
    request: Request, media_type: Literal["movies", "tv", "music", "books"]
) -> dict:
    """What the library holds of a media type: one item per movie, series,
    album or book, without its files."""
    return {"items": library(request).items(media_type)}


@router.get("/library/items/{item_id}")
@for_phones
def item(item_id: str, request: Request) -> dict:
    """An item with its files, and the languages of a movie."""
    try:
        return library(request).item(item_id)
    except LibraryError as exc:
        raise _error(exc)


@router.get("/library/items/{item_id}/names")
def names(item_id: str, request: Request) -> dict:
    """The files of a movie or a series, to rename them by hand."""
    try:
        return library(request).names(item_id)
    except LibraryError as exc:
        raise _error(exc)


@router.post("/library/items/{item_id}/names")
async def rename(item_id: str, new: NamesRequest, request: Request) -> dict:
    """Rename files of a movie or a series by hand, as one operation of the
    history; "problems" says why a name cannot be given, and then nothing is
    renamed."""
    try:
        return await library(request).rename(item_id, new.names)
    except LibraryError as exc:
        raise _error(exc)


@router.get("/library/items/{item_id}/subtitles")
async def find_subtitles(
    item_id: str, path: str, language: str, request: Request
) -> dict:
    """The subtitles of a movie or an episode in a language, those made for
    this version first (sure); downloads nothing."""
    try:
        return await request.app.state.subtitle_adder.search(item_id, path, language)
    except (LibraryError, AddError) as exc:
        raise _error(exc)


@router.post("/library/items/{item_id}/subtitles")
async def add_subtitle(item_id: str, one: SubtitleRequest, request: Request) -> dict:
    """Download a subtitle and put it next to the video, as an operation of
    the history; "place" says whether it then goes into its MKV."""
    try:
        return await request.app.state.subtitle_adder.add(
            item_id, one.path, one.language, one.file_id, one.hearing_impaired
        )
    except (LibraryError, AddError) as exc:
        raise _error(exc)


@router.post("/library/check", status_code=status.HTTP_202_ACCEPTED)
async def start_check(request: Request) -> dict:
    """Check the library; it runs in the background."""
    try:
        library(request).start()
    except LibraryError as exc:
        raise _error(exc)
    return library(request).status()


@router.post("/library/stop")
def stop_check(request: Request) -> dict:
    """Stop the running check; the report before it stays."""
    try:
        library(request).stop()
    except LibraryError as exc:
        raise _error(exc)
    return library(request).status()


@router.post("/library/fix")
async def fix(fix: FixRequest, request: Request) -> dict:
    """Fix findings as one operation of the history: what was fixed, what
    was left and why, the operation."""
    try:
        return await library(request).fix(fix.ids, fix.keep)
    except LibraryError as exc:
        raise _error(exc)


@router.post("/library/leave")
def leave(leave: LeaveRequest, request: Request) -> dict:
    """Leave a finding as it is, or show it again."""
    try:
        library(request).leave(
            leave.ids or ([leave.id] if leave.id else []), leave.left
        )
    except LibraryError as exc:
        raise _error(exc)
    return library(request).summary()


@router.post("/library/choose")
async def choose(choice: ChooseRequest, request: Request) -> dict:
    """Keep which series or album a finding is, and look it up at once;
    "lookup" says whether it could be (done, no_key, quota, offline,
    error)."""
    try:
        state = await library(request).choose(
            choice.id, choice.candidate, choice.searched
        )
    except LibraryError as exc:
        raise _error(exc)
    return {**library(request).summary(), "lookup": state}


@router.post("/library/search")
async def search(search: SearchRequest, request: Request) -> dict:
    """Search by hand the series or album of an unidentified finding, when
    the right one is not among its candidates: the results are in
    details["searched"]; "search" says whether the search could be done
    (done, no_key, quota, offline, error)."""
    try:
        state = await library(request).search(
            search.id, search.title, search.artist, search.album
        )
    except LibraryError as exc:
        raise _error(exc)
    return {**library(request).summary(), "search": state}
