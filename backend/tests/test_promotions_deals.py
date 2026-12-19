"""Fees program P4: a code's discount on a real hire and a real commission contract."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.core.config import get_settings
from app.db.session import system_session
from app.fees.quote import fee_of
from app.market_ledger.models import MarketStatement
from app.promotions.models import Promotion, PromotionRedemption
from app.social.fakes import FakePlatform
from tests.hire_support import hire_fakes_fixture  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_hire_settle import CPM, _published, _published_at, _read, _record, _settle
from tests.test_market_attribution import _commissions, _live, _ready, _take
from tests.test_market_money import _ids, _issue, _released, escrow_on  # noqa: F401
from tests.test_market_sponsored import _balances, _invariants_ok
from tests.test_market_supply import _seller, market_flags  # noqa: F401
from tests.test_promotions import _adds_up, _claim, _running


async def _code_for(shop: dict[str, Any]) -> uuid.UUID:
    """The shop holds a code: no ecomsbd fee, up to ৳500."""
    async with system_session("test: a held code") as db:
        promotion = await _running(db, "COUPON")
        await _claim(db, promotion, uuid.UUID(str(shop["tenant_id"])))
        return promotion.id


async def _use(promotion_id: uuid.UUID) -> tuple[str, int, int]:
    """``(state, set aside, used)``; the ledger adds up to the budget."""
    async with system_session("test: the use") as db:
        row = await db.scalar(
            sa.select(PromotionRedemption).where(PromotionRedemption.promotion_id == promotion_id)
        )
        assert row is not None
        used = await _adds_up(db, await db.get_one(Promotion, promotion_id))
        assert used == row.reserved_paisa
        return row.state, row.reserved_paisa, row.consumed_paisa


@pytest.mark.usefixtures("market_flags", "hire_fakes", "escrow_on")
async def test_a_cpm_hire_that_earned_less_keeps_its_discount_up_to_the_cap(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop = await _seller(client)
    tenant = uuid.UUID(str(shop["tenant_id"]))
    promotion = await _code_for(shop)
    _, hire, video = await _published(client, shop, hire_fakes["youtube"], terms=CPM)
    assert (hire["seller_fee_paisa"], hire["fee_discount_paisa"]) == (30_000, 50_000)
    assert hire["reserved_paisa"] == 830_000 and hire["promotion_id"] == str(promotion)
    assert await _use(promotion) == ("RESERVED", 50_000, 0)
    before = await _balances(tenant)

    published = await _published_at(hire["id"])
    video.views = 42_300
    await _read(published + timedelta(days=7, minutes=1))
    await _settle(published + timedelta(days=7, minutes=2))
    record = await _record(hire["id"])
    # ৳6,345 earned: the fee is ৳634.50, less ৳500.
    assert (record.gross_paisa, record.fee_seller_paisa, record.fee_discount_paisa) == (
        634_500,
        13_450,
        50_000,
    )
    after = await _balances(tenant)
    assert after["SELLER_WALLET"] - before["SELLER_WALLET"] == 165_500 + 30_000 - 13_450
    assert await _use(promotion) == ("CONSUMED", 50_000, 50_000)
    view = (await client.get(f"/v1/hires/{hire['id']}", headers=auth_header(shop))).json()
    assert view["settlement"]["fee_discount_paisa"] == 50_000
    await _invariants_ok()

    # The recheck takes ৳189 back: its fee comes back too, the discount stays at its cap.
    video.views = 36_000
    await _read(published + timedelta(days=30, minutes=1))
    await _settle(published + timedelta(days=30, minutes=2))
    last = await _balances(tenant)
    assert last["SELLER_WALLET"] - after["SELLER_WALLET"] == 18_900 + 1_890
    assert await _use(promotion) == ("CONSUMED", 50_000, 50_000)
    await _invariants_ok()


@pytest.mark.usefixtures("market_flags")
async def test_a_contracts_orders_carry_the_discount_to_the_statement(
    client: AsyncClient, db: Any, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "market_min_payout_paisa", 1)
    shop = await _seller(client)
    promotion = await _code_for(shop)
    listing = await _live(client, shop)
    creator = await _ready(client)
    contract = (await _take(client, creator, listing)).json()
    deal = {"shop": shop, "listing": listing, "creator": creator, "contract": contract}
    assert await _use(promotion) == ("RESERVED", 50_000, 0)

    row, _ = await _released(client, db, settings, deal, "01700000077")
    off = fee_of(row.commission_paisa, 1000)
    assert off > 0 and (row.fee_paisa, row.fee_discount_paisa) == (0, off)
    assert await _use(promotion) == ("RESERVED", 50_000, off)
    (seen,) = await _commissions(str(row.order_id))
    assert seen.promotion_id == promotion

    statement_id = await _issue(settings, deal, 60)
    assert statement_id is not None
    async with system_session("test: the statement") as sdb:
        statement = await sdb.get_one(MarketStatement, statement_id)
        assert statement.seller_tenant_id == _ids(deal)[0]
        assert (statement.fee_paisa, statement.fee_discount_paisa) == (0, off)
