"""Marketplace V2: ``/v1/market/today``, one request for the top of both homes.

``GET    /market/today``              Today cards, the picks of the day and, for a shop, the
                                      videos that sold
``POST   /market/today``              show a card (multipart: photo, kind, line, …)
``POST   /market/today/{id}/end``     take my own card down
``POST   /market/today/{id}/report``  hide it for me and tell staff

``market_today_enabled`` (global, or per workspace) off: no cards (``enabled: false``) and nobody posts, ends or
reports; the picks and the sold videos go on.
"""

from __future__ import annotations

import contextlib
import json
import uuid
from datetime import datetime
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import DbSession, Principal, SettingsDep, get_tenant_principal
from app.api.v1.discovery import deal_rows
from app.api.v1.market import _public_view
from app.api.v1.network_access import NetworkViewer
from app.common.cache import RateLimiter, get_cache
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ErrorCode, ForbiddenError, NotFoundError, RateLimitedError
from app.creators.models import MarketFollow
from app.discovery import daily
from app.discovery.creator_cards import creator_cards
from app.discovery.feed import chip_text
from app.market import today
from app.market.deal_models import Party
from app.market.listings import MAX_IMAGE_BYTES
from app.tenants.models import NetworkStatus, Tenant
from app.tenants.roles import Permission

router = APIRouter(prefix="/market/today", tags=["market-today"])

POSTS_PER_HOUR = 10
REPORTS_PER_HOUR = 20
#: The five creator cards of a shop's day, as they are shown: prices and numbers may be
#: this old, as in the feed. What the shop did with them is read every time.
CARDS_SECONDS = 600


async def _me(db: DbSession, principal: Principal) -> Tenant:
    tenant = await db.get(Tenant, principal.require_tenant())
    if tenant is None:
        raise NotFoundError("Workspace not found")
    return tenant


async def _on(db: DbSession, principal: Principal) -> bool:
    """On for everyone, or for this workspace alone: its own row wins over the global one."""
    return await FeatureFlagService(db).is_enabled(
        FlagKey.MARKET_TODAY_ENABLED, tenant_id=principal.tenant_id
    )


async def today_on(
    principal: Annotated[Principal, Depends(get_tenant_principal)], db: DbSession
) -> None:
    if not await _on(db, principal):
        raise ForbiddenError(code=ErrorCode.FEATURE_DISABLED, details={"feature": "market_today"})


async def poster(principal: Annotated[Principal, Depends(get_tenant_principal)]) -> Principal:
    if not principal.can(Permission.MARKET_MANAGE):
        raise ForbiddenError("Your role does not allow market.manage")
    return principal


Poster = Annotated[Principal, Depends(poster)]
TodayOn = Depends(today_on)


async def _limit(principal: Principal, scope: str, limit: int) -> None:
    hit = await RateLimiter().hit(scope, str(principal.tenant_id), limit=limit, window_seconds=3600)
    if not hit.allowed:
        raise RateLimitedError(retry_after_seconds=hit.retry_after_seconds)


# ------------------------------------------------------------------- reading ---


@router.get("", summary="Today cards, my picks of the day and what sold")
async def read(principal: NetworkViewer, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    me, now = await _me(db, principal), utc_now()
    side = today.side_of(me)
    on = await _on(db, principal)
    shop = side is Party.SELLER
    return {
        "enabled": on,
        "can_post": on
        and me.network_status == NetworkStatus.APPROVED
        and principal.can(Permission.MARKET_MANAGE),
        "kinds": list(today.KINDS[side]),
        "max_live": today.MAX_LIVE,
        "cards": await today.rail(db, settings, me, now=now) if on else [],
        "matches": await (_creators if shop else _deals)(db, settings, me, now),
        "sold": await today.sold(db, settings, me.is_test, now=now) if shop else [],
    }


async def _creators(db: DbSession, settings: Settings, me: Tenant, now: datetime) -> dict[str, Any]:
    found, next_at = await daily.picks(me.id, now, daily.creators_for(db, settings, me.id))
    ids = [item["id"] for item in found]
    views = await _creator_views(db, settings, me, ids)
    did = await daily.marks(db, me.id, ids, creators=True)
    following: set[str] = set()
    if ids:
        rows = await db.scalars(
            sa.select(MarketFollow.followee_tenant_id).where(
                MarketFollow.tenant_id == me.id,
                MarketFollow.followee_tenant_id.in_([uuid.UUID(i) for i in ids]),
            )
        )
        following = {str(i) for i in rows.all()}
    return {
        "next_at": next_at,
        "event_surface": "seller_matches",
        "items": [
            {
                "creator": views[item["id"]],
                "invite_listing_id": item["listing_id"],
                "kind": item["kind"],
                "params": item["params"],
                "chips": item["chips"],
                "why": item["reasons"],
                "request_id": item["request"],
                "following": item["id"] in following,
                **{mark: mark in did[item["id"]] for mark in ("saved", "passed", "invited")},
            }
            for item in found
            if item["id"] in views
        ],
    }


async def _creator_views(
    db: DbSession, settings: Settings, me: Tenant, ids: list[str]
) -> dict[str, dict[str, Any]]:
    if not ids:
        return {}
    keep = settings.discovery_feed_cache_seconds > 0
    # By the creators, not the day: a new list never shows the old cards.
    key = f"disc:daily:cards:{me.id}:{'-'.join(i[-12:] for i in ids)}"
    try:
        if keep and (raw := await get_cache().get(key)):
            return dict(json.loads(raw))
    except Exception:  # noqa: S110 - the cards are read again
        pass
    views = await creator_cards(db, settings, ids, include_test=me.is_test)
    # Blocked, left or no longer verified since this morning: not shown any more.
    views = {i: view for i, view in views.items() if view["listed"]}
    if keep:
        with contextlib.suppress(Exception):  # only slower next time
            await get_cache().set(key, json.dumps(views, default=str), ttl_seconds=CARDS_SECONDS)
    return views


async def _deals(db: DbSession, settings: Settings, me: Tenant, now: datetime) -> dict[str, Any]:
    found, next_at = await daily.picks(me.id, now, daily.deals_for(db, settings, me.id))
    ids = [item["id"] for item in found]
    rows = await deal_rows(db, [uuid.UUID(i) for i in ids])
    did = await daily.marks(db, me.id, ids, creators=False)
    return {
        "next_at": next_at,
        "event_surface": "matches",
        "items": [
            {
                "deal": await _public_view(rows[item["id"]][0], settings),
                "shop": rows[item["id"]][1],
                "reason_chips": [chip_text(c, rows[item["id"]][0].category) for c in item["chips"]],
                "request_id": item["request"],
                **{mark: mark in did[item["id"]] for mark in ("saved", "passed")},
                "taken": bool({"taken", "applied"} & did[item["id"]]),
            }
            for item in found
            if item["id"] in rows  # went offline since this morning
        ],
    }


# ------------------------------------------------------------------- writing ---


@router.post("", status_code=201, dependencies=[TodayOn], summary="Show a card for 24 hours")
async def post(
    principal: Poster,
    db: DbSession,
    settings: SettingsDep,
    image: Annotated[UploadFile, File()],
    kind: Annotated[str, Form(max_length=16)],
    line: Annotated[str, Form(max_length=400)],
    text: Annotated[str | None, Form(max_length=800)] = None,
    package_id: Annotated[uuid.UUID | None, Form()] = None,
    listing_id: Annotated[uuid.UUID | None, Form()] = None,
) -> dict[str, Any]:
    await _limit(principal, "market_today_post", POSTS_PER_HOUR)
    return await today.post(
        db,
        settings,
        await _me(db, principal),
        user_id=principal.user_id,
        kind=kind,
        line=line,
        text=text,
        image=await image.read(MAX_IMAGE_BYTES + 1),
        package_id=package_id,
        listing_id=listing_id,
    )


@router.post("/{card_id}/end", status_code=204, dependencies=[TodayOn], summary="End my card")
async def end(card_id: uuid.UUID, principal: Poster, db: DbSession) -> Response:
    await today.end(db, principal.require_tenant(), card_id)
    return Response(status_code=204)


class ReportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(max_length=16)


@router.post("/{card_id}/report", status_code=204, dependencies=[TodayOn], summary="Report a card")
async def report(
    card_id: uuid.UUID, body: ReportBody, principal: NetworkViewer, db: DbSession
) -> Response:
    await _limit(principal, "market_today_report", REPORTS_PER_HOUR)
    await today.report(db, await _me(db, principal), card_id, body.reason)
    return Response(status_code=204)
