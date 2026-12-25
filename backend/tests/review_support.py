"""Reviews written straight into the database, each on a hire of its own (real rows, so
PostgreSQL's foreign keys hold too)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any

import pytest_asyncio
import sqlalchemy as sa

from app.common.feature_flags import FlagKey
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import utc_now
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.hires.models import Hire, HireSettlement
from app.notifications.models import Notification
from app.reviews.models import MarketReview
from app.tenants.models import Tenant, TenantKind
from app.worker.jobs import HANDLERS
from tests.hire_support import set_flags

FORTNIGHT = timedelta(days=14)


@pytest_asyncio.fixture(name="reviews_on")
async def reviews_on_fixture() -> AsyncIterator[None]:
    await set_flags([str(FlagKey.MARKET_REVIEWS_ENABLED)])
    yield
    await set_flags([str(FlagKey.MARKET_REVIEWS_ENABLED)], enabled=False)


async def shop(*, test: bool = False, category: str = "CLOTHING", name: str = "Shop") -> uuid.UUID:
    async with system_session("test: a shop") as db:
        row = Tenant(
            name=name, kind=str(TenantKind.SELLER), business_category=category, is_test=test
        )
        db.add(row)
        await db.flush()
        return row.id


async def creator(*, test: bool = False, niche: str = "beauty", name: str = "Mina") -> uuid.UUID:
    async with system_session("test: a creator") as db:
        row = Tenant(name=name, kind=str(TenantKind.CREATOR), is_test=test)
        db.add(row)
        await db.flush()
        db.add(CreatorProfile(tenant_id=row.id, display_name=name, niches=[niche]))
        return row.id


async def hire(
    seller: uuid.UUID,
    of: uuid.UUID,
    *,
    state: str = "SETTLED",
    settled_at: datetime | None = None,
    kind: str = "SETTLED",
    **values: Any,
) -> uuid.UUID:
    now = utc_now()
    async with system_session("test: a hire") as db:
        row = Hire(
            seller_tenant_id=seller,
            creator_tenant_id=of,
            source="CUSTOM",
            state=state,
            title=values.pop("title", "Secret Eid video"),
            format="SHORT_VIDEO",
            terms={"model": "FLAT", "price_paisa": 100_000},
            pricing_model="FLAT",
            funding_paisa=100_000,
            seller_fee_bps=0,
            seller_fee_paisa=0,
            creator_fee_bps=0,
            protection="ESCROW",
            respond_by=now,
            draft_due_at=now,
            **values,
        )
        db.add(row)
        await db.flush()
        if settled_at is not None:
            db.add(
                HireSettlement(
                    seller_tenant_id=seller,
                    creator_tenant_id=of,
                    hire_id=row.id,
                    kind=kind,
                    protection="ESCROW",
                    settled_at=settled_at,
                    quote={},
                )
            )
        return row.id


async def review(
    seller: uuid.UUID,
    of: uuid.UUID,
    *,
    by: str = "SELLER",
    stars: int = 5,
    at: datetime | None = None,
    shown: bool = True,
    hire_id: uuid.UUID | None = None,
    **values: Any,
) -> uuid.UUID:
    """A review of a finished hire between the two; ``shown=False``: still blind."""
    at = at or utc_now() - timedelta(days=1)
    if hire_id is None and "contract_id" not in values:
        hire_id = await hire(seller, of)
    async with system_session("test: a review") as db:
        row = MarketReview(
            seller_tenant_id=seller,
            creator_tenant_id=of,
            hire_id=hire_id,
            author_side=by,
            stars=stars,
            submitted_at=at,
            reveal_due_at=at if shown else utc_now() + FORTNIGHT,
            revealed_at=at if shown else None,
            **values,
        )
        db.add(row)
        await db.flush()
        return row.id


async def load(review_id: uuid.UUID | str) -> MarketReview:
    async with system_session("test: read a review") as db:
        row = await db.get(MarketReview, uuid.UUID(str(review_id)))
        assert row is not None
        return row


async def change(review_id: uuid.UUID | str, **values: Any) -> None:
    async with system_session("test: change a review") as db:
        await db.execute(
            sa.update(MarketReview)
            .where(MarketReview.id == uuid.UUID(str(review_id)))
            .values(**values)
        )


async def deliver_reviews(seller: uuid.UUID) -> list[OutboxEvent]:
    """Run the handler on every review event of the shop, as often as it is called."""
    async with system_session("test: review events") as db:
        events = list(
            (
                await db.scalars(
                    sa.select(OutboxEvent)
                    .where(
                        OutboxEvent.topic == str(OutboxTopic.MARKET_REVIEW_CHANGED),
                        OutboxEvent.tenant_id == seller,
                    )
                    .order_by(OutboxEvent.created_at, OutboxEvent.id)
                )
            ).all()
        )
    for event in events:
        async with system_session("test: review handler") as db:
            await HANDLERS[event.topic](db, event)
    return events


async def told(tenant_id: uuid.UUID) -> list[Notification]:
    """The review notices of a workspace, oldest first."""
    async with system_session("test: review notices") as db:
        rows = await db.scalars(
            sa.select(Notification)
            .where(
                Notification.tenant_id == tenant_id,
                Notification.dedupe_key.like("review-%"),
            )
            .order_by(Notification.created_at, Notification.id)
        )
        return list(rows.all())


def events_of(notices: list[Notification]) -> list[str]:
    return [row.payload["params"]["event"] for row in notices]
