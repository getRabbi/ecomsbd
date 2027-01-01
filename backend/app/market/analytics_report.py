"""``GET /market/seller/analytics``: the whole Analytics page in one read (Analytics B2/B3).

Built only from :mod:`app.market.analytics` (the A2 definitions). Every number is a
real row of this seller (``seller_tenant_id``); creators' names and channels are read
across tenants only for the creators who brought this seller orders.
"""

from __future__ import annotations

import uuid
from bisect import bisect_left
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.attribution.models import AttributionStatus, MarketOrderAttribution
from app.core.clock import DHAKA, utc_now
from app.core.config import Settings
from app.db.tenancy import allow_cross_tenant
from app.market import analytics as an

__all__ = ["creator_panel", "platform_of_host", "report"]

PLATFORMS = ("FACEBOOK", "TIKTOK", "INSTAGRAM", "YOUTUBE", "OTHER")
METHODS = ("CODE", "LINK", "SELLER_TAG", "CLAIM")
TOP_DISTRICTS = 5
MIN_FINISHED_FOR_RATE = 5
OTHER_ORDERS_MIN_FINISHED = 10
STORY_MIN_ORDERS = 3
STORY_DAYS = 2


def platform_of_host(host: str | None) -> str:
    h = (host or "").lower()
    if any(k in h for k in ("facebook.", "fb.com", "fb.me", "messenger.")):
        return "FACEBOOK"
    if "tiktok." in h:
        return "TIKTOK"
    if "instagram." in h:
        return "INSTAGRAM"
    if "youtube." in h or "youtu.be" in h:
        return "YOUTUBE"
    return "OTHER"


def platform_of_channel(value: str | None) -> str:
    v = (value or "").upper()
    for p in ("FACEBOOK", "TIKTOK", "INSTAGRAM", "YOUTUBE"):
        if v.startswith(p):
            return p
    return "OTHER"


def method_group(method: str | None) -> str:
    return "LINK" if method in an.LINK_METHODS else (method or "CODE")


def weekday_sat_first(day_number: int) -> int:
    """Dhaka day number → 0 = Saturday … 6 = Friday (1970-01-01 was a Thursday)."""
    return (day_number + 5) % 7


def _slot(hour: int) -> int:
    """Dhaka hour → its index in ``an.SLOTS``."""
    return 4 if hour < 6 else 0 if hour < 12 else 1 if hour < 16 else 2 if hour < 20 else 3


async def _own_listing_title(
    db: AsyncSession, seller: uuid.UUID, listing_id: uuid.UUID
) -> dict[str, Any] | None:
    from app.market.models import MarketListing

    row = (
        await db.execute(
            sa.select(MarketListing.id, MarketListing.title_en, MarketListing.title_bn).where(
                MarketListing.id == listing_id, MarketListing.tenant_id == seller
            )
        )
    ).first()
    return (
        None
        if row is None
        else {"id": str(row.id), "title": row.title_en, "title_bn": row.title_bn}
    )


async def creator_meta(
    db: AsyncSession, settings: Settings, seller: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """Name, handle, avatar, main platform and code (with this seller) per creator."""
    if not ids:
        return {}
    from app.creators.models import CreatorChannel, CreatorProfile
    from app.market.deal_models import MarketPromoCode
    from app.market.images import image_urls

    out: dict[uuid.UUID, dict[str, Any]] = {
        tid: {"name": "", "handle": None, "avatar_url": None, "platform": "OTHER", "code": None}
        for tid in ids
    }
    with allow_cross_tenant("seller analytics: names of creators who brought this seller orders"):
        named: set[uuid.UUID] = set()
        best: dict[uuid.UUID, int] = {}
        for tid, name, handle, avatar, platform, declared, verified in (
            await db.execute(
                sa.select(
                    CreatorProfile.tenant_id,
                    CreatorProfile.display_name,
                    CreatorProfile.handle,
                    CreatorProfile.avatar_key,
                    CreatorChannel.platform,
                    CreatorChannel.followers_declared,
                    CreatorChannel.followers_verified,
                )
                .outerjoin(CreatorChannel, CreatorChannel.tenant_id == CreatorProfile.tenant_id)
                .where(CreatorProfile.tenant_id.in_(ids))
            )
        ).all():
            if tid not in named:
                named.add(tid)
                urls = await image_urls(settings, [avatar] if avatar else [], limit=1)
                out[tid].update(
                    name=name or handle or "", handle=handle, avatar_url=urls[0] if urls else None
                )
            size = int(verified or declared or 0)
            if platform is not None and (tid not in best or size > best[tid]):
                best[tid] = size
                out[tid]["platform"] = platform_of_channel(platform)
    for tid, code in (
        await db.execute(
            sa.select(MarketPromoCode.creator_tenant_id, MarketPromoCode.code)
            .where(
                MarketPromoCode.seller_tenant_id == seller,
                MarketPromoCode.creator_tenant_id.in_(ids),
                MarketPromoCode.disabled_at.is_(None),
            )
            .order_by(MarketPromoCode.created_at)
        )
    ).all():
        out[tid]["code"] = out[tid]["code"] or code
    return out


async def _clicks(
    db: AsyncSession,
    seller: uuid.UUID,
    since: datetime,
    until: datetime,
    listing_id: uuid.UUID | None,
    creator_id: uuid.UUID | None = None,
) -> tuple[dict[uuid.UUID, dict[str, int]], dict[str, int]]:
    """Per creator: human clicks and people (distinct visitor per Dhaka day); and the
    bot / preview clicks left out."""
    from app.market.deal_models import MarketContract, MarketLinkClick, MarketTrackingLink

    dialect = an.dialect_of(db)

    def scoped(stmt: Any) -> Any:
        stmt = stmt.where(
            MarketLinkClick.seller_tenant_id == seller,
            MarketLinkClick.clicked_at >= since,
            MarketLinkClick.clicked_at < until,
        )
        if creator_id is not None:
            stmt = stmt.where(MarketLinkClick.creator_tenant_id == creator_id)
        if listing_id is not None:
            stmt = (
                stmt.join(MarketTrackingLink, MarketTrackingLink.id == MarketLinkClick.link_id)
                .join(MarketContract, MarketContract.id == MarketTrackingLink.contract_id)
                .where(MarketContract.listing_id == listing_id)
            )
        return stmt

    per: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: {"clicks": 0, "people": 0})
    left_out = {"bots": 0, "previews": 0}
    human = MarketLinkClick.is_bot.is_(False)
    preview = sa.and_(MarketLinkClick.is_bot.is_(True), MarketLinkClick.bot_reason == "PREVIEW")
    visitor = sa.func.coalesce(MarketLinkClick.vid_hash, MarketLinkClick.ip_hash)
    day = sa.cast(an.dhaka_day(MarketLinkClick.clicked_at, dialect), sa.String)
    rows = (
        await db.execute(
            scoped(
                sa.select(
                    MarketLinkClick.creator_tenant_id,
                    sa.func.count(),
                    sa.func.sum(sa.case((human, 1), else_=0)),
                    sa.func.sum(sa.case((preview, 1), else_=0)),
                    sa.func.count(sa.distinct(sa.case((human, day + ":" + visitor)))),
                ).select_from(MarketLinkClick)
            ).group_by(MarketLinkClick.creator_tenant_id)
        )
    ).all()
    for tid, total, clicks, previews, people in rows:
        left_out["previews"] += int(previews)
        left_out["bots"] += int(total) - int(clicks) - int(previews)
        if clicks:
            per[tid].update(clicks=int(clicks), people=int(people))
    return dict(per), left_out


async def _posts(
    db: AsyncSession,
    seller: uuid.UUID,
    since: datetime,
    until: datetime,
    listing_id: uuid.UUID | None,
    creator_id: uuid.UUID | None = None,
) -> list[Any]:
    from app.market.deal_models import MarketContract, MarketContractPost

    stmt = sa.select(
        MarketContractPost.creator_tenant_id,
        MarketContractPost.contract_id,
        MarketContractPost.platform,
        MarketContractPost.posted_at,
    ).where(
        MarketContractPost.seller_tenant_id == seller,
        MarketContractPost.posted_at >= since,
        MarketContractPost.posted_at < until,
    )
    if creator_id is not None:
        stmt = stmt.where(MarketContractPost.creator_tenant_id == creator_id)
    if listing_id is not None:
        stmt = stmt.join(MarketContract, MarketContract.id == MarketContractPost.contract_id).where(
            MarketContract.listing_id == listing_id
        )
    return list((await db.execute(stmt.order_by(MarketContractPost.posted_at))).all())


async def _platform_split(
    db: AsyncSession,
    seller: uuid.UUID,
    w: an.Window,
    grouped: list[tuple[tuple[uuid.UUID, uuid.UUID, bool], an.Totals]],
    meta: dict[uuid.UUID, dict[str, Any]],
) -> dict[str, an.Totals]:
    """Post platform; else the clicks' referrer; a code with no click → main channel."""
    from app.market.deal_models import MarketContractPost, MarketLinkClick, MarketTrackingLink

    contracts = list({key[0] for key, _ in grouped})
    post_platform: dict[uuid.UUID, tuple[datetime, str]] = {}
    click_platform: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    if contracts:
        for cid, platform, posted in (
            await db.execute(
                sa.select(
                    MarketContractPost.contract_id,
                    MarketContractPost.platform,
                    MarketContractPost.posted_at,
                ).where(
                    MarketContractPost.seller_tenant_id == seller,
                    MarketContractPost.contract_id.in_(contracts),
                    MarketContractPost.posted_at < w.end,
                )
            )
        ).all():
            if cid not in post_platform or posted > post_platform[cid][0]:
                post_platform[cid] = (posted, platform_of_channel(platform))
        for cid, host, n in (
            await db.execute(
                sa.select(
                    MarketTrackingLink.contract_id, MarketLinkClick.referrer_host, sa.func.count()
                )
                .join(MarketTrackingLink, MarketTrackingLink.id == MarketLinkClick.link_id)
                .where(
                    MarketLinkClick.seller_tenant_id == seller,
                    MarketTrackingLink.contract_id.in_(contracts),
                    MarketLinkClick.is_bot.is_(False),
                    MarketLinkClick.clicked_at >= w.start,
                    MarketLinkClick.clicked_at < w.end,
                )
                .group_by(MarketTrackingLink.contract_id, MarketLinkClick.referrer_host)
            )
        ).all():
            click_platform[cid][platform_of_host(host)] += int(n)
    out: dict[str, an.Totals] = {p: an.Totals() for p in PLATFORMS}
    for (cid, creator, is_link), t in grouped:
        if cid in post_platform:
            platform = post_platform[cid][1]
        elif is_link and click_platform.get(cid):
            platform = max(click_platform[cid].items(), key=lambda kv: kv[1])[0]
        else:
            platform = meta.get(creator, {}).get("platform", "OTHER")
        out[platform].add(t)
    return out


def _split_view(name: str, t: an.Totals) -> dict[str, Any]:
    return {
        "key": name,
        "orders": t.orders,
        "delivered": t.delivered,
        "finished": t.finished,
        "sales_paisa": t.sales_paisa,
        "delivery_rate_bps": t.rate if t.finished >= MIN_FINISHED_FOR_RATE else None,
    }


async def _other_orders_rate(db: AsyncSession, seller: uuid.UUID, w: an.Window) -> int | None:
    """The shop's own (non-creator) orders with a courier outcome, same period."""
    from app.consignments.models import Consignment
    from app.orders.models import Order

    creator_orders = sa.select(MarketOrderAttribution.order_id).where(
        MarketOrderAttribution.seller_tenant_id == seller,
        MarketOrderAttribution.status == AttributionStatus.ACTIVE.value,
        MarketOrderAttribution.order_created_at >= w.start,
    )
    rows = (
        await db.execute(
            sa.select(
                sa.func.sum(sa.case((Consignment.status.in_(an.DELIVERED), 1), else_=0)),
                sa.func.sum(sa.case((Consignment.status.in_(an.RETURNED), 1), else_=0)),
            )
            .select_from(Consignment)
            .join(Order, Order.id == Consignment.order_id)
            .where(
                Order.tenant_id == seller,
                Order.created_at >= w.start,
                Order.created_at < w.end,
                Consignment.booked_at.is_not(None),
                Order.id.not_in(creator_orders),
            )
        )
    ).first()
    delivered, returned = int(rows[0] or 0) if rows else 0, int(rows[1] or 0) if rows else 0
    if delivered + returned < OTHER_ORDERS_MIN_FINISHED:
        return None
    return an.rate_bps(delivered, delivered + returned)


async def _quiet(
    db: AsyncSession, seller: uuid.UUID, now: datetime, listing_id: uuid.UUID | None
) -> list[tuple[uuid.UUID, int]]:
    """Creators with orders before, none in the last 14 days, and a contract still active."""
    from app.market.deal_models import ContractStatus, MarketContract

    stmt = sa.select(
        MarketOrderAttribution.creator_tenant_id,
        sa.func.max(MarketOrderAttribution.order_created_at),
    ).where(
        MarketOrderAttribution.seller_tenant_id == seller,
        MarketOrderAttribution.status == AttributionStatus.ACTIVE.value,
    )
    if listing_id is not None:
        stmt = stmt.where(MarketOrderAttribution.listing_id == listing_id)
    last = (await db.execute(stmt.group_by(MarketOrderAttribution.creator_tenant_id))).all()
    cutoff = now - timedelta(days=an.QUIET_DAYS)
    quiet = {tid: at for tid, at in last if at is not None and _aware(at) < cutoff}
    if not quiet:
        return []
    active = set(
        (
            await db.scalars(
                sa.select(MarketContract.creator_tenant_id).where(
                    MarketContract.seller_tenant_id == seller,
                    MarketContract.creator_tenant_id.in_(list(quiet)),
                    MarketContract.status == ContractStatus.ACTIVE.value,
                )
            )
        ).all()
    )
    return [(tid, (now - _aware(at)).days) for tid, at in quiet.items() if tid in active]


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


async def _feedback(db: AsyncSession, seller: uuid.UUID, now: datetime) -> dict[str, Any]:
    """A13: only what exists. Revealed reviews, statements paid on time, first reply,
    disputes; 2 recent review lines."""
    from app.discovery.models import DiscoveryEntityStats
    from app.disputes.models import DisputeState, MarketDispute
    from app.market.deal_models import Party
    from app.market_ledger.models import MarketStatement, StatementState
    from app.reviews.nightly import TRUST_DAYS
    from app.reviews.service import ReviewService
    from app.reviews.trust import ON_TIME_DAYS

    out: dict[str, Any] = {}
    since = now - timedelta(days=TRUST_DAYS)
    dialect = an.dialect_of(db)
    statement = (
        MarketStatement.seller_tenant_id == seller,
        MarketStatement.created_at >= since,
        MarketStatement.state.in_(
            [
                StatementState.SETTLED.value,
                StatementState.PAID_MARKED.value,
                StatementState.OVERDUE.value,
            ]
        ),
    )
    took = an.epoch_seconds(MarketStatement.marked_at, dialect) - an.epoch_seconds(
        MarketStatement.created_at, dialect
    )
    dispute = (MarketDispute.seller_tenant_id == seller, MarketDispute.created_at >= since)
    solved_states = (DisputeState.RESOLVED.value, DisputeState.WITHDRAWN.value)

    def counted(model: Any, *where: Any) -> Any:
        return sa.select(sa.func.count()).select_from(model).where(*where).scalar_subquery()

    # One round trip: the shop's stats row and the four counts.
    params, made, on_time, total, solved = (
        await db.execute(
            sa.select(
                sa.select(DiscoveryEntityStats.params)
                .where(
                    DiscoveryEntityStats.entity_type == "SELLER",
                    DiscoveryEntityStats.entity_id == str(seller),
                )
                .scalar_subquery(),
                counted(MarketStatement, *statement),
                counted(
                    MarketStatement,
                    *statement,
                    MarketStatement.marked_at.is_not(None),
                    took <= ON_TIME_DAYS * an.DAY_S,
                ),
                counted(MarketDispute, *dispute),
                counted(MarketDispute, *dispute, MarketDispute.state.in_(solved_states)),
            )
        )
    ).one()
    stats = dict(params or {})
    if int(stats.get("reviews") or 0) > 0 and stats.get("rating") is not None:
        out["rating"] = {
            "rating": stats.get("rating"),
            "rating_avg": stats.get("rating_avg"),
            "reviews": int(stats["reviews"]),
        }
    if int(stats.get("reply_threads") or 0) > 0 and stats.get("reply_median_minutes") is not None:
        out["reply_median_minutes"] = stats.get("reply_median_minutes")
    if made:
        out["statements"] = {"on_time": int(on_time), "total": int(made)}
    if total:
        out["disputes"] = {"total": int(total), "solved": int(solved)}
    received = await ReviewService(db).listed(seller, Party.SELLER, "received")
    lines = [
        {"stars": r.stars, "text": r.text, "submitted_at": r.submitted_at}
        for r in received
        if r.text
    ][:2]
    if lines:
        out["recent"] = lines
    return out


async def _ever_had_orders(db: AsyncSession, seller: uuid.UUID) -> bool:
    return (
        await db.scalar(
            sa.select(MarketOrderAttribution.id)
            .where(
                MarketOrderAttribution.seller_tenant_id == seller,
                MarketOrderAttribution.status == AttributionStatus.ACTIVE.value,
            )
            .limit(1)
        )
    ) is not None


def _buckets(w: an.Window) -> list[tuple[int, int]]:
    """``[(first day number, last day number)]``: a day each for 7 days, a week each
    for 30 and 90 (the last one may be short)."""
    first = an.dhaka_day_number(w.start)
    last = an.dhaka_day_number(w.end - timedelta(seconds=1))
    step = 1 if w.days <= 7 else 7
    out = []
    d = first
    while d <= last:
        out.append((d, min(d + step - 1, last)))
        d += step
    return out


def _series(w: an.Window, by_day: dict[int, an.Totals]) -> list[dict[str, Any]]:
    out = []
    for a, b in _buckets(w):
        t = an.Totals()
        for d in range(a, b + 1):
            if d in by_day:
                t.add(by_day[d])
        out.append(
            {
                "start": an.day_from_number(a).isoformat(),
                "end": an.day_from_number(b).isoformat(),
                "orders": t.orders,
                "delivered": t.delivered,
                "returned": t.returned,
                "lost": t.lost,
                "on_way": t.on_way,
                "cancelled": t.cancelled,
                "delivery_rate_bps": t.rate,
                "sales_paisa": t.sales_paisa,
                "commission_paisa": t.commission_paisa,
            }
        )
    return out


def _daily(start: datetime, days: int, by_day: dict[int, an.Totals]) -> list[dict[str, Any]]:
    first = an.dhaka_day_number(start)
    out = []
    for number in range(first, first + days):
        t = by_day.get(number) or an.Totals()
        out.append(
            {
                "day": an.day_from_number(number).isoformat(),
                "sales_paisa": t.sales_paisa,
                "orders": t.orders,
                "commission_paisa": t.commission_paisa,
            }
        )
    return out


async def report(
    db: AsyncSession,
    settings: Settings,
    seller: uuid.UUID,
    days: int,
    listing_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    w = an.window(days, now)
    listing = None
    if listing_id is not None:
        listing = await _own_listing_title(db, seller, listing_id)
        if listing is None:
            from app.core.errors import NotFoundError

            raise NotFoundError("Listing not found")

    split = await an.breakdowns(db, seller, w, listing_id=listing_id)
    #: A shop no creator has ever sold for sees the first steps, not the page: none of
    #: the reads below can have anything to say about it.
    started = bool(split["creator"]) or await _ever_had_orders(db, seller)
    current, previous = an.Totals(), an.Totals()
    cur_c: dict[uuid.UUID, an.Totals] = defaultdict(an.Totals)
    prev_c: dict[uuid.UUID, an.Totals] = defaultdict(an.Totals)
    listing_rows: dict[uuid.UUID, dict[str, Any]] = {}
    for (is_current, creator_key, listing_key), t in split["creator"]:
        creator = uuid.UUID(creator_key)
        if is_current != "1":
            previous.add(t)
            prev_c[creator].add(t)
            continue
        current.add(t)
        cur_c[creator].add(t)
        row = listing_rows.setdefault(
            uuid.UUID(listing_key), {"totals": an.Totals(), "creators": 0}
        )
        row["totals"].add(t)
        row["creators"] += 1

    by_day: dict[int, an.Totals] = defaultdict(an.Totals)
    heat = [[0] * 7 for _ in an.SLOTS]
    for (is_current, day, hour), t in split["time"]:
        number = int(day or 0)
        by_day[number].add(t)
        if is_current != "1":
            continue
        heat[_slot(int(hour or 0))][weekday_sat_first(number)] += t.orders
    best_slot = None
    if current.orders:
        best = max(
            ((d, s) for s in range(len(an.SLOTS)) for d in range(7)),
            key=lambda ds: heat[ds[1]][ds[0]],
        )
        if heat[best[1]][best[0]] > 0:
            best_slot = best

    methods: dict[str, an.Totals] = {m: an.Totals() for m in METHODS}
    for (method,), t in split["method"]:
        methods.setdefault(method_group(method), an.Totals()).add(t)

    districts = sorted(
        ((key[0] or "", t) for key, t in split["district"]),
        key=lambda kv: kv[1].orders,
        reverse=True,
    )

    creator_ids = sorted(set(cur_c) | set(prev_c), key=str)
    clicks: dict[uuid.UUID, dict[str, int]] = {}
    left_out = {"bots": 0, "previews": 0}
    if started:
        clicks, left_out = await _clicks(db, seller, w.start, w.end, listing_id)
    for tid in clicks:
        if tid not in creator_ids:
            creator_ids.append(tid)
    posts = await _posts(db, seller, w.start, w.end, listing_id) if started else []
    post_count: dict[uuid.UUID, int] = defaultdict(int)
    for p in posts:
        post_count[p.creator_tenant_id] += 1
    quiet_rows = await _quiet(db, seller, now, listing_id) if started else []
    meta = await creator_meta(
        db, settings, seller, list({*creator_ids, *(q[0] for q in quiet_rows)})
    )
    by_contract = [
        ((uuid.UUID(contract), uuid.UUID(creator), is_link == "1"), t)
        for (contract, creator, is_link), t in split["contract"]
    ]
    platforms = await _platform_split(db, seller, w, by_contract, meta)

    with_five = [t.orders for t in cur_c.values() if t.orders >= 5]
    med = an.median(with_five)
    creators = []
    for tid in creator_ids:
        t = cur_c.get(tid, an.Totals())
        c = clicks.get(tid, {"clicks": 0, "people": 0})
        m = meta.get(tid, {})
        creators.append(
            {
                "creator_tenant_id": str(tid),
                "name": m.get("name", ""),
                "handle": m.get("handle"),
                "avatar_url": m.get("avatar_url"),
                "platform": m.get("platform", "OTHER"),
                "code": m.get("code"),
                "posts": post_count.get(tid, 0),
                "clicks": c["clicks"],
                "people": c["people"],
                "click_to_order_bps": (
                    round(t.orders * 10_000 / c["people"]) if c["people"] else None
                ),
                "chip": an.chip(t.orders, t.finished, t.delivered, med),
                "previous_orders": prev_c.get(tid, an.Totals()).orders,
                **t.view(),
            }
        )
    creators.sort(key=lambda r: (r["sales_paisa"], r["orders"]), reverse=True)

    retention_start = now - timedelta(days=settings.market_retention_click_days)
    people = sum(c["people"] for c in clicks.values())
    funnel = {
        "people": people,
        "clicks": sum(c["clicks"] for c in clicks.values()),
        "bots": left_out["bots"],
        "previews": left_out["previews"],
        "orders": current.orders,
        "orders_of_people_bps": round(current.orders * 10_000 / people) if people else None,
        "delivered": current.delivered,
        "finished": current.finished,
        "delivery_rate_bps": current.rate,
        "returned": current.returned,
        "lost": current.lost,
        "clicks_since": (
            retention_start.astimezone(DHAKA).date().isoformat()
            if w.start < retention_start
            else None
        ),
    }

    top_districts = districts[:TOP_DISTRICTS]
    others = an.Totals()
    for _name, t in districts[TOP_DISTRICTS:]:
        others.add(t)
    district_rows = [_split_view(n, t) for n, t in top_districts]
    if others.orders:
        district_rows.append(_split_view("OTHERS", others))
    worst_district = None
    if current.rate is not None:
        for n, t in top_districts:
            if (
                t.finished >= MIN_FINISHED_FOR_RATE
                and t.rate is not None
                and current.rate - t.rate >= an.DISTRICT_GAP_POINTS * 100
                and (worst_district is None or t.rate < worst_district[1])
            ):
                worst_district = (n, t.rate)

    link_t, code_t = methods.get("LINK", an.Totals()), methods.get("CODE", an.Totals())
    facts = an.InsightFacts(
        days=days,
        total=current,
        creators=[
            an.CreatorFacts(
                tid, meta.get(tid, {}).get("name", ""), cur_c[tid], prev_c.get(tid, an.Totals())
            )
            for tid in cur_c
        ],
        code=code_t,
        link=link_t,
        best_slot=best_slot,
        districts=districts,
        quiet=[(tid, meta.get(tid, {}).get("name", ""), d) for tid, d in quiet_rows],
    )

    titles: dict[uuid.UUID, tuple[str, str | None]] = {}
    if listing_rows:
        from app.market.models import MarketListing

        for lid, en, bn in (
            await db.execute(
                sa.select(MarketListing.id, MarketListing.title_en, MarketListing.title_bn).where(
                    MarketListing.id.in_(list(listing_rows)), MarketListing.tenant_id == seller
                )
            )
        ).all():
            titles[lid] = (en, bn)
    listings_view = sorted(
        (
            {
                "listing_id": str(lid),
                "title": titles.get(lid, ("", None))[0],
                "title_bn": titles.get(lid, ("", None))[1],
                "creators": row["creators"],
                **row["totals"].view(),
            }
            for lid, row in listing_rows.items()
        ),
        key=lambda r: r["sales_paisa"],
        reverse=True,
    )

    cur_v, prev_v = current.view(), previous.view()
    changes = {
        "sales_paisa": an.change(cur_v["sales_paisa"], prev_v["sales_paisa"]),
        "delivered": an.change(cur_v["delivered"], prev_v["delivered"]),
        "delivery_rate_bps": an.change(
            cur_v["delivery_rate_bps"], prev_v["delivery_rate_bps"], points=True
        ),
        "commission_paisa": an.change(
            cur_v["commission_paisa"], prev_v["commission_paisa"], lower_is_better=True
        ),
        "back_per_taka_x100": an.change(cur_v["back_per_taka_x100"], prev_v["back_per_taka_x100"]),
        "cost_per_delivered_paisa": an.change(
            cur_v["cost_per_delivered_paisa"],
            prev_v["cost_per_delivered_paisa"],
            lower_is_better=True,
        ),
    }
    return {
        "days": days,
        "listing": listing,
        "first_day": w.first_day.isoformat(),
        "last_day": w.last_day.isoformat(),
        "empty": not started,
        "current": cur_v,
        "previous": prev_v,
        "changes": changes,
        "other_orders_rate_bps": await _other_orders_rate(db, seller, w) if started else None,
        "series": _series(w, by_day),
        # Each day, and the same days one period earlier: for a running total beside it.
        "daily": _daily(w.start, days, by_day),
        "daily_before": _daily(w.prev_start, days, by_day),
        "funnel": funnel,
        "creators": creators,
        "median_orders": med,
        "splits": {
            "platform": [_split_view(p, platforms[p]) for p in PLATFORMS if platforms[p].orders],
            "method": [_split_view(m, t) for m, t in methods.items() if t.orders],
            "district": district_rows,
            "district_note": (
                {"district": worst_district[0], "rate_pct": round(worst_district[1] / 100)}
                if worst_district
                else None
            ),
        },
        "heatmap": {
            "cells": heat,
            "best": (
                {"weekday": best_slot[0], "slot": best_slot[1]}
                if best_slot and current.orders >= an.BEST_TIME_MIN_ORDERS
                else None
            ),
        },
        "listings": listings_view,
        "feedback": await _feedback(db, seller, now) if started else {},
        "insights": an.insights(facts),
    }


async def creator_panel(
    db: AsyncSession,
    settings: Settings,
    seller: uuid.UUID,
    creator_id: uuid.UUID,
    days: int,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """B3: one creator's orders per day (with the days they posted), a story line,
    their top districts, how their orders came and your rating of them."""
    from app.market.deal_models import MarketContract
    from app.reviews.counted import counted

    now = now or datetime.now(UTC)
    w = an.window(days, now)
    dialect = an.dialect_of(db)
    known = await db.scalar(
        sa.select(MarketContract.id)
        .where(
            MarketContract.seller_tenant_id == seller,
            MarketContract.creator_tenant_id == creator_id,
        )
        .limit(1)
    )
    if known is None:
        return None
    total = await an.totals(db, seller, w.start, w.end, creator_id=creator_id)
    day = an.dhaka_day(MarketOrderAttribution.order_created_at, dialect)
    by_day = {
        int(k[0]): t
        for k, t in await an.aggregate(db, seller, w.start, w.end, [day], creator_id=creator_id)
    }
    first = an.dhaka_day_number(w.start)
    last = an.dhaka_day_number(w.end - timedelta(seconds=1))
    posts = await _posts(db, seller, w.start, w.end, None, creator_id)
    posted_days = {an.dhaka_day_number(_aware(p.posted_at)) for p in posts}
    daily = [
        {
            "day": an.day_from_number(d).isoformat(),
            "orders": by_day[d].orders if d in by_day else 0,
            "posted": d in posted_days,
        }
        for d in range(first, last + 1)
    ]
    story = None
    if total.orders >= STORY_MIN_ORDERS and posts:
        times = sorted(
            _aware(t)
            for t in (
                await db.scalars(
                    an.scope(
                        sa.select(MarketOrderAttribution.order_created_at),
                        seller,
                        w.start,
                        w.end,
                        creator_id=creator_id,
                    )
                )
            ).all()
        )
        best = None
        for p in posts:
            at = _aware(p.posted_at)
            n = bisect_left(times, at + timedelta(days=STORY_DAYS)) - bisect_left(times, at)
            if n >= STORY_MIN_ORDERS and (best is None or n > best[0]):
                best = (n, p)
        if best is not None:
            story = {
                "code": "POST_BROUGHT",
                "params": {
                    "platform": platform_of_channel(best[1].platform),
                    "date": _aware(best[1].posted_at).astimezone(DHAKA).date().isoformat(),
                    "orders": best[0],
                    "days": STORY_DAYS,
                },
            }
    districts = sorted(
        (
            (k[0] or "", t)
            for k, t in await an.aggregate(
                db,
                seller,
                w.start,
                w.end,
                [MarketOrderAttribution.district],
                creator_id=creator_id,
            )
        ),
        key=lambda kv: kv[1].orders,
        reverse=True,
    )[:3]
    methods: dict[str, an.Totals] = {}
    for (method,), t in await an.aggregate(
        db, seller, w.start, w.end, [MarketOrderAttribution.method], creator_id=creator_id
    ):
        methods.setdefault(method_group(method), an.Totals()).add(t)
    # The same rule as everywhere: not before both can read it, not once it is removed.
    given = counted(utc_now(), about="CREATOR", tenants=[creator_id], author=seller).c
    with allow_cross_tenant("seller analytics: this shop's own reviews (author = the shop)"):
        ratings = (
            await db.execute(sa.select(sa.func.avg(given.stars), sa.func.count(given.id)))
        ).first()
    meta = (await creator_meta(db, settings, seller, [creator_id]))[creator_id]
    return {
        "creator_tenant_id": str(creator_id),
        **meta,
        "days": days,
        "totals": total.view(),
        "daily": daily,
        "story": story,
        "districts": [_split_view(n, t) for n, t in districts],
        "methods": [_split_view(m, t) for m, t in methods.items()],
        "your_rating": (
            {"stars": round(float(ratings[0]), 1), "count": int(ratings[1])}
            if ratings and ratings[1]
            else None
        ),
    }
