"""Seller Home in one read (seller final: D4, D5, D6): how ready the shop page is, the first
steps of a new shop and "Needs you today", sorted.

Facts only, no sentences: the apps write the words in EN and BN and know their own
addresses. Every number is counted by the rule of the page it leads to."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import ensure_utc
from app.creator_profiles.explore import typical_views
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.disputes.models import DisputeState, MarketDispute
from app.hires.models import DeliverableState, Hire, HireDeliverable
from app.market.deal_models import (
    ApplicationState,
    MarketApplication,
    MarketSampleRequest,
    Party,
    SampleState,
)
from app.market.models import (
    ListingStatus,
    MarketListing,
    MarketPublicCreator,
    SellerMarketSettings,
)
from app.market_ledger.owed import Owed, days_late, split
from app.tenants.models import NetworkStatus, Tenant

__all__ = [
    "INVITES_TO_START",
    "SHOP_STEPS",
    "drafts",
    "first_problem",
    "first_request",
    "needs",
    "problem_waits",
    "selling",
    "setup",
    "start",
]

#: ``(key, how much it adds)``, in the order the shop is asked for them; 100 in all.
SHOP_STEPS: tuple[tuple[str, int], ...] = (
    ("logo", 15),
    ("phone", 15),
    ("page_or_website", 15),
    ("name", 10),
    ("category", 10),
    ("about", 10),
    ("cover", 10),
    ("blue_tick", 10),
    ("city", 5),
)
#: What our team looks at before the blue tick (``network.service.SELLER_ITEMS``).
_BEFORE_TICK = ("name", "category", "phone", "page_or_website", "logo")
INVITES_TO_START = 3
_DRAFTS = 20


def setup(tenant: Tenant, shop: SellerMarketSettings | None) -> dict[str, Any]:
    """How ready the shop page is, 0-100. The blue tick cannot be asked for before the five
    things our team checks are there (``locked``), nor while they look at it (``waiting``)."""

    def has(*names: str) -> bool:
        return shop is not None and any(str(getattr(shop, name) or "").strip() for name in names)

    status = tenant.network_status
    done = {
        "logo": has("logo_key"),
        "phone": bool(tenant.pickup_phone_last4) or has("whatsapp_number_enc"),
        "page_or_website": has("facebook_page", "website"),
        "name": has("public_name") or bool((tenant.name or "").strip()),
        "category": bool(tenant.business_category) or has("shop_category"),
        "about": has("about_en", "about_bn"),
        "cover": has("cover_key"),
        "blue_tick": status == NetworkStatus.APPROVED,
        "city": has("city"),
    }
    waiting = status == NetworkStatus.REQUESTED
    ready = all(done[key] for key in _BEFORE_TICK)
    steps = [
        {
            "key": key,
            "gain": gain,
            "done": done[key],
            "locked": key == "blue_tick" and not done[key] and (waiting or not ready),
            "waiting": key == "blue_tick" and waiting,
        }
        for key, gain in SHOP_STEPS
    ]
    return {
        "score": sum(gain for key, gain in SHOP_STEPS if done[key]),
        "steps": steps,
        "status": status,
        "decided_at": tenant.network_decided_at,
        # What our team asked to change, only while it is asked.
        "reason": tenant.network_reason if status == NetworkStatus.DECLINED else None,
    }


def start(ready: dict[str, Any], posted: int, invited: int, works: bool) -> dict[str, Any]:
    """D4: the first steps of a new shop. ``works``: it already has a creator, so it needs the
    full Home, whatever step it skipped."""
    done = {step["key"]: step["done"] for step in ready["steps"]}
    steps = [
        ("account", True),
        ("shop_page", done["logo"] and done["category"] and done["page_or_website"]),
        ("product", posted > 0),
        ("invites", invited >= INVITES_TO_START),
    ]
    return {
        "new_shop": not works and not all(ok for _key, ok in steps),
        "steps": [{"key": key, "done": ok} for key, ok in steps],
        "invited": invited,
        "invites_wanted": INVITES_TO_START,
    }


#: What :func:`selling` counts, and the state of the listing each one is. Home keeps them
#: under ``listed_…``: ``drafts`` alone is the work that waits for the shop.
SELLING: dict[str, ListingStatus] = {
    "live": ListingStatus.ACTIVE,
    "paused": ListingStatus.PAUSED,
    "review": ListingStatus.PENDING_REVIEW,
    "drafts": ListingStatus.DRAFT,
}


def selling(numbers: dict[str, int]) -> dict[str, int]:
    """What creators can sell for the shop today. The steps of :func:`start` are history: a
    product that ended keeps its step, but nobody can be invited to it any more
    (``ContractService.require_open``)."""
    return {key: numbers[f"listed_{key}"] for key in SELLING}


# ------------------------------------------------------------------ reads ---


async def drafts(db: AsyncSession, waits: Sequence[sa.ColumnElement[bool]]) -> list[Any]:
    """The drafts to watch and the posts to check, the first deadline first."""
    d = HireDeliverable
    due = sa.func.coalesce(
        sa.case((d.state == str(DeliverableState.IN_REVIEW), d.review_due_at)),
        d.seller_confirm_due_at,
    )
    with allow_cross_tenant("seller home: the creators whose drafts wait for this shop"):
        return list(
            (
                await db.execute(
                    sa.select(
                        d.hire_id,
                        d.state,
                        due.label("due_at"),
                        Hire.title,
                        CreatorProfile.display_name,
                        CreatorProfile.handle,
                        CreatorProfile.avatar_key,
                    )
                    .join(Hire, Hire.id == d.hire_id)
                    .outerjoin(CreatorProfile, CreatorProfile.tenant_id == d.creator_tenant_id)
                    .where(*waits)
                    .order_by(due, d.hire_id)
                    .limit(_DRAFTS)
                )
            ).all()
        )


async def first_request(db: AsyncSession, seller: uuid.UUID, kind: str) -> Any:
    """Who asked first: a creator who wants to sell a product, or one who wants a sample."""
    model: Any = MarketApplication if kind == "REQUEST" else MarketSampleRequest
    pending = ApplicationState.PENDING if kind == "REQUEST" else SampleState.PENDING
    with allow_cross_tenant("seller home: the creator who asked this shop first"):
        return (
            await db.execute(
                sa.select(
                    CreatorProfile.display_name,
                    CreatorProfile.handle,
                    CreatorProfile.avatar_key,
                    MarketListing.title_en,
                    MarketListing.title_bn,
                    MarketPublicCreator.channel_stats,
                )
                .select_from(model)
                .join(MarketListing, MarketListing.id == model.listing_id)
                .join(CreatorProfile, CreatorProfile.tenant_id == model.creator_tenant_id)
                .outerjoin(MarketPublicCreator, MarketPublicCreator.id == CreatorProfile.id)
                .where(model.seller_tenant_id == seller, model.state == str(pending))
                .order_by(model.created_at, model.id)
                .limit(1)
            )
        ).first()


def problem_waits(seller: uuid.UUID) -> tuple[Any, ...]:
    """A creator says something is wrong (the money did not come), and this shop has not
    answered. Without an answer in 72 hours our team looks at it."""
    return (
        MarketDispute.seller_tenant_id == seller,
        MarketDispute.state == str(DisputeState.OPEN),
        MarketDispute.opened_by_side == str(Party.CREATOR),
    )


async def first_problem(db: AsyncSession, seller: uuid.UUID) -> Any:
    with allow_cross_tenant("seller home: the creator whose problem waits for this shop"):
        return (
            await db.execute(
                sa.select(
                    MarketDispute.statement_id,
                    MarketDispute.respond_by,
                    CreatorProfile.display_name,
                    CreatorProfile.handle,
                    CreatorProfile.avatar_key,
                )
                .outerjoin(
                    CreatorProfile, CreatorProfile.tenant_id == MarketDispute.creator_tenant_id
                )
                .where(*problem_waits(seller))
                .order_by(MarketDispute.respond_by, MarketDispute.id)
                .limit(1)
            )
        ).first()


# ------------------------------------------------------------------ needs ---


def _row(kind: str, count: int = 1, **facts: Any) -> dict[str, Any]:
    empty = dict.fromkeys(
        ("amount_paisa", "due_at", "days_late", "name", "handle", "avatar_key", "views", "id")
    )
    return {"kind": kind, "count": count, "title_en": None, "title_bn": None, **empty, **facts}


def _pay_rows(rows: Sequence[Owed], bill: Any, now: datetime) -> list[dict[str, Any]]:
    """Late money before money that is due, the oldest first inside each. One payment names
    itself, several become one row."""
    late: list[dict[str, Any]] = []
    due: list[dict[str, Any]] = []
    for kind, one, many in (("WEEK", "PAY", "PAY"), ("JOB", "PAY_JOB", "PAY_JOBS")):
        parts = split([r for r in rows if r.kind == kind], now)
        for name, target in (("late", late), ("due", due)):
            part = parts[name]
            if not part["count"]:
                continue
            first = next(r for r in rows if r.kind == kind and (r.due_at < now) == (name == "late"))
            single = part["count"] == 1
            target.append(
                _row(
                    one if single else many,
                    part["creators"] if kind == "WEEK" else part["count"],
                    amount_paisa=part["amount_paisa"],
                    due_at=part["due_at"],
                    days_late=part["days_late"],
                    name=part["name"],
                    handle=part["handle"],
                    id=(first.hire_id if kind == "JOB" else first.id) if single else None,
                )
            )
    if bill is not None:
        at = ensure_utc(bill.due_at)
        gone = days_late(at, now)
        (late if gone else due).append(
            _row("BILL", amount_paisa=bill.amount_paisa, due_at=at, days_late=gone, id=bill.id)
        )
    for group in (late, due):
        group.sort(key=lambda row: row["due_at"])
    return late + due


def needs(
    *,
    now: datetime,
    numbers: dict[str, int],
    draft_rows: Sequence[Any] = (),
    problem: Any = None,
    owed: Sequence[Owed] = (),
    bill: Any = None,
    request: Any = None,
    sample: Any = None,
    unread_from: str | None = None,
    reviews: int = 0,
) -> list[dict[str, Any]]:
    """D5, in this order: drafts with a deadline, a problem to answer, late money, money
    that is due, orders to call about and parcels to send, requests, messages, reviews."""
    rows = [
        _row(
            "DRAFT" if d.state == str(DeliverableState.IN_REVIEW) else "POST",
            due_at=d.due_at,
            name=d.display_name,
            handle=d.handle,
            avatar_key=d.avatar_key,
            id=d.hire_id,
            title_en=d.title,
            title_bn=d.title,
        )
        for d in draft_rows
    ]
    if problem is not None:
        rows.append(
            _row(
                "PROBLEM",
                numbers["problems"],
                due_at=problem.respond_by,
                name=problem.display_name,
                handle=problem.handle,
                avatar_key=problem.avatar_key,
                # A payment that did not come is answered on that payment.
                id=problem.statement_id if numbers["problems"] == 1 else None,
            )
        )
    rows += _pay_rows(owed, bill, now)
    for kind, key in (("CHECK", "to_check"), ("CALL", "to_call"), ("SEND", "to_send")):
        if numbers.get(key):
            rows.append(_row(kind, numbers[key]))
    for kind, key, who in (("REQUEST", "requests", request), ("SAMPLE", "samples", sample)):
        if numbers.get(key):
            facts: dict[str, Any] = {}
            if who is not None:
                facts = {
                    "name": who.display_name,
                    "handle": who.handle,
                    "avatar_key": who.avatar_key,
                    "title_en": who.title_en,
                    "title_bn": who.title_bn,
                    "views": typical_views(who.channel_stats or []),
                }
            rows.append(_row(kind, numbers[key], **facts))
    if numbers.get("bids"):
        rows.append(_row("BID", numbers["bids"]))
    if numbers.get("unread"):
        rows.append(_row("MESSAGE", numbers["unread"], name=unread_from))
    if reviews:
        rows.append(_row("REVIEW", reviews))
    return rows
