"""The ``SocialPlatform`` port, its manifests and value types (V6 spec §6.2, ADR 0010).

A manifest says what an adapter can do; code reads capabilities only from it.
A capability a manifest does not declare (or declares ``false``) is unsupported:
CPM needs ``verified_views: true`` and, where ``needs_connection``, a live
connection. Adapters never write money; they read, and ``metrics`` stores the
readings as append-only snapshots.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

import yaml

__all__ = [
    "PLATFORM_CODES",
    "SANDBOX_LEVEL",
    "ChannelStats",
    "Connection",
    "ContentNotFoundError",
    "ContentRef",
    "PlatformManifest",
    "PlatformUnavailableError",
    "QuotaExhaustedError",
    "SocialError",
    "SocialPlatform",
    "StatsReading",
    "UnsupportedUrlError",
    "get_manifest",
    "manifests",
    "withheld_from_shops",
    "withheld_platforms",
]

PLATFORM_CODES = ("youtube", "facebook_page", "instagram", "tiktok")
#: The level of a number read through TikTok's Sandbox app. It is not ``L1`` or ``L2``, so
#: settlement, "verified" labels, public pages and view models all leave it out.
SANDBOX_LEVEL = "T2"
_DIR = Path(__file__).resolve().parent / "manifests"


class SocialError(Exception):
    """Base for adapter failures. Messages never carry tokens or keys."""

    code = "SOCIAL_ERROR"


class UnsupportedUrlError(SocialError):
    code = "SOCIAL_URL_UNSUPPORTED"


class ContentNotFoundError(SocialError):
    code = "SOCIAL_CONTENT_NOT_FOUND"


class NotOwnVideoError(ContentNotFoundError):
    """Not a public video of the connected account: TikTok only answers for its own."""


class PlatformUnavailableError(SocialError):
    """The adapter is off, not approved, unconfigured or its API failed. Retry later."""

    code = "SOCIAL_PLATFORM_UNAVAILABLE"

    def __init__(self, message: str, *, reason: str | None = None) -> None:
        super().__init__(message)
        #: e.g. ``YOUTUBE_API_KEY_REQUIRED``, ``FLAG_OFF``, ``HTTP_503``.
        self.reason = reason


class QuotaExhaustedError(SocialError):
    code = "SOCIAL_QUOTA_EXHAUSTED"


@dataclass(frozen=True, slots=True)
class PlatformManifest:
    code: str
    name: str
    flag: str
    level: str
    verified_views: bool
    needs_connection: bool
    account_types: tuple[str, ...]
    batch_size: int
    quota_cost: dict[str, int]
    audience_breakdown: bool
    embed: bool
    rate_limit: dict[str, int]
    blocked_code: str | None = None
    #: Whether a shop may be shown this platform's numbers of a creator's post.
    shop_sees_numbers: bool = True

    def cost(self, operation: str) -> int:
        return int(self.quota_cost.get(operation, 1))

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "level": self.level,
            "verified_views": self.verified_views,
            "needs_connection": self.needs_connection,
            "account_types": list(self.account_types),
            "batch_size": self.batch_size,
            "audience_breakdown": self.audience_breakdown,
            "embed": self.embed,
        }


def _manifest(raw: dict[str, Any]) -> PlatformManifest:
    code = str(raw["code"])
    if code not in PLATFORM_CODES:
        raise ValueError(f"unknown platform manifest {code}")
    level = str(raw["level"])
    if level not in ("L1", "L2"):
        raise ValueError(f"{code}: an adapter reads at L1 or L2")
    return PlatformManifest(
        code=code,
        name=str(raw["name"]),
        flag=str(raw["flag"]),
        level=level,
        verified_views=bool(raw["verified_views"]),
        needs_connection=bool(raw["needs_connection"]),
        account_types=tuple(str(a) for a in raw["account_types"]),
        batch_size=int(raw["batch_size"]),
        quota_cost={str(k): int(v) for k, v in (raw.get("quota_cost") or {}).items()},
        audience_breakdown=bool(raw.get("audience_breakdown", False)),
        embed=bool(raw.get("embed", False)),
        rate_limit={str(k): int(v) for k, v in (raw.get("rate_limit") or {}).items()},
        blocked_code=raw.get("blocked_code"),
        shop_sees_numbers=bool(raw.get("shop_sees_numbers", True)),
    )


@lru_cache(maxsize=1)
def manifests() -> dict[str, PlatformManifest]:
    found = {}
    for path in sorted(_DIR.glob("*.yaml")):
        manifest = _manifest(yaml.safe_load(path.read_text(encoding="utf-8")))
        if path.stem != manifest.code:
            raise ValueError(f"{path.name}: file name must be the platform code")
        found[manifest.code] = manifest
    if set(found) != set(PLATFORM_CODES):
        raise ValueError("a manifest is missing")
    return found


def get_manifest(code: str) -> PlatformManifest:
    return manifests()[code]


def withheld_from_shops(code: str | None) -> str | None:
    """Why a shop is not shown this platform's numbers, or ``None`` when it may see them."""
    manifest = manifests().get(code or "")
    if manifest is None or manifest.shop_sees_numbers:
        return None
    return manifest.blocked_code or "NOT_APPROVED"


def withheld_platforms() -> list[str]:
    return [code for code in PLATFORM_CODES if withheld_from_shops(code)]


@dataclass(frozen=True, slots=True)
class ContentRef:
    """One piece of content on a platform: a video, Short, Reel, live or post."""

    platform: str
    content_id: str
    kind: str
    url: str
    #: The owning channel/page/account id, once the platform said it.
    channel_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "content_id": self.content_id,
            "kind": self.kind,
            "url": self.url,
            "channel_id": self.channel_id,
        }


@dataclass(frozen=True, slots=True)
class StatsReading:
    """What the platform said about one piece of content at ``read_at``."""

    ref: ContentRef
    read_at: datetime
    #: False when the platform no longer returns it (removed, private, wrong id).
    available: bool
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    channel_id: str | None = None
    title: str | None = None
    published_at: datetime | None = None
    privacy: str | None = None
    #: Only for ownership checks; never stored.
    description: str | None = None
    #: sha256 of the platform's raw item (``metric_snapshots.raw_hash``).
    raw_hash: str | None = None
    duration_seconds: int | None = None
    #: The platform's own picture link; TikTok's stops working after about six hours.
    cover_url: str | None = None


@dataclass(frozen=True, slots=True)
class ChannelStats:
    platform: str
    channel_id: str
    title: str | None = None
    handle: str | None = None
    #: Subscribers/followers; ``None`` when the platform hides the count.
    followers: int | None = None
    video_count: int | None = None
    view_count: int | None = None
    #: Only for ownership checks; never stored.
    description: str | None = None
    thumbnail_url: str | None = None
    following: int | None = None
    #: Likes on everything the account has posted.
    likes_total: int | None = None
    is_verified: bool | None = None
    profile_url: str | None = None


@dataclass(frozen=True, slots=True)
class Connection:
    """A creator's live OAuth connection, with its token already decrypted."""

    platform: str
    external_account_id: str
    access_token: str = field(repr=False)
    scopes: tuple[str, ...] = ()
    #: ``PRODUCTION`` or ``SANDBOX`` (:class:`app.social.models.ConnectionEnvironment`).
    environment: str = "PRODUCTION"


class SocialPlatform(Protocol):
    code: str
    manifest: PlatformManifest

    async def resolve(self, url: str) -> ContentRef: ...

    async def read_stats(
        self, refs: list[ContentRef], *, purpose: str = "snapshots"
    ) -> list[StatsReading]: ...

    async def channel_profile(self, conn: Connection | None, channel_id: str) -> ChannelStats: ...

    async def recent_items(
        self, conn: Connection | None, channel_id: str, limit: int
    ) -> list[ContentRef]: ...
