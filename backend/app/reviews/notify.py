"""Who hears about a review, and when.

A side is asked at most three times per deal or hire, and only while it has not written:

1. when the window opens (a settled hire: the ending of its ``HIRE_SETTLED`` notice);
2. on day 3, or when the other side writes, whichever comes first (one key, so never both);
3. on day 11.

Then one notice when a review can be read (both wrote, or the window closed) and one when a
reply arrives. No notice carries the stars or a word of the review. Requests stop while
``market_reviews_enabled`` is off; news about a review that exists does not.

:func:`reviews_due` (11:00 Dhaka) sends the requests; :func:`on_review_changed` follows
``market.review.changed``. Quiet hours, the daily push cap and preferences are the
dispatcher's, as for every ``MARKET_DEAL_UPDATE`` and ``HIRE_UPDATE``.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import RateLimiter
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.common.outbox import OutboxEvent
from app.core.clock import business_date, utc_now
from app.core.logging import get_logger
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.discovery.budget import JobBudget
from app.hires.models import Hire
from app.hires.reviews import open_hires
from app.market.deal_models import MarketContract, Party
from app.market.models import MarketListing, SellerMarketSettings
from app.notifications.models import NotificationKind, Severity
from app.notifications.service import NewNotice, NotificationService
from app.notifications.templates import render
from app.reviews.models import MarketReview, ModerationState
from app.reviews.service import Job, OpenJob, open_deals
from app.tenants.models import Tenant
from app.tenants.roles import Permission

__all__ = ["News", "due_step", "on_review_changed", "reviews_due", "tell"]

log = get_logger(__name__)

#: Step and the day of the window it is due on (Dhaka calendar days).
STEPS = (("REVIEW_LAST", 11), ("REVIEW_DAY3", 3), ("REVIEW_OPEN", 0))
CHUNK = 200


@dataclass(frozen=True, slots=True)
class News:
    job: Job
    #: The side that hears it.
    side: Party
    event: str
    key: str
    days: int | None = None


def _ask_key(job: Job, side: Party, step: str) -> str:
    return f"review-ask:{job.kind}:{job.id}:{side}:{step}"


def due_step(job: OpenJob, now: datetime) -> str | None:
    """The newest step that became due today or yesterday. So one missed run is made up
    for, and the first run after the switch goes on starts no backlog."""
    day = (business_date(at=now) - business_date(at=job.opens_at)).days
    for step, due in STEPS:
        if day >= due:
            fresh = day - due <= 1
            return step if fresh and not (step == "REVIEW_OPEN" and job.announced) else None
    return None


async def _names(
    db: AsyncSession, shops: set[uuid.UUID], creators: set[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """Public names, as in the other deal and hire notices, in one read per kind."""
    names: dict[uuid.UUID, str] = {}
    if shops:
        rows = await db.execute(
            sa.select(Tenant.id, Tenant.name, SellerMarketSettings.public_name)
            .outerjoin(SellerMarketSettings, SellerMarketSettings.tenant_id == Tenant.id)
            .where(Tenant.id.in_(shops))
        )
        names |= {key: public or name or "" for key, name, public in rows.tuples()}
    if creators:
        people = await db.execute(
            sa.select(
                CreatorProfile.tenant_id, CreatorProfile.display_name, CreatorProfile.handle
            ).where(CreatorProfile.tenant_id.in_(creators))
        )
        names |= {
            key: f"{name} (@{handle})" if handle else name for key, name, handle in people.tuples()
        }
    return names


async def _deal_titles(
    db: AsyncSession, ids: set[uuid.UUID]
) -> dict[uuid.UUID, tuple[str, str | None]]:
    if not ids:
        return {}
    rows = await db.execute(
        sa.select(MarketListing.id, MarketListing.title_en, MarketListing.title_bn).where(
            MarketListing.id.in_(ids)
        )
    )
    return {key: (en, bn) for key, en, bn in rows.tuples()}


async def tell(db: AsyncSession, news: Sequence[News]) -> int:
    """Write the notices in the caller's system session, in a few statements whatever
    their number. One that exists already is passed over. Returns how many are new."""
    if not news:
        return 0
    names = await _names(
        db,
        {n.job.seller_tenant_id for n in news if n.side is Party.CREATOR},
        {n.job.creator_tenant_id for n in news if n.side is Party.SELLER},
    )
    titles = await _deal_titles(db, {n.job.listing_id for n in news if n.job.listing_id})
    ready: dict[NotificationKind, list[NewNotice]] = defaultdict(list)
    for n in news:
        job, to_seller, hire = n.job, n.side is Party.SELLER, n.job.kind == "HIRE"
        params: dict[str, Any] = {
            "event": n.event,
            "who": names.get(job.creator_tenant_id if to_seller else job.seller_tenant_id, ""),
        }
        if n.days is not None:
            params["days"] = n.days
        target: dict[str, Any]
        if hire:
            kind = NotificationKind.HIRE_UPDATE
            params["job"] = job.title or ""
            target = {"route": "hire_seller" if to_seller else "hire_studio", "id": str(job.id)}
        else:
            kind = NotificationKind.MARKET_DEAL_UPDATE
            en, bn = titles.get(job.listing_id, ("", None)) if job.listing_id else ("", None)
            params |= {"deal": en, "deal_bn": bn or en}
            # The exact deal: ``contract_id``. An app that does not know it opens the list.
            target = {
                "route": "market_seller" if to_seller else "market_studio",
                "event": n.event,
                "contract_id": str(job.id),
            }
        title, body = render(kind, params, "en") or ("", "")
        ready[kind].append(
            NewNotice(
                tenant_id=job.seller_tenant_id if to_seller else job.creator_tenant_id,
                title=title,
                body=body,
                dedupe_key=n.key,
                audience=Permission.HIRE_MANAGE if hire and to_seller else Permission.MARKET_VIEW,
                payload={"params": params, "target": target},
                entity_id=job.id,
            )
        )
    service = NotificationService(db)
    return sum(
        [
            await service.notify_many(
                notices,
                kind=kind,
                severity=Severity.ACTION,
                entity_type="hire" if kind is NotificationKind.HIRE_UPDATE else "market_contract",
            )
            for kind, notices in ready.items()
        ]
    )


# ---------------------------------------------------------------- the outbox ---


async def _job_of(db: AsyncSession, row: MarketReview) -> Job | None:
    if row.hire_id is not None:
        hire = await db.get(Hire, row.hire_id)
        if hire is None:
            return None
        return Job(
            kind="HIRE",
            id=hire.id,
            seller_tenant_id=row.seller_tenant_id,
            creator_tenant_id=row.creator_tenant_id,
            title=hire.title,
        )
    contract = await db.get(MarketContract, row.contract_id) if row.contract_id else None
    if contract is None:
        return None
    return Job(
        kind="DEAL",
        id=contract.id,
        seller_tenant_id=row.seller_tenant_id,
        creator_tenant_id=row.creator_tenant_id,
        listing_id=contract.listing_id,
    )


async def on_review_changed(session: AsyncSession, event: OutboxEvent) -> None:
    """Handler body for ``market.review.changed`` (the dispatcher's system session)."""
    payload = event.payload or {}
    try:
        review_id = uuid.UUID(str(payload.get("review_id")))
    except ValueError:
        log.error("review event without a review", extra={"outbox_event_id": str(event.id)})
        return
    row = await session.get(MarketReview, review_id)
    if row is None or row.moderation_state == ModerationState.REMOVED:
        return
    job = await _job_of(session, row)
    if job is None:
        return
    author = Party(row.author_side)
    about = Party.CREATOR if author is Party.SELLER else Party.SELLER
    name = str(payload.get("event") or "")
    if name == "REPLIED":
        await tell(session, [News(job, author, "REVIEW_REPLY", f"review-reply:{row.id}")])
        return
    # One key for "you can read this review now", whichever way it became readable.
    readable = f"review-in:{row.id}"
    if name == "REVEALED":
        await tell(session, [News(job, about, "REVIEW_SHOWN", readable)])
        return
    column = MarketReview.hire_id if job.kind == "HIRE" else MarketReview.contract_id
    theirs = (
        await session.execute(
            sa.select(MarketReview.submitted_at, MarketReview.id).where(
                column == job.id, MarketReview.author_side == str(about)
            )
        )
    ).first()
    if theirs is None:
        if await FeatureFlagService(session).is_enabled(FlagKey.MARKET_REVIEWS_ENABLED):
            key = _ask_key(job, about, "REVIEW_DAY3")
            await tell(session, [News(job, about, "REVIEW_WRITTEN", key)])
    elif (theirs[0], theirs[1]) < (row.submitted_at, row.id):
        # This one came second: the first writer can read it. The second one saw both
        # when they pressed Send.
        await tell(session, [News(job, about, "REVIEWS_IN", readable)])


# ------------------------------------------------------------- the daily job ---


def _requests(jobs: Iterable[OpenJob], now: datetime) -> list[News]:
    out = []
    for job in jobs:
        step = due_step(job, now)
        if step is None:
            continue
        left = (business_date(at=job.closes_at) - business_date(at=now)).days
        out += [
            News(job, side, step, _ask_key(job, side, step), left)
            for side in (Party.SELLER, Party.CREATOR)
            if str(side) not in job.written
        ]
    return out


async def reviews_due(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Ask for the reviews that are open. Safe to run again: every request has its key."""
    async with system_session("reviews: due flag") as db:
        if not await FeatureFlagService(db).is_enabled(FlagKey.MARKET_REVIEWS_ENABLED):
            return {"skipped": "market_reviews_enabled off"}
    report: dict[str, Any] = {"deals": 0, "hires": 0}
    budget = JobBudget.for_job("reviews_due")
    now = utc_now()
    async with RateLimiter().lock("reviews_due", ttl_seconds=1800) as acquired:
        if not acquired:
            return {"skipped": "locked"}
        for what, open_jobs in (("deals", open_deals), ("hires", open_hires)):
            after: uuid.UUID | None = uuid.UUID(int=0)
            while after is not None and not budget.exhausted():
                async with system_session("reviews: requests that are due") as db:
                    jobs, after = await open_jobs(db, now, after=after, limit=CHUNK)
                    report[what] += await tell(db, _requests(jobs, now))
    report |= budget.report()
    log.info("reviews due", extra={k: v for k, v in report.items() if v is not None})
    return report
