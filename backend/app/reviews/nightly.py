"""The trust part of ``discovery_stats_nightly`` (V5 spec §3.12, §8, WP-M6.1).

Runs inside the nightly job's system session, every read bounded (keyset
chunks of ≤ 5,000 rows, creators and sellers 500 at a time, §1.7):

* :func:`reveal_due`: reviews whose window closed are revealed, and the
  reviewed side is told;
* :func:`ratings`: the plain and the Bayesian average (``C = 5``, ``m`` = the
  platform mean of that side) of creators and sellers, from the reviews that
  count (:mod:`app.reviews.counted`);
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
from app.discovery.models import DiscoveryEntityStats
from app.reviews.counted import counted, reviewed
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
    "payment_strip",
    "ratings",
    "refresh_numbers",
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
#: "Do they pay on time?": the last statements a creator sees, and from how many on.
STRIP_SIZE = 12
STRIP_FROM = 5
POST_DELIVERY_RETURN = "POST_DELIVERY_RETURN"
#: A review shown longer ago than this is not announced any more.
TELL_WITHIN = timedelta(days=2)
_NUMBER_KEYS = frozenset({"rating", "rating_avg", "reviews", "rating_mean"})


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


def _morning(now: datetime) -> datetime:
    """The end of this night's quiet hours, or ``now`` once they are over."""
    local = now.astimezone(DHAKA)
    return max(now, local.replace(hour=9, minute=5, second=0, microsecond=0))


async def reveal_due(db: AsyncSession, now: datetime) -> int:
    """Reviews whose window closed are shown, and the reviewed side hears it once, in the
    morning. Not about one that has been readable for days (a job that stood still)."""
    from app.common.outbox import OutboxTopic, enqueue

    shown = 0
    while True:
        rows = (
            await db.execute(
                sa.select(
                    MarketReview.id, MarketReview.seller_tenant_id, MarketReview.reveal_due_at
                )
                .where(MarketReview.revealed_at.is_(None), MarketReview.reveal_due_at <= now)
                .order_by(MarketReview.id)
                .limit(CHUNK_ROWS)
            )
        ).all()
        if not rows:
            return shown
        await db.execute(
            sa.update(MarketReview)
            .where(MarketReview.id.in_([row[0] for row in rows]))
            .values(revealed_at=MarketReview.reveal_due_at)
            .execution_options(synchronize_session=False)
        )
        for review_id, seller, due in rows:
            if now - due < TELL_WITHIN:
                await enqueue(
                    db,
                    OutboxTopic.MARKET_REVIEW_CHANGED,
                    {"event": "REVEALED", "review_id": str(review_id)},
                    tenant_id=seller,
                    available_at=_morning(now),
                )
        shown += len(rows)


def _numbers(stars: int, count: int, mean: float) -> dict[str, Any]:
    """What is stored per workspace: the Bayesian ``rating`` sorts, filters and gives
    badges; ``rating_avg``, the plain mean, is what people read."""
    return {
        "rating": rating_text(bayesian_rating(stars, count, mean)),
        "rating_avg": rating_text(stars / count),
        "reviews": count,
        "rating_mean": round(mean, 3),
    }


async def ratings(db: AsyncSession, now: datetime) -> dict[str, dict[str, dict[str, Any]]]:
    """``{"CREATOR": {tenant: {...}}, "SELLER": {...}}`` from the reviews that count.
    A seller's review rates the creator; a creator's rates the seller."""
    out: dict[str, dict[str, dict[str, Any]]] = {"CREATOR": {}, "SELLER": {}}
    for kind in out:
        c = counted(now, about=kind).c
        target = reviewed(kind, c)
        totals: dict[str, tuple[int, int]] = {}
        last = uuid.UUID(int=0)
        while True:
            rows = (
                await db.execute(
                    sa.select(target, sa.func.count(), sa.func.sum(c.stars))
                    .where(target > last)
                    .group_by(target)
                    .order_by(target)
                    .limit(CHUNK_ROWS)
                )
            ).all()
            for tenant_id, count, stars in rows:
                totals[str(tenant_id)] = (int(count or 0), int(stars or 0))
            if len(rows) < CHUNK_ROWS:
                break
            last = rows[-1][0]
        n_all = sum(n for n, _ in totals.values())
        mean = (sum(s for _, s in totals.values()) / n_all) if n_all else DEFAULT_MEAN
        out[kind] = {key: _numbers(stars, count, mean) for key, (count, stars) in totals.items()}
    return out


async def refresh_numbers(
    db: AsyncSession, now: datetime, about: str, tenant_id: uuid.UUID
) -> None:
    """One workspace's stored numbers again, after staff decided about a review of it."""
    c = counted(now, about=about).c
    mine = reviewed(about, c) == tenant_id
    count, stars, n_all, s_all = (
        await db.execute(
            sa.select(
                sa.func.count(c.id).filter(mine),
                sa.func.sum(c.stars).filter(mine),
                sa.func.count(c.id),
                sa.func.sum(c.stars),
            )
        )
    ).one()
    row = await db.scalar(
        sa.select(DiscoveryEntityStats).where(
            DiscoveryEntityStats.entity_type == str(about),
            DiscoveryEntityStats.entity_id == str(tenant_id),
        )
    )
    numbers = _numbers(int(stars), int(count), int(s_all) / int(n_all)) if count else {}
    if row is None:
        if not numbers:
            return
        row = DiscoveryEntityStats(
            entity_type=str(about), entity_id=str(tenant_id), params={}, windows={}
        )
        db.add(row)
    kept = {key: value for key, value in (row.params or {}).items() if key not in _NUMBER_KEYS}
    row.params = kept | numbers
    await db.flush()


async def hire_ratings(
    db: AsyncSession, now: datetime, creators: Sequence[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The same numbers from reviews of **hires** only, against the mean of all of them
    (V6 §2.10.9: the "Top rated" badge and the public hire record)."""
    c = counted(now, about="CREATOR").c
    of_hires = c.hire_id.is_not(None)
    total, stars_all = (
        await db.execute(sa.select(sa.func.count(c.id), sa.func.sum(c.stars)).where(of_hires))
    ).one()
    if not total:
        return {}
    mean = int(stars_all or 0) / int(total)
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for start in range(0, len(creators), PROFILE_CHUNK):
        chunk = creators[start : start + PROFILE_CHUNK]
        rows = await db.execute(
            sa.select(c.creator_tenant_id, sa.func.count(c.id), sa.func.sum(c.stars))
            .where(of_hires, c.creator_tenant_id.in_(chunk))
            .group_by(c.creator_tenant_id)
        )
        for creator, count, stars in rows.all():
            out[creator] = _numbers(int(stars or 0), int(count), mean)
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


def payment_strip(paid: Sequence[tuple[datetime, bool]]) -> list[bool] | None:
    """The newest :data:`STRIP_SIZE` commission statements, oldest first: ``True`` paid
    within ``ON_TIME_DAYS``, ``False`` late. ``None`` under :data:`STRIP_FROM`."""
    if len(paid) < STRIP_FROM:
        return None
    return [on_time for _issued, on_time in sorted(paid)[-STRIP_SIZE:]]


async def _statements(
    db: AsyncSession, sellers: Sequence[uuid.UUID], since: datetime, now: datetime
) -> tuple[dict[uuid.UUID, int], set[uuid.UUID], dict[uuid.UUID, list[tuple[datetime, bool]]]]:
    """Statements paid on time, who is overdue, and ``(issued, on time)`` per statement
    whose answer is known: paid and settled, or not paid and already past its days. Nothing
    to pay, a payment nobody confirmed yet, a dispute under way and a statement still inside
    its days say nothing about a shop."""
    from app.market_ledger.models import UNPAID_STATEMENT_STATES, MarketStatement, StatementState

    in_time = timedelta(days=ON_TIME_DAYS)
    known: dict[uuid.UUID, list[tuple[datetime, bool]]] = defaultdict(list)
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
                    MarketStatement.state,
                )
                .where(
                    MarketStatement.seller_tenant_id.in_(sellers),
                    MarketStatement.state.in_([StatementState.SETTLED, *UNPAID_STATEMENT_STATES]),
                    MarketStatement.amount_paisa > 0,
                    MarketStatement.created_at >= since,
                    MarketStatement.id > last,
                )
                .order_by(MarketStatement.id)
                .limit(CHUNK_ROWS)
            )
        ).all()
        for _id, seller, issued, marked, state in rows:
            settled = state == StatementState.SETTLED
            if marked is None if settled else now - issued <= in_time:
                continue
            good = settled and marked - issued <= in_time
            known[seller].append((issued, good))
            on_time[seller] += good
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
    return dict(on_time), overdue, dict(known)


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
        on_time, overdue, paid = await _statements(db, chunk, since, now)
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
                "payment_strip": payment_strip(paid.get(seller, [])),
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
