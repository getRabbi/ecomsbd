"""The trust part of ``discovery_stats_nightly`` (V5 spec §3.12, §8, WP-M6.1).

Runs inside the nightly job's system session, every read bounded (keyset
chunks of ≤ 5,000 rows, creators and sellers 500 at a time, §1.7):

* :func:`reveal_due`: reviews whose window closed are revealed;
* :func:`ratings`: Bayesian ratings of creators and sellers from revealed
  reviews (``C = 5``, ``m`` = the platform mean of that side);
* :func:`creator_levels`: every creator's level from delivered and failed
  commissions and upheld disputes against it; a change writes
  ``creator_level_history`` and a ``market.creator.level_changed`` event
  (the level-up notice and the storefront follow from its handler);
* :func:`seller_trust`: "Pays on time", "High delivery", "Fast reply";
* :func:`leaderboard`: this month's delivered value of the creators who opted
  in. The board shows rank, name, handle, level and an orders band from k = 5:
  never an amount.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.models import CommissionState, MarketCommission
from app.core.clock import DHAKA, business_date
from app.core.logging import get_logger
from app.creators.models import CreatorLevelHistory, CreatorProfile
from app.discovery.budget import CHUNK_ROWS
from app.reviews.models import MarketReview
from app.reviews.trust import (
    FAST_REPLY_MINUTES,
    LEVEL_RULES,
    ON_TIME_DAYS,
    LevelRule,
    bayesian_rating,
    creator_level,
    rank_leaderboard,
    rate_band,
    rating_text,
    seller_badges,
)
from app.tenants.models import test_tenant_ids

__all__ = [
    "DEFAULT_MEAN",
    "LEADERBOARD_SIZE",
    "creator_levels",
    "delivered_clause",
    "failed_clause",
    "hire_ratings",
    "leaderboard",
    "month_start",
    "ratings",
    "reveal_due",
    "seller_trust",
]

log = get_logger(__name__)

#: The platform mean before any review exists (only used once one does).
DEFAULT_MEAN = 4.0
LEADERBOARD_SIZE = 50
PROFILE_CHUNK = 500
TRUST_DAYS = 180
REPLY_DAYS = 90
POST_DELIVERY_RETURN = "POST_DELIVERY_RETURN"


def delivered_clause() -> Any:
    """Reached EARNED and was not returned after delivery."""
    return sa.and_(
        MarketCommission.earned_at.is_not(None),
        sa.or_(
            MarketCommission.void_reason.is_(None),
            MarketCommission.void_reason != POST_DELIVERY_RETURN,
        ),
    )


def failed_clause() -> Any:
    """Voided by the parcel's outcome (returned, cancelled, lost…) or a return
    after delivery. A cancelled order or a self-purchase is not the creator's
    delivery record."""
    return sa.and_(
        MarketCommission.state == str(CommissionState.VOID),
        sa.or_(
            MarketCommission.void_reason.like("CONSIGNMENT_%"),
            MarketCommission.void_reason == POST_DELIVERY_RETURN,
        ),
    )


# ------------------------------------------------------------------ reviews ---


async def reveal_due(db: AsyncSession, now: datetime) -> int:
    result = await db.execute(
        sa.update(MarketReview)
        .where(MarketReview.revealed_at.is_(None), MarketReview.reveal_due_at <= now)
        .values(revealed_at=MarketReview.reveal_due_at)
        .execution_options(synchronize_session=False)
    )
    return int(getattr(result, "rowcount", 0) or 0)


async def ratings(db: AsyncSession, now: datetime) -> dict[str, dict[str, dict[str, Any]]]:
    """``{"CREATOR": {tenant: {...}}, "SELLER": {...}}`` from revealed reviews.
    A seller's review rates the creator; a creator's rates the seller."""
    out: dict[str, dict[str, dict[str, Any]]] = {"CREATOR": {}, "SELLER": {}}
    totals: dict[str, dict[str, tuple[int, int]]] = {"CREATOR": {}, "SELLER": {}}
    revealed = sa.or_(MarketReview.revealed_at.is_not(None), MarketReview.reveal_due_at <= now)
    for kind, target, author in (
        ("CREATOR", MarketReview.creator_tenant_id, "SELLER"),
        ("SELLER", MarketReview.seller_tenant_id, "CREATOR"),
    ):
        last = uuid.UUID(int=0)
        while True:
            rows = (
                await db.execute(
                    sa.select(target, sa.func.count(), sa.func.sum(MarketReview.stars))
                    .where(MarketReview.author_side == author, revealed, target > last)
                    .group_by(target)
                    .order_by(target)
                    .limit(CHUNK_ROWS)
                )
            ).all()
            for tenant_id, count, stars in rows:
                totals[kind][str(tenant_id)] = (int(count or 0), int(stars or 0))
            if len(rows) < CHUNK_ROWS:
                break
            last = rows[-1][0]
    for kind, by_tenant in totals.items():
        n_all = sum(n for n, _ in by_tenant.values())
        mean = (sum(s for _, s in by_tenant.values()) / n_all) if n_all else DEFAULT_MEAN
        for tenant_id, (count, stars) in by_tenant.items():
            value = bayesian_rating(stars, count, mean)
            out[kind][tenant_id] = {
                "rating": rating_text(value),
                "reviews": count,
                "rating_mean": round(mean, 3),
            }
    return out


async def hire_ratings(
    db: AsyncSession, now: datetime, creators: Sequence[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The same Bayesian rating from revealed reviews of **hires** only, against the mean
    of all of them (V6 §2.10.9: the "Top rated" badge and the public hire record)."""
    written = sa.and_(
        MarketReview.hire_id.is_not(None),
        MarketReview.author_side == "SELLER",
        sa.or_(MarketReview.revealed_at.is_not(None), MarketReview.reveal_due_at <= now),
    )
    total, stars_all = (
        await db.execute(sa.select(sa.func.count(), sa.func.sum(MarketReview.stars)).where(written))
    ).one()
    if not total:
        return {}
    mean = int(stars_all or 0) / int(total)
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for start in range(0, len(creators), PROFILE_CHUNK):
        rows = await db.execute(
            sa.select(
                MarketReview.creator_tenant_id, sa.func.count(), sa.func.sum(MarketReview.stars)
            )
            .where(
                written,
                MarketReview.creator_tenant_id.in_(creators[start : start + PROFILE_CHUNK]),
            )
            .group_by(MarketReview.creator_tenant_id)
        )
        for creator, count, stars in rows.all():
            value = bayesian_rating(int(stars or 0), int(count), mean)
            out[creator] = {"rating": rating_text(value), "reviews": int(count)}
    return out


# ------------------------------------------------------------------- levels ---


async def _upheld(db: AsyncSession, creators: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
    from app.disputes.models import DisputeOutcome, MarketDispute

    rows = (
        await db.execute(
            sa.select(MarketDispute.creator_tenant_id, sa.func.count())
            .where(
                MarketDispute.creator_tenant_id.in_(creators),
                MarketDispute.outcome == str(DisputeOutcome.UPHELD),
                MarketDispute.opened_by_side == "SELLER",
            )
            .group_by(MarketDispute.creator_tenant_id)
        )
    ).all()
    return {tenant_id: int(count or 0) for tenant_id, count in rows}


async def creator_levels(
    db: AsyncSession, now: datetime, *, rules: Sequence[LevelRule] | None = None
) -> dict[str, dict[str, Any]]:
    """Every creator's level and the numbers behind it; changes are written."""
    from app.common.outbox import OutboxTopic, enqueue

    out: dict[str, dict[str, Any]] = {}
    changed = 0
    last = uuid.UUID(int=0)
    while True:
        profiles = (
            await db.execute(
                sa.select(CreatorProfile.tenant_id, CreatorProfile.level)
                .where(CreatorProfile.tenant_id > last)
                .order_by(CreatorProfile.tenant_id)
                .limit(PROFILE_CHUNK)
            )
        ).all()
        if not profiles:
            break
        ids = [row[0] for row in profiles]
        counts = {
            tenant_id: (int(ok or 0), int(bad or 0))
            for tenant_id, ok, bad in (
                await db.execute(
                    sa.select(
                        MarketCommission.creator_tenant_id,
                        sa.func.count().filter(delivered_clause()),
                        sa.func.count().filter(failed_clause()),
                    )
                    .where(MarketCommission.creator_tenant_id.in_(ids))
                    .group_by(MarketCommission.creator_tenant_id)
                )
            ).all()
        }
        upheld = await _upheld(db, ids)
        for tenant_id, current in profiles:
            delivered, failed = counts.get(tenant_id, (0, 0))
            disputes = upheld.get(tenant_id, 0)
            level, lower_bound = creator_level(
                delivered, failed, disputes, rules=rules or LEVEL_RULES
            )
            out[str(tenant_id)] = {
                "level": level,
                "delivered_all": delivered,
                "failed_all": failed,
                "lower_bound": round(lower_bound, 4),
                "upheld_disputes": disputes,
            }
            if level == int(current or 1):
                continue
            changed += 1
            await db.execute(
                sa.update(CreatorProfile)
                .where(CreatorProfile.tenant_id == tenant_id)
                .values(level=level, level_changed_at=now)
                .execution_options(synchronize_session=False)
            )
            db.add(
                CreatorLevelHistory(
                    tenant_id=tenant_id,
                    from_level=int(current or 1),
                    to_level=level,
                    delivered=delivered,
                    failed=failed,
                    lower_bound_bp=round(lower_bound * 10_000),
                    upheld_disputes=disputes,
                    changed_at=now,
                )
            )
            await enqueue(
                db,
                OutboxTopic.MARKET_CREATOR_LEVEL_CHANGED,
                {"tenant_id": str(tenant_id), "from": int(current or 1), "to": level},
                tenant_id=tenant_id,
            )
        await db.flush()
        last = ids[-1]
        if len(profiles) < PROFILE_CHUNK:
            break
    if changed:
        log.info("creator levels changed", extra={"changed": changed})
    return out


# ------------------------------------------------------------------ sellers ---


async def _statements(
    db: AsyncSession, sellers: Sequence[uuid.UUID], since: datetime
) -> tuple[dict[uuid.UUID, int], set[uuid.UUID]]:
    from app.market_ledger.models import MarketStatement, StatementState

    on_time: dict[uuid.UUID, int] = defaultdict(int)
    last = uuid.UUID(int=0)
    while True:
        rows = (
            await db.execute(
                sa.select(
                    MarketStatement.id,
                    MarketStatement.seller_tenant_id,
                    MarketStatement.created_at,
                    MarketStatement.marked_at,
                )
                .where(
                    MarketStatement.seller_tenant_id.in_(sellers),
                    MarketStatement.state == str(StatementState.SETTLED),
                    MarketStatement.created_at >= since,
                    MarketStatement.id > last,
                )
                .order_by(MarketStatement.id)
                .limit(CHUNK_ROWS)
            )
        ).all()
        for _id, seller, issued, marked in rows:
            if marked is not None and marked - issued <= timedelta(days=ON_TIME_DAYS):
                on_time[seller] += 1
        if len(rows) < CHUNK_ROWS:
            break
        last = rows[-1][0]
    overdue = set(
        (
            await db.scalars(
                sa.select(MarketStatement.seller_tenant_id)
                .where(
                    MarketStatement.seller_tenant_id.in_(sellers),
                    MarketStatement.state == str(StatementState.OVERDUE),
                )
                .distinct()
            )
        ).all()
    )
    return dict(on_time), overdue


async def _reply_minutes(
    db: AsyncSession, sellers: Sequence[uuid.UUID], now: datetime
) -> dict[uuid.UUID, list[float]]:
    """Per seller, minutes from a creator's first message in a thread to the
    seller's first answer after it (90 days). A question older than 2 hours
    with no answer counts as slow; a newer one is not counted yet."""
    from sqlalchemy.orm import aliased

    from app.market.deal_models import MarketMessage

    since = now - timedelta(days=REPLY_DAYS)
    asked = (
        sa.select(
            MarketMessage.thread_id.label("thread_id"),
            MarketMessage.seller_tenant_id.label("seller"),
            sa.func.min(MarketMessage.created_at).label("asked"),
        )
        .where(
            MarketMessage.seller_tenant_id.in_(sellers),
            MarketMessage.sender_tenant_id == MarketMessage.creator_tenant_id,
            MarketMessage.created_at >= since,
        )
        .group_by(MarketMessage.thread_id, MarketMessage.seller_tenant_id)
        .subquery()
    )
    answer = aliased(MarketMessage)
    out: dict[uuid.UUID, list[float]] = defaultdict(list)
    last = uuid.UUID(int=0)
    while True:
        rows = (
            await db.execute(
                sa.select(
                    asked.c.thread_id,
                    asked.c.seller,
                    asked.c.asked,
                    sa.func.min(answer.created_at),
                )
                .select_from(asked)
                .outerjoin(
                    answer,
                    sa.and_(
                        answer.thread_id == asked.c.thread_id,
                        answer.sender_tenant_id == asked.c.seller,
                        answer.created_at > asked.c.asked,
                    ),
                )
                .where(asked.c.thread_id > last)
                .group_by(asked.c.thread_id, asked.c.seller, asked.c.asked)
                .order_by(asked.c.thread_id)
                .limit(CHUNK_ROWS)
            )
        ).all()
        for _thread, seller, at, replied in rows:
            at = _aware(at)
            if replied is not None:
                out[seller].append((_aware(replied) - at).total_seconds() / 60)
            elif now - at > timedelta(minutes=FAST_REPLY_MINUTES):
                out[seller].append(float("inf"))
        if len(rows) < CHUNK_ROWS:
            break
        last = rows[-1][0]
    return dict(out)


def _aware(value: Any) -> datetime:
    """``min()`` over a subquery column may come back naive (SQLite) or as text."""
    from app.core.clock import ensure_utc

    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return ensure_utc(value)


async def _escrow_funded(db: AsyncSession, sellers: Sequence[uuid.UUID]) -> set[uuid.UUID]:
    from app.common.feature_flags import FeatureFlagService, FlagKey
    from app.core.config import get_settings
    from app.market_ledger.escrow import EscrowService
    from app.market_ledger.models import SettlementMode
    from app.market_ledger.modes import settlement_mode_for
    from app.payment_rails.registry import rail_for

    settings = get_settings()
    if rail_for(settings) is None or not await FeatureFlagService(db).is_enabled(
        FlagKey.MARKET_ESCROW_ENABLED
    ):
        return set()
    funded: set[uuid.UUID] = set()
    service = EscrowService(db, settings)
    for seller in sellers:
        if await settlement_mode_for(db, settings, seller) != SettlementMode.ESCROW:
            continue
        view = await service.seller_view(seller)
        if view["wallet_paisa"] > 0 and view["funding_needed_paisa"] == 0:
            funded.add(seller)
    return funded


async def seller_trust(
    db: AsyncSession,
    sellers: set[uuid.UUID],
    parcels: dict[str, dict[str, Any]],
    now: datetime,
) -> dict[str, dict[str, Any]]:
    """Badges and the numbers behind them, per seller. ``parcels`` is the
    nightly job's 180-day parcel count per seller (``parcels``, ``delivered``)."""
    out: dict[str, dict[str, Any]] = {}
    ids = sorted(sellers)
    since = now - timedelta(days=TRUST_DAYS)
    for start in range(0, len(ids), PROFILE_CHUNK):
        chunk = ids[start : start + PROFILE_CHUNK]
        on_time, overdue = await _statements(db, chunk, since)
        replies = await _reply_minutes(db, chunk, now)
        funded = await _escrow_funded(db, chunk)
        for seller in chunk:
            entry = parcels.get(str(seller), {})
            total = int(entry.get("parcels") or 0)
            ok = int(entry.get("delivered") or 0)
            minutes = sorted(replies.get(seller, []))
            median = minutes[len(minutes) // 2] if minutes else None
            out[str(seller)] = {
                "badges": seller_badges(
                    on_time_statements=on_time.get(seller, 0),
                    overdue_now=seller in overdue,
                    escrow_funded=seller in funded,
                    parcels=total,
                    delivered=ok,
                    reply_minutes=minutes,
                ),
                "on_time_statements": on_time.get(seller, 0),
                "overdue_now": seller in overdue,
                "escrow_funded": seller in funded,
                "delivered_rate_band": rate_band(ok, total),
                "reply_threads": len(minutes),
                "reply_median_minutes": (
                    None if median is None or median == float("inf") else round(median, 1)
                ),
            }
    return out


# -------------------------------------------------------------- leaderboard ---


def month_start(now: datetime) -> datetime:
    """The first instant of this BDT month, in UTC."""
    local = now.astimezone(DHAKA).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return local.astimezone(now.tzinfo)


async def leaderboard(db: AsyncSession, now: datetime) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(board, ranks)``: the top 50 opted-in creators this month by delivered
    value (base of commissions that reached EARNED this month, minus returns
    after delivery), and ``{creator: {"rank", "of"}}`` for every one of them.
    Test workspaces (``tenants.is_test``) are left out."""
    from app.market.projections import band

    start = month_start(now)
    values: dict[str, tuple[int, int]] = {}
    last = uuid.UUID(int=0)
    while True:
        rows = (
            await db.execute(
                sa.select(
                    MarketCommission.creator_tenant_id,
                    sa.func.sum(MarketCommission.base_paisa),
                    sa.func.count(),
                )
                .where(
                    delivered_clause(),
                    MarketCommission.earned_at >= start,
                    MarketCommission.creator_tenant_id > last,
                )
                .group_by(MarketCommission.creator_tenant_id)
                .order_by(MarketCommission.creator_tenant_id)
                .limit(CHUNK_ROWS)
            )
        ).all()
        for tenant_id, value, orders in rows:
            values[str(tenant_id)] = (int(value or 0), int(orders or 0))
        if len(rows) < CHUNK_ROWS:
            break
        last = rows[-1][0]
    opted: dict[str, tuple[str, str, int]] = {}
    ids = [uuid.UUID(key) for key in values]
    for start_at in range(0, len(ids), PROFILE_CHUNK):
        chunk = ids[start_at : start_at + PROFILE_CHUNK]
        for tenant_id, handle, name, level in (
            await db.execute(
                sa.select(
                    CreatorProfile.tenant_id,
                    CreatorProfile.handle,
                    CreatorProfile.display_name,
                    CreatorProfile.level,
                ).where(
                    CreatorProfile.tenant_id.in_(chunk),
                    CreatorProfile.leaderboard_opt_in.is_(True),
                    CreatorProfile.handle.is_not(None),
                    # Pilot prep: test creators never rank.
                    CreatorProfile.tenant_id.not_in(test_tenant_ids()),
                )
            )
        ).all():
            opted[str(tenant_id)] = (handle, name, int(level or 1))
    ranked = rank_leaderboard({key: values[key] for key in opted})
    month = business_date(at=now).strftime("%Y-%m")
    board = {
        "month": month,
        "updated_at": now.isoformat(),
        "entries": [
            {
                "rank": i + 1,
                "handle": opted[key][0],
                "display_name": opted[key][1],
                "level": opted[key][2],
                "orders_band": band(orders),
            }
            for i, (key, _value, orders) in enumerate(ranked[:LEADERBOARD_SIZE])
        ],
        "count": len(ranked),
    }
    ranks = {
        key: {"month": month, "rank": i + 1, "of": len(ranked)}
        for i, (key, _value, _orders) in enumerate(ranked)
    }
    return board, ranks
