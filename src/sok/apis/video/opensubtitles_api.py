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
"""OpenSubtitles.com API client: search and download subtitles.

One key identifies the application (never a key per user: a rule of
OpenSubtitles), with the name and version of S.O.K as User-Agent.
"""

import asyncio
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import urlsplit

import aiohttp

from sok.__version__ import __version__
from sok.apis.base_api import BaseAPI
from sok.core.exceptions import (
    APIConnectionError,
    APIError,
    APIResponseError,
    APITimeoutError,
)
from sok.core.interfaces import ContentType, MediaType

# The codes of S.O.K and those OpenSubtitles writes otherwise.
_TO_SERVICE = {
    "pt": ("pt-pt",),
    "pt-BR": ("pt-br",),
    "zh": ("zh-cn", "zh-tw"),
}
_FROM_SERVICE = {code: ours for ours, codes in _TO_SERVICE.items() for code in codes}


HOST = "opensubtitles.com"
# No subtitle is larger: something else came.
MAX_BYTES = 5 * 1024 * 1024


class DownloadQuotaError(APIError):
    """No download left today; reset is when there are again (ISO, UTC)."""

    def __init__(self, message: str, api_name: str, reset: Optional[str] = None):
        super().__init__(message, api_name)
        self.reset = reset


class OpenSubtitlesApi(BaseAPI):
    """The search of OpenSubtitles.com needs the key only. A download counts
    for the account of login(), or for the address of the server without one.
    """

    def __init__(self, api_key: str):
        super().__init__(api_key, f"https://api.{HOST}/api/v1/")
        self.token: Optional[str] = None
        self._middlewares = (self._only_to_the_service,)

    async def _only_to_the_service(
        self, request: aiohttp.ClientRequest, handler: aiohttp.ClientHandlerType
    ) -> aiohttp.ClientResponse:
        """Refuse to follow a redirection that takes the key elsewhere:
        aiohttp would send it along, and the password with a login."""
        url = request.url
        base = urlsplit(self.base_url)
        ours = str(url.origin()) == f"{base.scheme}://{base.netloc}" or (
            url.scheme == "https" and f".{url.host}".endswith(f".{HOST}")
        )
        if "Api-Key" in request.headers and not ours:
            raise aiohttp.ClientError(f"redirected to {url.host}")
        return await handler(request)

    @property
    def supported_media_types(self) -> List[MediaType]:
        return [MediaType.VIDEO]

    @property
    def supported_content_types(self) -> List[ContentType]:
        return [ContentType.MOVIE, ContentType.TV_SERIES]

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Api-Key": self.api_key,
            "User-Agent": f"SOK v{__version__}",
            "Accept": "application/json",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def _read_response(self, response: aiohttp.ClientResponse) -> Any:
        if response.status == 406:
            try:
                body = await response.json(content_type=None)
            except (aiohttp.ClientError, ValueError):
                body = {}
            reset = body.get("reset_time_utc") if isinstance(body, dict) else None
            raise DownloadQuotaError(
                f"{self.api_name}: no download left today", self.api_name, reset
            )
        return await super()._read_response(response)

    async def login(self, username: str, password: str) -> Optional[int]:
        """Open a session of the account, valid 24 hours, for the next calls.

        Returns:
            The downloads the account has a day, None when it does not say.

        Raises:
            APIAuthenticationError: A wrong name or password.
            APIError: The service refused or could not be reached.
        """
        self.token = None
        raw = await self._make_request(
            "login",
            headers=self._headers(),
            method="POST",
            json_data={"username": username, "password": password},
        )
        if not raw.get("token"):
            raise APIResponseError(f"{self.api_name}: no token", self.api_name)
        self.token = str(raw["token"])
        # A VIP account has a server of its own; the token goes nowhere else.
        host = str(raw.get("base_url") or "").strip("/")
        host = urlsplit(host).netloc if "//" in host else host
        if host.endswith(f".{HOST}"):
            self.base_url = f"https://{host}/api/v1/"
        allowed = (raw.get("user") or {}).get("allowed_downloads")
        return allowed if isinstance(allowed, int) else None

    async def remaining(self) -> Optional[int]:
        """The downloads the account has left today, None without a login."""
        if not self.token:
            return None
        raw = await self._make_request("infos/user", headers=self._headers())
        left = (raw.get("data") or {}).get("remaining_downloads")
        return left if isinstance(left, int) else None

    async def download(self, file_id: int) -> Dict[str, Any]:
        """Ask for a subtitle, as SRT: this counts for the day.

        Returns:
            {link, remaining (or None), reset (ISO, UTC, or None)}.

        Raises:
            DownloadQuotaError: No download left today.
            APIError: The service refused or could not be reached.
        """
        raw = await self._make_request(
            "download",
            headers=self._headers(),
            method="POST",
            json_data={"file_id": file_id, "sub_format": "srt"},
        )
        if not raw.get("link"):
            raise APIResponseError(f"{self.api_name}: no link", self.api_name)
        left = raw.get("remaining")
        return {
            "link": str(raw["link"]),
            "remaining": left if isinstance(left, int) else None,
            "reset": raw.get("reset_time_utc"),
        }

    async def fetch(self, link: str) -> bytes:
        """The subtitle behind the link of a download (no key sent there)."""
        session = await self._ensure_session()
        agent = {"User-Agent": self._headers()["User-Agent"]}
        try:
            async with session.get(link, headers=agent) as response:
                if response.status >= 400:
                    raise APIResponseError(
                        f"{self.api_name}: HTTP {response.status}",
                        self.api_name,
                        response.status,
                    )
                data = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    data += chunk
                    if len(data) > MAX_BYTES:
                        raise APIResponseError(
                            f"{self.api_name}: not a subtitle", self.api_name
                        )
                return bytes(data)
        except aiohttp.ClientError as exc:
            raise APIConnectionError(
                f"{self.api_name}: request failed: {exc}", self.api_name
            ) from exc
        except asyncio.TimeoutError as exc:
            raise APITimeoutError(
                f"{self.api_name}: the request timed out", self.api_name
            ) from exc

    async def find_subtitles(
        self,
        languages: Sequence[str],
        tmdb_id: Optional[str] = None,
        season: Optional[int] = None,
        episode: Optional[int] = None,
        movie_hash: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """The subtitles of a video, in some languages.

        Args:
            languages: The codes of S.O.K ("fr", "pt-BR").
            tmdb_id: The movie, or the series with season and episode.
            season, episode: The episode, None for a movie.
            movie_hash: The hash of the file (missing_subtitles.movie_hash).

        Returns:
            [{file_id, language, release, hash_match, hearing_impaired,
            trusted, downloads, tmdb_id, season, episode}]: the subtitles of
            one file. Those made by a machine, and those of the foreign
            parts only, are left out.

        Raises:
            ValueError: Neither an id nor a hash to search with.
            APIError: The service refused or could not be reached.
        """
        if not languages or not (tmdb_id or movie_hash):
            raise ValueError("Nothing to search subtitles with")
        codes = {
            code
            for language in languages
            for code in _TO_SERVICE.get(language, (language.lower(),))
        }
        params: Dict[str, Any] = {
            "ai_translated": "exclude",
            "foreign_parts_only": "exclude",
            "languages": ",".join(sorted(codes)),
        }
        if movie_hash:
            params["moviehash"] = movie_hash
        if tmdb_id and season is not None and episode is not None:
            params["parent_tmdb_id"] = tmdb_id
            params["season_number"] = season
            params["episode_number"] = episode
        elif tmdb_id:
            params["tmdb_id"] = tmdb_id
        # In this order, the service answers without a redirection.
        raw = await self._make_request(
            "subtitles", dict(sorted(params.items())), self._headers()
        )
        found = [_subtitle(item) for item in raw.get("data") or []]
        return [subtitle for subtitle in found if subtitle is not None]

    async def search(
        self, query: str, content_type: ContentType, **kwargs: Any
    ) -> Dict[str, Any]:
        raise NotImplementedError("OpenSubtitles gives subtitles, not titles.")

    async def get_details(
        self, item_id: str, content_type: ContentType, **kwargs: Any
    ) -> Dict[str, Any]:
        raise NotImplementedError("OpenSubtitles gives subtitles, not titles.")

    async def get_related_items(
        self, item_id: str, content_type: ContentType, **kwargs: Any
    ) -> List[Dict[str, Any]]:
        raise NotImplementedError("OpenSubtitles gives subtitles, not titles.")


def _subtitle(item: Any) -> Optional[Dict[str, Any]]:
    """What S.O.K keeps of a result, None for one it never uses."""
    data = item.get("attributes") if isinstance(item, dict) else None
    if not isinstance(data, dict):
        return None
    files = data.get("files") or []
    # Several files: a movie cut in two CDs.
    if len(files) != 1 or not files[0].get("file_id"):
        return None
    if any(
        data.get(key)
        for key in ("ai_translated", "machine_translated", "foreign_parts_only")
    ):
        return None
    code = str(data.get("language") or "").lower()
    about = data.get("feature_details") or {}
    season, episode = about.get("season_number"), about.get("episode_number")
    # An episode has its own id too: the one of its series is its parent's.
    about_id = about.get("parent_tmdb_id" if episode else "tmdb_id")
    return {
        "file_id": files[0]["file_id"],
        "language": _FROM_SERVICE.get(code, code),
        "release": str(data.get("release") or ""),
        "hash_match": bool(data.get("moviehash_match")),
        "hearing_impaired": bool(data.get("hearing_impaired")),
        "trusted": bool(data.get("from_trusted")),
        "downloads": int(data.get("download_count") or 0),
        "tmdb_id": str(about_id or "") or None,
        "season": season,
        "episode": episode,
    }
