"""The hold before an EARNED commission can be released (V5 spec §3.7, Appendix A.8).

The event of interest is a **post-delivery** return (RETURN_REQUESTED,
RETURNING or RETURNED after a delivery); returns before delivery (RTO) never
reach EARNED. For one segment (category, delivery zone), each delivered parcel
is a duration in whole days from delivery to its return, or censored at today
when it has not come back:

    Ŝ(t) = Π_{t_i ≤ t} (1 − d_i / n_i),   F(t) = 1 − Ŝ(t)
    H = min{ t : F(t) ≥ 0.95 · F(t_max) },  clamped to [MIN, MAX]

Until a segment has ≥ 200 delivered parcels and ≥ 30 post-delivery returns
the hold is ``MARKET_HOLD_DEFAULT_DAYS``. :func:`market_hold_estimator` runs
weekly (Sun 04:15 BDT) and writes ``market_hold_segments``.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.logging import get_logger

__all__ = [
    "KM_MIN_DELIVERED",
    "KM_MIN_RETURNS",
    "hold_for",
    "hold_from_observations",
    "kaplan_meier",
    "market_hold_estimator",
    "zone_of",
]

log = get_logger(__name__)

KM_MIN_DELIVERED = 200
KM_MIN_RETURNS = 30
#: Parcels delivered in this many days feed the estimate (bounded work, §1.7).
LOOKBACK_DAYS = 365
CHUNK = 5000
_RETURN_AFTER_DELIVERY = ("RETURN_REQUESTED", "RETURNING", "RETURNED")


def kaplan_meier(observations: Sequence[tuple[int, bool]]) -> list[tuple[int, float]]:
    """``[(t, Ŝ(t))]`` at each event time from ``(days, returned)`` pairs.

    At a time where returns and censorings tie, the returns are counted first
    (the usual convention: a parcel censored at day t was at risk at t).
    """
    events: dict[int, int] = {}
    for days, returned in observations:
        if returned:
            events[max(0, days)] = events.get(max(0, days), 0) + 1
    durations = sorted(max(0, days) for days, _ in observations)
    survival = 1.0
    curve: list[tuple[int, float]] = []
    for t in sorted(events):
        at_risk = len(durations) - bisect_left(durations, t)
        if at_risk <= 0:
            continue
        survival *= 1.0 - events[t] / at_risk
        curve.append((t, survival))
    return curve


def hold_from_observations(
    observations: Sequence[tuple[int, bool]],
    *,
    default_days: int,
    min_days: int,
    max_days: int,
) -> tuple[str, int]:
    """``("DEFAULT" | "KM", days)`` for one segment."""
    returns = sum(1 for _, returned in observations if returned)
    if len(observations) < KM_MIN_DELIVERED or returns < KM_MIN_RETURNS:
        return "DEFAULT", default_days
    curve = kaplan_meier(observations)
    if not curve:
        return "DEFAULT", default_days
    final = 1.0 - curve[-1][1]
    target = 0.95 * final
    for t, survival in curve:
        if 1.0 - survival >= target - 1e-12:
            return "KM", max(min_days, min(max_days, t))
    return "KM", max(min_days, min(max_days, curve[-1][0]))


def zone_of(district: str | None) -> str:
    return "INSIDE_DHAKA" if (district or "").strip().casefold() == "dhaka" else "OUTSIDE_DHAKA"


async def hold_for(
    db: AsyncSession, settings: Settings, *, category: str, district: str | None
) -> int:
    """The segment's hold in days (the default when it has no row yet)."""
    from app.commissions.models import MarketHoldSegment

    days = await db.scalar(
        sa.select(MarketHoldSegment.hold_days).where(
            MarketHoldSegment.category == category, MarketHoldSegment.zone == zone_of(district)
        )
    )
    return int(days) if days is not None else settings.market_hold_default_days


async def _observations(
    db: AsyncSession, now: datetime
) -> dict[tuple[str, str], list[tuple[int, bool]]]:
    """Delivered parcels of listed products, per (category, zone), in chunks."""
    from app.consignments.models import Consignment
    from app.market.models import MarketListing
    from app.orders.models import Order, OrderItem
    from app.tenants.models import test_tenant_ids

    since = now - timedelta(days=LOOKBACK_DAYS)
    segments: dict[tuple[str, str], list[tuple[int, bool]]] = {}
    seen: set[Any] = set()
    offset = 0
    while True:
        rows = (
            await db.execute(
                sa.select(
                    Consignment.id,
                    Consignment.delivered_at,
                    Consignment.status,
                    Consignment.returned_at,
                    Consignment.last_status_at,
                    Order.delivery_district,
                    MarketListing.category,
                )
                .join(Order, Order.id == Consignment.order_id)
                .join(OrderItem, OrderItem.order_id == Order.id)
                .join(
                    MarketListing,
                    sa.and_(
                        MarketListing.product_id == OrderItem.product_id,
                        MarketListing.tenant_id == Order.tenant_id,
                    ),
                )
                .where(
                    Consignment.delivered_at.is_not(None),
                    Consignment.delivered_at >= since,
                    # A test shop's parcels say nothing about real returns.
                    Order.tenant_id.not_in(test_tenant_ids()),
                )
                .order_by(Consignment.id)
                .offset(offset)
                .limit(CHUNK)
            )
        ).all()
        if not rows:
            break
        offset += len(rows)
        for consignment_id, delivered_at, status, returned_at, last_at, district, category in rows:
            if consignment_id in seen:
                continue
            seen.add(consignment_id)
            returned = status in _RETURN_AFTER_DELIVERY
            end = (returned_at or last_at or now) if returned else now
            days = max(0, (end - delivered_at).days)
            segments.setdefault((category, zone_of(district)), []).append((days, returned))
        if len(rows) < CHUNK:
            break
    return segments


async def market_hold_estimator(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Weekly: the KM hold per segment into ``market_hold_segments``."""
    from app.commissions.models import MarketHoldSegment
    from app.core.config import get_settings
    from app.db.session import system_session

    settings = get_settings()
    now = utc_now()
    written = 0
    async with system_session("market: hold estimator") as db:
        segments = await _observations(db, now)
        for (category, zone), observations in segments.items():
            method, days = hold_from_observations(
                observations,
                default_days=settings.market_hold_default_days,
                min_days=settings.market_hold_min_days,
                max_days=settings.market_hold_max_days,
            )
            row = await db.scalar(
                sa.select(MarketHoldSegment).where(
                    MarketHoldSegment.category == category, MarketHoldSegment.zone == zone
                )
            )
            if row is None:
                row = MarketHoldSegment(category=category, zone=zone)
                db.add(row)
            row.method = method
            row.delivered = len(observations)
            row.returns = sum(1 for _, returned in observations if returned)
            row.hold_days = days
            row.computed_at = now
            written += 1
    log.info("market hold segments written", extra={"segments": written})
    return {"segments": written}
