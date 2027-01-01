"""An offer in chat, or an invite with its own rate, changes the commission and nothing
else (operator's rule, 2026-12-29).

Before, an accepted offer held only its rate: the deal page said "10% off with a creator's
code" while that creator's code gave the buyer nothing, and the shop lost its limit.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from httpx import AsyncClient

from app.commissions.estimate import per_delivered_paisa
from app.db.session import system_session
from app.market.deal_models import MarketMessage
from app.market.terms import TermsV1, with_commission_of
from tests.test_auth_flow import auth_header
from tests.test_market_deals import _live, _ready, _take
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)
from tests.test_terms_changes import RICH

TIERS = RICH["tiers"]


@pytest.mark.parametrize(
    ("listing", "offer", "changed"),
    [
        # Higher rates for more orders stay only while they are higher.
        ({}, {"rate_bps": 1300}, {"rate_bps": 1300}),
        ({}, {"rate_bps": 900}, {"rate_bps": 900}),
        ({}, {"rate_bps": 1500}, {"rate_bps": 1500, "tiers": TIERS[1:]}),
        ({}, {"rate_bps": 2000}, {"rate_bps": 2000, "tiers": []}),
        (
            {},
            {"basis": "FIXED", "fixed_paisa_per_unit": 9_000},
            {"basis": "FIXED", "rate_bps": None, "fixed_paisa_per_unit": 9_000, "tiers": []},
        ),
        # Tiers next to a fixed amount never counted: a percent offer does not wake them.
        (
            {"basis": "FIXED", "rate_bps": None, "fixed_paisa_per_unit": 9_000},
            {"rate_bps": 1200},
            {"rate_bps": 1200, "tiers": []},
        ),
        # Anything else in the offer is not part of it.
        (
            {},
            {"rate_bps": 1300, "customer_discount_bps": 0, "cap_paisa_per_order": 1},
            {"rate_bps": 1300},
        ),
    ],
)
def test_only_the_commission_comes_from_the_offer(
    listing: dict[str, Any], offer: dict[str, Any], changed: dict[str, Any]
) -> None:
    own = TermsV1.model_validate({**RICH, **listing})
    got = with_commission_of(own, TermsV1.model_validate({"basis": "PERCENT", **offer}))
    assert got.dump() == {**RICH, **changed}
    assert own.dump() == {**RICH, **listing}


class Chat:
    def __init__(self, client: AsyncClient, shop: Any, listing: Any, creator: Any) -> None:
        self.client, self.shop, self.listing, self.creator = client, shop, listing, creator
        self.id = ""

    async def open(self) -> Chat:
        opened = await self.client.post(
            "/v1/market/threads",
            json={"listing_id": self.listing["id"]},
            headers=auth_header(self.creator),
        )
        assert opened.status_code == 200, opened.text
        self.id = opened.json()["id"]
        return self

    async def post(self, who: Any, path: str, body: Any = None) -> Any:
        return await self.client.post(f"/v1/market/{path}", json=body, headers=auth_header(who))

    async def offer(self, who: Any, **terms: Any) -> dict[str, Any]:
        body = {"terms": {"basis": "PERCENT", **terms}}
        sent = await self.post(who, f"threads/{self.id}/offers", body)
        assert sent.status_code == 201, sent.text
        return dict(sent.json())

    async def accept(self, who: Any, message_id: str) -> dict[str, Any]:
        done = await self.post(who, f"messages/{message_id}/offer/accept")
        assert done.status_code == 200, done.text
        return await self.contract(done.json()["contract_id"])

    async def contract(self, contract_id: str) -> dict[str, Any]:
        seen = await self.client.get(
            f"/v1/market/contracts/{contract_id}", headers=auth_header(self.creator)
        )
        assert seen.status_code == 200, seen.text
        return dict(seen.json())


async def _chat(client: AsyncClient) -> Chat:
    shop = await _seller(client)
    listing = await _live(client, shop, terms=RICH)
    return await Chat(client, shop, listing, await _ready(client)).open()


@pytest.mark.usefixtures("market_flags")
async def test_an_accepted_offer_keeps_what_the_deal_page_promises(client: AsyncClient) -> None:
    chat = await _chat(client)
    first = await chat.offer(chat.shop, rate_bps=1300)
    assert first["offer_terms"] == {**RICH, "rate_bps": 1300}
    counter = await chat.post(
        chat.creator,
        f"messages/{first['id']}/offer/counter",
        {"terms": {"basis": "PERCENT", "rate_bps": 1600}},
    )
    agreed = {**RICH, "rate_bps": 1600, "tiers": TIERS[1:]}
    # Both sides read the whole deal before anyone accepts it.
    assert counter.status_code == 201, counter.text
    for who in (chat.shop, chat.creator):
        page = await client.get(f"/v1/market/threads/{chat.id}/messages", headers=auth_header(who))
        shown = [m for m in page.json()["items"] if m["offer_state"] == "OPEN"]
        assert [m["offer_terms"] for m in shown] == [agreed]

    contract = await chat.accept(chat.shop, counter.json()["id"])
    assert (contract["source"], contract["terms"]) == ("CUSTOM_OFFER", agreed)
    price = chat.listing["display_price_paisa"]
    assert contract["per_delivered_paisa"] == per_delivered_paisa(
        TermsV1.model_validate(agreed), price
    )
    # The buyer gets the discount of the deal page with this creator's code.
    check = await chat.post(chat.shop, "codes/check", {"code": contract["promo_code"]["code"]})
    assert check.status_code == 200, check.text
    assert check.json()["customer_discount_bps"] == RICH["customer_discount_bps"]

    # Agreed is agreed: the shop's next edit of the listing does not reach it.
    edited = await client.put(
        f"/v1/market/listings/{chat.listing['id']}/terms",
        json={**RICH, "customer_discount_bps": 0, "rate_bps": 800},
        headers=auth_header(chat.shop),
    )
    assert edited.status_code == 200, edited.text
    after = await chat.contract(contract["id"])
    assert (after["terms"], after["pending_terms"]) == (agreed, None)


@pytest.mark.usefixtures("market_flags")
async def test_a_running_contract_changes_only_when_the_offer_is_accepted(
    client: AsyncClient,
) -> None:
    chat = await _chat(client)
    taken = (await _take(client, chat.creator, chat.listing)).json()
    offer = await chat.offer(chat.creator, rate_bps=1400)
    assert (await chat.contract(taken["id"]))["terms"] == RICH
    now = await chat.accept(chat.shop, offer["id"])
    assert (now["id"], now["terms"]) == (taken["id"], {**RICH, "rate_bps": 1400})


@pytest.mark.usefixtures("market_flags")
async def test_an_offer_made_before_this_rule_is_accepted_as_it_was_shown(
    client: AsyncClient,
) -> None:
    chat = await _chat(client)
    offer = await chat.offer(chat.shop, rate_bps=1300)
    old = TermsV1(rate_bps=1300).dump()
    async with system_session("test: an offer of the old kind") as db:
        message = await db.get(MarketMessage, uuid.UUID(offer["id"]))
        assert message is not None
        message.offer_terms = old
    assert (await chat.accept(chat.creator, offer["id"]))["terms"] == old


@pytest.mark.usefixtures("market_flags")
async def test_an_invite_with_its_own_rate_keeps_the_other_terms(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop, terms=RICH)
    agreed = {**RICH, "rate_bps": 1600, "tiers": TIERS[1:]}
    pays = per_delivered_paisa(TermsV1.model_validate(agreed), listing["display_price_paisa"])
    one, many = await _ready(client), await _ready(client)

    async def send(path: str, **body: Any) -> dict[str, Any]:
        terms = {"basis": "PERCENT", "rate_bps": 1600}
        sent = await client.post(
            f"/v1/market/{path}",
            json={"listing_id": listing["id"], "terms": terms, **body},
            headers=auth_header(shop),
        )
        assert sent.status_code in (200, 201), sent.text
        return dict(sent.json())

    assert (await send("invites", handle=one["handle"]))["terms"] == agreed
    assert (await send("invites/bulk", handles=[many["handle"]]))["items"][0]["ok"] is True
    for creator in (one, many):
        headers = auth_header(creator)
        (seen,) = (await client.get("/v1/market/invites", headers=headers)).json()["items"]
        assert (seen["terms"], seen["per_delivered_paisa"]) == (agreed, pays)
        accepted = await client.post(f"/v1/market/invites/{seen['id']}/accept", headers=headers)
        assert accepted.status_code == 200, accepted.text
        contract = accepted.json()
        assert (contract["terms_origin"], contract["terms"]) == ("PRIVATE", agreed)
        assert contract["per_delivered_paisa"] == pays


@pytest.mark.usefixtures("market_flags")
async def test_an_invite_is_held_to_the_marketplace_limits_with_the_terms_it_keeps(
    client: AsyncClient,
) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop, terms=RICH)
    creator = await _ready(client)
    refused = await client.post(
        "/v1/market/invites",
        json={
            "listing_id": listing["id"],
            "handle": creator["handle"],
            "terms": {"basis": "PERCENT", "rate_bps": 9_000},
        },
        headers=auth_header(shop),
    )
    assert refused.status_code == 422, refused.text
    assert refused.json()["details"]["problems"] == ["rate_bps_out_of_bounds"]
