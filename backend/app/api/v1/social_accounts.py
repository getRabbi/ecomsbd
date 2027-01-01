"""A creator's accounts on every platform, in one place (``/v1/social/accounts``).

One list says for YouTube, Facebook, Instagram and TikTok whether the creator can connect now
and what is connected, with the account's own numbers and when they were read. The last step
of every login is here too (the ticket from the callback, :mod:`app.social.oauth`), a refresh
by hand and leaving. No answer holds a token.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import DbSession, SettingsDep
from app.api.v1.hire_access import social_errors
from app.api.v1.social import Manager, Viewer
from app.common.cache import RateLimiter
from app.core.errors import ConflictError, RateLimitedError
from app.core.logging import get_logger
from app.creator_profiles.jobs import sync_channel
from app.creator_profiles.service import ProfileService
from app.creators.service import CreatorService
from app.social import oauth, registry
from app.social.channels import ChannelService
from app.social.connections import ConnectionService
from app.social.models import ChannelStatus, ConnectionStatus, SocialChannel, SocialConnection
from app.social.port import SANDBOX_LEVEL, SocialError, get_manifest

__all__ = ["finish_login", "limited", "router"]

router = APIRouter(prefix="/social", tags=["social"])
log = get_logger(__name__)

#: The order on the screens.
_ORDER = ("facebook_page", "youtube", "instagram", "tiktok")
_SCOPES = {
    "facebook_page": oauth.META_SCOPES,
    "instagram": oauth.INSTAGRAM_SCOPES,
    "tiktok": oauth.TIKTOK_SCOPES,
}
#: Refreshes by hand: one a minute, twenty an hour, per account.
_REFRESH_LIMITS = ((1, 60), (20, 3600))
#: A refresh by hand answers while the creator waits; the hourly job reads the rest.
_REFRESH_ITEMS = 12


class Finish(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket: str = Field(min_length=16, max_length=64)


async def limited(scope: str, identity: str, limits: tuple[tuple[int, int], ...]) -> None:
    for limit, window in limits:
        hit = await RateLimiter().hit(scope, identity, limit=limit, window_seconds=window)
        if not hit.allowed:
            raise RateLimitedError(
                "It was refreshed a moment ago. Try again shortly.",
                retry_after_seconds=hit.retry_after_seconds,
                message_bn="একটু আগেই রিফ্রেশ করা হয়েছে। কিছুক্ষণ পরে আবার চেষ্টা করুন।",
            )


def _account(channel: SocialChannel, connection: SocialConnection | None) -> dict[str, Any]:
    """One account for its owner. A number the platform did not give is ``None``, never 0."""
    if channel.status != ChannelStatus.VERIFIED:
        state = "PENDING"
    elif get_manifest(channel.platform).needs_connection and (
        connection is None or connection.status != ConnectionStatus.LIVE
    ):
        state = "EXPIRED"
    else:
        state = "LIVE"
    asked = _SCOPES.get(channel.platform, ())
    given = (connection.scopes or []) if connection is not None else asked
    return {
        "id": channel.id,
        "state": state,
        "name": channel.title,
        "username": channel.handle,
        "avatar_url": channel.thumbnail_url,
        "url": channel.url,
        "followers": channel.followers,
        "following": channel.following,
        "likes_total": channel.likes_total,
        "video_count": channel.video_count,
        "view_count": channel.view_count,
        "is_verified": channel.is_verified,
        "read_at": channel.stats_read_at,
        "sandbox": channel.verified_level == SANDBOX_LEVEL,
        "missing_scopes": [s for s in asked if s not in given],
    }


async def _accounts(db: DbSession, tenant_id: uuid.UUID) -> dict[str, list[dict[str, Any]]]:
    rows = (
        await db.execute(
            sa.select(SocialChannel, SocialConnection)
            .outerjoin(SocialConnection, SocialConnection.id == SocialChannel.connection_id)
            .where(
                SocialChannel.tenant_id == tenant_id,
                SocialChannel.status != ChannelStatus.REMOVED,
            )
            .order_by(SocialChannel.created_at)
        )
    ).tuples()
    out: dict[str, list[dict[str, Any]]] = {}
    for channel, connection in rows.all():
        out.setdefault(channel.platform, []).append(_account(channel, connection))
    return out


@router.get("/accounts", summary="Every platform: can I connect it, and what is connected")
async def accounts(principal: Viewer, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    status = {p["code"]: p for p in await registry.status(db, settings, tenant_id=tenant_id)}
    mine = await _accounts(db, tenant_id)
    return {
        "platforms": [
            {
                "code": code,
                "name": status[code]["name"],
                #: Sign in at the platform; ``code``: a code in the description proves it.
                "connect": "login"
                if status[code]["login"]
                else "code"
                if code == "youtube" and status[code]["available"]
                else None,
                "accounts": mine.get(code, []),
            }
            for code in _ORDER
        ]
    }


async def finish_login(
    body: Finish, principal: Manager, db: DbSession, settings: SettingsDep
) -> tuple[str, str | None, Sequence[SocialChannel]]:
    """``(outcome, platform, channels)``. ``connected``, ``expired`` (start again),
    ``claimed`` (another workspace has it), ``nothing`` (the login holds no account we can
    follow) or ``failed``."""
    tenant_id = principal.require_tenant()
    taken = await oauth.take_ticket(
        body.ticket, tenant_id=tenant_id, user_id=principal.user_id, settings=settings
    )
    if taken is None:
        return "expired", None, []
    state, code = taken
    try:
        async with db.begin_nested():
            channels = await ConnectionService(db, settings).connect(state, code)
    except ConflictError:
        return "claimed", state.platform, []
    except oauth.NothingToConnectError:
        return "nothing", state.platform, []
    except SocialError as exc:
        reason = str(getattr(exc, "reason", None) or exc.code)
        log.warning(
            "social: connection failed", extra={"platform": state.platform, "reason": reason}
        )
        return "failed", state.platform, []
    await CreatorService(db).channel_connected(tenant_id)
    await ProfileService(db, settings, tenant_id).changed()
    # Before the answer: the screen reads the accounts and the next onboarding step right away.
    await db.commit()
    return "connected", state.platform, channels


@router.post("/connections/finish", summary="Finish a login, signed in as who started it")
async def finish(
    body: Finish, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    outcome, platform, channels = await finish_login(body, principal, db, settings)
    return {
        "outcome": outcome,
        "platform": platform,
        "account_ids": [channel.id for channel in channels],
    }


async def _one(db: DbSession, tenant_id: uuid.UUID, account_id: uuid.UUID) -> dict[str, Any]:
    found = await _accounts(db, tenant_id)
    return next(a for group in found.values() for a in group if a["id"] == account_id)


@router.post("/accounts/{account_id}/refresh", summary="Read this account's numbers now")
async def refresh(
    account_id: uuid.UUID, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    await ChannelService(db, settings).get(account_id)
    await limited("social:refresh", str(account_id), _REFRESH_LIMITS)
    # No database connection waits while the platform answers.
    await db.commit()
    with social_errors():
        await sync_channel(account_id, limit=_REFRESH_ITEMS)
    db.expire_all()
    return await _one(db, principal.require_tenant(), account_id)


@router.delete("/accounts/{account_id}", status_code=204, summary="Disconnect this account")
async def leave(
    account_id: uuid.UUID, principal: Manager, db: DbSession, settings: SettingsDep
) -> Response:
    service = ChannelService(db, settings)
    await service.remove(await service.get(account_id))
    await ProfileService(db, settings, principal.require_tenant()).changed()
    await db.commit()
    return Response(status_code=204)
