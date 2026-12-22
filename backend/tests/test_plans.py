"""Plans, Free 15 % and SMS/call credits (PLANS_PROMPT.md Q1).

What must hold:

*   the book's plan rules: Free costs nothing, a dearer plan never has a higher fee or fewer
    benefits, a year is at most twelve months, the top-level fee is Free's;
*   the two versions: plans and cheaper packs now, Free 15 % only with 7 days' notice, on the
    D1 date or the next 1st that is far enough;
*   a deal's fee follows the shop's plan; a commission order pays the lower of its stored rate
    and today's plan rate; the welcome offer still beats every plan;
*   credits are spent plan, ad bonus, grants, bought; 20 % and 0 warn once a month; a
    campaign out of SMS pauses and goes on after a top-up; an admin grant is in the ledger;
*   the trial is once per person and a big trial deal is flagged; a web plan has 3 days of
    grace, then Free; Play maps its four products to plans;
*   the old endpoints keep their shape.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr
from pydantic import ValidationError as BodyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.plans import flag_trial_deal, plans_hourly, start_trial, trial_state
from app.billing.providers.google_play import GooglePlayBillingProvider
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import utc_now
from app.core.config import get_settings
from app.core.errors import ValidationError
from app.credits import balance, packs, sms
from app.credits.models import PackSource
from app.db.session import system_session
from app.entitlements.catalog import Entitlement, PlanCode, plan_catalog
from app.entitlements.models import Subscription
from app.fees import rates as fee_rates
from app.fees.quote import DealType
from app.messaging.campaigns import NO_CREDIT, pause_for_credit
from app.messaging.models import Campaign
from app.pricing import service as pricing
from app.pricing.models import PricingVersion
from app.pricing.plans_release import change_date, first_of_month_on_or_after, publish_plans
from app.pricing.schema import PackKind, PriceBody, changes
from app.pricing.seed import V1_EFFECTIVE_FROM, V2_BODY, V2_ID, plans_later, plans_now
from app.pricing.service import PricingService
from app.promotions.engine import Deal
from app.promotions.models import LedgerKind, PromotionLedger, PromotionType
from app.promotions.offers import OfferService
from app.voice.credits import VoiceCredits
from tests.conftest_billing import FakePlayApi, billing_settings, play_response
from tests.conftest_commerce import signed_in_shop
from tests.test_admin import admin_client, admin_header  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_entitlements import _tenant
from tests.test_manual_payments import payments_on  # noqa: F401
from tests.test_pricing import clean_book  # noqa: F401
from tests.test_promotions import _person, _running, some_phone

NOW_BODY = plans_now(V2_BODY)
LATER_BODY = plans_later(NOW_BODY)


@pytest.fixture(autouse=True)
def _pepper(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "promo_phone_pepper", SecretStr("q" * 40))


def plans_book(
    monkeypatch: pytest.MonkeyPatch, *, body: dict[str, Any] | None = None, **benefits: Any
) -> PriceBody:
    """For one test the book in force has plans (Free 15 %, metered unless said)."""
    raw = dict(body or LATER_BODY)
    if benefits:
        raw["benefits"] = {**raw["benefits"], **benefits}
        free = next(p for p in raw["plans"] if p["code"] == "free")
        raw["plans"] = [
            {**p, **{k: v for k, v in benefits.items() if k != "metered"}} if p is free else p
            for p in raw["plans"]
        ]
    parsed = PriceBody.model_validate(raw)
    version = pricing.Version(V2_ID, 2, V1_EFFECTIVE_FROM, parsed)
    monkeypatch.setattr(pricing, "_cache", (time.monotonic() + 1e6, (version,)))
    return parsed


async def _on_plan(
    db: AsyncSession, shop: uuid.UUID, plan: str, *, status: str = "ACTIVE", days: int = 30
) -> Subscription:
    row = Subscription(
        tenant_id=shop,
        plan_code=plan,
        status=status,
        source="manual_admin",
        current_period_start=utc_now(),
        current_period_end=utc_now() + timedelta(days=days),
    )
    db.add(row)
    await db.flush()
    return row


# ================================================================ the book ===


def _with_plan(code: str, **changes_: Any) -> dict[str, Any]:
    return {
        **NOW_BODY,
        "plans": [{**p, **changes_} if p["code"] == code else p for p in NOW_BODY["plans"]],
    }


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        (_with_plan("free", price_monthly_paisa=100), "free plan costs nothing"),
        (_with_plan("pro", seller_fee_bps=800), "higher fee"),
        (_with_plan("pro", sms_segments=10), "fewer sms_segments"),
        (_with_plan("starter", price_yearly_paisa=12 * 49_900 + 1), "at most 12 times"),
        ({**NOW_BODY, "seller_fee_bps": 1200}, "free plan's fee"),
        (_with_plan("pro", price_monthly_paisa=49_900, price_yearly_paisa=499_000), "same price"),
    ],
)
def test_the_plan_rules(raw: dict[str, Any], problem: str) -> None:
    with pytest.raises(BodyError) as caught:
        PriceBody.model_validate(raw)
    assert problem in str(caught.value)


def test_the_numbers_of_part_1() -> None:
    now, later = PriceBody.model_validate(NOW_BODY), PriceBody.model_validate(LATER_BODY)
    fees = {p.code: p.seller_fee_bps for p in later.all_plans()}
    assert fees == {"free": 1500, "starter": 700, "pro": 500}
    assert now.plan_terms("free").seller_fee_bps == 1000
    growth = later.plan_terms("starter")
    assert (growth.name_en, growth.price_monthly_paisa, growth.price_yearly_paisa) == (
        "Growth",
        49_900,
        499_000,
    )
    assert (growth.sms_segments, growth.auto_calls, growth.trial_days) == (200, 50, 7)
    prices = {p.code: p.price_paisa for p in now.packs}
    assert (prices["SMS_1000"], prices["CALLS_500"], prices["SMS_200"]) == (45_000, 45_000, 10_000)
    # Plans now are better for everyone; Free 15 % and metering are worse.
    assert not [c.key for c in changes(PriceBody.model_validate(V2_BODY), now) if c.worse]
    assert [c.key for c in changes(now, later) if c.worse] == ["seller_fee_bps", "benefits.metered"]
    # A dearer plan, a higher plan fee, fewer benefits, a dearer pack: each needs notice.
    for raw, key in (
        (_with_plan("starter", price_monthly_paisa=59_900), "plans.starter.price_monthly_paisa"),
        (_with_plan("pro", seller_fee_bps=600), "plans.pro.seller_fee_bps"),
        (_with_plan("pro", auto_calls=150), "plans.pro.auto_calls"),
        (_with_plan("starter", on_sale=False), "plans.starter.on_sale"),
    ):
        assert [c.key for c in changes(now, PriceBody.model_validate(raw)) if c.worse] == [key]


def test_the_change_date_follows_the_seven_day_rule() -> None:
    d1 = datetime(2026, 12, 31, 18, tzinfo=UTC)  # 1 January 00:00 in Dhaka
    assert first_of_month_on_or_after(datetime(2026, 12, 25, tzinfo=UTC)) == d1
    assert change_date(d1, datetime(2026, 12, 22, tzinfo=UTC), 7) == d1
    # Under 7 days before D1: both move to the next 1st that is far enough.
    late = change_date(d1, datetime(2026, 12, 26, tzinfo=UTC), 7)
    assert late == datetime(2027, 1, 31, 18, tzinfo=UTC)
    assert change_date(None, datetime(2027, 1, 3, tzinfo=UTC), 7) == late


@pytest.mark.usefixtures("clean_book")
async def test_two_versions_and_free_15_only_with_notice(settings: Any) -> None:
    async with system_session("test: D1 waits") as db:
        service = PricingService(db, settings, actor="Tester")
        d1 = first_of_month_on_or_after(utc_now() + timedelta(days=7, minutes=5))
        await service.create_draft(
            {**V2_BODY, "benefits": {**V2_BODY["benefits"], "metered": True}}
        )
        waiting = await service.publish(effective_from=d1, reason="D1")
        # Free 15 % under 7 days is refused.
        await service.create_draft(LATER_BODY)
        with pytest.raises(ValidationError) as caught:
            await service.publish(
                effective_from=utc_now() + timedelta(days=6),
                reason="too soon",
                replace_scheduled=True,
            )
        assert caught.value.details["reason"] == "notice"
        await db.delete(await service.draft())
        await db.flush()

    async with system_session("test: plans") as db:
        now_row, later_row = await publish_plans(db, settings, actor="Tester")
        assert (now_row.state, later_row.state) == ("ACTIVE", "SCHEDULED")
        assert later_row.effective_from == d1
        retired = await db.get(PricingVersion, waiting.id)
        assert retired is not None and retired.effective_from is None
    async with system_session("test: read") as db:
        here = await pricing.active(db)
        assert here.body.seller_fee_bps == 1000 and here.body.plan_terms("starter").on_sale
        later = await pricing.upcoming(db)
        assert later is not None and later.body.seller_fee_bps == 1500
        assert later.body.benefits.metered


# ================================================================== fees ===


async def test_the_fee_follows_the_plan_and_a_commission_takes_the_lower(
    system_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    plans_book(monkeypatch)
    db = system_db
    shop = await _tenant(db, "Plan Fee Shop")
    assert await fee_rates.seller_fee_bps(db, shop, None, DealType.SPONSOR) == 1500
    sub = await _on_plan(db, shop, "starter")
    rates = await fee_rates.current(db, shop)
    assert (rates.seller_fee_bps, rates.plan_code) == (700, "starter")
    assert (await fee_rates.current(db)).seller_fee_bps == 1500  # a public quote
    # An open contract made at 10 % is lowered by the upgrade...
    assert (
        await fee_rates.seller_fee_bps(db, shop, None, DealType.COMMISSION, stored_bps=1000) == 700
    )
    # ...a sponsored post or a hire keeps what it stored.
    assert await fee_rates.seller_fee_bps(db, shop, None, DealType.HIRE, stored_bps=1000) == 1000
    # Downgrade: a contract made on Growth keeps 7 %.
    sub.status = "EXPIRED"
    await db.flush()
    fresh = await _tenant(db, "Plan Fee Shop 2")
    await _on_plan(db, fresh, "pro")
    assert (
        await fee_rates.seller_fee_bps(db, fresh, None, DealType.COMMISSION, stored_bps=1500) == 500
    )
    assert (
        await fee_rates.seller_fee_bps(db, shop, None, DealType.COMMISSION, stored_bps=700) == 700
    )
    assert plan_catalog(PriceBody.model_validate(LATER_BODY))[PlanCode.PRO].price_paisa == 149_900


async def test_the_welcome_offer_still_beats_every_plan(
    system_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    plans_book(monkeypatch)
    db = system_db
    shop = await _tenant(db, "Welcome On Growth")
    await _person(db, shop, some_phone())
    await _on_plan(db, shop, "starter")
    await _running(db)
    quoted = await OfferService(db, get_settings()).quote(shop, Deal("HIRE", 200_000))
    assert quoted["seller_fee_bps"] == 700
    assert (quoted["fee_gross_paisa"], quoted["fee_paisa"]) == (14_000, 0)


# =============================================================== credits ===


async def _sms_pack(
    db: AsyncSession, shop: uuid.UUID, units: int, source: PackSource, age: int = 0
):
    at = utc_now() - timedelta(days=age)
    pack, _ = await packs.grant(
        db,
        PackKind.SMS,
        shop,
        units=units,
        source=source,
        grant_key=uuid.uuid4().hex,
        reason="test",
        granted_by="test",
        now=at,
    )
    pack.created_at = at
    await db.flush()
    return pack.id


async def test_plan_then_bonus_then_grants_then_bought_and_the_balance(
    system_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    plans_book(monkeypatch, sms_segments=2, auto_calls=20)
    db = system_db
    shop = await _tenant(db, "Four Sources")
    bought = await _sms_pack(db, shop, 2, PackSource.PAYMENT_SUBMISSION, age=5)
    admin = await _sms_pack(db, shop, 2, PackSource.ADMIN_GRANT)
    bonus = await _sms_pack(db, shop, 2, PackSource.AD_BONUS)
    state = await balance.balance(db, shop, PackKind.SMS, now=utc_now())
    assert (state.plan_left, state.ad_bonus, state.grants, state.bought) == (2, 2, 2, 2)
    assert (state.total_left, state.total_month, state.days_left) == (8, 8, None)

    first = await sms.reserve(db, shop, 2)
    assert first is not None and first.benefit == 2
    second = await sms.reserve(db, shop, 5)
    # The admin's grant goes before an older bought pack.
    assert second is not None and second.packs == ((bonus, 2), (admin, 2), (bought, 1))
    state = await balance.balance(db, shop, PackKind.SMS, now=utc_now())
    assert (state.total_left, state.per_day) == (1, 1.0)
    assert state.days_left == 1


async def test_low_and_empty_warn_once_a_month(
    system_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    plans_book(monkeypatch, sms_segments=10, auto_calls=20)
    db = system_db
    shop = await _tenant(db, "Low Credit Shop")

    async def warned() -> list[int]:
        rows = await db.scalars(
            sa.select(OutboxEvent.payload).where(
                OutboxEvent.topic == str(OutboxTopic.CREDITS_LOW), OutboxEvent.tenant_id == shop
            )
        )
        return sorted(int(p["level"]) for p in rows)

    assert await sms.reserve(db, shop, 7) is not None
    assert await warned() == []
    assert await sms.reserve(db, shop, 1) is not None  # 2 of 10 left: 20 %
    assert await sms.reserve(db, shop, 1) is not None  # still low: no second warning
    assert await warned() == [20]
    assert await sms.reserve(db, shop, 1) is not None  # 0 left
    assert await sms.reserve(db, shop, 1) is None
    assert await warned() == [0, 20]
    # Out of calls: the auto-call goes to the manual queue (None) and warns once.
    plans_book(monkeypatch, sms_segments=10, auto_calls=0)
    calls = VoiceCredits(db)
    assert await calls.reserve(shop, now=utc_now()) is None
    assert await calls.reserve(shop, now=utc_now()) is None
    kinds = await db.scalars(
        sa.select(OutboxEvent.payload).where(
            OutboxEvent.topic == str(OutboxTopic.CREDITS_LOW), OutboxEvent.tenant_id == shop
        )
    )
    assert sorted((p["kind"], p["level"]) for p in kinds) == [("CALLS", 0), ("SMS", 0), ("SMS", 20)]


async def test_a_campaign_out_of_sms_pauses_and_goes_on_after_a_top_up(
    system_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    plans_book(monkeypatch, sms_segments=0, auto_calls=20)
    db = system_db
    shop = await _tenant(db, "Paused Campaign Shop")
    campaign = Campaign(
        tenant_id=shop,
        name="Eid",
        channel="SMS",
        template_key="promo",
        locale="en",
        status="SENDING",
        created_by=uuid.uuid4(),
    )
    db.add(campaign)
    await db.flush()
    await pause_for_credit(db, campaign.id)
    assert (campaign.status, campaign.last_error) == (NO_CREDIT, "NO_SMS_CREDIT")
    # The ad bonus is not a top-up; a bought pack is.
    await _sms_pack(db, shop, 50, PackSource.AD_BONUS)
    await db.refresh(campaign)
    assert campaign.status == NO_CREDIT
    await _sms_pack(db, shop, 200, PackSource.PAYMENT_SUBMISSION)
    await db.refresh(campaign)
    assert (campaign.status, campaign.last_error) == ("SENDING", None)


async def test_every_limit_error_carries_top_up(
    system_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.errors import EntitlementRequiredError
    from app.entitlements.service import EntitlementService

    plans_book(monkeypatch, sms_segments=0, auto_calls=0)
    db = system_db
    shop = await _tenant(db, "Top Up Shop")
    with pytest.raises(EntitlementRequiredError) as caught:
        await EntitlementService(db).consume(shop, Entitlement.SMS_SEGMENTS_MONTHLY)
    details = caught.value.details
    assert details["top_up"] is True
    assert [p["code"] for p in details["packs"]] == ["SMS_200", "SMS_1000"]


@pytest.mark.usefixtures("payments_on")
async def test_an_admin_sms_grant_is_audited_and_in_the_ledger(
    client: AsyncClient,
    unique_phone: str,
) -> None:
    shop = await signed_in_shop(client, unique_phone)
    tenant = shop["tenant_id"]
    body = {"units": 300, "reason": "Sorry for the outage", "idempotency_key": uuid.uuid4().hex}
    got = await client.post(
        f"/v1/admin/sms/credits/{tenant}/packs", json=body, headers=admin_header()
    )
    assert got.status_code == 200, got.text
    again = await client.post(
        f"/v1/admin/sms/credits/{tenant}/packs", json=body, headers=admin_header()
    )
    assert again.json()["created"] is False
    async with system_session("test: ledger") as db:
        rows = list(
            await db.scalars(
                sa.select(PromotionLedger).where(
                    PromotionLedger.tenant_id == uuid.UUID(tenant),
                    PromotionLedger.type == PromotionType.ADMIN_GRANT,
                )
            )
        )
    assert [(r.kind, r.sms_segments, r.amount_paisa) for r in rows] == [
        (LedgerKind.GRANT, 300, 300 * 35)
    ]
    assert rows[0].context["reason"] == "Sorry for the outage"
    from app.common.audit import AuditAction, AuditLog

    async with system_session("test: audit") as db:
        audited = (
            await db.scalars(
                sa.select(AuditLog).where(
                    AuditLog.tenant_id == uuid.UUID(tenant),
                    AuditLog.action == str(AuditAction.ADMIN_SMS_PACK_GRANTED),
                )
            )
        ).all()
    assert len(audited) == 1


# ================================================================= trial ===


async def _trial_promotion(db: AsyncSession) -> None:
    await _running(
        db, "PLAN_TRIAL", benefit={"kind": "PLAN_TRIAL", "plan": "starter"}, per_shop_limit=1
    )


async def test_the_trial_once_per_person_and_its_review_flag(
    system_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    plans_book(monkeypatch)
    db, settings = system_db, get_settings()
    await _trial_promotion(db)
    one, two = await _tenant(db, "Trial One"), await _tenant(db, "Trial Two")
    assert (await trial_state(db, one))["reason"] == "PHONE"
    phone = some_phone()
    await _person(db, one, phone)
    await _person(db, two, phone)
    row = await start_trial(db, settings, one, actor_id=None)
    assert (row.plan_code, row.status) == ("starter", "TRIAL")
    assert row.trial_end is not None and row.trial_end - utc_now() > timedelta(days=6, hours=23)
    assert (await fee_rates.current(db, one)).seller_fee_bps == 700
    # The same person's second shop: no second trial.
    with pytest.raises(ValidationError) as caught:
        await start_trial(db, settings, two, actor_id=None)
    assert caught.value.details["code"] in ("TRIAL_USED", "TRIAL_ON_PLAN")
    assert (await trial_state(db, one))["reason"] == "ON_PLAN"
    # A big deal on the trial is flagged, never refused; a small one is not.
    assert not await flag_trial_deal(db, one, "HIRE", uuid.uuid4(), 5_000_000)
    assert await flag_trial_deal(db, one, "HIRE", uuid.uuid4(), 5_000_001)
    # After 7 days: Free again.
    row.trial_end = utc_now() - timedelta(minutes=1)
    await db.flush()
    assert (await fee_rates.current(db, one)).seller_fee_bps == 1500


# ============================================================ web, Play ===


@pytest.mark.usefixtures("payments_on")
async def test_a_web_plan_has_three_days_of_grace_then_free(
    client: AsyncClient,
    unique_phone: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plans_book(monkeypatch)
    shop = await signed_in_shop(client, unique_phone)
    options = await client.get("/v1/billing/plan-options", headers=auth_header(shop))
    assert options.status_code == 200, options.text
    seen = options.json()
    assert (seen["pay_with"], seen["available"], seen["current"]["plan"]) == (
        "TRX_ID",
        True,
        "free",
    )
    assert [p["code"] for p in seen["plans"]] == ["free", "starter", "pro"]
    # C5: both are off for a shop until support opens them, so the cards say "Soon".
    assert seen["features"] == {"auto_calls": False, "ai_parse": False}
    paid = await client.post(
        "/v1/billing/plans/pay",
        json={
            "plan_code": "starter",
            "period": "YEARLY",
            "method": "BKASH",
            "payer_number": "01700000077",
            "trx_id": "TX" + uuid.uuid4().hex[:10].upper(),
        },
        headers=auth_header(shop),
    )
    assert paid.status_code == 201, paid.text
    assert (paid.json()["amount"]["amount_paisa"], paid.json()["months"]) == (499_000, 12)
    approved = await client.post(
        f"/v1/admin/payments/{paid.json()['id']}/approve", json={}, headers=admin_header()
    )
    assert approved.status_code == 200, approved.text
    tenant = uuid.UUID(shop["tenant_id"])
    async with system_session("test: the paid end") as db:
        sub = await db.scalar(sa.select(Subscription).where(Subscription.tenant_id == tenant))
        assert sub is not None and sub.current_period_end is not None
        assert sub.grace_until == sub.current_period_end + timedelta(days=3)
        # Three days before the end: the reminder.
        sub.current_period_end = utc_now() + timedelta(days=2)
        sub.grace_until = sub.current_period_end + timedelta(days=3)
    await plans_hourly()
    async with system_session("test: reminded") as db:
        topics = await db.scalars(
            sa.select(OutboxEvent.payload).where(
                OutboxEvent.tenant_id == tenant,
                OutboxEvent.topic == str(OutboxTopic.PLAN_RENEWAL_DUE),
            )
        )
        assert [p["event"] for p in topics] == ["RENEW_DUE"]
        sub = await db.scalar(sa.select(Subscription).where(Subscription.tenant_id == tenant))
        assert sub is not None
        # In the grace: still Growth.
        sub.current_period_end = utc_now() - timedelta(days=1)
        sub.grace_until = utc_now() + timedelta(days=2)
        await db.flush()
        assert (await fee_rates.current(db, tenant)).plan_code == "starter"
        sub.grace_until = utc_now() - timedelta(minutes=1)
    await plans_hourly()
    async with system_session("test: free again") as db:
        sub = await db.scalar(sa.select(Subscription).where(Subscription.tenant_id == tenant))
        assert sub is not None and sub.status in ("EXPIRED", "CANCELLED")
        assert (await fee_rates.current(db, tenant)).plan_code == "free"


async def test_a_plan_line_is_open_once_the_feature_runs_for_the_shop(
    client: AsyncClient, unique_phone: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.tenants import switches

    shop = await signed_in_shop(client, unique_phone)
    blocked = switches._platform_blocker

    async def calls_run(db: Any, switch: Any, tenant: Any) -> str | None:
        return None if switch == "voice_calls" else await blocked(db, switch, tenant)

    monkeypatch.setattr(switches, "_platform_blocker", calls_run)
    seen = await client.get("/v1/billing/plan-options", headers=auth_header(shop))
    assert seen.json()["features"] == {"auto_calls": True, "ai_parse": False}


def test_no_user_copy_calls_growth_starter() -> None:
    """C3: ``starter`` is a code. People read the Pricing Book's name, Growth."""
    root = Path(__file__).resolve().parents[2]
    seen = []
    for folder, suffixes in (
        ("backend/app", {".py"}),
        ("apps/web/app", {".ts", ".tsx"}),
        ("apps/web/components", {".ts", ".tsx"}),
        ("apps/web/lib", {".ts", ".tsx"}),
        ("apps/mobile_flutter/lib", {".dart"}),
    ):
        for path in (root / folder).rglob("*"):
            if path.suffix in suffixes and re.search(
                r"\bStarter\b|স্টার্টার", path.read_text(encoding="utf-8")
            ):
                seen.append(str(path.relative_to(root)))
    assert seen == []


@pytest.mark.parametrize(
    ("plan", "en", "bn"), [("starter", "Growth", "গ্রোথ"), ("pro", "Pro", "প্রো")]
)
def test_the_approval_notice_names_the_plan(plan: str, en: str, bn: str) -> None:
    from app.notifications.models import NotificationKind
    from app.notifications.templates import render

    # As stored before the names were kept, and as stored now (the book's name wins).
    old = {"state": "APPROVED", "plan": plan, "valid_until": "2027-02-17"}
    kind = NotificationKind.BILLING_PAYMENT_REVIEWED
    for locale, name in (("en", en), ("bn", bn)):
        shown = render(kind, old, locale)
        assert shown and name in shown[1] and plan not in shown[1]
        renamed = render(kind, {**old, "plan_en": "Gold", "plan_bn": "গোল্ড"}, locale)
        assert renamed and {"en": "Gold", "bn": "গোল্ড"}[locale] in renamed[1]


async def test_play_maps_its_four_products_with_a_fake_client(settings: Any) -> None:
    live = billing_settings(settings, play_product_plan_map={})
    fake = FakePlayApi(default=play_response())
    provider = GooglePlayBillingProvider(live, api=fake)
    assert provider.availability().available
    for product, plan in (
        ("growth_monthly", "starter"),
        ("growth_yearly", "starter"),
        ("pro_monthly", "pro"),
        ("pro_yearly", "pro"),
    ):
        got = await provider.verify_purchase(
            {"purchase_token": f"tok-{product}", "product_id": product}
        )
        assert (str(got.result), str(got.plan)) == ("VERIFIED", plan)
    unknown = await provider.verify_purchase({"purchase_token": "t", "product_id": "gold"})
    assert str(unknown.result) == "UNKNOWN_PRODUCT"
    # Renew, cancel, grace, hold and revoke arrive as RTDN types 2, 3, 6, 5 and 12.
    for kind, event in (
        (2, "SUBSCRIPTION_RENEWED"),
        (3, "SUBSCRIPTION_CANCELLED"),
        (6, "GRACE_STARTED"),
        (5, "PAYMENT_FAILED"),
        (12, "SUBSCRIPTION_REVOKED"),
    ):
        note = {
            "notificationType": kind,
            "purchaseToken": "tok",
            "subscriptionId": "growth_monthly",
        }
        body = json.dumps({"subscriptionNotification": note}).encode()
        (parsed,) = provider.parse_webhook(body)
        assert (str(parsed.event_type), str(parsed.plan)) == (event, "starter")


@pytest.mark.usefixtures("payments_on")
async def test_the_old_shapes_only_gain_fields(
    client: AsyncClient,
    unique_phone: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plans_book(monkeypatch)
    shop = await signed_in_shop(client, unique_phone)
    plans = (await client.get("/v1/billing/plans", headers=auth_header(shop))).json()
    assert [p["code"] for p in plans] == ["free", "starter", "pro"]
    assert set(plans[0]) >= {"code", "name", "price", "entitlements"}
    assert plans[1]["price"]["amount_paisa"] == 49_900
    assert plans[1]["entitlements"]["sms_segments_monthly"] == 200
    ent = (await client.get("/v1/billing/entitlements", headers=auth_header(shop))).json()
    assert ent["plan"] == "free" and ent["entitlements"]["sms_segments_monthly"] == 50
    packs_seen = (await client.get("/v1/billing/packs", headers=auth_header(shop))).json()
    assert set(packs_seen) >= {"available", "pay_with", "packs", "credit"}
    credits = (await client.get("/v1/billing/credits", headers=auth_header(shop))).json()
    assert [c["kind"] for c in credits["credits"]] == ["SMS", "CALLS"]
    config = (await client.get("/v1/public/site-config")).json()
    assert set(config["fees"]["market_seller_bps"]) == {"free", "starter", "pro"}
    assert config["fees"]["market_seller_bps"]["starter"] == 700
    old = {"code", "name", "monthly_price_paisa", "limits"}
    assert all(set(p) >= old | {"seller_fee_bps", "yearly_price_paisa"} for p in config["plans"])
    assert [p["code"] for p in config["pricing"]["plans"]] == ["free", "starter", "pro"]


# ================================================================= admin ===


def test_the_preview_numbers_of_part_1() -> None:
    from app.pricing.plan_preview import best_plan, plan_preview

    body = PriceBody.model_validate(LATER_BODY)
    got = plan_preview(body, [])
    rows = {row["code"]: row for row in got["plans"]}
    at_30k = {code: row["at"][2] for code, row in rows.items()}
    assert {code: a["deals_paisa"] for code, a in at_30k.items()} == dict.fromkeys(rows, 3_000_000)
    for code, want in (("free", 3_846), ("starter", 2_160), ("pro", 2_293)):
        assert abs(at_30k[code]["net_web_paisa"] - want * 100) <= 200, code
    assert [at_30k[c]["seller_pays_paisa"] for c in rows] == [450_000, 259_900, 299_900]
    # Break-evens ৳6,238 (Growth over Free) and ৳50,000 (Pro over Growth).
    assert [rows[c]["break_even_paisa"] for c in rows] == [None, 623_750, 5_000_000]
    # Play keeps less of the subscription; the fee part is the same.
    assert rows["starter"]["fixed_net_paisa"]["play"] < rows["starter"]["fixed_net_paisa"]["web"]
    assert [rows[c]["tau"] for c in rows] == [0.128185, 0.05982, 0.042728]
    # The calculator's choice at ৳5k / ৳20k / ৳60k.
    plans = body.all_plans()
    assert [best_plan(plans, g).code for g in (500_000, 2_000_000, 6_000_000)] == [
        "free",
        "starter",
        "pro",
    ]


@pytest.mark.usefixtures("clean_book", "admin_client")
async def test_the_admin_sees_plans_in_the_preview_and_the_lists(client: AsyncClient) -> None:
    head = admin_header()
    assert (await client.get("/v1/admin/plans/numbers")).status_code in (401, 403)
    made = await client.post("/v1/admin/pricing/draft", json={}, headers=head)
    assert made.status_code == 201
    put = await client.put("/v1/admin/pricing/draft", json={"body": NOW_BODY}, headers=head)
    assert put.status_code == 200, put.text
    preview = (await client.post("/v1/admin/pricing/draft/preview", headers=head)).json()
    assert [p["code"] for p in preview["plans"]["plans"]] == ["free", "starter", "pro"]
    assert preview["needs_notice"] is False
    assert {"shops_would_save", "g_points_paisa"} <= set(preview["plans"])
    for path in ("subscriptions", "trial", "numbers"):
        got = await client.get(f"/v1/admin/plans/{path}", headers=head)
        assert got.status_code == 200, (path, got.text)
    numbers = (await client.get("/v1/admin/plans/numbers", headers=head)).json()
    assert set(numbers) >= {"paid_share_pct", "churn_30d", "ad_value"}
    trial = (await client.get("/v1/admin/plans/trial", headers=head)).json()
    assert set(trial) == {
        "started",
        "running",
        "converted",
        "conversion_pct",
        "flagged",
        "review_paisa",
    }


def test_the_admin_web_fixture_is_the_seeded_plans_book() -> None:
    """``apps/web/tests/fixtures/price-body-plans.json`` is what the admin form round-trips."""
    import json
    from pathlib import Path

    path = Path(__file__).parents[2] / "apps/web/tests/fixtures/price-body-plans.json"
    assert json.loads(path.read_text(encoding="utf-8")) == json.loads(json.dumps(LATER_BODY))
