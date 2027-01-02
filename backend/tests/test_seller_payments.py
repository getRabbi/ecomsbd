"""Seller final, S6: what a shop owes and paid in one call, one payment by its link, the orders'
new fields, and the work with a creator beside the chat."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.core.clock import utc_now
from app.db.session import system_session
from app.market_ledger.models import MarketStatement
from app.market_ledger.statements import StatementService
from tests.hire_support import (  # noqa: F401  (fixtures)
    hire_fakes_fixture,
    unprotected_on_fixture,
)
from tests.test_auth_flow import auth_header
from tests.test_manual_payments import payments_on  # noqa: F401  (fixture)
from tests.test_market_attribution import _deal
from tests.test_market_money import _issue, _released, disputes_on  # noqa: F401  (fixture)
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)
from tests.test_seller_home import _read

pytestmark = pytest.mark.usefixtures("market_flags", "payments_on")

PAYMENTS = "/market/seller-payments"


async def _late(statement_id: Any, days: float) -> None:
    async with system_session("test: a due date in the past") as db:
        await db.execute(
            sa.update(MarketStatement)
            .where(MarketStatement.id == statement_id)
            .values(due_at=utc_now() - timedelta(days=days))
        )


@pytest.mark.usefixtures("disputes_on")
async def test_owed_sent_and_received_in_one_call(client: AsyncClient, db, settings) -> None:
    deal = await _deal(client)
    shop, creator = deal["shop"], deal["creator"]
    empty = await _read(client, shop, PAYMENTS)
    assert (empty["to_pay"], empty["problems"], empty["lately"]) == ([], [], [])
    assert empty["late"]["count"] == empty["due"]["count"] == 0
    assert len(empty["paid"]["weeks"]) == 12 and empty["overdue"] is False
    assert empty["next_list_at"] > utc_now().isoformat()

    await _released(client, db, settings, deal, "01700000061")
    statement_id = await _issue(settings, deal, days=1)
    data = await _read(client, shop, PAYMENTS)
    (row,) = data["to_pay"]
    assert (row["kind"], row["id"], row["state"]) == ("WEEK", str(statement_id), "DUE")
    assert (row["amount_paisa"], row["orders"], row["days_late"]) == (10_000, 1, 0)
    assert row["creator"]["handle"] == creator["handle"]
    assert row["creator"]["pay_to_kind"] is None and row["refused"] is False
    assert data["due"]["amount_paisa"] == 10_000 and data["late"]["count"] == 0

    number = {"kind": "BKASH", "number": "01700000099"}
    path = "/v1/market/creator/receive-method"
    assert (await client.put(path, json=number, headers=auth_header(creator))).status_code == 200
    raw = await client.get(f"/v1{PAYMENTS}", headers=auth_header(shop))
    assert raw.json()["to_pay"][0]["creator"]["pay_to_kind"] == "BKASH"
    # D17: the full number is only on the payment itself.
    assert "01700000099" not in raw.text

    # Three days late: it moves over to "late" and stops new creators.
    await _late(statement_id, 3)
    data = await _read(client, shop, PAYMENTS)
    assert data["overdue"] is True and data["to_pay"][0]["days_late"] == 3
    assert (data["late"]["count"], data["due"]["count"]) == (1, 0)

    paid = await client.post(
        f"/v1/market/statements/{statement_id}/mark-paid",
        json={"trx_ref": "bKash 9HK4T7Q2LM"},
        headers=auth_header(shop),
    )
    assert paid.status_code == 200, paid.text
    data = await _read(client, shop, PAYMENTS)
    assert data["overdue"] is False and data["to_pay"] == []
    (sent,) = data["lately"]
    assert (sent["state"], sent["trx_ref"]) == ("SENT", "bKash 9HK4T7Q2LM")
    assert sent["check_until"] and sent["days_late"] == 0
    assert data["paid"]["total_paisa"] == 10_000 == data["paid"]["weeks"][-1]["amount_paisa"]

    await client.post(
        f"/v1/market/statements/{statement_id}/received", headers=auth_header(creator)
    )
    one = await _read(client, shop, f"{PAYMENTS}/{statement_id}")
    assert (one["state"], one["auto_confirmed"]) == ("GOT", False) and one["confirmed_at"]


async def test_a_payment_is_only_for_its_shop(client: AsyncClient, db, settings) -> None:
    deal = await _deal(client)
    await _released(client, db, settings, deal, "01700000062")
    statement_id = await _issue(settings, deal, days=1)
    other = await _seller(client)
    for who, expected in ((other, 404), (deal["creator"], 403)):
        got = await client.get(f"/v1{PAYMENTS}/{statement_id}", headers=auth_header(who))
        assert got.status_code == expected, got.text
    assert (await _read(client, other, PAYMENTS))["to_pay"] == []
    assert (await _read(client, other, f"{PAYMENTS}/sent"))["items"] == []
    nothing = await client.get(f"/v1{PAYMENTS}/{uuid.uuid4()}", headers=auth_header(deal["shop"]))
    assert nothing.status_code == 404


@pytest.mark.usefixtures("disputes_on")
async def test_not_received_is_a_problem_with_an_answer_date(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    shop, studio = deal["shop"], auth_header(deal["creator"])
    await _released(client, db, settings, deal, "01700000063")
    statement_id = await _issue(settings, deal, days=1)
    path = f"/v1/market/statements/{statement_id}"
    await client.post(f"{path}/mark-paid", json={"trx_ref": "TX1"}, headers=auth_header(shop))
    said = await client.post(
        f"{path}/not-received", json={"summary": "Nothing arrived in my bKash"}, headers=studio
    )
    assert said.status_code == 201, said.text
    data = await _read(client, shop, PAYMENTS)
    (problem,) = data["problems"]
    assert problem["state"] == "REFUSED" and problem["refused"] is True
    assert problem["dispute_id"] and problem["answer_by"]
    # It is with the two of them now: neither to pay again nor a block.
    assert data["to_pay"] == [] and data["lately"] == [] and data["overdue"] is False


@pytest.mark.usefixtures("disputes_on")
async def test_everything_sent_comes_page_by_page(client: AsyncClient, db, settings) -> None:
    deal = await _deal(client)
    ids = []
    for n in (1, 2, 3):
        await _released(client, db, settings, deal, f"0170000007{n}")
        statement_id = await _issue(settings, deal, days=n)
        ids.append(str(statement_id))
        done = await client.post(
            f"/v1/market/statements/{statement_id}/mark-paid",
            json={"trx_ref": f"TX{n}"},
            headers=auth_header(deal["shop"]),
        )
        assert done.status_code == 200, done.text
    first = await _read(client, deal["shop"], f"{PAYMENTS}/sent?limit=2")
    assert [one["id"] for one in first["items"]] == [ids[2], ids[1]] and first["next_cursor"]
    rest = await _read(
        client, deal["shop"], f"{PAYMENTS}/sent?limit=2&cursor={first['next_cursor']}"
    )
    assert [one["id"] for one in rest["items"]] == [ids[0]] and rest["next_cursor"] is None
    async with system_session("test: nobody answered") as sdb:
        await StatementService(sdb, settings).auto_confirm(now=utc_now() + timedelta(days=8))
    after = await _read(client, deal["shop"], f"{PAYMENTS}/sent")
    assert {(one["state"], one["auto_confirmed"]) for one in after["items"]} == {("GOT", True)}


async def test_the_work_with_a_creator_beside_the_chat(client: AsyncClient, db, settings) -> None:
    deal = await _deal(client)
    shop = deal["shop"]
    opened = await client.post(
        "/v1/market/threads",
        json={"listing_id": deal["listing"]["id"]},
        headers=auth_header(deal["creator"]),
    )
    assert opened.status_code in (200, 201), opened.text
    (thread,) = (await _read(client, shop, "/market/threads"))["items"]
    path = f"/market/threads/{thread['id']}/work"
    quiet = await _read(client, shop, path)
    assert (quiet["jobs"], quiet["products"], quiet["payment"]) == ([], 1, None)
    await _released(client, db, settings, deal, "01700000064")
    statement_id = await _issue(settings, deal, days=1)
    await _late(statement_id, 2)
    busy = await _read(client, shop, path)
    assert busy["delivered"] == 1 and busy["days"] > 0
    assert (busy["payment"]["amount_paisa"], busy["payment"]["days_late"]) == (10_000, 2)
    other = await _seller(client)
    hidden = await client.get(f"/v1{path}", headers=auth_header(other))
    assert hidden.status_code == 404, hidden.text


async def test_an_order_opens_by_its_link(client: AsyncClient, db, settings) -> None:
    deal = await _deal(client)
    first, _ = await _released(client, db, settings, deal, "01700000065")
    await _released(client, db, settings, deal, "01700000066")
    path = f"/market/seller-orders?order={first.order_id}"
    (item,) = (await _read(client, deal["shop"], path))["items"]
    assert item["id"] == str(first.order_id) and item["customer_id"]
    assert {"image_url", "price_paisa", "phone_masked"} <= set(item)
    assert "avatar_url" in item["creator"] and "01700000065" not in str(item)
    other = await _seller(client)
    assert (await _read(client, other, path))["items"] == []
