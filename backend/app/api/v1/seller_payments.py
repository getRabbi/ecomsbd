"""Payments of a shop (seller final, S6, D16 to D18), and what a shop and a creator do together.

* ``GET /v1/market/seller-payments``: the page's first screen in one call: what is owed (late
  first), what the shop paid per week, the list to pay, the last ones paid, the ecomsbd bill.
* ``GET /v1/market/seller-payments/sent``: everything paid, page by page.
* ``GET /v1/market/seller-payments/{id}``: one of them, for a link that opens it.
* ``GET /v1/market/threads/{id}/work``: beside a chat: the jobs, the orders and the next payment
  with that creator.

A creator's number is masked here; the full one is on the payment itself, each look logged.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Query

from app.api.deps import DbSession, SettingsDep
from app.api.v1.hires import Service, hire_view
from app.api.v1.market_deals import Threads
from app.api.v1.market_money import Escrow, Money, Viewer, seller_summary
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.common.pagination import Cursor, decode_cursor, encode_cursor
from app.core.clock import utc_now
from app.core.errors import NotFoundError
from app.db.tenancy import allow_cross_tenant
from app.fees import rates
from app.hires.models import Hire
from app.market import together
from app.market_ledger import payments
from app.market_ledger.fees import FeeInvoiceService
from app.market_ledger.owed import owed, split
from app.market_ledger.statements import WEEK, period_end_for
from app.tenants.roles import Permission

router = APIRouter(prefix="/market", tags=["seller-payments"])

#: Beside a chat: the newest jobs, the rest is on Work.
CHAT_JOBS = 3


@router.get("/seller-payments", summary="What the shop owes and paid, for the first screen")
async def seller_payments(
    principal: Money, db: DbSession, settings: SettingsDep, escrow: Escrow
) -> dict[str, Any]:
    tenant, now = principal.require_tenant(), utc_now()
    rows = await payments.open_payments(db, tenant)
    summary = await seller_summary(db, settings, escrow, tenant, payments.as_owed(rows))
    lately = await payments.sent_payments(db, tenant)
    shown = await payments.views(db, settings, [*rows, *lately], now)
    rate = await rates.current(db, tenant)
    return summary | {
        "disputes_enabled": await FeatureFlagService(db).is_enabled(
            FlagKey.MARKET_DISPUTES_ENABLED
        ),
        "to_pay": [one for one in shown if one["state"] == payments.DUE],
        "problems": [one for one in shown if one["state"] == payments.REFUSED],
        "lately": shown[len(rows) :],
        "running": await FeeInvoiceService(db, settings).running(tenant, now),
        "fee": {"bps": rate.seller_fee_bps, "plan": rate.plan_code},
        # The weekly lists close on Friday morning.
        "next_list_at": period_end_for(now) + WEEK,
    }


@router.get("/seller-payments/sent", summary="Every payment the shop sent, newest first")
async def sent(
    principal: Money,
    db: DbSession,
    settings: SettingsDep,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> dict[str, Any]:
    rows = await payments.sent_payments(
        db,
        principal.require_tenant(),
        after=decode_cursor(cursor) if cursor else None,
        limit=limit + 1,
    )
    more, rows = len(rows) > limit, rows[:limit]
    return {
        "items": await payments.views(db, settings, rows, utc_now()),
        "next_cursor": (
            encode_cursor(Cursor(created_at=rows[-1].sent_at, id=rows[-1].id)) if more else None
        ),
    }


@router.get("/seller-payments/{payment_id}", summary="One payment, whatever its state")
async def payment(
    payment_id: uuid.UUID, principal: Money, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    row = await payments.one_payment(db, principal.require_tenant(), payment_id)
    if row is None:
        raise NotFoundError("Payment not found")
    return (await payments.views(db, settings, [row], utc_now()))[0]


@router.get("/threads/{thread_id}/work", summary="Beside a chat: the work with that creator")
async def thread_work(
    thread_id: uuid.UUID,
    principal: Viewer,
    db: DbSession,
    threads: Threads,
    hires: Service,
) -> dict[str, Any]:
    tenant, now = principal.require_tenant(), utc_now()
    creator = (await threads.get(thread_id)).creator_tenant_id
    jobs = list(
        (
            await db.scalars(
                sa.select(Hire)
                .where(
                    Hire.seller_tenant_id == tenant,
                    Hire.creator_tenant_id == creator,
                    Hire.state.not_in(together.OVER),
                )
                .order_by(Hire.created_at.desc())
                .limit(CHAT_JOBS)
            )
        ).all()
    )
    with allow_cross_tenant("beside a chat: what this shop sells with this creator"):
        sells = int(
            await db.scalar(
                sa.select(sa.func.count()).select_from(
                    together.contracts_with(tenant)
                    .where(together.MarketContract.creator_tenant_id == creator)
                    .subquery()
                )
            )
            or 0
        )
    done = (await together.results(db, tenant, [creator])).get(creator)
    # The sums are for the people who may see the shop's money.
    due = (
        [one for one in await owed(db, tenant) if one.creator_tenant_id == creator]
        if principal.can(Permission.MARKET_MONEY)
        else []
    )
    parts = split(due, now)
    return {
        "jobs": await hire_view(db, hires, tenant, jobs),
        "products": sells,
        "days": together.DAYS,
        "delivered": done["delivered"] if done else 0,
        "payment": next((p for p in (parts["late"], parts["due"]) if p["count"]), None),
    }
