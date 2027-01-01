"""Which adapter serves a platform, and whether it may (ADR 0010).

An adapter is served only when its manifest flag is on and it is configured;
otherwise :class:`PlatformUnavailableError` carries the reason (``FLAG_OFF`` or
the manifest's ``blocked_code``, e.g. ``YOUTUBE_API_KEY_REQUIRED``). Tests and
local runs install doubles with :func:`override`.

With a ``tenant_id`` the flag is that workspace's, so a platform can be on for one workspace
before it is on for all. A test workspace uses TikTok's Sandbox app (:mod:`app.social.tiktok`).
"""

from __future__ import annotations

import uuid
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.config import Settings
from app.social.oauth import login_configured
from app.social.port import (
    PLATFORM_CODES,
    Connection,
    PlatformManifest,
    PlatformUnavailableError,
    SocialPlatform,
    UnsupportedUrlError,
    get_manifest,
)

__all__ = [
    "clear_overrides",
    "cpm_supported",
    "overridden",
    "override",
    "platform_for",
    "status",
]

_OVERRIDES: dict[str, SocialPlatform] = {}


def override(code: str, adapter: SocialPlatform) -> None:
    _OVERRIDES[code] = adapter


def clear_overrides() -> None:
    _OVERRIDES.clear()


def overridden(code: str) -> bool:
    return code in _OVERRIDES


def _configured(code: str, settings: Settings) -> bool:
    if code in _OVERRIDES:
        return True
    if code == "youtube":
        return settings.youtube_api_key is not None
    if code in ("facebook_page", "instagram"):
        # Until Meta's App Review only people with a role on the app get through the login.
        return login_configured(code, settings) and settings.social_token_enc_key is not None
    # Live use waits for TikTok app approval (BLOCKED: TIKTOK_APP_APPROVAL_REQUIRED).
    from app.social.tiktok import is_configured

    return is_configured(settings)


async def platform_for(
    code: str,
    db: AsyncSession,
    settings: Settings,
    *,
    connection: Connection | None = None,
    http: httpx.AsyncClient | None = None,
    tenant_id: uuid.UUID | None = None,
) -> SocialPlatform:
    if code not in PLATFORM_CODES:
        raise UnsupportedUrlError(f"unknown platform {code}")
    manifest = get_manifest(code)
    if not await FeatureFlagService(db).is_enabled(FlagKey(manifest.flag), tenant_id=tenant_id):
        raise PlatformUnavailableError(f"{code} is off", reason="FLAG_OFF")
    if code in _OVERRIDES:
        return _OVERRIDES[code]
    if not _configured(code, settings):
        raise PlatformUnavailableError(f"{code} is not available", reason=manifest.blocked_code)
    if code == "youtube":
        from app.social.youtube import YouTubePublic

        return YouTubePublic(settings, http=http)
    if code == "tiktok" and tenant_id is not None:
        from app.social.tiktok import open_accounts

        return await open_accounts(db, settings, tenant_id)
    if connection is None:
        raise PlatformUnavailableError(f"{code} needs a connection", reason="NOT_CONNECTED")
    from app.social.connected import InstagramAdapter, MetaPageAdapter, TikTokAdapter

    client = http or httpx.AsyncClient(timeout=20.0)
    if code == "facebook_page":
        return MetaPageAdapter(connection, http=client)
    if code == "instagram":
        return InstagramAdapter(connection, http=client)
    return TikTokAdapter(connection, http=client)


def cpm_supported(manifest: PlatformManifest, *, connection_live: bool) -> bool:
    """Spec H3 / invariant 2: verified views declared, and a live connection where needed."""
    return manifest.verified_views and (connection_live or not manifest.needs_connection)


async def status(
    db: AsyncSession, settings: Settings, *, tenant_id: uuid.UUID | None = None
) -> list[dict[str, Any]]:
    """Every platform's manifest and whether it serves now (admin + creator screens), for one
    workspace when it is given. ``login``: the creator can connect by signing in there."""
    flags = FeatureFlagService(db)
    out = []
    for code in PLATFORM_CODES:
        manifest = get_manifest(code)
        on = await flags.is_enabled(FlagKey(manifest.flag), tenant_id=tenant_id)
        configured = _configured(code, settings)
        if code == "tiktok" and tenant_id is not None and code not in _OVERRIDES:
            from app.social.tiktok import environment_for

            configured = await environment_for(db, settings, tenant_id) is not None
        out.append(
            {
                **manifest.as_dict(),
                "flag_on": on,
                "configured": configured,
                "available": on and configured,
                "login": on and configured and login_configured(code, settings),
                "blocked": None if configured else manifest.blocked_code,
            }
        )
    return out
