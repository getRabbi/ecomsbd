"""Connected-platform adapters: Facebook Page, Instagram, TikTok (V6 WP-H1.2, §0.3).

Each instance is bound to one creator :class:`~app.social.port.Connection`
(its decrypted token). Verified level L2 once the platform's review passes;
until then the manifests say ``verified_views: false`` and live use is
``BLOCKED: META_APP_REVIEW_REQUIRED`` / ``BLOCKED: TIKTOK_APP_APPROVAL_REQUIRED``.
A TikTok connection made through the Sandbox app reads at ``T2``, which pays nothing.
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
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx

from app.core.clock import utc_now
from app.social.models import ConnectionEnvironment
from app.social.oauth import GRAPH, TIKTOK_API, tiktok_profile, tiktok_user_fields
from app.social.port import (
    SANDBOX_LEVEL,
    ChannelStats,
    Connection,
    ContentNotFoundError,
    ContentRef,
    NotOwnVideoError,
    PlatformUnavailableError,
    SocialError,
    StatsReading,
    UnsupportedUrlError,
    get_manifest,
)

__all__ = [
    "InstagramAdapter",
    "MetaPageAdapter",
    "ScopeMissingError",
    "TikTokAdapter",
    "TokenExpiredError",
    "VideoPage",
    "expand_tiktok_url",
    "parse_facebook_url",
    "parse_instagram_url",
    "parse_tiktok_url",
]


class TokenExpiredError(SocialError):
    code = "SOCIAL_TOKEN_EXPIRED"


class ScopeMissingError(SocialError):
    """The creator did not allow this reading. The token is fine: only a new connection
    with that permission ticked helps."""

    code = "SOCIAL_SCOPE_MISSING"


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
    """``("video"|"photo", id)`` or ``("account", @user)``. A photo post is an item like any
    other in the Display API, but its shared link says ``/photo/``. A phone's short share link
    has no id in it: :func:`expand_tiktok_url` first."""
    host, path, _ = _split(url)
    if host != "tiktok.com":
        raise UnsupportedUrlError("not a full TikTok link")
    if (
        len(path) >= 3
        and path[0].startswith("@")
        and path[1] in ("video", "photo")
        and re.fullmatch(r"\d{8,25}", path[2])
    ):
        return path[1], path[2]
    if len(path) == 2 and path[0] == "v" and re.fullmatch(r"\d{8,25}(\.html)?", path[1]):
        return "video", path[1].removesuffix(".html")
    if len(path) == 1 and re.fullmatch(r"@[A-Za-z0-9._]{2,24}", path[0]):
        return "account", path[0]
    raise UnsupportedUrlError("not a TikTok video or account link")


_TIKTOK_SHORT = ("vm.tiktok.com", "vt.tiktok.com")
_MAX_HOPS = 3


def _is_short(url: str) -> bool:
    host, path, _ = _split(url)
    return bool(path) and (host in _TIKTOK_SHORT or (host == "tiktok.com" and path[0] == "t"))


async def expand_tiktok_url(url: str, http: httpx.AsyncClient) -> str:
    """The full link behind ``vm.``/``vt.tiktok.com`` or ``tiktok.com/t/``, which is what a
    phone's Share button copies. Only TikTok's own hosts are ever asked, over https, and the
    page itself is not read. Any other link comes back as it is."""
    if not _is_short(url):
        return url
    link = "https://" + re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", "", url.strip())
    for _ in range(_MAX_HOPS):
        try:
            response = await http.get(link, follow_redirects=False)
        except httpx.HTTPError as exc:
            raise PlatformUnavailableError("TikTok did not answer", reason="NETWORK") from exc
        target = response.headers.get("location")
        if response.status_code not in (301, 302, 303, 307, 308) or not target:
            raise ContentNotFoundError("this TikTok share link leads nowhere")
        link = urljoin(link, target)
        parts = urlsplit(link)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not (host == "tiktok.com" or host.endswith(".tiktok.com")):
            raise UnsupportedUrlError("this share link leaves TikTok")
        if not _is_short(link):
            return link
    raise UnsupportedUrlError("this TikTok share link leads in a circle")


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


@dataclass(frozen=True, slots=True)
class VideoPage:
    """One page of the account's own public videos, newest first."""

    readings: list[StatsReading]
    #: Where the next page starts (TikTok's own number); ``None`` on the last page.
    cursor: int | None


#: Everything the Display API says about a video that a screen here shows.
_TIKTOK_VIDEO_FIELDS = (
    "id,title,video_description,create_time,duration,cover_image_url,share_url,"
    "view_count,like_count,comment_count,share_count"
)


class TikTokAdapter(_Connected):
    """The Display API for one connected account. TikTok only answers for videos that belong
    to the account and are public, so an answer is also the proof of ownership."""

    code = "tiktok"

    @property
    def level(self) -> str:
        """``T2`` through the Sandbox app: shown to the test workspace, never paid on."""
        if self.conn.environment == ConnectionEnvironment.SANDBOX:
            return SANDBOX_LEVEL
        return self.manifest.level

    def _allowed(self, scope: str) -> bool:
        # A connection made before scopes were kept says nothing: TikTok decides.
        return not self.conn.scopes or scope in self.conn.scopes

    async def _ask(self, method: str, path: str, fields: str, body: Any = None) -> dict[str, Any]:
        """One call; the ``data`` of the answer. TikTok says what went wrong in
        ``error.code``; a 401 alone may be a missing permission, not an ended token."""
        await self._wait()
        try:
            response = await self._http.request(
                method,
                f"{TIKTOK_API}/{path}/",
                params={"fields": fields},
                headers={"Authorization": f"Bearer {self.conn.access_token}"},
                **({} if body is None else {"json": body}),
            )
        except httpx.HTTPError as exc:
            raise PlatformUnavailableError("tiktok did not answer", reason="NETWORK") from exc
        try:
            data = response.json()
        except ValueError:
            data = None
        error = data.get("error") if isinstance(data, dict) else None
        code = str(error.get("code") or "") if isinstance(error, dict) else ""
        if code in ("scope_not_authorized", "scope_permission_missed"):
            raise ScopeMissingError("the creator did not allow this")
        if code == "access_token_invalid" or (response.status_code == 401 and not code):
            raise TokenExpiredError("tiktok token no longer valid")
        if response.status_code == 429 or code == "rate_limit_exceeded":
            raise PlatformUnavailableError("tiktok rate limited", reason="RATE_LIMITED")
        if response.status_code != 200 or (code and code != "ok"):
            raise PlatformUnavailableError(
                f"tiktok answered {response.status_code}", reason=f"HTTP_{response.status_code}"
            )
        if not isinstance(data, dict) or not isinstance(data.get("data"), dict):
            # Not "no such video": an answer we cannot read must never count as removed.
            raise PlatformUnavailableError("tiktok's answer cannot be read", reason="HTTP_BAD")
        return data["data"]

    def _reading(self, ref: ContentRef, video: dict[str, Any] | None) -> StatsReading:
        now = utc_now()
        if video is None:
            return StatsReading(ref=ref, read_at=now, available=False)
        caption = str(video.get("video_description") or "").strip()
        return StatsReading(
            ref=ref,
            read_at=now,
            available=True,
            views=_count(video.get("view_count")),
            likes=_count(video.get("like_count")),
            comments=_count(video.get("comment_count")),
            shares=_count(video.get("share_count")),
            channel_id=self.conn.external_account_id,
            title=str(video.get("title") or "").strip() or caption or None,
            published_at=_when(video.get("create_time")),
            description=caption or None,
            # The picture link is new at every call, so it is not part of "what TikTok said".
            raw_hash=_hash({k: v for k, v in video.items() if k != "cover_image_url"}),
            duration_seconds=_count(video.get("duration")),
            cover_url=_https_or_none(video.get("cover_image_url")),
        )

    def _ref(self, video: dict[str, Any]) -> ContentRef:
        video_id = str(video["id"])
        # ``share_url`` carries tracking parameters; the link itself is enough.
        url = str(video.get("share_url") or "").split("?")[0]
        return ContentRef(self.code, video_id, "video", url, self.conn.external_account_id)

    async def resolve(self, url: str) -> ContentRef:
        full = await expand_tiktok_url(url, self._http)
        kind, ident = parse_tiktok_url(full)
        account = self.conn.external_account_id
        if kind == "account":
            return ContentRef(self.code, account, "channel", full.split("?")[0][:300], account)
        link = full.split("?")[0][:300]
        ref = ContentRef(self.code, ident, kind, link, account)
        readings = await self.read_stats([ref])
        if not readings or not readings[0].available:
            raise NotOwnVideoError("this video is not on the TikTok account you connected")
        return ref

    async def read_stats(
        self, refs: list[ContentRef], *, purpose: str = "snapshots"
    ) -> list[StatsReading]:
        if refs and not self._allowed("video.list"):
            raise ScopeMissingError("the creator did not allow reading videos")
        out: list[StatsReading] = []
        size = self.manifest.batch_size
        for start in range(0, len(refs), size):
            batch = refs[start : start + size]
            data = await self._ask(
                "POST",
                "video/query",
                _TIKTOK_VIDEO_FIELDS,
                {"filters": {"video_ids": [r.content_id for r in batch]}},
            )
            videos = {str(v.get("id")): v for v in _videos(data)}
            out.extend(self._reading(ref, videos.get(ref.content_id)) for ref in batch)
        return out

    async def video_page(self, cursor: int | None = None, limit: int = 20) -> VideoPage:
        """The account's public videos, newest first, 20 at most."""
        if not self._allowed("video.list"):
            raise ScopeMissingError("the creator did not allow reading videos")
        body: dict[str, Any] = {"max_count": max(1, min(20, limit))}
        if cursor:
            body["cursor"] = cursor
        data = await self._ask("POST", "video/list", _TIKTOK_VIDEO_FIELDS, body)
        readings = [self._reading(self._ref(v), v) for v in _videos(data) if v.get("id")]
        after = _int(data.get("cursor")) if data.get("has_more") else None
        # The same place again would be a page that never ends.
        return VideoPage(readings, after if after and after != cursor else None)

    async def channel_profile(self, conn: Connection | None, channel_id: str) -> ChannelStats:
        data = await self._ask("GET", "user/info", tiktok_user_fields(self.conn.scopes))
        return tiktok_profile(data.get("user") or {}, channel_id)

    async def recent_items(
        self, conn: Connection | None, channel_id: str, limit: int
    ) -> list[ContentRef]:
        return [r.ref for r in (await self.video_page(limit=limit)).readings][:limit]


def _videos(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [v for v in data.get("videos") or [] if isinstance(v, dict)]


def _count(value: Any) -> int | None:
    """A count TikTok gave, or ``None``: never a 0 it did not say."""
    number = _int(value)
    return number if number is not None and number >= 0 else None


def _https_or_none(value: Any) -> str | None:
    url = str(value or "").strip()
    return url if url.startswith("https://") else None


def query_value(url: str, name: str) -> str | None:
    """A query parameter of ``url`` (callback helpers)."""
    values = parse_qs(urlsplit(url).query).get(name)
    return values[0] if values else None
