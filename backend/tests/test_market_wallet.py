"""The wallet a shop pays creators from, filled on EPS's page.

What must hold: the money is added once for one payment, whatever is clicked or asked again; it is
added also when a switch went off in between; a refund takes back only what is still free; a
creator sees their balance and what shops owe them straight, side by side; and the books balance.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.market.jobs  # noqa: F401  (handlers)
from app.admin.alerts import alert_staff
from app.commissions.service import CommissionService
from app.common.feature_flags import FeatureFlag, FlagKey
from app.common.outbox import OutboxEvent, OutboxTopic
from app.consignments.models import ConsignmentStatus
from app.core.clock import utc_now
from app.db.session import system_session
from app.market.models import SellerMarketSettings
from app.market_ledger.models import AccountKind, MarketRailOperation
from app.market_ledger.service import LedgerService
from app.payment_rails.manual import ManualRail
from app.payment_rails.registry import set_rail_override
from tests.conftest import _global_flag_on
from tests.conftest_online import (
    HISTORY,
    START,
    Eps,
    as_browser,
    clock,
    eps_server,
    key,
    market_on,
    order,
    pay_env,
    rows,
    web,
    web_shop,
)
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _commissions, _deal, _order
from tests.test_market_money import _ids, _patch, _ship_and_finish
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)
from tests.test_online_payments_delivery import begun, staff_check, tenant_of
from tests.test_online_payments_staff import paid, refund

__all__ = ["clock", "eps_server", "market_on", "pay_env"]

TOP_UP = 150_000


def top_up(paisa: int = TOP_UP) -> dict[str, Any]:
    return {"pack_code": None, "wallet_paisa": paisa, "expected_total_paisa": paisa}


@pytest.fixture
async def wallets(settings: Any) -> AsyncIterator[None]:
    previous = set_rail_override(ManualRail())
    try:
        async for _ in _global_flag_on(settings, str(FlagKey.MARKET_ESCROW_ENABLED)):
            yield
    finally:
        set_rail_override(previous)


async def mode(tenant: uuid.UUID, value: str | None) -> None:
    async with system_session("test: how this shop pays") as db:
        row = await db.scalar(
            sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id == tenant)
        )
        if row is None:
            row = SellerMarketSettings(tenant_id=tenant)
            db.add(row)
        row.settlement_mode = value


async def wallet_shop(client: AsyncClient, phone: str) -> dict[str, Any]:
    shop = await web_shop(client, phone)
    await mode(tenant_of(shop), "ESCROW")
    return shop


async def in_wallet(tenant: uuid.UUID) -> int:
    async with system_session("test: the wallet") as db:
        ledger = LedgerService(db)
        assert (await ledger.check_invariants())["ok"]
        return await ledger.balance(tenant, AccountKind.SELLER_WALLET)


async def operations(tenant: uuid.UUID) -> list[tuple[str, str, str, int]]:
    found = await rows(MarketRailOperation, MarketRailOperation.tenant_id == tenant)
    return sorted((op.kind, op.rail, op.status, op.amount_paisa) for op in found)


@pytest.mark.usefixtures("market_on", "wallets")
async def test_a_paid_top_up_reaches_the_wallet_once(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await wallet_shop(client, unique_phone)
    seen = (await client.get("/v1/market/wallet", headers=web(shop))).json()
    assert seen["online"]["available"] is True and seen["wallet_paisa"] == 0

    number = await begun(client, shop, **top_up())
    assert await in_wallet(tenant_of(shop)) == 0, "a started payment is no money"
    eps_server.pays(number, TOP_UP)
    await asyncio.gather(
        *(client.get(f"{HISTORY}/{number}", headers=web(shop)) for _ in range(3)),
        return_exceptions=True,
    )
    await staff_check(client, number)
    view = (await client.get(f"{HISTORY}/{number}", headers=web(shop))).json()
    assert (view["state"], view["purpose"]) == ("PAID", "MARKET_WALLET")
    assert await in_wallet(tenant_of(shop)) == TOP_UP
    assert await operations(tenant_of(shop)) == [("DEPOSIT", "eps", "SUCCEEDED", TOP_UP)]
    told = await rows(
        OutboxEvent,
        OutboxEvent.tenant_id == tenant_of(shop),
        OutboxEvent.topic == str(OutboxTopic.MARKET_STATEMENT_CHANGED),
    )
    assert [event.payload["event"] for event in told] == ["DEPOSIT_RECEIVED"]


@pytest.mark.usefixtures("market_on", "wallets")
async def test_one_click_is_one_payment_and_another_sum_is_another(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await wallet_shop(client, unique_phone)
    same = order(**top_up())
    first = await client.post(START, json=same, headers=web(shop))
    again = await client.post(START, json=same, headers=web(shop))
    assert (first.status_code, again.status_code) == (201, 200), again.text
    numbers = {r.json()["payment"]["merchant_txn_id"] for r in (first, again)}
    assert len(numbers) == 1 and len(eps_server.started) == 1
    # Trying again with another sum is not the same order for EPS.
    more = order(**top_up(200_000), retry_of=numbers.pop(), request_key=key())
    assert (await client.post(START, json=more, headers=web(shop))).status_code == 201
    asked = [body["CustomerOrderId"] for body in eps_server.started]
    assert len(set(asked)) == 2


@pytest.mark.usefixtures("market_on", "wallets")
@pytest.mark.parametrize("paisa", [9_900, 10_050, 5_000_100])
async def test_a_sum_that_cannot_be_added(
    client: AsyncClient, unique_phone: str, eps_server: Eps, paisa: int
) -> None:
    shop = await wallet_shop(client, unique_phone)
    answer = await client.post(START, json=order(**top_up(paisa)), headers=web(shop))
    assert answer.status_code == 422 and answer.json()["details"]["code"] == "WALLET_AMOUNT"
    assert eps_server.started == []


@pytest.mark.usefixtures("market_on", "wallets")
async def test_a_shop_that_pays_straight_has_no_wallet_to_fill(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    seen = (await client.get("/v1/market/wallet", headers=web(shop))).json()
    assert seen["online"]["available"] is False
    answer = await client.post(START, json=order(**top_up()), headers=web(shop))
    assert answer.status_code >= 400 and eps_server.started == []


@pytest.mark.usefixtures("market_on", "wallets")
async def test_money_that_came_in_is_added_with_everything_switched_off(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await wallet_shop(client, unique_phone)
    number = await begun(client, shop, **top_up())
    eps_server.pays(number, TOP_UP)
    await mode(tenant_of(shop), "DIRECT")
    async with system_session("test: the switch") as db:
        await db.execute(
            sa.update(FeatureFlag)
            .where(FeatureFlag.key == str(FlagKey.MARKET_ESCROW_ENABLED))
            .values(enabled=False, rollout_percentage=0)
        )
    assert (await staff_check(client, number))["state"] == "PAID"
    assert await in_wallet(tenant_of(shop)) == TOP_UP


@pytest.mark.usefixtures("market_on", "wallets")
async def test_a_refund_takes_back_what_is_still_free(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    from app.market_ledger.book import reserve_lines
    from app.market_ledger.models import EntryKind

    shop = await wallet_shop(client, unique_phone)
    first = await paid(client, shop, eps_server, **top_up())
    done = await refund(client, first, TOP_UP)
    assert done.json()["refund_result"] == {
        "kind": "WALLET", "taken_paisa": TOP_UP, "used_paisa": 0,
    }, done.text  # fmt: skip
    assert await in_wallet(tenant_of(shop)) == 0
    await refund(client, first, TOP_UP)
    assert await in_wallet(tenant_of(shop)) == 0, "the same refund again changes nothing"

    second = await paid(client, shop, eps_server, **top_up())
    async with system_session("test: an order keeps some of it") as db:
        await LedgerService(db).post(
            EntryKind.RESERVE, f"test:{uuid.uuid4()}", reserve_lines(tenant_of(shop), 100_000)
        )
    done = await refund(client, second, TOP_UP)
    assert done.json()["refund_result"] == {
        "kind": "WALLET", "taken_paisa": 50_000, "used_paisa": 100_000,
    }  # fmt: skip
    assert await in_wallet(tenant_of(shop)) == 0
    assert [op[0] for op in await operations(tenant_of(shop))] == [
        "DEPOSIT", "DEPOSIT", "REFUND", "REFUND",
    ]  # fmt: skip


@pytest.mark.usefixtures("market_flags", "wallets")
async def test_from_the_shops_payment_to_the_creators_phone(
    client: AsyncClient, db, settings, eps_server: Eps, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    live = get_settings()
    for one in {id(settings): settings, id(live): live}.values():
        _patch(
            monkeypatch,
            one,
            market_min_payout_paisa=10_000,
            market_payout_cooldown_days=7,
            market_payout_method_wait_hours=0,
            market_min_wallet_to_publish_paisa=0,
        )
    deal = await _deal(client)
    seller, _creator = _ids(deal)
    studio = auth_header(deal["creator"])

    async def summary(path: str = "money") -> dict[str, Any]:
        return (await client.get(f"/v1/market/{path}/summary", headers=studio)).json()

    # Nothing of theirs went through a wallet: told how shops pay, and that they can withdraw.
    before = await summary()
    assert (before["settlement_mode"], before["withdrawals_open"]) == ("DIRECT", True)
    assert before["balance"]["available_paisa"] == 0
    assert "balance" not in await summary("earnings")

    await mode(seller, "ESCROW")
    await as_browser(deal["shop"])
    await paid(client, deal["shop"], eps_server, **top_up(100_000))
    promo = deal["contract"]["promo_code"]["code"]
    order_id = (await _order(client, deal, code=promo, phone="01700000077")).json()["order"]["id"]
    await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    async with system_session("test: the return time is over") as sdb:
        await CommissionService(sdb, settings).release_due(utc_now() + timedelta(days=30))
    (released,) = await _commissions(order_id)
    assert released.state == "RELEASED"

    after = await summary("earnings")
    assert (after["settlement_mode"], after["withdrawals_open"]) == ("ESCROW", True)
    assert after["balance"]["available_paisa"] == released.net_to_creator_paisa
    assert after["eligible"]["count"] == 0 and after["next_statement_at"]
    assert after["paid_by_shops"] == {"count": 0, "amount_paisa": 0}

    await client.put(
        "/v1/market/creator/receive-method",
        json={"kind": "NAGAD", "number": "01700000098"},
        headers=studio,
    )
    asked = await client.post(
        "/v1/market/payout-requests", json={"request_key": "wallet-0001"}, headers=studio
    )
    assert asked.status_code == 201 and asked.json()["status"] == "PROCESSING", asked.text
    twice = await client.post(
        "/v1/market/payout-requests", json={"request_key": "wallet-0002"}, headers=studio
    )
    assert twice.status_code == 409
    seen = (await summary())["balance"]
    assert seen["available_paisa"] == 0
    assert seen["payout_pending_paisa"] == released.net_to_creator_paisa
    left = await in_wallet(seller)
    assert 0 < left < 100_000


@pytest.mark.usefixtures("market_on", "wallets")
async def test_staff_hear_of_money_in_an_account_that_closes(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await wallet_shop(client, unique_phone)
    assert await alert_staff("MONEY_CLOSING", tenant_of(shop)) == "GONE"
    await paid(client, shop, eps_server, **top_up())
    assert await alert_staff("MONEY_CLOSING", tenant_of(shop)) != "GONE"
