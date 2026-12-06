"""V5 WP-M6.4: sponsored posts (spec §3.2 ``SPONSORED``), ESCROW through the fake rail.

* the fee split and a mediated share keep the books balanced (memory ledger);
* outside ESCROW the seller gets no button and the offer is refused (503);
* offer reserves fee + platform fee (short wallet → 409), masked brief before a
  contract, the creator never sees the platform fee, a third workspace gets
  404, each side only does its own steps; accept starts a SPONSORED contract;
  post → changes → post again → approve releases (net to the creator, fee to
  the platform); a post under review cannot be removed; notices both ways;
* endings return the money: superseded, declined, private terms on an
  existing contract then cancelled, withdrawn, post missed, auto-approved after
  3 days, expired after 14 days; the ledger invariants stay green;
* a CONTENT_BREACH dispute holds the fee (no auto-approval), PARTIAL needs the
  creator's share and pays it; a creator's FRAUD dispute withdrawn puts the
  sponsorship back where it was.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.market.jobs  # noqa: F401  (handlers)
from app.common.outbox import OutboxTopic
from app.core.clock import utc_now
from app.db.session import system_session
from app.market.sponsor_models import MarketSponsorship
from app.market.sponsorships import SponsorshipService, share_parts, split
from app.market_ledger.book import (
    MemoryBook,
    deposit_lines,
    release_lines,
    reserve_lines,
)
from app.market_ledger.models import AccountKind
from app.market_ledger.service import LedgerService
from tests.test_admin import admin_client, admin_header  # noqa: F401  (fixture)
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _deal
from tests.test_market_deals import _ready
from tests.test_market_money import (  # noqa: F401  (fixtures)
    _events_heard,
    _ids,
    _run_handlers,
    disputes_on,
    escrow_on,
)
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)

A = AccountKind


# ======================================================================= pure


def test_the_fee_split_and_a_mediated_share_keep_the_books_balanced() -> None:
    seller, creator, platform = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    platform_fee, tds = split(50_000, 2_000, 1_000)
    assert (platform_fee, tds) == (10_000, 5_000)
    row = SimpleNamespace(fee_paisa=50_000, tds_paisa=tds, platform_fee_paisa=platform_fee)
    assert share_parts(row, 50_000) == (5_000, 10_000)
    share = 20_000
    s_tds, s_fee = share_parts(row, share)
    assert (s_tds, s_fee) == (2_000, 4_000)

    book = MemoryBook()
    book.post("dep", deposit_lines(seller, platform, 100_000))
    book.post("res", reserve_lines(seller, 60_000))
    book.post(
        "rel",
        release_lines(
            seller,
            creator,
            platform,
            reserved=60_000,
            net=share - s_tds,
            tds=s_tds,
            fee=s_fee,
            receivable=0,
        ),
    )
    assert book.balance(seller, A.SELLER_RESERVE) == 0
    assert book.balance(seller, A.SELLER_WALLET) == 100_000 - 24_000
    assert book.balance(creator, A.CREATOR_AVAILABLE) == 18_000
    assert book.balance(platform, A.PLATFORM_FEES) == 4_000
    assert book.balance(platform, A.TDS_PAYABLE) == 2_000
    assert all(value >= 0 for value in book.balances().values())


# ==================================================================== helpers


async def _deposit(client: AsyncClient, shop: dict[str, Any], amount: int) -> None:
    response = await client.post(
        "/v1/market/deposits",
        json={"amount_paisa": amount, "request_key": f"dep-{uuid.uuid4().hex[:10]}"},
        headers=auth_header(shop),
    )
    assert response.status_code == 201 and response.json()["status"] == "SUCCEEDED", response.text


async def _thread(
    client: AsyncClient, shop: dict[str, Any], listing: dict[str, Any], creator: dict[str, Any]
) -> dict[str, Any]:
    response = await client.post(
        "/v1/market/threads",
        json={"listing_id": listing["id"], "creator_tenant_id": str(creator["tenant_id"])},
        headers=auth_header(shop),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _offer(
    client: AsyncClient, shop: dict[str, Any], thread: dict[str, Any], fee: int, **extra: Any
) -> Any:
    return await client.post(
        f"/v1/market/threads/{thread['id']}/sponsored-offers",
        json={"fee_paisa": fee, "brief": extra.pop("brief", "Show the panjabi on Eid"), **extra},
        headers=auth_header(shop),
    )


async def _act(
    client: AsyncClient, who: dict[str, Any], sponsorship_id: Any, step: str, **body: Any
) -> Any:
    return await client.post(
        f"/v1/market/sponsorships/{sponsorship_id}/{step}",
        json=body or None,
        headers=auth_header(who),
    )


async def _balances(tenant_id: uuid.UUID) -> dict[str, int]:
    async with system_session("test: balances") as sdb:
        found = await LedgerService(sdb).balances(tenant_id)
    return {str(kind): value for kind, value in found.items()}


async def _invariants_ok() -> None:
    async with system_session("test: invariants") as sdb:
        result = await LedgerService(sdb).check_invariants()
    assert result["ok"], result


async def _run_due(settings: Any, days: float) -> dict[str, int]:
    async with system_session("test: sponsorships due") as sdb:
        return await SponsorshipService(sdb, settings).run_due(utc_now() + timedelta(days=days))


async def _row(sponsorship_id: Any) -> MarketSponsorship:
    async with system_session("test: sponsorship") as sdb:
        row = await sdb.scalar(
            sa.select(MarketSponsorship).where(
                MarketSponsorship.id == uuid.UUID(str(sponsorship_id))
            )
        )
        assert row is not None
        return row


# ====================================================================== flows


@pytest.mark.usefixtures("market_flags")
async def test_sponsored_offers_need_escrow(client: AsyncClient) -> None:
    deal = await _deal(client)
    thread = await _thread(client, deal["shop"], deal["listing"], deal["creator"])
    view = await client.get(
        f"/v1/market/threads/{thread['id']}/messages", headers=auth_header(deal["shop"])
    )
    assert view.status_code == 200 and view.json()["sponsored_offers"] is False
    refused = await _offer(client, deal["shop"], thread, 50_000)
    assert refused.status_code == 503 and refused.json()["code"] == "MARKET_RAIL_UNAVAILABLE"


@pytest.mark.usefixtures("market_flags", "escrow_on")
async def test_offer_accept_post_changes_and_approval_pay_the_creator(
    client: AsyncClient, settings
) -> None:
    deal = await _deal(client)
    seller, _ = _ids(deal)
    shop = deal["shop"]
    creator = await _ready(client, "Tania Looks")
    creator_id = uuid.UUID(str(creator["tenant_id"]))
    await _deposit(client, shop, 100_000)
    thread = await _thread(client, shop, deal["listing"], creator)

    seller_view = await client.get(
        f"/v1/market/threads/{thread['id']}/messages", headers=auth_header(shop)
    )
    assert seller_view.json()["sponsored_offers"] is True
    creator_view = await client.get(
        f"/v1/market/threads/{thread['id']}/messages", headers=auth_header(creator)
    )
    assert creator_view.json()["sponsored_offers"] is False
    by_creator = await _offer(client, creator, thread, 50_000)
    assert by_creator.status_code == 403

    short = await _offer(client, shop, thread, 200_000)
    assert short.status_code == 409 and short.json()["code"] == "MARKET_INSUFFICIENT_BALANCE"
    assert short.json()["details"]["needed_paisa"] == 240_000
    too_small = await _offer(client, shop, thread, 1_000)
    assert too_small.status_code == 422

    made = await _offer(
        client, shop, thread, 50_000, brief="Show it on Eid, call me 01711-223344", post_due_days=5
    )
    assert made.status_code == 201, made.text
    message = made.json()
    sponsorship = message["sponsorship"]
    assert message["kind"] == "SPONSORED" and message["offer_state"] == "OPEN"
    assert (sponsorship["state"], sponsorship["fee_paisa"], sponsorship["reserved_paisa"]) == (
        "OFFERED",
        50_000,
        60_000,
    )
    assert (
        sponsorship["platform_fee_paisa"] == 10_000 and sponsorship["seller_cost_paisa"] == 60_000
    )
    assert sponsorship["brief_masked"] is True and "223344" not in sponsorship["brief"]
    balances = await _balances(seller)
    assert (balances["SELLER_WALLET"], balances["SELLER_RESERVE"]) == (40_000, 60_000)

    seen = await client.get(
        f"/v1/market/threads/{thread['id']}/messages", headers=auth_header(creator)
    )
    (offer,) = [m for m in seen.json()["items"] if m["kind"] == "SPONSORED"]
    assert offer["sponsorship"]["platform_fee_paisa"] is None
    assert offer["sponsorship"]["creator_net_paisa"] == 50_000
    outsider = await _ready(client, "Outsider")
    hidden = await client.get(
        f"/v1/market/sponsorships/{sponsorship['id']}", headers=auth_header(outsider)
    )
    assert hidden.status_code == 404
    assert (await _act(client, shop, sponsorship["id"], "accept")).status_code == 403
    assert (await _act(client, creator, sponsorship["id"], "approve")).status_code == 403

    accepted = await _act(client, creator, sponsorship["id"], "accept")
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["state"] == "FUNDED" and accepted.json()["post_due_at"]
    contract = await client.get(
        f"/v1/market/contracts/{accepted.json()['contract_id']}", headers=auth_header(creator)
    )
    assert contract.json()["source"] == "SPONSORED"
    assert contract.json()["terms_origin"] == "LISTING"

    posted = await _act(
        client,
        creator,
        sponsorship["id"],
        "post",
        platform="FACEBOOK_PAGE",
        url="facebook.com/tanialooks/posts/1",
    )
    assert posted.status_code == 200, posted.text
    assert posted.json()["state"] == "POST_SUBMITTED" and posted.json()["review_due_at"]
    removed = await client.delete(
        f"/v1/market/posts/{posted.json()['post']['id']}", headers=auth_header(creator)
    )
    assert removed.status_code == 409
    assert removed.json()["details"]["reason"] == "sponsored_post_in_review"

    changes = await _act(
        client, shop, sponsorship["id"], "request-changes", note="Show the price too"
    )
    assert changes.status_code == 200, changes.text
    assert (changes.json()["state"], changes.json()["change_requests"]) == ("FUNDED", 1)
    again = await _act(
        client,
        creator,
        sponsorship["id"],
        "post",
        platform="FACEBOOK_PAGE",
        url="facebook.com/tanialooks/posts/2",
    )
    assert again.status_code == 200 and again.json()["state"] == "POST_SUBMITTED"

    approved = await _act(client, shop, sponsorship["id"], "approve")
    assert approved.status_code == 200, approved.text
    assert (approved.json()["state"], approved.json()["released_paisa"]) == ("RELEASED", 50_000)
    assert (await _act(client, shop, sponsorship["id"], "approve")).status_code == 409
    balances = await _balances(seller)
    assert (balances["SELLER_WALLET"], balances["SELLER_RESERVE"]) == (40_000, 0)
    assert (await _balances(creator_id))["CREATOR_AVAILABLE"] == 50_000
    platform = await _balances(settings.market_platform_tenant_id)
    assert platform["PLATFORM_FEES"] >= 10_000
    await _invariants_ok()

    await _run_handlers(OutboxTopic.MARKET_CONTRACT_CHANGED, seller)
    assert {"SPONSOR_ACCEPTED", "SPONSOR_POST_SUBMITTED"} <= await _events_heard(seller)
    assert {"SPONSOR_CHANGES_REQUESTED", "SPONSOR_RELEASED"} <= await _events_heard(creator_id)


@pytest.mark.usefixtures("market_flags", "escrow_on")
async def test_every_other_ending_returns_the_money(client: AsyncClient, settings) -> None:
    deal = await _deal(client)
    seller, creator_id = _ids(deal)
    shop, creator = deal["shop"], deal["creator"]
    await _deposit(client, shop, 200_000)
    thread = await _thread(client, shop, deal["listing"], creator)

    first = (await _offer(client, shop, thread, 30_000, brief="call 01711-223344")).json()
    assert first["sponsorship"]["brief_masked"] is False  # an ACTIVE contract unmasks
    second = (await _offer(client, shop, thread, 40_000)).json()
    assert (await _row(first["sponsorship"]["id"])).end_reason == "SUPERSEDED"
    messages = (
        await client.get(f"/v1/market/threads/{thread['id']}/messages", headers=auth_header(shop))
    ).json()["items"]
    states = {m["id"]: m["offer_state"] for m in messages}
    assert (states[first["id"]], states[second["id"]]) == ("SUPERSEDED", "OPEN")
    assert (await _balances(seller))["SELLER_RESERVE"] == 48_000

    declined = await _act(client, creator, second["sponsorship"]["id"], "decline")
    assert declined.json()["state"] == "CLOSED" and declined.json()["end_reason"] == "DECLINED"
    assert (await _act(client, creator, second["sponsorship"]["id"], "accept")).json()[
        "code"
    ] == "MARKET_OFFER_CLOSED"
    assert (await _balances(seller))["SELLER_WALLET"] == 200_000

    private = (
        await _offer(client, shop, thread, 30_000, terms={"basis": "PERCENT", "rate_bps": 1500})
    ).json()["sponsorship"]
    taken = await _act(client, creator, private["id"], "accept")
    assert taken.status_code == 200 and taken.json()["contract_id"] == deal["contract"]["id"]
    contract = (
        await client.get(
            f"/v1/market/contracts/{deal['contract']['id']}", headers=auth_header(shop)
        )
    ).json()
    assert contract["terms_origin"] == "PRIVATE"
    cancelled = await _act(client, creator, private["id"], "cancel")
    assert (cancelled.json()["state"], cancelled.json()["end_reason"]) == (
        "REFUNDED",
        "CREATOR_CANCELLED",
    )

    taken_back = (await _offer(client, shop, thread, 30_000)).json()["sponsorship"]
    withdrawn = await _act(client, shop, taken_back["id"], "withdraw")
    assert withdrawn.json()["end_reason"] == "WITHDRAWN"
    assert (await _balances(seller))["SELLER_WALLET"] == 200_000

    missed = (await _offer(client, shop, thread, 30_000, post_due_days=3)).json()["sponsorship"]
    assert (await _act(client, creator, missed["id"], "accept")).status_code == 200
    counts = await _run_due(settings, 4)
    assert counts["post_missed"] >= 1
    assert (await _row(missed["id"])).end_reason == "POST_MISSED"

    auto = (await _offer(client, shop, thread, 30_000)).json()["sponsorship"]
    assert (await _act(client, creator, auto["id"], "accept")).status_code == 200
    posted = await _act(
        client, creator, auto["id"], "post", platform="FACEBOOK_PAGE", url="facebook.com/r/posts/9"
    )
    assert posted.json()["state"] == "POST_SUBMITTED"
    assert (await _run_due(settings, 2))["auto_approved"] == 0
    assert (await _run_due(settings, 3.5))["auto_approved"] >= 1
    released = await _row(auto["id"])
    assert (released.state, released.end_reason) == ("RELEASED", "AUTO_APPROVED")

    expiring = (await _offer(client, shop, thread, 30_000)).json()["sponsorship"]
    assert (await _run_due(settings, 15))["expired"] >= 1
    assert (await _row(expiring["id"])).end_reason == "EXPIRED"

    balances = await _balances(seller)
    assert (balances["SELLER_WALLET"], balances["SELLER_RESERVE"]) == (200_000 - 36_000, 0)
    assert (await _balances(creator_id))["CREATOR_AVAILABLE"] == 30_000
    await _invariants_ok()
    await _run_handlers(OutboxTopic.MARKET_CONTRACT_CHANGED, seller)
    assert {"SPONSOR_DECLINED", "SPONSOR_CANCELLED", "SPONSOR_REFUNDED", "SPONSOR_EXPIRED"} <= (
        await _events_heard(seller)
    )
    assert {"SPONSOR_WITHDRAWN", "SPONSOR_REFUNDED", "SPONSOR_RELEASED"} <= await _events_heard(
        creator_id
    )


@pytest.mark.usefixtures("market_flags", "admin_client", "disputes_on", "escrow_on")
async def test_a_deal_dispute_holds_the_fee_and_mediation_decides(
    client: AsyncClient, settings
) -> None:
    deal = await _deal(client)
    seller, creator_id = _ids(deal)
    shop, creator = deal["shop"], deal["creator"]
    await _deposit(client, shop, 200_000)
    thread = await _thread(client, shop, deal["listing"], creator)

    held = (await _offer(client, shop, thread, 50_000)).json()["sponsorship"]
    assert (await _act(client, creator, held["id"], "accept")).status_code == 200
    await _act(
        client, creator, held["id"], "post", platform="FACEBOOK_PAGE", url="facebook.com/r/posts/3"
    )
    opened = await client.post(
        "/v1/market/disputes",
        json={
            "kind": "CONTENT_BREACH",
            "summary": "The post never shows the product",
            "contract_id": deal["contract"]["id"],
        },
        headers=auth_header(shop),
    )
    assert opened.status_code == 201, opened.text
    dispute_id = opened.json()["id"]
    row = await _row(held["id"])
    assert (row.state, row.disputed_from) == ("DISPUTED", "POST_SUBMITTED")
    assert (await _run_due(settings, 10))["auto_approved"] == 0
    assert (await _row(held["id"])).state == "DISPUTED"

    vague = await client.post(
        f"/v1/admin/market/disputes/{dispute_id}/resolve",
        json={"outcome": "PARTIAL", "note": "Half of it was fine"},
        headers=admin_header(),
    )
    assert vague.status_code == 422, vague.text
    assert (await _row(held["id"])).state == "DISPUTED"
    resolved = await client.post(
        f"/v1/admin/market/disputes/{dispute_id}/resolve",
        json={
            "outcome": "PARTIAL",
            "note": "Half of it was fine",
            "adjustment_direction": "CREDIT_CREATOR",
            "adjustment_paisa": 20_000,
        },
        headers=admin_header(),
    )
    assert resolved.status_code == 200, resolved.text
    row = await _row(held["id"])
    assert (row.state, row.end_reason, row.released_paisa, row.refunded_paisa) == (
        "RELEASED",
        "DISPUTE",
        20_000,
        36_000,
    )
    assert (await _balances(creator_id))["CREATOR_AVAILABLE"] == 20_000
    assert (await _balances(seller))["SELLER_WALLET"] == 200_000 - 24_000

    later = (await _offer(client, shop, thread, 30_000)).json()["sponsorship"]
    assert (await _act(client, creator, later["id"], "accept")).status_code == 200
    complaint = await client.post(
        "/v1/market/disputes",
        json={
            "kind": "FRAUD",
            "summary": "The seller asks me to pay outside",
            "contract_id": deal["contract"]["id"],
        },
        headers=auth_header(creator),
    )
    assert complaint.status_code == 201, complaint.text
    assert (await _row(later["id"])).state == "DISPUTED"
    withdrawn = await client.post(
        f"/v1/market/disputes/{complaint.json()['id']}/events",
        json={"action": "WITHDRAW"},
        headers=auth_header(creator),
    )
    assert withdrawn.status_code == 200, withdrawn.text
    back = await _row(later["id"])
    assert (back.state, back.dispute_id, back.disputed_from) == ("FUNDED", None, None)
    await _invariants_ok()
