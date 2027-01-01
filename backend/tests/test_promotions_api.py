"""Fees program P4 over HTTP: a welcome offer on a real sponsored post, and the console."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

from app.core.clock import utc_now
from app.core.config import get_settings
from app.db.session import system_session
from app.market.sponsor_models import MarketSponsorship
from app.promotions.models import (
    Promotion,
    PromotionPhone,
    PromotionRedemption,
    PromotionStatus,
    RedemptionState,
)
from tests.conftest_commerce import signed_in_shop
from tests.test_admin import admin_client, admin_header  # noqa: F401  (fixture)
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _deal
from tests.test_market_deals import _ready
from tests.test_market_money import escrow_on  # noqa: F401  (fixture)
from tests.test_market_sponsored import _act, _balances, _deposit, _invariants_ok, _offer, _thread
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)
from tests.test_promotions import promo_body, some_phone

WELCOME = uuid.UUID("00000000-0000-0000-0000-0000000c0001")


@pytest.fixture
async def welcome_on(settings: Any, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[uuid.UUID]:
    """The seeded welcome offer, switched on as an admin would."""
    monkeypatch.setattr(get_settings(), "promo_phone_pepper", SecretStr("q" * 40))
    async with system_session("test: welcome on") as db:
        row = await db.get_one(Promotion, WELCOME)
        assert row.status == PromotionStatus.DRAFT  # decision D2
        row.status, row.activated_at = PromotionStatus.ACTIVE, utc_now()
    yield WELCOME
    async with system_session("test cleanup: welcome off") as db:
        row = await db.get_one(Promotion, WELCOME)
        row.status, row.activated_at = PromotionStatus.DRAFT, None


async def prove_phone(client: AsyncClient, shop: dict[str, Any]) -> str:
    phone, head = some_phone(), auth_header(shop)
    sent = await client.post("/v1/promotions/phone/start", json={"phone": phone}, headers=head)
    assert sent.status_code == 200, sent.text
    body = {"challenge_id": sent.json()["challenge_id"], "code": sent.json()["debug_code"]}
    wrong = {**body, "code": "000000" if body["code"] != "000000" else "111111"}
    refused = await client.post("/v1/promotions/phone/verify", json=wrong, headers=head)
    assert refused.json()["details"]["attempts_left"] == 4
    done = await client.post("/v1/promotions/phone/verify", json=body, headers=head)
    assert done.status_code == 200 and done.json()["phone"]["last2"] == phone[-2:], done.text
    return phone


@pytest.mark.usefixtures("market_flags", "escrow_on")
async def test_a_new_shops_first_sponsored_post_costs_no_fee(
    client: AsyncClient, welcome_on: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    deal = await _deal(client)
    shop, head = deal["shop"], auth_header(deal["shop"])
    creator = await _ready(client, "Welcome Creator")
    tenant = uuid.UUID(str(shop["tenant_id"]))
    quote = "/v1/promotions/quote?type=SPONSOR&amount=200000"
    locked = (await client.get(quote, headers=head)).json()
    assert (locked["fee_paisa"], locked["locked"]["type"]) == (20_000, "WELCOME_DEAL")
    # While no phone can be proved, the offer is not shown.
    with monkeypatch.context() as no_pepper:
        no_pepper.setattr(get_settings(), "promo_phone_pepper", None)
        assert (await client.get(quote, headers=head)).json()["locked"] is None
        assert (await client.get("/v1/promotions/mine", headers=head)).json()["items"] == []
    phone = await prove_phone(client, shop)
    async with system_session("test: no number is kept") as db:
        row = await db.scalar(sa.select(PromotionPhone).where(PromotionPhone.tenant_id == tenant))
        assert row is not None and phone[1:] not in str(vars(row))
    seen = (await client.get(quote, headers=head)).json()
    assert (seen["discount_paisa"], seen["fee_paisa"], seen["locked"]) == (20_000, 0, None)
    assert seen["promotion"]["id"] == str(welcome_on)

    await _deposit(client, shop, 500_000)
    thread = await _thread(client, shop, deal["listing"], creator)

    async def used() -> tuple[str, int]:
        async with system_session("test: the use") as db:
            rows = await db.scalars(
                sa.select(PromotionRedemption)
                .where(PromotionRedemption.tenant_id == tenant)
                .order_by(PromotionRedemption.created_at.desc())
            )
            row = rows.first()
            assert row is not None
            return row.state, row.consumed_paisa

    # Called off first: the offer is free for the next one.
    off = (await _offer(client, shop, thread, 200_000)).json()["sponsorship"]
    assert (off["platform_fee_paisa"], off["fee_discount_paisa"]) == (0, 20_000)
    assert (await _balances(tenant))["SELLER_RESERVE"] == 200_000
    declined = await _act(client, creator, off["id"], "decline")
    assert declined.status_code == 200, declined.text
    assert await used() == ("RELEASED", 0)

    made = (await _offer(client, shop, thread, 200_000)).json()["sponsorship"]
    assert made["platform_fee_paisa"] == 0 and made["promotion_id"] == str(welcome_on)
    # A use an admin still checks is named, so the deal can say "under review".
    for state, waiting in ((RedemptionState.HELD, [made["id"]]), (RedemptionState.RESERVED, [])):
        async with system_session("test: the use waits") as db:
            await db.execute(
                sa.update(PromotionRedemption)
                .where(PromotionRedemption.deal_id == uuid.UUID(made["id"]))
                .values(state=state)
            )
        held = (await client.get("/v1/promotions/mine", headers=head)).json()["held"]
        assert held == waiting
    assert (await _act(client, creator, made["id"], "accept")).status_code == 200
    posted = await _act(
        client, creator, made["id"], "post", platform="FACEBOOK_PAGE", url="facebook.com/r/posts/9"
    )
    assert posted.status_code == 200, posted.text
    approved = await _act(client, shop, made["id"], "approve")
    assert approved.status_code == 200, approved.text
    assert await used() == ("CONSUMED", 20_000)
    assert (await _balances(tenant))["SELLER_WALLET"] == 300_000
    await _invariants_ok()
    mine = (await client.get("/v1/promotions/mine", headers=head)).json()
    assert mine["saved_paisa"] == 20_000 and mine["items"] == []
    # The second deal pays the fee.
    again = (await client.get(quote, headers=head)).json()
    assert (again["fee_paisa"], again["promotion"], again["locked"]) == (20_000, None, None)
    async with system_session("test: what the deal keeps") as db:
        kept = await db.get_one(MarketSponsorship, uuid.UUID(made["id"]))
        assert (kept.platform_fee_paisa, kept.fee_discount_paisa) == (0, 20_000)


async def test_the_site_shows_only_advertised_offers_that_run(welcome_on: uuid.UUID) -> None:
    from app.site import config as site

    async with system_session("test: site config") as db:
        offers = (await site.build_site_config(db, get_settings()))["offers"]
    assert [offer["id"] for offer in offers] == [str(welcome_on)]
    assert offers[0]["name_bn"] and offers[0]["rule_en"] and offers[0]["ends_at"]
    # Who can use it is said where it is advertised.
    assert offers[0]["needs_phone"] is True


async def test_the_admin_writes_starts_and_ends_a_promotion(
    client: AsyncClient,
    admin_client: Any,  # noqa: F811
    unique_phone: str,
) -> None:
    head, base = admin_header(), "/v1/admin/promotions"
    body = promo_body("COUPON").model_dump(mode="json")
    guess = await client.post(f"{base}/simulate", json=body, headers=head)
    assert guess.status_code == 200 and guess.json()["cost_per_use_paisa"] <= 50_000
    made = await client.post(base, json=body, headers=head)
    assert made.status_code == 201, made.text
    path = f"{base}/{made.json()['id']}"
    assert (await client.post(f"{path}/activate", headers=head)).status_code == 409
    bulk = await client.post(f"{path}/codes/bulk", json={"count": 3, "channel": "=x"}, headers=head)
    assert bulk.status_code == 201 and len(bulk.json()["items"]) == 3
    sheet = await client.get(f"{path}/codes?format=csv", headers=head)
    assert sheet.headers["content-type"].startswith("text/csv") and "'=x" in sheet.text
    started = await client.post(f"{path}/activate", headers=head)
    assert started.status_code == 200 and started.json()["status"] == "ACTIVE"
    benefit = {"kind": "FEE_SET_BPS", "bps": 100, "cap_paisa": 50_000}
    refused = await client.put(path, json={**body, "benefit": benefit}, headers=head)
    assert refused.status_code == 409 and refused.json()["details"]["reason"] == "locked_fields"
    more = await client.put(path, json={**body, "budget_paisa": 2_000_000}, headers=head)
    assert more.status_code == 200 and more.json()["budget_paisa"] == 2_000_000

    shop = await signed_in_shop(client, unique_phone)
    code = bulk.json()["items"][0]["code"]
    context = {"place": "DEAL", "deal_type": "HIRE", "amount_paisa": 100_000}
    used = await client.post(
        "/v1/promotions/code/apply",
        json={"code": code.lower(), "context": context},
        headers=auth_header(shop),
    )
    assert used.status_code == 200 and used.json()["saved_paisa"] == 10_000, used.text
    mine = (await client.get("/v1/promotions/mine", headers=auth_header(shop))).json()["items"]
    assert [(i["from"], i["uses_left"]) for i in mine] == [("CODE", 1)]
    found = (await client.get(f"{base}/coupons?q={code[:5].lower()}", headers=head)).json()["items"]
    assert code in [c["code"] for c in found] and found[0]["promotion_name"] == "Test offer"
    of_code = f"{path}/redemptions?code_id={bulk.json()['items'][0]['id']}"
    assert (await client.get(of_code, headers=head)).json() == {"items": []}
    detail = (await client.get(path, headers=head)).json()
    assert detail["stats"]["uses"] == 0 and detail["economics"]["worst_case_paisa"] > 0
    assert (await client.get(f"{base}/review", headers=head)).status_code == 200
    assert (await client.post(f"{path}/end", headers=head)).json()["status"] == "ENDED"
    assert (await client.get(base)).status_code in (401, 403, 404)

    gift = {"units": 25, "reason": "sorry for the outage", "idempotency_key": uuid.uuid4().hex}
    grant = f"/v1/admin/sms/credits/{shop['tenant_id']}/packs"
    made_now = [(await client.post(grant, json=gift, headers=head)).json() for _ in range(2)]
    assert [g["created"] for g in made_now] == [True, False]
