"""Connected-platform adapters: Facebook Page, Instagram, TikTok (V6 WP-H1.2, §0.3).

Each instance is bound to one creator :class:`~app.social.port.Connection`
(its decrypted token). Verified level L2 once the platform's review passes;
until then the manifests say ``verified_views: false`` and live use is
``BLOCKED: META_APP_REVIEW_REQUIRED`` / ``BLOCKED: TIKTOK_APP_APPROVAL_REQUIRED``.
Tests run on recorded fixtures only.

Rate limits: a per-instance pacer (manifest ``rate_limit.per_second``); a 429
or 4xx answer is :class:`PlatformUnavailableError` at once (no retry storms);
an expired or revoked token is :class:`TokenExpiredError` (the connection goes
``EXPIRED``).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

from app.core.clock import utc_now
from app.social.oauth import GRAPH, TIKTOK_API
from app.social.port import (
    ChannelStats,
    Connection,
    ContentNotFoundError,
    ContentRef,
    PlatformUnavailableError,
    SocialError,
    StatsReading,
    UnsupportedUrlError,
    get_manifest,
)

__all__ = [
    "InstagramAdapter",
    "MetaPageAdapter",
    "TikTokAdapter",
    "TokenExpiredError",
    "parse_facebook_url",
    "parse_instagram_url",
    "parse_tiktok_url",
]


class TokenExpiredError(SocialError):
    code = "SOCIAL_TOKEN_EXPIRED"


def _split(url: str) -> tuple[str, list[str], dict[str, list[str]]]:
    raw = url.strip()
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
        raw = "https://" + raw
    parts = urlsplit(raw)
    host = (parts.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    return host, [p for p in parts.path.split("/") if p], parse_qs(parts.query)


def parse_facebook_url(url: str) -> tuple[str, str]:
    """``("video"|"reel", id)`` or ``("page", name_or_id)``."""
    host, path, query = _split(url)
    if host not in ("facebook.com", "web.facebook.com"):
        raise UnsupportedUrlError("not a Facebook link")
    if path[:1] == ["watch"] and re.fullmatch(r"\d{5,25}", (query.get("v") or [""])[0]):
        return "video", query["v"][0]
    if len(path) >= 2 and path[0] == "reel" and re.fullmatch(r"\d{5,25}", path[1]):
        return "reel", path[1]
    if len(path) >= 3 and path[1] == "videos":
        last = path[-1]
        if re.fullmatch(r"\d{5,25}", last):
            return "video", last
    if (
        len(path) == 1
        and re.fullmatch(r"[A-Za-z0-9.\-]{3,80}", path[0])
        and path[0] not in ("watch", "reel", "groups", "profile.php")
    ):
        return "page", path[0]
    raise UnsupportedUrlError("not a Facebook Page video, reel or Page link")


def parse_instagram_url(url: str) -> tuple[str, str]:
    """``("reel"|"post", shortcode)`` or ``("account", username)``."""
    host, path, _ = _split(url)
    if host != "instagram.com":
        raise UnsupportedUrlError("not an Instagram link")
    if (
        len(path) >= 2
        and path[0] in ("reel", "reels", "p", "tv")
        and re.fullmatch(r"[A-Za-z0-9_-]{5,40}", path[1])
    ):
        return ("post" if path[0] == "p" else "reel"), path[1]
    if len(path) == 1 and re.fullmatch(r"[A-Za-z0-9._]{1,30}", path[0]):
        return "account", path[0]
    raise UnsupportedUrlError("not an Instagram reel, post or account link")


def parse_tiktok_url(url: str) -> tuple[str, str]:
    """``("video", id)`` or ``("account", @user)``. Short ``vm.`` links are refused."""
    host, path, _ = _split(url)
    if host != "tiktok.com":
        raise UnsupportedUrlError("not a full TikTok link")
    if (
        len(path) >= 3
        and path[0].startswith("@")
        and path[1] == "video"
        and re.fullmatch(r"\d{8,25}", path[2])
    ):
        return "video", path[2]
    if len(path) == 1 and re.fullmatch(r"@[A-Za-z0-9._]{2,24}", path[0]):
        return "account", path[0]
    raise UnsupportedUrlError("not a TikTok video or account link")


def _int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _when(value: Any) -> datetime | None:
    if isinstance(value, int | float):
        return datetime.fromtimestamp(value, tz=utc_now().tzinfo)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00").replace("+0000", "+00:00"))
        except ValueError:
            return None
    return None


def _hash(item: Any) -> str:
    return hashlib.sha256(json.dumps(item, sort_keys=True, default=str).encode()).hexdigest()


class _Connected:
    code = ""

    def __init__(
        self, connection: Connection, *, http: httpx.AsyncClient, pace: bool = True
    ) -> None:
        if connection.platform != self.code:
            raise ValueError("connection is for another platform")
        self.manifest = get_manifest(self.code)
        self.conn = connection
        self._http = http
        self._pace = pace
        self._calls: list[float] = []

    async def _wait(self) -> None:
        if not self._pace:
            return
        per_second = max(1, self.manifest.rate_limit.get("per_second", 1))
        now = time.monotonic()
        self._calls = [t for t in self._calls if now - t < 1.0]
        if len(self._calls) >= per_second:
            await asyncio.sleep(1.0 - (now - self._calls[0]))
        self._calls.append(time.monotonic())

    async def _call(self, method: str, url: str, **kw: Any) -> dict[str, Any]:
        await self._wait()
        try:
            response = await self._http.request(method, url, **kw)
        except httpx.HTTPError as exc:
            raise PlatformUnavailableError(f"{self.code} did not answer", reason="NETWORK") from exc
        data: Any
        try:
            data = response.json()
        except ValueError:
            data = {}
        error = data.get("error") if isinstance(data, dict) else None
        # Meta: 190 = token expired/revoked; TikTok: access_token_invalid.
        if isinstance(error, dict) and error.get("code") in (
            190,
            "access_token_invalid",
            "token_expired",
        ):
            raise TokenExpiredError(f"{self.code} token no longer valid")
        if response.status_code == 401:
            raise TokenExpiredError(f"{self.code} token no longer valid")
        if response.status_code == 429:
            raise PlatformUnavailableError(f"{self.code} rate limited", reason="RATE_LIMITED")
        if response.status_code != 200:
            raise PlatformUnavailableError(
                f"{self.code} answered {response.status_code}",
                reason=f"HTTP_{response.status_code}",
            )
        return data if isinstance(data, dict) else {}


class MetaPageAdapter(_Connected):
    code = "facebook_page"

    def _params(self, **kw: str) -> dict[str, str]:
        return {**kw, "access_token": self.conn.access_token}

    async def resolve(self, url: str) -> ContentRef:
        kind, ident = parse_facebook_url(url)
        if kind == "page":
            page = await self._call("GET", f"{GRAPH}/{ident}", params=self._params(fields="id"))
            return ContentRef(self.code, str(page.get("id")), "channel", url, str(page.get("id")))
        item = await self._call(
            "GET", f"{GRAPH}/{ident}", params=self._params(fields="id,from,permalink_url")
        )
        if not item.get("id"):
            raise ContentNotFoundError("this video is not on a Page you connected")
        owner = (item.get("from") or {}).get("id")
        return ContentRef(self.code, ident, kind, url, str(owner) if owner else None)

    async def read_stats(
        self, refs: list[ContentRef], *, purpose: str = "snapshots"
    ) -> list[StatsReading]:
        out: list[StatsReading] = []
        for ref in refs:
            try:
                meta = await self._call(
                    "GET",
                    f"{GRAPH}/{ref.content_id}",
                    params=self._params(
                        fields="id,from,title,description,created_time,"
                        "likes.summary(true).limit(0),comments.summary(true).limit(0)"
                    ),
                )
                insights = await self._call(
                    "GET",
                    f"{GRAPH}/{ref.content_id}/video_insights",
                    params=self._params(metric="total_video_views"),
                )
            except PlatformUnavailableError as exc:
                if exc.reason in ("HTTP_400", "HTTP_404"):
                    out.append(StatsReading(ref=ref, read_at=utc_now(), available=False))
                    continue
                raise
            views = None
            for metric in insights.get("data") or []:
                if metric.get("name") == "total_video_views":
                    values = metric.get("values") or [{}]
                    views = _int(values[-1].get("value"))
            out.append(
                StatsReading(
                    ref=ref,
                    read_at=utc_now(),
                    available=True,
                    views=views,
                    likes=_int(((meta.get("likes") or {}).get("summary") or {}).get("total_count")),
                    comments=_int(
                        ((meta.get("comments") or {}).get("summary") or {}).get("total_count")
                    ),
                    channel_id=(meta.get("from") or {}).get("id"),
                    title=meta.get("title"),
                    published_at=_when(meta.get("created_time")),
                    description=meta.get("description"),
                    raw_hash=_hash({"insights": insights.get("data"), "id": meta.get("id")}),
                )
            )
        return out

    async def channel_profile(self, conn: Connection | None, channel_id: str) -> ChannelStats:
        page = await self._call(
            "GET",
            f"{GRAPH}/{channel_id}",
            params=self._params(fields="id,name,username,followers_count,about,picture{url}"),
        )
        return ChannelStats(
            platform=self.code,
            channel_id=str(page.get("id")),
            title=page.get("name"),
            handle=page.get("username"),
            followers=_int(page.get("followers_count")),
            description=page.get("about"),
            thumbnail_url=((page.get("picture") or {}).get("data") or {}).get("url"),
        )

    async def recent_items(
        self, conn: Connection | None, channel_id: str, limit: int
    ) -> list[ContentRef]:
        data = await self._call(
            "GET",
            f"{GRAPH}/{channel_id}/videos",
            params=self._params(fields="id,permalink_url", limit=str(max(1, min(50, limit)))),
        )
        return [
            ContentRef(
                self.code,
                str(v["id"]),
                "video",
                "https://www.facebook.com" + str(v.get("permalink_url") or ""),
                channel_id,
            )
            for v in data.get("data") or []
            if v.get("id")
        ][:limit]


class InstagramAdapter(_Connected):
    code = "instagram"

    def _params(self, **kw: str) -> dict[str, str]:
        return {**kw, "access_token": self.conn.access_token}

    async def _media(self, limit: int = 50) -> list[dict[str, Any]]:
        data = await self._call(
            "GET",
            f"{GRAPH}/{self.conn.external_account_id}/media",
            params=self._params(
                fields="id,shortcode,permalink,media_type,timestamp",
                limit=str(max(1, min(50, limit))),
            ),
        )
        return [m for m in data.get("data") or [] if isinstance(m, dict)]

    async def resolve(self, url: str) -> ContentRef:
        kind, ident = parse_instagram_url(url)
        account = self.conn.external_account_id
        if kind == "account":
            return ContentRef(self.code, account, "channel", url, account)
        for media in await self._media():
            if media.get("shortcode") == ident or f"/{ident}/" in str(media.get("permalink")):
                return ContentRef(self.code, str(media["id"]), kind, url, account)
        raise ContentNotFoundError("this post is not on the Instagram account you connected")

    async def read_stats(
        self, refs: list[ContentRef], *, purpose: str = "snapshots"
    ) -> list[StatsReading]:
        out: list[StatsReading] = []
        for ref in refs:
            try:
                meta = await self._call(
                    "GET",
                    f"{GRAPH}/{ref.content_id}",
                    params=self._params(
                        fields="id,owner,caption,like_count,comments_count,timestamp"
                    ),
                )
                insights = await self._call(
                    "GET", f"{GRAPH}/{ref.content_id}/insights", params=self._params(metric="views")
                )
            except PlatformUnavailableError as exc:
                if exc.reason in ("HTTP_400", "HTTP_404"):
                    out.append(StatsReading(ref=ref, read_at=utc_now(), available=False))
                    continue
                raise
            views = None
            for metric in insights.get("data") or []:
                if metric.get("name") == "views":
                    values = metric.get("values") or [{}]
                    views = _int(values[-1].get("value"))
            out.append(
                StatsReading(
                    ref=ref,
                    read_at=utc_now(),
                    available=True,
                    views=views,
                    likes=_int(meta.get("like_count")),
                    comments=_int(meta.get("comments_count")),
                    channel_id=(meta.get("owner") or {}).get("id"),
                    published_at=_when(meta.get("timestamp")),
                    description=meta.get("caption"),
                    raw_hash=_hash({"insights": insights.get("data"), "id": meta.get("id")}),
                )
            )
        return out

    async def channel_profile(self, conn: Connection | None, channel_id: str) -> ChannelStats:
        user = await self._call(
            "GET",
            f"{GRAPH}/{channel_id}",
            params=self._params(
                fields="id,username,followers_count,media_count,biography,profile_picture_url"
            ),
        )
        return ChannelStats(
            platform=self.code,
            channel_id=str(user.get("id")),
            title=user.get("username"),
            handle=user.get("username"),
            followers=_int(user.get("followers_count")),
            video_count=_int(user.get("media_count")),
            description=user.get("biography"),
            thumbnail_url=user.get("profile_picture_url"),
        )

    async def recent_items(
        self, conn: Connection | None, channel_id: str, limit: int
    ) -> list[ContentRef]:
        return [
            ContentRef(
                self.code,
                str(m["id"]),
                "reel" if m.get("media_type") == "VIDEO" else "post",
                str(m.get("permalink") or ""),
                channel_id,
            )
            for m in await self._media(limit)
            if m.get("id")
        ][:limit]


class TikTokAdapter(_Connected):
    code = "tiktok"

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.conn.access_token}"}

    async def resolve(self, url: str) -> ContentRef:
        kind, ident = parse_tiktok_url(url)
        account = self.conn.external_account_id
        if kind == "account":
            return ContentRef(self.code, account, "channel", url, account)
        readings = await self.read_stats([ContentRef(self.code, ident, "video", url, account)])
        if not readings or not readings[0].available:
            raise ContentNotFoundError("this video is not on the TikTok account you connected")
        return ContentRef(self.code, ident, "video", url, account)

    async def read_stats(
        self, refs: list[ContentRef], *, purpose: str = "snapshots"
    ) -> list[StatsReading]:
        out: list[StatsReading] = []
        size = self.manifest.batch_size
        fields = (
            "id,title,video_description,create_time,view_count,like_count,comment_count,share_count"
        )
        for start in range(0, len(refs), size):
            batch = refs[start : start + size]
            data = await self._call(
                "POST",
                f"{TIKTOK_API}/video/query/",
                params={"fields": fields},
                headers=self._auth(),
                json={"filters": {"video_ids": [r.content_id for r in batch]}},
            )
            videos = {str(v.get("id")): v for v in (data.get("data") or {}).get("videos") or []}
            now = utc_now()
            for ref in batch:
                v = videos.get(ref.content_id)
                if v is None:
                    out.append(StatsReading(ref=ref, read_at=now, available=False))
                    continue
                out.append(
                    StatsReading(
                        ref=ref,
                        read_at=now,
                        available=True,
                        views=_int(v.get("view_count")),
                        likes=_int(v.get("like_count")),
                        comments=_int(v.get("comment_count")),
                        shares=_int(v.get("share_count")),
                        channel_id=self.conn.external_account_id,
                        title=v.get("title"),
                        published_at=_when(v.get("create_time")),
                        description=v.get("video_description"),
                        raw_hash=_hash(v),
                    )
                )
        return out

    async def channel_profile(self, conn: Connection | None, channel_id: str) -> ChannelStats:
        data = await self._call(
            "GET",
            f"{TIKTOK_API}/user/info/",
            headers=self._auth(),
            params={
                "fields": "open_id,display_name,username,follower_count,video_count,"
                "bio_description,avatar_url"
            },
        )
        user = (data.get("data") or {}).get("user") or {}
        return ChannelStats(
            platform=self.code,
            channel_id=str(user.get("open_id") or channel_id),
            title=user.get("display_name"),
            handle=user.get("username"),
            followers=_int(user.get("follower_count")),
            video_count=_int(user.get("video_count")),
            description=user.get("bio_description"),
            thumbnail_url=user.get("avatar_url"),
        )

    async def recent_items(
        self, conn: Connection | None, channel_id: str, limit: int
    ) -> list[ContentRef]:
        data = await self._call(
            "POST",
            f"{TIKTOK_API}/video/list/",
            params={"fields": "id,share_url"},
            headers=self._auth(),
            json={"max_count": max(1, min(20, limit))},
        )
        return [
            ContentRef(self.code, str(v["id"]), "video", str(v.get("share_url") or ""), channel_id)
            for v in (data.get("data") or {}).get("videos") or []
            if v.get("id")
        ][:limit]


def query_value(url: str, name: str) -> str | None:
    """A query parameter of ``url`` (callback helpers)."""
    values = parse_qs(urlsplit(url).query).get(name)
    return values[0] if values else None
