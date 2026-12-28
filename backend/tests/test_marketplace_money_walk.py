"""One deal from the listing to the settled statement (QA-01…QA-07 together).

listing → application → approval → link click → order form → the seller's confirm
→ delivery → commission → statement → paid and received, with every step sent
twice where a person, a courier or a job can send it twice, and a second order
that comes back. No money moves: the seller types a reference, the creator says
"received", as DIRECT settlement works.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.market.jobs  # noqa: F401  (handlers + consumers, as the worker does)
from app.chat_orders import jobs as chat_jobs
from app.commissions.models import MarketCommissionTransition
from app.commissions.service import CommissionService
from app.consignments.models import ConsignmentStatus
from app.core.context import use_context
from app.core.errors import ConflictError
from app.db.session import system_session
from app.market_ledger.models import MarketJournalLine
from app.market_ledger.service import LedgerService
from tests.test_auth_flow import auth_header
from tests.test_landing_quantity import _drafts, landing_on  # noqa: F401  (fixture)
from tests.test_market_attribution import _commissions, _post_landing, _services, _ship_and_finish
from tests.test_market_deals import _go, _live, _ready
from tests.test_market_money import _issue, _released, _statement
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)

PRICE = 100_000  # the shop's price for one, as ``_listing`` makes it
QUANTITY = 3


async def _form_order(
    client: AsyncClient, deal: dict[str, Any], *, phone: str, quantity: int, ip: str
) -> dict[str, Any]:
    """A buyer opens the creator's link and orders; the seller confirms the draft as it stands."""
    code = deal["contract"]["links"][0]["code"]
    assert (await _go(client, code, ip=ip)).status_code == 200
    placed = await _post_landing(
        client,
        {
            "listing_slug": deal["listing"]["slug"],
            "link_code": code,
            "name": "Shirin Akter",
            "phone": phone,
            "address": "House 9, Road 2, Dhanmondi",
            "district": "Dhaka",
            "items": [{"quantity": quantity}],
        },
        ip=ip,
    )
    assert placed.status_code == 201, placed.text
    await chat_jobs.process_chat_messages()
    [draft] = [
        row for row in await _drafts(deal["shop"]["tenant_id"]) if row.confirmed_order_id is None
    ]
    [item] = draft.items
    assert item["quantity"] == quantity
    confirmed = await client.post(
        f"/v1/chat-orders/{draft.id}/confirm",
        json={
            "phone": phone,
            "address": "House 9, Road 2, Dhanmondi, Dhaka",
            "items": [
                {
                    "product_id": item["match"]["product_id"],
                    "quantity": item["quantity"],
                    "unit_price_paisa": item["match"]["unit_price_paisa"],
                }
            ],
        },
        headers=auth_header(deal["shop"]),
    )
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()["order"]


async def _transitions(commission_id: uuid.UUID) -> list[str]:
    async with system_session("test: transitions") as sdb:
        return list(
            (
                await sdb.scalars(
                    sa.select(MarketCommissionTransition.to_state)
                    .where(MarketCommissionTransition.commission_id == commission_id)
                    .order_by(MarketCommissionTransition.occurred_at)
                )
            ).all()
        )


async def _lines(seller: uuid.UUID) -> int:
    """The shop's journal lines: a repeated step must add none."""
    async with system_session("test: journal") as sdb:
        return int(
            await sdb.scalar(
                sa.select(sa.func.count())
                .select_from(MarketJournalLine)
                .where(MarketJournalLine.tenant_id == seller)
            )
            or 0
        )


# An exact percentage with two decimals, and an amount per piece.
@pytest.mark.parametrize(
    ("terms", "each"),
    [
        ({"basis": "PERCENT", "rate_bps": 1234}, 12_340),
        ({"basis": "FIXED", "fixed_paisa_per_unit": 7_550}, 7_550),
    ],
)
async def test_a_deal_from_the_listing_to_the_settled_statement(
    client: AsyncClient,
    db,
    settings,
    landing_on: None,  # noqa: F811 - the fixture, requested by name
    terms: dict[str, Any],
    each: int,
) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop, terms=terms, deal_mode="APPROVAL")
    creator = await _ready(client)
    seller_id = uuid.UUID(str(shop["tenant_id"]))

    # The creator applies; the seller reads the same amount the creator was shown.
    applied = await client.post(
        f"/v1/market/listings/{listing['id']}/apply",
        json={"note": "I post cotton outfits every week"},
        headers=auth_header(creator),
    )
    assert applied.status_code == 201, applied.text
    application = applied.json()["application"]
    waiting = (await client.get("/v1/market/applications", headers=auth_header(shop))).json()
    assert [row["id"] for row in waiting["items"]] == [application["id"]]
    approve = f"/v1/market/applications/{application['id']}/approve"
    approved = await client.post(approve, headers=auth_header(shop))
    assert approved.status_code == 200, approved.text
    contract_id = approved.json()["contract_id"]
    # Pressed twice: still the one contract.
    await client.post(approve, headers=auth_header(shop))
    contracts = (await client.get("/v1/market/contracts", headers=auth_header(creator))).json()
    assert [row["id"] for row in contracts["items"]] == [contract_id]
    contract = (
        await client.get(f"/v1/market/contracts/{contract_id}", headers=auth_header(creator))
    ).json()
    assert contract["per_delivered_paisa"] == each == listing["per_delivered_paisa"]
    deal = {"shop": shop, "listing": listing, "creator": creator, "contract": contract}

    # The buyer's order through the creator's link: three pieces, attributed.
    order = await _form_order(
        client, deal, phone="01700000071", quantity=QUANTITY, ip="203.0.113.71"
    )
    line = await client.get(
        f"/v1/market/orders/{order['id']}/attribution", headers=auth_header(shop)
    )
    assert line.json()["attribution"]["method"] == "LANDING"
    assert line.json()["attribution"]["creator"]["handle"] == creator["handle"]
    (tracked,) = await _commissions(order["id"])
    assert tracked.state == "TRACKED"
    assert tracked.expected_quote["commission_paisa"] == each * QUANTITY

    # Delivered: the commission earned is the amount promised for each piece.
    parcel = await _ship_and_finish(db, settings, deal, order["id"], ConsignmentStatus.DELIVERED)
    (earned,) = await _commissions(order["id"])
    assert (earned.state, earned.base_paisa) == ("EARNED", PRICE * QUANTITY)
    assert earned.commission_paisa == earned.net_to_creator_paisa == each * QUANTITY
    steps = await _transitions(earned.id)
    assert steps == ["TRACKED", "PENDING", "EARNED"]

    # The courier says "delivered" again: refused, and nothing is earned twice.
    from app.consignments.service import DeliveryOutcome

    with use_context(tenant_id=seller_id):
        with pytest.raises(ConflictError):
            await _services(db).record_outcome(
                parcel.id, DeliveryOutcome(status=ConsignmentStatus.DELIVERED, items=[])
            )
        await db.rollback()
        await CommissionService(db, settings).sync(uuid.UUID(order["id"]))
        await db.commit()
    (again,) = await _commissions(order["id"])
    assert (again.id, again.commission_paisa) == (earned.id, earned.commission_paisa)
    assert await _transitions(earned.id) == steps

    # A second order comes back: no commission, and nothing on the statement.
    back = await _form_order(client, deal, phone="01700000072", quantity=1, ip="203.0.113.72")
    await _ship_and_finish(db, settings, deal, back["id"], ConsignmentStatus.RETURNED)
    (void,) = await _commissions(back["id"])
    assert (void.state, void.void_reason) == ("VOID", "CONSIGNMENT_RETURNED")

    # The week's statement (issued once however often the job runs) holds the delivered order.
    third, _ = await _released(client, db, settings, deal, "01700000073")
    assert third.commission_paisa == each
    due = each * QUANTITY + each
    statement_id = await _issue(settings, deal, days=5)
    written = await _lines(seller_id)
    assert statement_id is not None and await _issue(settings, deal, days=5) == statement_id
    assert await _lines(seller_id) == written
    view = await _statement(client, shop, statement_id)
    assert (view["state"], view["amount_paisa"], view["gross_paisa"]) == ("OPEN", due, due)
    assert {row["order_number"] for row in view["commissions"]} == {
        order["order_number"],
        (await client.get(f"/v1/orders/{third.order_id}", headers=auth_header(shop))).json()[
            "order_number"
        ],
    }
    theirs = await _statement(client, creator, statement_id)
    assert theirs["amount_paisa"] == due and "fee_paisa" not in theirs

    # Settled by hand: a reference from the seller, "received" from the creator (twice).
    paid = await client.post(
        f"/v1/market/statements/{statement_id}/mark-paid",
        json={"trx_ref": "bKash QA12 34"},
        headers=auth_header(shop),
    )
    assert (paid.status_code, paid.json()["state"]) == (200, "PAID_MARKED"), paid.text
    received = f"/v1/market/statements/{statement_id}/received"
    settled = await client.post(received, headers=auth_header(creator))
    assert (settled.status_code, settled.json()["state"]) == (200, "SETTLED"), settled.text
    written = await _lines(seller_id)
    await client.post(received, headers=auth_header(creator))
    assert await _lines(seller_id) == written
    assert (await _statement(client, creator, statement_id))["state"] == "SETTLED"
    assert {c.state for c in await _commissions(order["id"])} == {"SETTLED"}
    ledger = (await client.get("/v1/market/ledger", headers=auth_header(shop))).json()
    assert ledger["balances"].get("SELLER_PAYABLE", 0) == 0
    async with system_session("test: invariants") as sdb:
        assert (await LedgerService(sdb).check_invariants())["ok"]
