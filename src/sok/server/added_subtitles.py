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
"""Subtitles the user adds to a video of the library, from the Library page.

search() lists the subtitles of a movie or an episode in one language: those
made for this very version first, as the automatic download picks them, then
the others, which the user may try. add() downloads the one picked.

The library keeps neither the TMDB id of a video nor the release name it
came with: the id is looked up again with its title (no guess when several
have it), and the names are those the history remembers.

The download, the queue and the undo are those of server/subtitles.py.
"""

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sok.core.exceptions import APIError
from sok.file_operations.missing_subtitles import BY_USER, Choice, movie_hash, ranked
from sok.file_operations.subtitle_language import WORD_LANGUAGES
from sok.library.contents import MAX_RENAMES, names_before
from sok.library.report import MOVIES, TV
from sok.server.history import History
from sok.server.library import Library, languages_of
from sok.server.subtitles import UNREACHABLE, AddError, SubtitleFetcher

# The subtitles listed at most.
LISTED = 30


def release_names(path: str, before: Dict[str, str]) -> List[str]:
    """The names a video has and had, its file and its folder, as they may
    tell its release.

    Args:
        before: names_before() of the history.
    """
    names: List[str] = []
    current: Optional[str] = path
    for _ in range(MAX_RENAMES + 1):
        if current is None:
            break
        names += [Path(current).name, Path(current).parent.name]
        current = before.get(current)
    return list(dict.fromkeys(names))


class SubtitleAdder:
    def __init__(
        self, library: Library, fetcher: SubtitleFetcher, history: History
    ) -> None:
        self._library = library
        self._fetcher = fetcher
        self._history = history

    def _video(
        self, item_id: str, path: str, language: str
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """An item of the library and its file at this path."""
        item = self._library.listed(item_id)
        held = next((file for file in item["held"] if file["path"] == path), None)
        if held is None or item["media_type"] not in (MOVIES, TV):
            raise AddError("unknown_file")
        if language not in WORD_LANGUAGES.values():
            raise AddError("unknown_language")
        if not Path(path).is_file():
            raise AddError("unknown_file")
        return item, held

    async def search(self, item_id: str, path: str, language: str) -> Dict[str, Any]:
        """The subtitles of a video in a language.

        Returns:
            {"subtitles": [{file_id, release, downloads, hearing_impaired,
            sure}], "identified": whether S.O.K knows which movie or series
            it is, "languages": those the video has, "place"}.

        Raises:
            LibraryError: unknown_item.
            AddError: See its codes.
        """
        item, held = await asyncio.to_thread(self._video, item_id, path, language)
        season = episode = None
        if item["media_type"] == TV:
            # Two episodes in one file: no subtitle has both.
            if held["season"] is None or len(held["numbers"]) != 1:
                raise AddError("no_episode")
            season, episode = held["season"], held["numbers"][0]
        try:
            tmdb_id = await self._library.tmdb_id(item, path)
        except APIError as exc:
            raise AddError(UNREACHABLE) from exc
        about: Dict[str, Any] = {
            "tmdb_id": tmdb_id,
            "season": season,
            "episode": episode,
        }
        video = Path(path)
        what = {**about, "hash": await asyncio.to_thread(movie_hash, video)}
        found = await self._fetcher.find(language, what)
        operations = await asyncio.to_thread(self._history.operations)
        names = release_names(path, names_before(operations))
        return {
            "subtitles": [
                {
                    "file_id": one["file_id"],
                    "release": one["release"],
                    "downloads": one["downloads"],
                    "hearing_impaired": one["hearing_impaired"],
                    "sure": sure,
                }
                for one, sure in ranked(found, language, names, **about)[:LISTED]
            ],
            "identified": tmdb_id is not None,
            "languages": await asyncio.to_thread(languages_of, [held], held["quality"]),
            "place": await asyncio.to_thread(self._fetcher.place_of, video),
        }

    async def add(
        self,
        item_id: str,
        path: str,
        language: str,
        file_id: int,
        hearing_impaired: bool = False,
    ) -> Dict[str, Any]:
        """Download a subtitle of search() for a video.

        Returns:
            {"operation", "place"}: with "mkv", it goes into the video next.

        Raises:
            LibraryError: unknown_item.
            AddError: See its codes.
        """
        await asyncio.to_thread(self._video, item_id, path, language)
        choice = Choice(file_id, language, BY_USER, hearing_impaired, release="")
        return await self._fetcher.add(Path(path), choice)
