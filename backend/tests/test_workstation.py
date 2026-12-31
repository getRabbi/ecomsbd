"""Seller final, S7 (D21): the Workstation's first screen and its menu's two numbers."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.consignments.models import Consignment
from app.core.clock import utc_now
from app.db.session import system_session
from app.money.models import CodReceivable
from app.orders.desk import DESK
from app.orders.models import Order
from app.tenants.roles import TenantRole
from tests.conftest_commerce import create_order, create_product, signed_in_shop
from tests.test_auth_flow import auth_header
from tests.test_seller_home import _read
from tests.test_team import _member_session

TODAY = "/workstation/today"


@pytest.fixture
async def shop(client: AsyncClient, unique_phone: str) -> dict[str, Any]:
    return await signed_in_shop(client, unique_phone, shop_name="Desk Shop", plan="pro")


async def _new(client: AsyncClient, shop: dict[str, Any], product: dict[str, Any]) -> str:
    line = {"product_id": product["id"], "quantity": 1, "unit_price_paisa": 100_000}
    made = await create_order(client, shop, items=[line], cod_amount_paisa=100_000)
    return str(made["order"]["id"])


async def _send(client: AsyncClient, shop: dict[str, Any], order_id: str) -> str:
    sent = await client.post(
        f"/v1/consignments/orders/{order_id}/dispatch",
        json={"provider": "manual"},
        headers=auth_header(shop),
    )
    assert sent.status_code == 201, sent.text
    return str(sent.json()["id"])


async def _set(model: Any, row_id: str, **values: Any) -> None:
    async with system_session("test: the state of one order") as db:
        await db.execute(sa.update(model).where(model.id == uuid.UUID(row_id)).values(**values))


async def _desk(client: AsyncClient, shop: dict[str, Any], step: str) -> list[str]:
    rows = await _read(client, shop, f"/orders?desk={step}")
    return [row["id"] for row in rows["items"]]


async def test_every_count_is_the_list_behind_it(client: AsyncClient, shop: dict[str, Any]) -> None:
    empty = await _read(client, shop, TODAY)
    assert {step: value["count"] for step, value in empty["steps"].items()} == dict.fromkeys(
        ("new", "pack", "hand", "way", "today"), 0
    )
    assert empty["call_first"] == [] and empty["cash"] == []

    product = await create_product(client, shop, opening_stock=100)
    fresh, waiting, pack, hand, way, stuck, done = [
        await _new(client, shop, product) for _ in range(7)
    ]
    await _set(Order, waiting, created_at=utc_now() - timedelta(hours=5))
    await _set(Order, pack, status="CONFIRMED")
    await _set(Order, hand, status="PACKED")
    await _send(client, shop, way)
    await _set(
        Consignment,
        await _send(client, shop, stuck),
        last_status_at=utc_now() - timedelta(days=6),
    )
    outcome = await client.post(
        f"/v1/consignments/{await _send(client, shop, done)}/outcome",
        json={"status": "DELIVERED"},
        headers=auth_header(shop),
    )
    assert outcome.status_code == 200, outcome.text

    data = await _read(client, shop, TODAY)
    steps = data["steps"]
    lists = {step: await _desk(client, shop, step) for step in DESK}
    assert {k: set(v) for k, v in lists.items()} == {
        "new": {fresh, waiting},
        "pack": {pack},
        "hand": {hand},
        "way": {way, stuck},
        "stuck": {stuck},
        "today": {done},
    }
    for step in ("new", "pack", "hand", "way", "today"):
        assert steps[step]["count"] == len(lists[step]), step
    assert steps["new"]["waiting"] == 1 and steps["way"]["stuck"] == 1
    assert steps["pack"]["short"] == 0 and steps["today"]["cod_paisa"] == 100_000

    counts = await _read(client, shop, "/workstation/counts")
    assert counts == {"orders": 2, "chats": 0}


async def test_who_waits_longest_is_called_first(client: AsyncClient, shop: dict[str, Any]) -> None:
    product = await create_product(client, shop, opening_stock=100)
    ids = [await _new(client, shop, product) for _ in range(7)]
    for hours, order_id in enumerate(ids):
        await _set(Order, order_id, created_at=utc_now() - timedelta(hours=hours + 1))
    # A draft from last month is no buyer who waits.
    await _set(Order, ids[0], created_at=utc_now() - timedelta(days=30))
    data = await _read(client, shop, TODAY)
    assert [row["id"] for row in data["call_first"]] == ids[:1:-1]
    row = data["call_first"][0]
    assert row["cod_paisa"] == 100_000 and row["creator"] is None
    assert "*" in row["phone_masked"], "the full number is never in a list"


async def test_cash_per_courier_and_who_may_see_it(
    client: AsyncClient, shop: dict[str, Any]
) -> None:
    product = await create_product(client, shop, opening_stock=100)
    for days in (1, 12):
        parcel = await _send(client, shop, await _new(client, shop, product))
        done = await client.post(
            f"/v1/consignments/{parcel}/outcome",
            json={"status": "DELIVERED"},
            headers=auth_header(shop),
        )
        assert done.status_code == 200, done.text
        async with system_session("test: the courier holds the money since") as db:
            await db.execute(
                sa.update(CodReceivable)
                .where(CodReceivable.consignment_id == uuid.UUID(parcel))
                .values(eligible_at=utc_now() - timedelta(days=days))
            )
    (cash,) = (await _read(client, shop, TODAY))["cash"]
    assert (cash["courier"], cash["paisa"], cash["parcels"]) == ("manual", 200_000, 2)
    assert (cash["late_paisa"], cash["days"]) == (100_000, 12)

    packer = await _member_session(client, shop, "01733777001", TenantRole.ORDER_OPERATOR)
    assert (await _read(client, packer, TODAY))["cash"] is None


async def test_another_shop_is_never_counted(
    client: AsyncClient, shop: dict[str, Any], unique_phone: str
) -> None:
    product = await create_product(client, shop, opening_stock=10)
    await _new(client, shop, product)
    other = await signed_in_shop(client, "01733777002", shop_name="Next Door", plan="pro")
    data = await _read(client, other, TODAY)
    assert data["steps"]["new"]["count"] == 0 and data["call_first"] == []
    assert (await _read(client, other, "/workstation/counts"))["orders"] == 0
    assert await _desk(client, other, "new") == []
