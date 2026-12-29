"""A creator's TikTok accounts (``/v1/social/tiktok``).

What the Studio shows before and after connecting, the last step of connecting (the ticket
from TikTok's callback, :mod:`app.social.oauth`), the account's own public videos page by
page, choosing videos for the portfolio, and a manual refresh. Disconnecting is
``DELETE /v1/social/connections/{id}``. No answer holds a token.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import DbSession, SettingsDep
from app.api.v1.hire_access import social_errors
from app.api.v1.social import Manager, Viewer
from app.common.cache import RateLimiter
from app.core.clock import utc_now
from app.core.errors import ConflictError, NotFoundError, RateLimitedError, ValidationError
from app.core.logging import get_logger
from app.creator_profiles.models import PortfolioItem
from app.creator_profiles.service import ProfileService
from app.metrics import tracking
from app.social import oauth, tiktok
from app.social.connected import TikTokAdapter
from app.social.connections import ConnectionService
from app.social.models import ConnectionEnvironment, SocialChannel, SocialConnection
from app.social.port import ContentRef, PlatformUnavailableError, SocialError, StatsReading

__all__ = ["router"]

router = APIRouter(prefix="/social/tiktok", tags=["social"])
log = get_logger(__name__)

#: TikTok videos a creator can keep in the portfolio.
MAX_PICKED = 60
#: Refreshes by hand: one a minute, twenty an hour, per account.
_REFRESH_LIMITS = ((1, 60), (20, 3600))


class Finish(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket: str = Field(min_length=16, max_length=64)


class Pick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video_ids: list[Annotated[str, Field(pattern=r"^\d{8,25}$")]] = Field(
        min_length=1, max_length=20
    )


def _profile(channel: SocialChannel | None) -> dict[str, Any] | None:
    """Only what TikTok gave: a field the creator did not allow is ``None``."""
    if channel is None:
        return None
    return {
        "channel_row_id": channel.id,
        "display_name": channel.title,
        "username": channel.handle,
        "avatar_url": channel.thumbnail_url,
        "bio": channel.bio,
        "is_verified": channel.is_verified,
        "followers": channel.followers,
        "following": channel.following,
        "likes_total": channel.likes_total,
        "video_count": channel.video_count,
        "profile_url": channel.url if channel.handle else None,
        "read_at": channel.stats_read_at,
    }


async def _channels(db: DbSession, tenant_id: uuid.UUID) -> dict[uuid.UUID | None, SocialChannel]:
    rows = await db.scalars(
        sa.select(SocialChannel).where(
            SocialChannel.tenant_id == tenant_id, SocialChannel.platform == tiktok.PLATFORM
        )
    )
    return {c.connection_id: c for c in rows.all()}


async def _account(db: DbSession, row: SocialConnection) -> dict[str, Any]:
    channel = (await _channels(db, row.tenant_id)).get(row.id)
    return {**tiktok.connection_state(row), "profile": _profile(channel)}


async def _mine(db: DbSession, settings: SettingsDep, connection_id: uuid.UUID) -> SocialConnection:
    row = await ConnectionService(db, settings).get(connection_id)
    if row.platform != tiktok.PLATFORM:
        raise NotFoundError()
    return row


@router.get("", summary="TikTok: can I connect, and my connected accounts")
async def overview(principal: Viewer, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    environment, why = await tiktok.available(db, settings, tenant_id)
    rows = [
        r for r in await ConnectionService(db, settings).live() if r.platform == tiktok.PLATFORM
    ]
    channels = await _channels(db, tenant_id) if rows else {}
    return {
        "available": environment is not None,
        "reason": why,
        "sandbox": environment == ConnectionEnvironment.SANDBOX,
        "scopes": list(oauth.TIKTOK_SCOPES),
        "accounts": [
            {**tiktok.connection_state(r), "profile": _profile(channels.get(r.id))} for r in rows
        ],
    }


@router.post("/finish", summary="Finish connecting, signed in as the person who started")
async def finish(
    body: Finish, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    """``outcome``: ``connected``, ``expired`` (start again), ``claimed`` (another workspace
    has this account) or ``failed``."""
    taken = await oauth.take_ticket(
        body.ticket,
        tenant_id=principal.require_tenant(),
        user_id=principal.user_id,
        settings=settings,
    )
    if taken is None or taken[0].platform != tiktok.PLATFORM:
        return {"outcome": "expired", "account": None}
    state, code = taken
    try:
        async with db.begin_nested():
            (row,) = await ConnectionService(db, settings).complete(state, code)
    except ConflictError:
        return {"outcome": "claimed", "account": None}
    except SocialError as exc:
        reason = str(getattr(exc, "reason", None) or exc.code)
        log.warning("tiktok: connection failed", extra={"reason": reason})
        return {"outcome": "failed", "account": None}
    await ProfileService(db, settings, state.tenant_id).changed()
    return {"outcome": "connected", "account": await _account(db, row)}


async def limited(scope: str, identity: str, limits: tuple[tuple[int, int], ...]) -> None:
    for limit, window in limits:
        hit = await RateLimiter().hit(scope, identity, limit=limit, window_seconds=window)
        if not hit.allowed:
            raise RateLimitedError(
                "It was refreshed a moment ago. Try again shortly.",
                retry_after_seconds=hit.retry_after_seconds,
                message_bn="একটু আগেই রিফ্রেশ করা হয়েছে। কিছুক্ষণ পরে আবার চেষ্টা করুন।",
            )


@router.post("/{connection_id}/refresh", summary="Read my profile and chosen videos now")
async def refresh(
    connection_id: uuid.UUID, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    row = await _mine(db, settings, connection_id)
    await limited("tiktok:refresh", str(row.id), _REFRESH_LIMITS)
    channel = (await _channels(db, row.tenant_id)).get(row.id)
    if channel is None:
        raise NotFoundError()
    items = (
        await db.scalars(
            sa.select(PortfolioItem)
            .where(
                PortfolioItem.tenant_id == row.tenant_id,
                PortfolioItem.channel_row_id == channel.id,
            )
            .limit(MAX_PICKED * 2)
        )
    ).all()
    account = row.external_account_id
    with social_errors():
        adapter = await tiktok.open_accounts(db, settings, row.tenant_id, connection_id=row.id)
        try:
            stats = await adapter.channel_profile(None, account)
            may_read = "video.list" not in tiktok.missing_scopes(row.scopes)
            refs = [ContentRef(i.platform, i.content_id, i.kind, i.url, account) for i in items]
            readings = await adapter.read_stats(refs) if refs and may_read else []
        finally:
            await adapter.aclose()
    now = utc_now()
    tiktok.apply_profile(channel, stats, now)
    row.last_synced_at, row.last_error = now, None
    read = await tracking.store_readings(
        db, items, readings, level=adapter.level, now=now, settings=settings
    )
    await ProfileService(db, settings, row.tenant_id).changed()
    return {**await _account(db, row), "videos_read": read}


def _video(reading: StatsReading, item: PortfolioItem | None) -> dict[str, Any]:
    return {
        "video_id": reading.ref.content_id,
        "url": reading.ref.url,
        "title": reading.title,
        "cover_url": reading.cover_url,
        "published_at": reading.published_at,
        "duration_seconds": reading.duration_seconds,
        "views": reading.views,
        "likes": reading.likes,
        "comments": reading.comments,
        "shares": reading.shares,
        "read_at": reading.read_at,
        "item_id": item.id if item is not None and item.source != "HIRE" else None,
    }


async def _known(
    db: DbSession, tenant_id: uuid.UUID, video_ids: list[str]
) -> dict[str, PortfolioItem]:
    rows = await db.scalars(
        sa.select(PortfolioItem).where(
            PortfolioItem.tenant_id == tenant_id,
            PortfolioItem.platform == tiktok.PLATFORM,
            PortfolioItem.content_id.in_(video_ids),
        )
    )
    return {r.content_id: r for r in rows.all()}


@router.get("/{connection_id}/videos", summary="My public TikTok videos, newest first")
async def videos(
    connection_id: uuid.UUID,
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    cursor: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, Any]:
    """Straight from TikTok and not stored: only a chosen video is."""
    row = await _mine(db, settings, connection_id)
    await limited("tiktok:videos", str(row.id), ((30, 60),))
    with social_errors():
        adapter = await tiktok.open_accounts(db, settings, row.tenant_id, connection_id=row.id)
        try:

            async def page(one: TikTokAdapter) -> Any:
                return await one.video_page(cursor)

            found = await adapter.call(row.external_account_id, page)
        finally:
            await adapter.aclose()
    known = await _known(db, row.tenant_id, [r.ref.content_id for r in found.readings])
    return {
        "items": [_video(r, known.get(r.ref.content_id)) for r in found.readings],
        "cursor": found.cursor,
        "sandbox": row.environment == ConnectionEnvironment.SANDBOX,
    }


@router.post("/{connection_id}/import", summary="Put chosen videos in my portfolio")
async def pick(
    connection_id: uuid.UUID, body: Pick, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    """TikTok is asked about each id with this account's token, and answers only for the
    account's own public videos: anything else comes back in ``missing``."""
    row = await _mine(db, settings, connection_id)
    channel = (await _channels(db, row.tenant_id)).get(row.id)
    if channel is None:
        raise NotFoundError()
    ids = list(dict.fromkeys(body.video_ids))
    known = await _known(db, row.tenant_id, ids)
    shown = await db.scalar(
        sa.select(sa.func.count())
        .select_from(PortfolioItem)
        .where(
            PortfolioItem.tenant_id == row.tenant_id,
            PortfolioItem.platform == tiktok.PLATFORM,
            PortfolioItem.source != "HIRE",
        )
    )
    new = [i for i in ids if i not in known or known[i].source == "HIRE"]
    if int(shown or 0) + len(new) > MAX_PICKED:
        raise ValidationError(
            f"A portfolio holds {MAX_PICKED} TikTok videos: remove one first",
            details={"field": "video_ids", "reason": "limit", "limit": MAX_PICKED},
            message_bn=f"পোর্টফোলিওতে সর্বোচ্চ {MAX_PICKED}টি TikTok ভিডিও রাখা যায়: আগে একটি সরান",
        )
    account = row.external_account_id
    name = channel.handle
    refs = [
        ContentRef(
            tiktok.PLATFORM,
            i,
            "video",
            # The link TikTok uses; a player link when the @name was not allowed.
            f"https://www.tiktok.com/@{name}/video/{i}"
            if name
            else f"https://www.tiktok.com/player/v1/{i}",
            account,
        )
        for i in ids
    ]
    with social_errors():
        adapter = await tiktok.open_accounts(db, settings, row.tenant_id, connection_id=row.id)
        try:
            readings = await adapter.read_stats(refs)
        finally:
            await adapter.aclose()
        if refs and not readings:
            raise PlatformUnavailableError("tiktok did not answer", reason="NETWORK")
    mine = {r.ref.content_id: r for r in readings if r.available}
    rows: list[PortfolioItem] = []
    for ref in refs:
        if ref.content_id not in mine:
            continue
        item = known.get(ref.content_id)
        if item is None:
            item = PortfolioItem(
                tenant_id=row.tenant_id,
                platform=ref.platform,
                content_id=ref.content_id,
                kind=ref.kind,
                url=ref.url[:300],
            )
            db.add(item)
        item.source = "PICK"
        item.hidden = False
        item.channel_row_id = channel.id
        rows.append(item)
    await db.flush()
    now = utc_now()
    await tracking.store_readings(
        db, rows, mine.values(), level=adapter.level, now=now, settings=settings
    )
    await tracking.follow(db, rows, now, settings)
    await ProfileService(db, settings, row.tenant_id).changed()
    return {
        "added": [r.id for r in rows],
        "missing": [i for i in ids if i not in mine],
    }
