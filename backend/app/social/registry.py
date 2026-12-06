"""Which adapter serves a platform, and whether it may (ADR 0010).

An adapter is served only when its manifest flag is on and it is configured;
otherwise :class:`PlatformUnavailableError` carries the reason (``FLAG_OFF`` or
the manifest's ``blocked_code``, e.g. ``YOUTUBE_API_KEY_REQUIRED``). Tests and
local runs install doubles with :func:`override`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.config import Settings
from app.social.port import (
    PLATFORM_CODES,
    PlatformManifest,
    PlatformUnavailableError,
    SocialPlatform,
    UnsupportedUrlError,
    get_manifest,
)

__all__ = ["clear_overrides", "cpm_supported", "override", "platform_for", "status"]

_OVERRIDES: dict[str, SocialPlatform] = {}


def override(code: str, adapter: SocialPlatform) -> None:
    _OVERRIDES[code] = adapter


def clear_overrides() -> None:
    _OVERRIDES.clear()


def _configured(code: str, settings: Settings) -> bool:
    if code in _OVERRIDES:
        return True
    if code == "youtube":
        return settings.youtube_api_key is not None
    # Meta and TikTok: live adapters wait for app review (WP-H1.2, BLOCKED codes).
    return False


async def platform_for(
    code: str, db: AsyncSession, settings: Settings, **kw: Any
) -> SocialPlatform:
    if code not in PLATFORM_CODES:
        raise UnsupportedUrlError(f"unknown platform {code}")
    manifest = get_manifest(code)
    if not await FeatureFlagService(db).is_enabled(FlagKey(manifest.flag)):
        raise PlatformUnavailableError(f"{code} is off", reason="FLAG_OFF")
    if code in _OVERRIDES:
        return _OVERRIDES[code]
    if not _configured(code, settings):
        raise PlatformUnavailableError(f"{code} is not available", reason=manifest.blocked_code)
    from app.social.youtube import YouTubePublic

    return YouTubePublic(settings, **kw)


def cpm_supported(manifest: PlatformManifest, *, connection_live: bool) -> bool:
    """Spec H3 / invariant 2: verified views declared, and a live connection where needed."""
    return manifest.verified_views and (connection_live or not manifest.needs_connection)


async def status(db: AsyncSession, settings: Settings) -> list[dict[str, Any]]:
    """Every platform's manifest and whether it serves now (admin + creator screens)."""
    flags = FeatureFlagService(db)
    out = []
    for code in PLATFORM_CODES:
        manifest = get_manifest(code)
        on = await flags.is_enabled(FlagKey(manifest.flag))
        configured = _configured(code, settings)
        out.append(
            {
                **manifest.as_dict(),
                "flag_on": on,
                "configured": configured,
                "available": on and configured,
                "blocked": None if configured else manifest.blocked_code,
            }
        )
    return out
