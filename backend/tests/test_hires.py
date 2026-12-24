"""V6 WP-H2.3: hires to FUNDED / CONFIRMED (spec §2.5-§2.7, §2.10 items 1-4, 7-8, 10).

From a bid or a direct offer, through ESCROW funding, DIRECT-Unprotected consent and
advance, or commission only; capacity and the 18+ attestation; timers; chat, link,
code and orders per hire; notices to the right side; nobody else sees a hire.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.feature_flags import FeatureFlag, FlagKey
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import business_date, utc_now
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.hire_campaigns.service import campaigns_due
from app.hires.models import HIRE_TABLES, TRANSITIONS, Hire, HireOrder, HireState
from app.hires.notify import RECIPIENTS, recipients
from app.hires.service import HireService
from app.market.deal_models import MarketTrackingLink, Party
from app.market.links import resolve_go
from app.notifications import hire_templates
from app.notifications.models import Notification, NotificationKind
from app.notifications.templates import render
from app.product_events.models import ProductEvent
from app.realtime.topics import TABLE_TOPICS
from app.tenants.models import Tenant
from app.worker.jobs import HANDLERS
from tests.conftest_commerce import create_product, grant_plan
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import open_campaign, ready_creator, submit
from tests.test_market_deals import _live
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_sponsored import _balances, _deposit, _invariants_ok
from tests.test_market_supply import _creator, _onboard, _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")

SHORT = {"format": "SHORT_VIDEO", "platform": "youtube"}
PACKAGE = {
    **SHORT,
    "title": "One Short",
    "terms": {"model": "FLAT", "price_paisa": 300_000},
    "delivery_days": 7,
    "extras": {"rush_days": 3, "rush_paisa": 50_000},
}


@pytest_asyncio.fixture
async def unprotected_on() -> AsyncIterator[None]:
    key = str(FlagKey.HIRE_DIRECT_UNPROTECTED_ENABLED)
    await set_flags([key])
    try:
        yield
    finally:
        async with system_session("test cleanup: unprotected flag") as db:
            await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == key))


def _id(row: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(str(row["tenant_id"]))


async def _system(stmt: Any) -> None:
    async with system_session("test fixture: hires") as db:
        await db.execute(stmt)


async def _offer_body(creator: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {
        "creator_handle": creator["handle"],
        **SHORT,
        "terms": {"model": "FLAT", "price_paisa": 400_000},
        "instructions": "Show the panjabi in daylight, call me on 01711-223344",
        "draft_due": (business_date() + timedelta(days=10)).isoformat(),
        **changes,
    }


async def _deliver(shop: dict[str, Any]) -> None:
    """Run the V6 handlers on the shop's queued events, one session each (V5 tests do
    the same: the dispatcher's own write would lock SQLite under the notifier)."""
    topics = [str(t) for t in (OutboxTopic.HIRE_BID_CHANGED, OutboxTopic.HIRE_CHANGED)]
    async with system_session("test: hire events") as db:
        events = (
            await db.scalars(
                sa.select(OutboxEvent)
                .where(OutboxEvent.topic.in_(topics), OutboxEvent.tenant_id == _id(shop))
                .order_by(OutboxEvent.created_at)
            )
        ).all()
    for event in events:
        async with system_session("test: hire handler") as db:
            await HANDLERS[event.topic](db, event)


async def _notices(tenant_id: uuid.UUID) -> list[str]:
    async with system_session("test: notices") as db:
        rows = await db.scalars(
            sa.select(Notification).where(
                Notification.tenant_id == tenant_id,
                Notification.kind == str(NotificationKind.HIRE_UPDATE),
            )
        )
        return [row.payload["params"]["event"] for row in rows.all()]


async def _target(tenant_id: uuid.UUID, event: str) -> dict[str, Any]:
    async with system_session("test: notice target") as db:
        rows = await db.scalars(
            sa.select(Notification).where(
                Notification.tenant_id == tenant_id,
                Notification.kind == str(NotificationKind.HIRE_UPDATE),
            )
        )
        found = [r.payload["target"] for r in rows.all() if r.payload["params"]["event"] == event]
    return found[0]


def test_states_notices_and_tables() -> None:
    assert set(TRANSITIONS) == set(HireState)
    assert set(RECIPIENTS) == set(hire_templates.EN) == set(hire_templates.BN)
    for event in RECIPIENTS:
        for locale in ("en", "bn"):
            params = {"event": event, "who": "Rima", "job": "Eid video"}
            title, body = render(NotificationKind.HIRE_UPDATE, params, locale) or ("", "")
            assert title and body and "{" not in title + body, (event, locale)
    assert recipients("HIRE_CANCELLED", Party.SELLER) == (Party.CREATOR,)
    assert recipients("HIRE_CONFIRMED", Party.SYSTEM) == ()
    assert recipients("NOT_AN_EVENT", Party.SYSTEM) == ()
    assert set(HIRE_TABLES) <= set(TABLE_TOPICS)


@pytest.mark.usefixtures("escrow_on")
async def test_a_bid_becomes_a_funded_hire_and_a_cancel_returns_everything(
    client: AsyncClient,
) -> None:
    shop = await _seller(client)
    campaign = await open_campaign(client, shop)
    creator = await ready_creator(client)
    bid = (await submit(client, creator, campaign, price=300_000)).json()
    shop_h, studio = auth_header(shop), auth_header(creator)

    quote = (await client.get(f"/v1/hire/bids/{bid['id']}/quote", headers=shop_h)).json()
    assert (quote["protection"], quote["fee_paisa"], quote["total_paisa"]) == (
        "ESCROW",
        30_000,
        330_000,
    )
    hired = await client.post(f"/v1/hire/bids/{bid['id']}/accept", json={}, headers=shop_h)
    assert hired.status_code == 201, hired.text
    hire = hired.json()
    assert (hire["state"], hire["source"], hire["total_paisa"]) == ("ACCEPTED", "BID", 330_000)
    assert hire["link_code"] is None  # nothing to share before the money is in
    twice = await client.post(f"/v1/hire/bids/{bid['id']}/accept", json={}, headers=shop_h)
    assert twice.status_code == 409
    path = f"/v1/hires/{hire['id']}"
    theirs = (await client.get(path, headers=studio)).json()
    assert theirs["net_max_paisa"] == 300_000 and "total_paisa" not in theirs
    assert "seller_fee_paisa" not in theirs and "budget_paisa" not in theirs["brief"]

    assert (await client.post(f"{path}/fund", headers=studio)).status_code == 403
    await _deposit(client, shop, 100_000)
    short = await client.post(f"{path}/fund", headers=shop_h)
    assert short.status_code == 409 and short.json()["details"]["needed_paisa"] == 330_000
    await _deposit(client, shop, 300_000)
    funded = (await client.post(f"{path}/fund", headers=shop_h)).json()
    assert (funded["state"], funded["reserved_paisa"]) == ("FUNDED", 330_000)
    assert funded["link_code"] and funded["promo_code"]
    assert [e["event"] for e in funded["timeline"]] == ["HIRED", "FUNDED"]
    balances = await _balances(_id(shop))
    assert (balances["SELLER_WALLET"], balances["SELLER_RESERVE"]) == (70_000, 330_000)

    outsider, other_shop = await ready_creator(client, "Outsider"), await _seller(client)
    for stranger in (outsider, other_shop):
        assert (await client.get(path, headers=auth_header(stranger))).status_code == 404
        listed = await client.get("/v1/hires", headers=auth_header(stranger))
        assert listed.json()["items"] == []
    cancel_campaign = f"/v1/hire/campaigns/{campaign['id']}/cancel"
    refused = await client.post(cancel_campaign, headers=shop_h)
    assert refused.status_code == 409 and refused.json()["details"]["reason"] == "hire_funded"

    gone = await client.post(f"{path}/cancel", json={"reason": "I fell ill"}, headers=studio)
    assert (gone.json()["state"], gone.json()["ended_by"]) == ("CANCELLED", "CREATOR")
    seller_view = (await client.get(path, headers=shop_h)).json()
    assert (seller_view["reserved_paisa"], seller_view["refunded_paisa"]) == (0, 330_000)
    balances = await _balances(_id(shop))
    assert (balances["SELLER_WALLET"], balances["SELLER_RESERVE"]) == (400_000, 0)
    await _invariants_ok()
    assert (await client.post(cancel_campaign, headers=shop_h)).status_code == 200

    await _deliver(shop)
    assert {"HIRE_HIRED", "HIRE_FUNDED"} <= set(await _notices(_id(creator)))
    assert "HIRE_CANCELLED" in await _notices(_id(shop))
    assert await _target(_id(creator), "HIRE_FUNDED") == {"route": "hire_studio", "id": hire["id"]}
    assert await _target(_id(shop), "BID_RECEIVED") == {
        "route": "hire_campaign",
        "id": campaign["id"],
    }
    formats = await client.get("/v1/hire/campaigns/formats", headers=shop_h)
    assert {"SHORT_VIDEO", "UGC_ASSET"} <= {f["code"] for f in formats.json()["items"]}


async def test_a_shop_hears_that_it_cannot_hire_before_it_posts(client: AsyncClient) -> None:
    shop = await _seller(client)
    path = "/v1/hire/campaigns/hiring"
    off = await client.get(path, headers=auth_header(shop))
    assert off.json() == {"problem": "direct_off", "hire_from": None}
    creator = await ready_creator(client)
    assert (await client.get(path, headers=auth_header(creator))).status_code == 403


@pytest.mark.usefixtures("escrow_on")
async def test_protected_payment_lets_a_new_shop_hire(client: AsyncClient) -> None:
    shop = await _seller(client)
    answer = await client.get("/v1/hire/campaigns/hiring", headers=auth_header(shop))
    assert answer.json() == {"problem": None, "hire_from": None}


async def test_an_unprotected_direct_hire_needs_both_yeses_and_a_confirmed_advance(
    client: AsyncClient, unprotected_on: None
) -> None:
    shop, creator = await _seller(client), await ready_creator(client, level=1)
    shop_h, studio = auth_header(shop), auth_header(creator)

    async def offer(**changes: Any) -> Any:
        body = await _offer_body(creator, **changes)
        return await client.post("/v1/hires", json=body, headers=shop_h)

    async def reason(**changes: Any) -> str:
        response = await offer(**changes)
        assert response.status_code == 409, response.text
        return str(response.json()["details"]["reason"])

    async def hiring() -> dict[str, Any]:
        response = await client.get("/v1/hire/campaigns/hiring", headers=shop_h)
        assert response.status_code == 200, response.text
        return dict(response.json())

    assert await reason() == "seller_new"
    joined = utc_now() - timedelta(days=12)
    await _system(sa.update(Tenant).where(Tenant.id == _id(shop)).values(created_at=joined))
    # The shop hears it, with the day, before it writes a brief; the brief may go out.
    early = await hiring()
    assert early["problem"] == "seller_new"
    assert datetime.fromisoformat(early["hire_from"]) == joined + timedelta(days=30)
    long_ago = utc_now() - timedelta(days=40)
    await _system(sa.update(Tenant).where(Tenant.id == _id(shop)).values(created_at=long_ago))
    assert await hiring() == {"problem": None, "hire_from": None}
    assert await reason() == "creator_level"
    await _system(
        sa.update(CreatorProfile).where(CreatorProfile.tenant_id == _id(creator)).values(level=2)
    )
    assert await reason() == "unprotected_consent"
    big = {"model": "FLAT", "price_paisa": 1_000_100}
    assert await reason(terms=big, accept_unprotected=True) == "above_direct_max"
    quote = await client.post("/v1/hires/quote", json=await _offer_body(creator), headers=shop_h)
    assert (quote.json()["protection"], quote.json()["max_advance_paisa"]) == (
        "DIRECT_UNPROTECTED",
        200_000,
    )

    made = await offer(accept_unprotected=True, advance_bps=2500)
    assert made.status_code == 201, made.text
    hire = made.json()
    assert (hire["state"], hire["unprotected"], hire["advance_paisa"]) == ("OFFERED", True, 100_000)
    assert "223344" not in hire["brief"]["instructions"]
    path, chat = f"/v1/hires/{hire['id']}", f"/v1/market/threads/{hire['thread_id']}/messages"
    before = await client.post(chat, json={"body": "Call 01711-223344"}, headers=studio)
    assert before.json()["body_masked"] is True

    no = await client.post(f"{path}/accept", json={}, headers=studio)
    assert no.json()["details"]["reason"] == "unprotected_consent"
    accepted = await client.post(
        f"{path}/accept", json={"accept_unprotected": True}, headers=studio
    )
    assert accepted.json()["state"] == "ACCEPTED", accepted.text
    (advance,) = accepted.json()["milestones"]
    assert (advance["kind"], advance["amount_paisa"], advance["i_pay"]) == (
        "ADVANCE",
        100_000,
        False,
    )
    after = await client.post(chat, json={"body": "Call 01711-223344"}, headers=studio)
    assert after.json()["body_masked"] is False

    paid = f"{path}/milestones/{advance['id']}/paid"
    received = f"{path}/milestones/{advance['id']}/received"
    assert (await client.post(paid, json={}, headers=studio)).status_code == 409
    # The shop reads where to send it, only while it owes money; nobody else does.
    assert (await client.get(path, headers=shop_h)).json()["pay_to"] is None  # not set yet
    number = {"kind": "BKASH", "number": "01711223344"}
    saved = await client.put("/v1/market/creator/receive-method", json=number, headers=studio)
    assert saved.status_code == 200, saved.text
    owed = (await client.get(path, headers=shop_h)).json()
    assert (owed["pay_to"]["kind"], owed["pay_to"]["number"]) == ("BKASH", "01711223344")
    assert "pay_to" not in (await client.get(path, headers=studio)).json()
    listed = (await client.get("/v1/hires", headers=shop_h)).json()["items"]
    assert all("pay_to" not in row for row in listed)
    marked = await client.post(paid, json={"trx_ref": "TRX123"}, headers=shop_h)
    assert "pay_to" not in marked.json()
    refused = await client.post(received, json={"received": False}, headers=studio)
    assert refused.json()["milestones"][0]["state"] == "DUE"
    await client.post(paid, json={"trx_ref": "bkash trx124"}, headers=shop_h)
    told = (await client.get(path, headers=studio)).json()["milestones"][0]
    assert told["trx_ref"] == "bKash TRX124"  # what the creator checks against the SMS
    home = "/v1/market/earnings/summary"
    before = (await client.get(home, headers=studio)).json()["hires_paid"]
    assert before == {"count": 0, "amount_paisa": 0}  # marked is not received
    assert (await client.post(received, json={"received": True}, headers=shop_h)).status_code == 409
    started = (await client.post(received, json={"received": True}, headers=studio)).json()
    assert started["state"] == "CONFIRMED" and started["link_code"] and started["promo_code"]
    assert [e["event"] for e in started["timeline"]] == [
        "OFFERED",
        "ACCEPTED",
        "ADVANCE_MARKED",
        "ADVANCE_NOT_RECEIVED",
        "ADVANCE_MARKED",
        "CONFIRMED",
    ]
    chats = (await client.get("/v1/market/threads", headers=shop_h)).json()["items"]
    assert [(t["hire_id"], t["subject"]) for t in chats] == [(hire["id"], hire["title"])]

    arrived = (await client.get(home, headers=studio)).json()["hires_paid"]
    assert arrived == {"count": 1, "amount_paisa": 100_000}

    cancelled = (await client.post(f"{path}/cancel", json={}, headers=shop_h)).json()
    assert cancelled["state"] == "CANCELLED"
    mine = (await client.get(path, headers=studio)).json()["milestones"]
    assert [(m["kind"], m["state"], m["i_pay"]) for m in mine] == [
        ("ADVANCE", "CONFIRMED", False),
        ("RETURN", "DUE", True),
    ]
    assert "pay_to" not in (await client.get(path, headers=shop_h)).json()  # it owes nothing
    back = f"{path}/milestones/{mine[1]['id']}"
    await client.post(f"{back}/paid", json={"trx_ref": "Nagad R1"}, headers=studio)
    await client.post(f"{back}/received", json={"received": True}, headers=shop_h)
    returned = (await client.get(home, headers=studio)).json()["hires_paid"]
    assert returned == {"count": 1, "amount_paisa": 0}


@pytest.mark.usefixtures("escrow_on")
async def test_capacity_age_answers_and_timers(client: AsyncClient, settings: Any) -> None:
    shop = await _seller(client)
    shop_h = auth_header(shop)
    minor = await _creator(client, "Young")
    minor_handle = f"young{uuid.uuid4().hex[:6]}"
    await _onboard(client, minor, minor_handle)
    no_age = await client.post(
        "/v1/hires", json=await _offer_body({"handle": minor_handle}), headers=shop_h
    )
    assert no_age.json()["details"]["reason"] == "adult_attestation"

    creator = await ready_creator(client)
    studio = auth_header(creator)
    await client.patch("/v1/hire-settings", json={"max_active_hires": 1}, headers=studio)
    card = await client.put(
        "/v1/rate-card", json={"published": True, "packages": [PACKAGE]}, headers=studio
    )
    package = card.json()["packages"][0]["id"]
    rush = {"creator_handle": creator["handle"], "package_id": package, "rush": True}
    first = await client.post(
        "/v1/hires", json={**rush, "instructions": "Eid look"}, headers=shop_h
    )
    assert first.status_code == 201, first.text
    first_hire = first.json()
    assert (first_hire["source"], first_hire["terms"]["price_paisa"]) == ("RATE_CARD", 350_000)
    accepted = await client.post(f"/v1/hires/{first_hire['id']}/accept", json={}, headers=studio)
    assert accepted.json()["state"] == "ACCEPTED"
    busy = await client.post("/v1/hires", json=await _offer_body(creator), headers=shop_h)
    assert busy.json()["details"]["reason"] == "capacity"

    await client.patch("/v1/hire-settings", json={"max_active_hires": 3}, headers=studio)
    second = (
        await client.post("/v1/hires", json=await _offer_body(creator), headers=shop_h)
    ).json()
    no = await client.post(f"/v1/hires/{second['id']}/decline", json={}, headers=studio)
    assert no.json()["state"] == "DECLINED"
    third = (await client.post("/v1/hires", json=await _offer_body(creator), headers=shop_h)).json()
    await _deliver(shop)
    assert "HIRE_OFFERED" in await _notices(_id(creator))
    assert "HIRE_DECLINED" in await _notices(_id(shop))

    async with system_session("test: hires sla") as db:
        counts = await HireService(db, settings).run_due(now=utc_now() + timedelta(hours=49))
    assert counts["offers_expired"] >= 1 and counts["unpaid_expired"] >= 1
    for hire_id, event in ((third["id"], "OFFER_EXPIRED"), (first_hire["id"], "FUNDING_EXPIRED")):
        row = (await client.get(f"/v1/hires/{hire_id}", headers=shop_h)).json()
        assert (row["state"], row["timeline"][-1]["event"]) == ("EXPIRED", event)

    fourth = (
        await client.post("/v1/hires", json=await _offer_body(creator), headers=shop_h)
    ).json()
    await client.post(f"/v1/hires/{fourth['id']}/accept", json={}, headers=studio)
    await _deposit(client, shop, 440_000)
    funded = await client.post(f"/v1/hires/{fourth['id']}/fund", headers=shop_h)
    assert funded.json()["state"] == "FUNDED", funded.text
    soon = utc_now() + timedelta(hours=3)
    await _system(
        sa.update(Hire).where(Hire.id == uuid.UUID(fourth["id"])).values(draft_due_at=soon)
    )
    async with system_session("test: hires sla") as db:
        await HireService(db, settings).run_due()
        await HireService(db, settings).run_due()  # once only
    events = (await client.get(f"/v1/hires/{fourth['id']}", headers=studio)).json()["timeline"]
    assert [e["event"] for e in events].count("DRAFT_DUE") == 1


@pytest.mark.usefixtures("escrow_on")
async def test_campaign_phases_follow_the_intake_and_the_hires(
    client: AsyncClient,
) -> None:
    shop = await _seller(client)
    await grant_plan(str(shop["tenant_id"]), "starter")  # two live campaigns
    shop_h = auth_header(shop)
    hiring, quiet = await open_campaign(client, shop), await open_campaign(client, shop)
    a, b = await ready_creator(client, "Asha"), await ready_creator(client, "Bina")
    c = await ready_creator(client, "Chaya")
    bid_a = (await submit(client, a, hiring)).json()
    bid_b = (await submit(client, b, hiring, price=250_000)).json()
    bid_c = (await submit(client, c, quiet)).json()
    countered = await client.post(
        f"/v1/hire/bids/{bid_b['id']}/counter",
        json={"terms": {"model": "FLAT", "price_paisa": 200_000}},
        headers=shop_h,
    )
    assert countered.status_code == 200, countered.text
    hire = (
        await client.post(f"/v1/hire/bids/{bid_a['id']}/accept", json={}, headers=shop_h)
    ).json()
    await _deposit(client, shop, 330_000)
    await client.post(f"/v1/hires/{hire['id']}/fund", headers=shop_h)

    async def states() -> tuple[str, str, str, str]:
        one = await client.get(f"/v1/hire/campaigns/{hiring['id']}", headers=shop_h)
        two = await client.get(f"/v1/hire/campaigns/{quiet['id']}", headers=shop_h)
        mine_b = await client.get("/v1/opportunities/bids/mine", headers=auth_header(b))
        mine_c = await client.get("/v1/opportunities/bids/mine", headers=auth_header(c))
        return (
            one.json()["state"],
            two.json()["state"],
            mine_b.json()["items"][0]["state"],
            mine_c.json()["items"][0]["state"],
        )

    assert await states() == ("OPEN", "OPEN", "COUNTERED", "SUBMITTED")
    async with system_session("test: campaigns due") as db:
        await campaigns_due(db, now=utc_now() + timedelta(days=8))
    assert await states() == ("RUNNING", "REVIEWING", "SHORTLISTED", "SUBMITTED")
    async with system_session("test: campaigns due") as db:
        await campaigns_due(db, now=utc_now() + timedelta(days=15))
    assert await states() == ("RUNNING", "CLOSED", "EXPIRED", "EXPIRED")
    await _deliver(shop)
    assert {"BID_COUNTERED", "BID_CLOSED"} <= set(await _notices(_id(b)))
    assert "BID_COUNTER_EXPIRED" in await _notices(_id(shop))
    assert bid_c["state"] == "SUBMITTED"


@pytest.mark.usefixtures("escrow_on")
async def test_a_hires_code_and_link_count_its_orders(client: AsyncClient, settings: Any) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    shop_h = auth_header(shop)
    hire = (await client.post("/v1/hires", json=await _offer_body(creator), headers=shop_h)).json()
    await client.post(f"/v1/hires/{hire['id']}/accept", json={}, headers=auth_header(creator))
    await _deposit(client, shop, 440_000)
    funded = (await client.post(f"/v1/hires/{hire['id']}/fund", headers=shop_h)).json()
    code, link = funded["promo_code"], funded["link_code"]

    check = await client.post("/v1/market/codes/check", json={"code": code}, headers=shop_h)
    assert check.json()["valid"] and check.json()["hire_id"] == hire["id"], check.text
    assert check.json()["discount_paisa"] == 0
    product = await create_product(client, shop, name="Cotton Panjabi", price_paisa=100_000)
    order = await client.post(
        "/v1/orders",
        json={
            "phone": "01700000081",
            "customer_name": "Karim",
            "address": "House 3, Road 4, Mirpur, Dhaka",
            "district": "Dhaka",
            "items": [{"product_id": product["id"], "quantity": 2, "unit_price_paisa": 100_000}],
            "creator_code": code.lower(),
        },
        headers=shop_h,
    )
    assert order.status_code == 201, order.text
    async with system_session("test: hire orders") as db:
        row = await db.scalar(
            sa.select(HireOrder).where(HireOrder.hire_id == uuid.UUID(hire["id"]))
        )
    assert row is not None and (row.method, row.item_revenue_paisa) == ("CODE", 200_000)

    async def go() -> Any:
        async with system_session("market.link_resolve") as db:
            return await resolve_go(
                db,
                settings,
                code=link,
                address="203.0.113.9",
                user_agent="Mozilla/5.0 Chrome/120",
                referrer=None,
                vid=None,
            )

    first = await go()
    assert (first.kind, first.promo_code) == ("FALLBACK", code) and first.click_id is not None
    await client.post(f"/v1/hires/{hire['id']}/cancel", json={}, headers=shop_h)
    after = await go()
    assert after.kind == "FALLBACK" and after.click_id is None
    async with system_session("test: link") as db:
        clicks = await db.scalar(
            sa.select(MarketTrackingLink.clicks_human).where(MarketTrackingLink.code == link)
        )
    assert clicks == 1
    gone = await client.post("/v1/market/codes/check", json={"code": code}, headers=shop_h)
    assert gone.json()["valid"] is False


async def test_a_commission_only_hire_starts_its_own_v5_contract(client: AsyncClient) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    shop_h, studio = auth_header(shop), auth_header(creator)
    deal = await _live(client, shop)
    cpa = {"model": "CPA", "commission": {"basis": "PERCENT", "rate_bps": 1200}}
    body = await _offer_body(creator, format="PINNED_LINK", terms=cpa)
    missing = await client.post("/v1/hires", json=body, headers=shop_h)
    assert missing.json()["details"]["reason"] == "required_for_commission"
    made = await client.post("/v1/hires", json={**body, "listing_id": deal["id"]}, headers=shop_h)
    assert made.status_code == 201, made.text
    assert (made.json()["protection"], made.json()["funding_paisa"]) == ("COMMISSION_ONLY", 0)
    started = (
        await client.post(f"/v1/hires/{made.json()['id']}/accept", json={}, headers=studio)
    ).json()
    assert started["state"] == "CONFIRMED" and started["v5_contract_id"]
    contracts = (await client.get("/v1/market/contracts", headers=studio)).json()["items"]
    (contract,) = [c for c in contracts if c["id"] == started["v5_contract_id"]]
    assert (contract["source"], contract["terms"]["rate_bps"]) == ("HIRE", 1200)
    assert contract["promo_code"]["code"] == started["promo_code"]

    await client.post(f"/v1/hires/{started['id']}/cancel", json={}, headers=studio)
    contracts = (await client.get("/v1/market/contracts", headers=studio)).json()["items"]
    (ended,) = [c for c in contracts if c["id"] == started["v5_contract_id"]]
    assert ended["status"] == "ENDED"


@pytest.mark.usefixtures("escrow_on", "product_events_on")
async def test_an_agreed_hire_is_both_sides_first_hire(client: AsyncClient) -> None:
    """WP-S7: ``first_hire`` counts once a hire is agreed, for the shop and the
    creator, and replaying the events adds nothing."""
    from tests.test_market_growth import _steps

    shop = await _seller(client)
    creator = await ready_creator(client)
    made = await client.post(
        "/v1/hires", json=await _offer_body(creator), headers=auth_header(shop)
    )
    assert made.status_code == 201, made.text
    await _deliver(shop)
    # An offer alone is not a hire.
    assert "first_hire" not in await _steps(shop["tenant_id"])

    accepted = await client.post(
        f"/v1/hires/{made.json()['id']}/accept", json={}, headers=auth_header(creator)
    )
    assert accepted.status_code == 200, accepted.text
    await _deliver(shop)
    await _deliver(shop)
    for tenant in (shop["tenant_id"], creator["tenant_id"]):
        assert "first_hire" in await _steps(tenant), tenant
    async with system_session("test: first_hire once") as db:
        rows = await db.scalar(
            sa.select(sa.func.count())
            .select_from(ProductEvent)
            .where(ProductEvent.name == "first_hire")
            .where(ProductEvent.tenant_id.in_([_id(shop), _id(creator)]))
        )
    assert rows == 2
