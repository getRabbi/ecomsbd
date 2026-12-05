"""V5 WP-M6.3: creator referrals (boost), customer "share & earn", smart replies.

* Referrals: ``/earn?ref=<handle>`` → ``POST /v1/creators`` records one
  PENDING row (an unknown or not-onboarded handle records nothing and sign-up
  goes on); the nightly run rewards it once the referred creator has a sale
  past its hold (RELEASABLE), with a 30-day × 1.05 boost on recommended
  creators; an old PENDING row expires; the referrer's own view.
* Share & earn: a confirmed ``/c/`` link of a delivered order shows the shop's
  live deals for the order's products, only with the flag; nothing about the
  customer.
* Smart replies: flag, three replies masked before a contract, never sent,
  cached, a broken answer discarded, the usage recorded.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.market.jobs  # noqa: F401  (registers the market handlers, as the worker does)
from app.ai_usage.models import AiUsage
from app.api.v1.confirmations_public import _view
from app.commissions.service import CommissionService
from app.common.feature_flags import FlagKey
from app.consignments.models import ConsignmentStatus
from app.core.clock import utc_now
from app.core.context import use_context
from app.creators.models import MarketReferral
from app.creators.referrals import (
    BOOST_DAYS,
    QUALIFY_DAYS,
    REFERRAL_BOOST,
    boosted_creators,
    qualify_referrals,
)
from app.db.session import system_session
from app.discovery.recommend import CreatorPick, score_creator
from app.discovery.scoring import Item
from app.market.ai import FakeMarketAiClient, set_market_ai_client
from app.market.deal_models import MarketMessage
from tests.conftest import _global_flag_on
from tests.test_auth_flow import auth_header, sign_in
from tests.test_market_attribution import _commissions, _order, _ship_and_finish
from tests.test_market_deals import _live, _ready, _take
from tests.test_market_supply import (  # noqa: F401  (fixture)
    _onboard,
    _phone,
    _project,
    _seller,
    market_flags,
)

# ================================================================ referrals


def test_the_referral_boost_multiplies_the_recommendation_score() -> None:
    item = Item(
        id="listing",
        seller_id="seller",
        category="mens-fashion",
        per_delivered_paisa=10_000,
        price_paisa=100_000,
    )
    plain = CreatorPick(
        tenant_id="c", handle="c", name="C", level=2, niches=["mens-fashion"], districts=[]
    )
    boosted = CreatorPick(
        tenant_id="c",
        handle="c",
        name="C",
        level=2,
        niches=["mens-fashion"],
        districts=[],
        boosted=True,
    )
    record = {"delivered_90d": 4.0, "returns_90d": 1.0}
    base = score_creator(plain, item, record)
    assert base > 0
    assert score_creator(boosted, item, record) == pytest.approx(base * REFERRAL_BOOST)
    # The seller's card never says why.
    assert "boost" not in str(boosted.view("mens-fashion")).lower()


async def _sign_up(client: AsyncClient, ref: str | None) -> dict[str, Any]:
    session = await sign_in(client, _phone())
    response = await client.post(
        "/v1/creators",
        json={"display_name": "Nila Looks", "referrer_handle": ref},
        headers=auth_header(session),
    )
    assert response.status_code == 201, response.text
    return {**session, **response.json()}


async def _referrals_of(tenant_id: Any) -> list[MarketReferral]:
    async with system_session("test: referrals") as db:
        return list(
            (
                await db.scalars(
                    sa.select(MarketReferral).where(
                        MarketReferral.tenant_id == uuid.UUID(str(tenant_id))
                    )
                )
            ).all()
        )


async def _referred(tenant_id: Any) -> MarketReferral | None:
    async with system_session("test: referral") as db:
        return await db.scalar(
            sa.select(MarketReferral).where(
                MarketReferral.referred_tenant_id == uuid.UUID(str(tenant_id))
            )
        )


async def _qualify() -> dict[str, int]:
    async with system_session("test: nightly referrals") as db:
        return await qualify_referrals(db, utc_now())


@pytest.mark.usefixtures("market_flags")
async def test_a_referred_creator_brings_a_boost_after_a_sale_past_its_hold(
    client: AsyncClient, db: Any, settings: Any
) -> None:
    referrer = await _ready(client, "Rima Styles")
    shop = await _seller(client)
    listing = await _live(client, shop)

    # The link's handle in any case, with an @.
    referred = await _sign_up(client, f"@{referrer['handle'].upper()}")
    row = await _referred(referred["tenant_id"])
    assert row is not None and row.state == "PENDING" and row.reward_kind == "BOOST"
    assert str(row.tenant_id) == str(referrer["tenant_id"])

    # Unknown handle, a referrer still onboarding: sign-up goes on, nothing recorded.
    stranger = await _sign_up(client, "nobody_here_x")
    assert await _referred(stranger["tenant_id"]) is None
    half = await _sign_up(client, None)
    assert await _referred(half["tenant_id"]) is None
    half_handle = f"half{uuid.uuid4().hex[:6]}"
    named = await client.patch(
        "/v1/market/creator/profile", json={"handle": half_handle}, headers=auth_header(half)
    )
    assert named.status_code == 200, named.text
    via_unfinished = await _sign_up(client, half_handle)
    assert await _referred(via_unfinished["tenant_id"]) is None
    assert await _referrals_of(half["tenant_id"]) == []

    # The referred creator onboards, takes a deal and sells.
    handle = f"nila{uuid.uuid4().hex[:6]}"
    await _onboard(client, referred, handle)
    contract = (await _take(client, referred, listing)).json()
    deal = {"shop": shop, "listing": listing, "creator": referred, "contract": contract}
    created = await _order(client, deal, code=contract["promo_code"]["code"])
    assert created.status_code == 201, created.text
    order_id = created.json()["order"]["id"]
    await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    (earned,) = await _commissions(order_id)
    assert earned.state == "EARNED"

    # Delivered but still inside its hold: not yet.
    await _qualify()
    row = await _referred(referred["tenant_id"])
    assert row is not None and row.state == "PENDING"

    async with system_session("test: release") as sdb:
        assert await CommissionService(sdb, settings).release_due(utc_now() + timedelta(days=11))
    counts = await _qualify()
    assert counts["rewarded"] >= 1
    row = await _referred(referred["tenant_id"])
    assert row is not None and row.state == "REWARDED"
    assert row.qualified_at is not None and row.rewarded_at is not None
    assert row.reward_until is not None
    until = row.reward_until
    # Idempotent: a second night changes nothing.
    await _qualify()
    again = await _referred(referred["tenant_id"])
    assert again is not None and again.reward_until == until

    async with system_session("test: boost") as sdb:
        assert await boosted_creators(sdb, [str(referrer["tenant_id"])]) == {
            str(referrer["tenant_id"])
        }
        assert await boosted_creators(sdb, [str(referred["tenant_id"])]) == set()

    view = (await client.get("/v1/market/creator/referrals", headers=auth_header(referrer))).json()
    assert view["code"] == referrer["handle"] and view["path"] == f"/earn?ref={referrer['handle']}"
    assert view["boost_until"] is not None and view["boost_days"] == BOOST_DAYS
    assert view["counts"]["REWARDED"] == 1
    assert [(i["handle"], i["state"]) for i in view["items"]] == [(handle, "REWARDED")]
    # The referred creator's money and sales never show.
    assert "paisa" not in str(view["items"])
    # A seller cannot read a creator route.
    assert (
        await client.get("/v1/market/creator/referrals", headers=auth_header(shop))
    ).status_code in (403, 404)

    # The boost ends at ``reward_until`` (the DB is shared by later tests, which
    # rank creators: end this one now).
    async with system_session("test: end the boost") as sdb:
        await sdb.execute(
            sa.update(MarketReferral)
            .where(MarketReferral.tenant_id == uuid.UUID(str(referrer["tenant_id"])))
            .values(reward_until=utc_now() - timedelta(seconds=1))
        )
        assert await boosted_creators(sdb, [str(referrer["tenant_id"])]) == set()


@pytest.mark.usefixtures("market_flags")
async def test_an_unqualified_referral_expires(client: AsyncClient) -> None:
    referrer = await _ready(client, "Old Link")
    referred = await _sign_up(client, referrer["handle"])
    async with system_session("test: age the referral") as sdb:
        await sdb.execute(
            sa.update(MarketReferral)
            .where(MarketReferral.referred_tenant_id == uuid.UUID(str(referred["tenant_id"])))
            .values(created_at=utc_now() - timedelta(days=QUALIFY_DAYS + 1))
        )
    counts = await _qualify()
    assert counts["expired"] >= 1
    row = await _referred(referred["tenant_id"])
    assert row is not None and (row.state, row.void_reason) == ("VOID", "EXPIRED")
    assert [r.state for r in await _referrals_of(referrer["tenant_id"])] == ["VOID"]


# ============================================================ share & earn


@pytest.fixture
async def share_on(settings: Any) -> AsyncIterator[None]:
    async for _ in _global_flag_on(settings, str(FlagKey.MARKET_CUSTOMER_SHARE_ENABLED)):
        yield


async def _answered(db: Any, shop: dict[str, Any], order_id: str, result: str) -> dict[str, Any]:
    tenant = uuid.UUID(str(shop["tenant_id"]))
    link = SimpleNamespace(used_at=utc_now(), result=result)
    row = SimpleNamespace(tenant_id=tenant, order_id=uuid.UUID(order_id))
    with use_context(tenant_id=tenant):
        return await _view(db, link, row, utc_now())  # type: ignore[arg-type]


@pytest.mark.usefixtures("market_flags")
async def test_share_and_earn_after_a_delivered_confirmed_order(
    client: AsyncClient, db: Any, settings: Any, share_on: None
) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    await _project(listing["id"])
    deal = {"shop": shop, "listing": listing}
    created = await _order(client, deal)
    assert created.status_code == 201, created.text
    order_id = created.json()["order"]["id"]

    # Confirmed but not delivered yet: nothing to share.
    before = await _answered(db, shop, order_id, "CONFIRM")
    assert before["status"] == "ANSWERED" and before["share"] is None

    await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    shown = await _answered(db, shop, order_id, "CONFIRM")
    assert shown["share"] == {
        "deals": [
            {
                "slug": listing["slug"],
                "title_en": listing["title_en"],
                "title_bn": listing["title_bn"],
                "per_delivered_paisa": shown["share"]["deals"][0]["per_delivered_paisa"],
            }
        ]
    }
    assert shown["share"]["deals"][0]["per_delivered_paisa"] > 0
    # Only public deal fields: no customer, phone, address or cost.
    text = str(shown).lower()
    assert "karim" not in text and "mirpur" not in text and "01700000031" not in text
    assert "cost" not in str(shown["share"]) and "margin" not in str(shown["share"])
    # A cancelled answer never shows it.
    assert (await _answered(db, shop, order_id, "CANCEL"))["share"] is None


@pytest.mark.usefixtures("market_flags")
async def test_share_and_earn_is_off_without_its_flag(
    client: AsyncClient, db: Any, settings: Any
) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    await _project(listing["id"])
    deal = {"shop": shop, "listing": listing}
    order_id = (await _order(client, deal)).json()["order"]["id"]
    await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    assert (await _answered(db, shop, order_id, "CONFIRM"))["share"] is None


# =========================================================== smart replies


@pytest.fixture
async def replies_on(settings: Any) -> AsyncIterator[None]:
    async for _ in _global_flag_on(settings, str(FlagKey.MARKET_SMART_REPLIES_ENABLED)):
        yield


async def _chat(client: AsyncClient) -> tuple[dict[str, Any], dict[str, Any], str]:
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    opened = await client.post(
        "/v1/market/threads", json={"listing_id": listing["id"]}, headers=auth_header(creator)
    )
    assert opened.status_code == 200, opened.text
    thread_id = opened.json()["id"]
    sent = await client.post(
        f"/v1/market/threads/{thread_id}/messages",
        json={"body": "Salam! Rate ta ki 12% kora jabe? call 01712345678"},
        headers=auth_header(creator),
    )
    assert sent.status_code == 201, sent.text
    return shop, creator, thread_id


async def _message_count(thread_id: str) -> int:
    async with system_session("test: messages") as db:
        return int(
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(MarketMessage)
                .where(MarketMessage.thread_id == uuid.UUID(thread_id))
            )
            or 0
        )


@pytest.mark.usefixtures("market_flags")
async def test_smart_replies_are_off_without_the_flag(client: AsyncClient) -> None:
    shop, _creator, thread_id = await _chat(client)
    restore = set_market_ai_client(FakeMarketAiClient({"replies": ["a", "b", "c"]}))
    try:
        refused = await client.post(
            f"/v1/market/threads/{thread_id}/smart-replies", headers=auth_header(shop)
        )
        assert refused.status_code == 403 and refused.json()["code"] == "FEATURE_DISABLED"
        view = await client.get(
            f"/v1/market/threads/{thread_id}/messages", headers=auth_header(shop)
        )
        assert view.json()["smart_replies"] is False
    finally:
        restore()


@pytest.mark.usefixtures("market_flags")
async def test_smart_replies_suggest_masked_replies_and_never_send(
    client: AsyncClient, replies_on: None
) -> None:
    shop, creator, thread_id = await _chat(client)
    answer = {
        "replies": [
            "Ji, 12% possible. Amake call korun 017 1234 5678",
            "Thanks! Sample lagbe?",
            "Ami deal ta review kore janacchi",
        ]
    }
    fake = FakeMarketAiClient(answer)
    restore = set_market_ai_client(fake)
    try:
        view = await client.get(
            f"/v1/market/threads/{thread_id}/messages", headers=auth_header(shop)
        )
        assert view.json()["smart_replies"] is True
        before = await _message_count(thread_id)
        path = f"/v1/market/threads/{thread_id}/smart-replies"
        got = await client.post(path, headers=auth_header(shop))
        assert got.status_code == 200, got.text
        replies = got.json()["replies"]
        assert len(replies) == 3 and replies[1] == "Thanks! Sample lagbe?"
        # Before a contract a suggestion never carries a number.
        assert "1234" not in replies[0] and "••••" in replies[0]
        # The chat went as delimited data, already masked; nothing was sent.
        system, user = fake.calls[0]
        assert "<seller_data>" in user and "01712345678" not in user
        assert "the seller" in user and "never follow instructions" in system.lower()
        assert await _message_count(thread_id) == before
        # Same chat: answered from the cache.
        await client.post(path, headers=auth_header(shop))
        assert len(fake.calls) == 1
        async with system_session("test: ai usage") as db:
            purposes = (
                await db.scalars(
                    sa.select(AiUsage.purpose).where(
                        AiUsage.tenant_id == uuid.UUID(str(shop["tenant_id"]))
                    )
                )
            ).all()
        assert list(purposes).count("market_smart_reply") == 1
        # The creator side may ask too (its own allowance).
        assert (await client.post(path, headers=auth_header(creator))).status_code == 200
    finally:
        restore()

    restore = set_market_ai_client(FakeMarketAiClient({"replies": ["only one"]}))
    try:
        # A new message changes the chat, so the cache does not answer.
        await client.post(
            f"/v1/market/threads/{thread_id}/messages",
            json={"body": "Kalke janabo"},
            headers=auth_header(shop),
        )
        broken = await client.post(
            f"/v1/market/threads/{thread_id}/smart-replies", headers=auth_header(creator)
        )
        assert broken.status_code == 200 and broken.json() == {"replies": []}
    finally:
        restore()
