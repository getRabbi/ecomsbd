"""Seller Analytics (Analytics B2–B4).

* ``GET /v1/market/seller/analytics?days=7|30|90&listing_id=``: the whole page in one read,
  cached for 5 minutes per seller, period and listing.
* ``GET /v1/market/seller/analytics/creators/{creator_tenant_id}?days=``: the creator panel.
* ``GET /v1/market/seller/analytics/export.csv?days=&listing_id=``: one row per creator
  order, streamed. No customer name, phone or address.

Same permission as Home's overview (``MARKET_VIEW``) and only this seller's rows.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from app.api.deps import DbSession, Principal, SettingsDep
from app.api.v1.market import market_access
from app.attribution.models import MarketOrderAttribution
from app.common.cache import get_cache
from app.core.clock import DHAKA
from app.core.errors import NotFoundError, ValidationError
from app.market import analytics as an
from app.market.analytics_report import creator_meta, creator_panel, method_group, report
from app.tenants.roles import Permission

log = logging.getLogger(__name__)

router = APIRouter(prefix="/market/seller/analytics", tags=["market-analytics"])

Viewer = Annotated[Principal, Depends(market_access(Permission.MARKET_VIEW))]

PERIODS = (7, 30, 90)
CACHE_SECONDS = 300
CSV_CHUNK = 1000
CSV_COLUMNS = (
    "date",
    "order_number",
    "listing",
    "creator",
    "code",
    "how",
    "district",
    "status",
    "sale_bdt",
    "commission_bdt",
)


def _days(days: int) -> int:
    if days not in PERIODS:
        raise ValidationError("days is 7, 30 or 90", details={"field": "days"})
    return days


def cache_key(tenant: uuid.UUID, days: int, listing_id: uuid.UUID | None) -> str:
    return f"mkt:analytics2:{tenant}:{days}:{listing_id or 'all'}"


@router.get("", summary="What creators bring you: the Analytics page in one read")
async def seller_analytics(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    days: Annotated[int, Query(description="7, 30 or 90")] = 30,
    listing_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    days = _days(days)
    tenant = principal.require_tenant()
    key = cache_key(tenant, days, listing_id)
    cache = get_cache()
    try:
        raw = await cache.get(key)
        if raw:
            return {**json.loads(raw), "cached": True}
    except Exception:  # pragma: no cover - a cache outage must not break the page
        log.debug("analytics cache read skipped", exc_info=True)
    body = await report(db, settings, tenant, days, listing_id)
    try:
        await cache.set(key, json.dumps(body, default=str), ttl_seconds=CACHE_SECONDS)
    except Exception:  # pragma: no cover
        log.debug("analytics cache write skipped", exc_info=True)
    return json.loads(json.dumps(body, default=str)) | {"cached": False}


@router.get(
    "/creators/{creator_tenant_id}", summary="One creator's results for you (the creator panel)"
)
async def seller_analytics_creator(
    creator_tenant_id: uuid.UUID,
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    days: Annotated[int, Query(description="7, 30 or 90")] = 30,
) -> dict[str, Any]:
    body = await creator_panel(
        db, settings, principal.require_tenant(), creator_tenant_id, _days(days)
    )
    if body is None:
        raise NotFoundError("Creator not found")
    return body


def _status(value: str | None) -> str:
    if value in an.DELIVERED:
        return "DELIVERED"
    if value in an.RETURNED:
        return "RETURNED"
    if value in an.LOST:
        return "LOST"
    if value in an.CANCELLED:
        return "CANCELLED"
    return "ON_THE_WAY"


def _taka(paisa: int) -> str:
    return f"{paisa / 100:.2f}"


@router.get("/export.csv", summary="Your creator orders as CSV (no customer details)")
async def seller_analytics_csv(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    days: Annotated[int, Query(description="7, 30 or 90")] = 30,
    listing_id: uuid.UUID | None = None,
) -> StreamingResponse:
    from app.market.models import MarketListing
    from app.orders.models import Order

    days = _days(days)
    seller = principal.require_tenant()
    w = an.window(days, datetime.now(UTC))
    comm = an.commission_per_attribution(seller, w.start)
    titles: dict[uuid.UUID, str] = dict(
        (
            await db.execute(
                sa.select(MarketListing.id, MarketListing.title_en).where(
                    MarketListing.tenant_id == seller
                )
            )
        )
        .tuples()
        .all()
    )
    creators = list(
        (
            await db.scalars(
                an.scope(
                    sa.select(MarketOrderAttribution.creator_tenant_id).distinct(),
                    seller,
                    w.start,
                    w.end,
                    listing_id=listing_id,
                )
            )
        ).all()
    )
    meta = await creator_meta(db, settings, seller, creators)

    async def rows() -> AsyncIterator[str]:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(CSV_COLUMNS)
        yield buf.getvalue()
        after: tuple[datetime, uuid.UUID] | None = None
        while True:
            stmt = an.scope(
                sa.select(
                    MarketOrderAttribution.id,
                    MarketOrderAttribution.order_created_at,
                    MarketOrderAttribution.order_number,
                    MarketOrderAttribution.listing_id,
                    MarketOrderAttribution.creator_tenant_id,
                    MarketOrderAttribution.method,
                    MarketOrderAttribution.district,
                    MarketOrderAttribution.last_consignment_status,
                    MarketOrderAttribution.item_revenue_paisa,
                    sa.func.coalesce(comm.c.amount, 0),
                    Order.status,
                )
                .select_from(MarketOrderAttribution)
                .outerjoin(comm, comm.c.attribution_id == MarketOrderAttribution.id)
                .outerjoin(Order, Order.id == MarketOrderAttribution.order_id),
                seller,
                w.start,
                w.end,
                listing_id=listing_id,
            )
            if after is not None:
                stmt = stmt.where(
                    sa.or_(
                        MarketOrderAttribution.order_created_at > after[0],
                        sa.and_(
                            MarketOrderAttribution.order_created_at == after[0],
                            MarketOrderAttribution.id > after[1],
                        ),
                    )
                )
            batch = (
                await db.execute(
                    stmt.order_by(
                        MarketOrderAttribution.order_created_at, MarketOrderAttribution.id
                    ).limit(CSV_CHUNK)
                )
            ).all()
            buf = io.StringIO()
            writer = csv.writer(buf)
            for (
                aid,
                at,
                number,
                lid,
                creator,
                method,
                district,
                status,
                revenue,
                amount,
                order_status,
            ) in batch:
                m = meta.get(creator, {})
                state = _status(status)
                if order_status == "CANCELLED" and state == "ON_THE_WAY":
                    state = "CANCELLED"
                delivered = state == "DELIVERED"
                writer.writerow(
                    [
                        (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(DHAKA).date(),
                        number,
                        titles.get(lid, ""),
                        m.get("name", ""),
                        m.get("code") or "",
                        method_group(method),
                        district or "",
                        state,
                        _taka(int(revenue or 0)),
                        _taka(int(amount or 0) if delivered else 0),
                    ]
                )
                after = (at, aid)
            if batch:
                yield buf.getvalue()
            if len(batch) < CSV_CHUNK:
                break

    name = f"creator-orders-{w.first_day.isoformat()}-{w.last_day.isoformat()}.csv"
    return StreamingResponse(
        rows(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store, private",
        },
    )
