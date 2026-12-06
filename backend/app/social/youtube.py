"""YouTube public adapter (V6 WP-H1.1, spec §0.3, ADR 0010).

YouTube Data API v3 with an API key only (no creator login), verified level L1:

* :func:`parse_url` (pure): watch, ``youtu.be``, ``/shorts/``, ``/live/``,
  ``/embed/`` and ``m.``/``music.`` hosts for videos; ``/channel/UC…``,
  ``/@handle`` and ``/user/name`` for channels. ``/c/`` names need a 100-unit
  search and are refused.
* ``read_stats``: ``videos.list`` (``statistics,snippet,status``), 50 ids per
  call = 1 unit; an id the API no longer returns is ``available=False``.
* ``channel_profile``: ``channels.list`` by id, handle or user name (1 unit).
* ``recent_items``: the uploads playlist (``UU`` + channel id) through
  ``playlistItems.list`` (1 unit).

Every call takes its units from the :class:`~app.social.quota.QuotaBucket`
first. 403 ``quotaExceeded`` → :class:`QuotaExhaustedError`; other failures →
:class:`PlatformUnavailableError` (one attempt, no retry storms). The key never
appears in a log line or an exception.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

from app.core.clock import utc_now
from app.core.config import Settings
from app.social.port import (
    ChannelStats,
    Connection,
    ContentNotFoundError,
    ContentRef,
    PlatformUnavailableError,
    QuotaExhaustedError,
    StatsReading,
    UnsupportedUrlError,
    get_manifest,
)
from app.social.quota import QuotaBucket

__all__ = ["API_BASE", "YouTubePublic", "parse_url"]

API_BASE = "https://www.googleapis.com/youtube/v3"
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_CHANNEL_ID = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
_HANDLE = re.compile(r"^@[A-Za-z0-9._-]{3,30}$")
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}


def _split(url: str) -> tuple[str, list[str], dict[str, list[str]]]:
    raw = url.strip()
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
        raw = "https://" + raw
    parts = urlsplit(raw)
    host = (parts.hostname or "").lower()
    path = [p for p in parts.path.split("/") if p]
    return host, path, parse_qs(parts.query)


def parse_url(url: str) -> tuple[str, str]:
    """``(kind, id)`` for a YouTube URL: kind ``video``/``short``/``live`` or
    ``channel`` (id ``UC…``), ``handle`` (``@name``), ``user`` (legacy name)."""
    host, path, query = _split(url)
    if host == "youtu.be":
        if path and _VIDEO_ID.match(path[0]):
            return "video", path[0]
        raise UnsupportedUrlError("not a YouTube video link")
    if host not in _HOSTS:
        raise UnsupportedUrlError("not a YouTube link")
    if path[:1] == ["watch"]:
        vid = (query.get("v") or [""])[0]
        if _VIDEO_ID.match(vid):
            return "video", vid
    elif len(path) >= 2 and path[0] in ("shorts", "live", "embed") and _VIDEO_ID.match(path[1]):
        return {"shorts": "short", "live": "live", "embed": "video"}[path[0]], path[1]
    elif len(path) >= 2 and path[0] == "channel" and _CHANNEL_ID.match(path[1]):
        return "channel", path[1]
    elif path and _HANDLE.match(path[0]):
        return "handle", path[0]
    elif len(path) >= 2 and path[0] == "user" and re.match(r"^[A-Za-z0-9]{1,40}$", path[1]):
        return "user", path[1]
    raise UnsupportedUrlError("this YouTube link is not a video or a channel link")


def _int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _when(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _video_url(kind: str, video_id: str) -> str:
    if kind == "short":
        return f"https://www.youtube.com/shorts/{video_id}"
    return f"https://www.youtube.com/watch?v={video_id}"


class YouTubePublic:
    code = "youtube"

    def __init__(
        self,
        settings: Settings,
        *,
        http: httpx.AsyncClient | None = None,
        bucket: QuotaBucket | None = None,
    ) -> None:
        if settings.youtube_api_key is None:
            raise PlatformUnavailableError(
                "YouTube needs an API key", reason="YOUTUBE_API_KEY_REQUIRED"
            )
        self.manifest = get_manifest("youtube")
        self._key = settings.youtube_api_key.get_secret_value()
        self._http = http
        self._bucket = bucket or QuotaBucket("youtube", settings)

    async def _get(self, resource: str, params: dict[str, str], *, purpose: str) -> dict[str, Any]:
        await self._bucket.take(self.manifest.cost(f"{resource}.list"), purpose=purpose)
        client = self._http or httpx.AsyncClient(timeout=15.0)
        try:
            response = await client.get(
                f"{API_BASE}/{resource}", params={**params, "key": self._key}
            )
        except httpx.HTTPError as exc:
            raise PlatformUnavailableError("YouTube did not answer", reason="NETWORK") from exc
        finally:
            if self._http is None:
                await client.aclose()
        if response.status_code == 403 and "quotaExceeded" in response.text:
            raise QuotaExhaustedError("YouTube quota exceeded")
        if response.status_code != 200:
            raise PlatformUnavailableError(
                f"YouTube answered {response.status_code}", reason=f"HTTP_{response.status_code}"
            )
        data = response.json()
        return data if isinstance(data, dict) else {}

    async def resolve(self, url: str) -> ContentRef:
        kind, ident = parse_url(url)
        if kind in ("channel", "handle", "user"):
            stats = await self._channel(ident, kind, purpose="portfolio")
            return ContentRef(
                "youtube",
                stats.channel_id,
                "channel",
                f"https://www.youtube.com/channel/{stats.channel_id}",
                stats.channel_id,
            )
        readings = await self.read_stats(
            [ContentRef("youtube", ident, kind, _video_url(kind, ident))], purpose="portfolio"
        )
        if not readings or not readings[0].available:
            raise ContentNotFoundError("this video is not public or does not exist")
        reading = readings[0]
        return ContentRef("youtube", ident, kind, _video_url(kind, ident), reading.channel_id)

    async def read_stats(
        self, refs: list[ContentRef], *, purpose: str = "snapshots"
    ) -> list[StatsReading]:
        out: list[StatsReading] = []
        size = self.manifest.batch_size
        for start in range(0, len(refs), size):
            batch = refs[start : start + size]
            data = await self._get(
                "videos",
                {
                    "part": "statistics,snippet,status",
                    "id": ",".join(r.content_id for r in batch),
                    "maxResults": str(size),
                },
                purpose=purpose,
            )
            now = utc_now()
            items = {str(i.get("id")): i for i in data.get("items") or [] if isinstance(i, dict)}
            for ref in batch:
                item = items.get(ref.content_id)
                out.append(self._reading(ref, item, now))
        return out

    @staticmethod
    def _reading(ref: ContentRef, item: dict[str, Any] | None, now: datetime) -> StatsReading:
        if item is None:
            return StatsReading(ref=ref, read_at=now, available=False)
        stats = item.get("statistics") or {}
        snippet = item.get("snippet") or {}
        status = item.get("status") or {}
        raw = json.dumps({"statistics": stats, "status": status}, sort_keys=True)
        privacy = status.get("privacyStatus")
        return StatsReading(
            ref=ref,
            read_at=now,
            available=privacy in (None, "public", "unlisted"),
            views=_int(stats.get("viewCount")),
            likes=_int(stats.get("likeCount")),
            comments=_int(stats.get("commentCount")),
            channel_id=snippet.get("channelId"),
            title=snippet.get("title"),
            published_at=_when(snippet.get("publishedAt")),
            privacy=privacy,
            description=snippet.get("description"),
            raw_hash=hashlib.sha256(raw.encode()).hexdigest(),
        )

    async def _channel(self, ident: str, kind: str, *, purpose: str) -> ChannelStats:
        param = {"channel": "id", "handle": "forHandle", "user": "forUsername"}[kind]
        data = await self._get(
            "channels", {"part": "snippet,statistics", param: ident}, purpose=purpose
        )
        items = [i for i in data.get("items") or [] if isinstance(i, dict)]
        if not items:
            raise ContentNotFoundError("this YouTube channel does not exist")
        item = items[0]
        snippet = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        thumbs = (snippet.get("thumbnails") or {}).get("default") or {}
        return ChannelStats(
            platform="youtube",
            channel_id=str(item.get("id")),
            title=snippet.get("title"),
            handle=snippet.get("customUrl"),
            followers=None
            if stats.get("hiddenSubscriberCount")
            else _int(stats.get("subscriberCount")),
            video_count=_int(stats.get("videoCount")),
            view_count=_int(stats.get("viewCount")),
            description=snippet.get("description"),
            thumbnail_url=thumbs.get("url"),
        )

    async def channel_profile(self, conn: Connection | None, channel_id: str) -> ChannelStats:
        kind = "handle" if channel_id.startswith("@") else "channel"
        return await self._channel(channel_id, kind, purpose="portfolio")

    async def recent_items(
        self, conn: Connection | None, channel_id: str, limit: int
    ) -> list[ContentRef]:
        if not _CHANNEL_ID.match(channel_id):
            raise UnsupportedUrlError("a channel id starts with UC")
        data = await self._get(
            "playlistItems",
            {
                "part": "contentDetails",
                "playlistId": "UU" + channel_id[2:],
                "maxResults": str(max(1, min(50, limit))),
            },
            purpose="portfolio",
        )
        refs: list[ContentRef] = []
        for item in data.get("items") or []:
            vid = ((item or {}).get("contentDetails") or {}).get("videoId")
            if isinstance(vid, str) and _VIDEO_ID.match(vid):
                refs.append(
                    ContentRef("youtube", vid, "video", _video_url("video", vid), channel_id)
                )
        return refs[:limit]


def batches(ids: Sequence[str], size: int = 50) -> list[list[str]]:
    """Ids in batches of ``size`` (one ``videos.list`` call each)."""
    return [list(ids[i : i + size]) for i in range(0, len(ids), size)]
