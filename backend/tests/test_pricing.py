"""Fees program P2: the Pricing Book, the quote, the preview and the deals' snapshots."""

from __future__ import annotations

import copy
import re
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

import app.pricing.jobs as jobs
from app.common.audit import AuditLog
from app.common.outbox import OutboxEvent, OutboxTopic
from app.consignments.models import ConsignmentStatus
from app.core.clock import utc_now
from app.core.context import use_context
from app.core.errors import ConflictError, ValidationError
from app.db.session import system_session
from app.db.tenancy import allow_cross_tenant
from app.fees import rates as fee_rates
from app.fees.quote import fee_of, quote, vat_part
from app.market.deal_models import MarketContract
from app.notifications.models import Notification, NotificationKind
from app.notifications.templates import render
from app.pricing import service as book
from app.pricing.impact import ShopUse, impact, monthly_cost, recent_use, tau
from app.pricing.models import PricingState, PricingVersion
from app.pricing.schema import PriceBody, changes
from app.pricing.seed import V1_BODY, V1_ID, V2_BODY, V2_ID
from app.pricing.service import PricingService, activate_due, active, parse_body
from app.site.config import reset_site_config_cache
from app.tenants.models import Tenant
from app.worker.jobs import HANDLERS
from tests.test_admin import admin_client, admin_header  # noqa: F401  (fixture)
from tests.test_market_attribution import _commissions, _deal, _order, _ship_and_finish
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)

APP = Path(__file__).resolve().parents[1] / "app"


def body(**over: Any) -> dict[str, Any]:
    """The launch book with changes; ``group__key`` reaches into a group."""
    out = copy.deepcopy(V2_BODY)
    for key, value in over.items():
        group, _, leaf = key.partition("__")
        if leaf:
            out[group][leaf] = value
        else:
            out[key] = value
    return out


@pytest_asyncio.fixture
async def clean_book(settings: Any) -> AsyncIterator[None]:
    """Version 2 in force before and after, whatever the test published."""

    async def reset() -> None:
        async with system_session("test: the launch book") as db:
            await db.execute(sa.delete(OutboxEvent).where(OutboxEvent.topic.like("pricing.%")))
            await db.execute(
                sa.delete(PricingVersion).where(PricingVersion.id.not_in((V1_ID, V2_ID)))
            )
            await db.execute(
                sa.update(PricingVersion)
                .where(PricingVersion.id == V2_ID)
                .values(state=PricingState.ACTIVE)
            )
        book.reset_pricing_cache()
        reset_site_config_cache()

    await reset()
    yield
    await reset()


# -------------------------------------------------------------------- pure ---


@pytest.mark.parametrize(
    "bad",
    [
        {"seller_fee_bps": 2501},
        {"seller_fee_bps": -1},
        {"seller_fee_bps": 10.5},
        {"creator_fee_bps": 2001},
        {"payout_fee_bps": 1001},
        {"payout_fee_bps": -1},
        {"vat_bps": 2501},
        {"benefits__sms_segments": 10_001},
        {"ad_bonus__sms_per_1000": 1001},
        {"ad_bonus__calls_cap": 100_001},
        {"fair_use__risk_checks_daily": 0},
        {"packs": []},
        {"packs": [{**V2_BODY["packs"][0], "price_paisa": 0}]},
        {"packs": [V2_BODY["packs"][0]] * 2},
        {"packs": [{**V2_BODY["packs"][0], "code": f"P_{i}"} for i in range(21)]},
        {"surprise": 1},
    ],
)
def test_bounds(settings: Any, bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError) as caught:
        parse_body(body(**bad), settings)
    assert caught.value.details["fields"]


def test_both_seeded_bodies_are_valid_and_the_launch_price_needs_no_notice(settings: Any) -> None:
    v1, v2 = (parse_body(raw, settings) for raw in (V1_BODY, V2_BODY))
    # Plans added fields with defaults (plans, alerts, cost_basis.play_fee_bps): every old
    # key keeps its value.
    dumped = v2.dump()
    assert {k: dumped[k] for k in V2_BODY if k != "cost_basis"} == {
        k: v for k, v in V2_BODY.items() if k != "cost_basis"
    }
    assert dumped["cost_basis"].items() >= V2_BODY["cost_basis"].items()
    assert dumped["plans"] == [] and v2.plan_terms("pro").code == "free"
    assert [(c.key, c.old, c.new, c.worse) for c in changes(v1, v2)] == [
        ("seller_fee_bps", 2000, 1000, False)
    ]


def test_a_creator_fee_is_refused_while_sellers_pay_directly(
    settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValidationError) as caught:
        parse_body(body(creator_fee_bps=500), settings)
    assert caught.value.details["reason"] == "direct_settlement"
    monkeypatch.setattr(settings, "market_settlement_mode", "ESCROW")
    assert parse_body(body(creator_fee_bps=500), settings).creator_fee_bps == 500


def test_the_withdrawal_fee_is_absent_until_there_is_one(settings: Any) -> None:
    """Code from before the key refuses a body that has it, so 0 is never written."""
    old = parse_body(body(), settings)
    assert "payout_fee_bps" not in V2_BODY and old.payout_fee_bps == 0
    assert "payout_fee_bps" not in old.dump()
    assert parse_body(body(payout_fee_bps=0), settings).dump() == old.dump()
    # Sellers pay directly here: a creator fee is refused, this one waits for withdrawals.
    fee = parse_body(body(payout_fee_bps=250), settings)
    assert fee.dump() == {**old.dump(), "payout_fee_bps": 250}
    assert parse_body(fee.dump(), settings) == fee


@pytest.mark.parametrize(
    ("change", "worse"),
    [
        ({"seller_fee_bps": 1001}, True),
        ({"seller_fee_bps": 999}, False),
        ({"payout_fee_bps": 1}, True),
        ({"benefits__metered": True}, True),
        ({"benefits__sms_segments": 49}, True),
        ({"benefits__auto_calls": 21}, False),
        ({"ad_bonus__sms_per_1000": 49}, True),
        ({"ad_bonus__calls_cap": 201}, False),
        ({"fair_use__ai_parse_monthly": 999}, True),
        ({"packs": V2_BODY["packs"][1:]}, True),
        ({"packs": [{**V2_BODY["packs"][0], "price_paisa": 10_001}, *V2_BODY["packs"][1:]]}, True),
        ({"packs": [{**V2_BODY["packs"][0], "units": 201}, *V2_BODY["packs"][1:]]}, False),
        ({"packs": [*V2_BODY["packs"], {**V2_BODY["packs"][0], "code": "SMS_50"}]}, False),
    ],
)
def test_what_counts_as_worse(change: dict[str, Any], worse: bool) -> None:
    old, new = PriceBody.model_validate(V2_BODY), PriceBody.model_validate(body(**change))
    (found,) = changes(old, new)
    assert found.worse is worse
    (back,) = changes(new, old)
    assert back.worse is not worse


def test_vat_and_cost_basis_are_no_change_for_anyone() -> None:
    old = PriceBody.model_validate(V2_BODY)
    new = PriceBody.model_validate(body(vat_bps=1000, cost_basis__sms_paisa=40))
    assert changes(old, new) == []


def test_fee_rounds_half_up_and_the_vat_is_inside() -> None:
    assert [fee_of(amount, 1000) for amount in (4, 5, 14, 15, 100_000)] == [0, 1, 1, 2, 10_000]
    assert fee_of(-5, 1000) == fee_of(5, -1) == fee_of(100, 0) == 0
    assert vat_part(11_500, 1500) == 1_500
    rates = fee_rates.Rates(V2_ID, 2, 1000, 0, 1500)
    got = quote(200_000, rates)
    assert (got.fee_gross_paisa, got.discount_paisa, got.fee_paisa) == (20_000, 0, 20_000)
    assert (got.fee_vat_paisa, got.seller_total_paisa) == (2_609, 220_000)
    assert got.promotion is None and got.pricing_version == 2


def test_the_preview_against_a_hand_computed_fixture() -> None:
    """Three shops over 90 days, metering switched on and the fee raised to 12 %."""
    old = PriceBody.model_validate(V2_BODY)
    new = PriceBody.model_validate(body(seller_fee_bps=1200, benefits__metered=True))
    shops = [
        # ৳3,000 a month of deals, 400 SMS and 60 calls a month.
        ShopUse(deals_paisa=900_000, deals=4, sms=1200, calls=180),
        # No deals, 40 SMS a month: inside the free 50.
        ShopUse(sms=120),
        # No deals, 100 calls a month: 80 past the free 20.
        ShopUse(calls=300),
    ]
    assert tau(old) == pytest.approx(0.0854565, abs=1e-6)
    # Old: 10 % of ৳3,000. New: 12 %, SMS 50 + 3×50 free so 200 paid at ৳0.50,
    # calls 20 + 3×10 free so 10 paid at ৳1.
    assert monthly_cost(old, shops[0]) == 30_000
    assert monthly_cost(new, shops[0]) == 36_000 + 10_000 + 1_000
    assert [monthly_cost(new, shop) for shop in shops[1:]] == [0, 8_000]

    got = impact(old, new, shops)
    assert (got["settled_deals"], got["deals_paisa"]) == (4, 900_000)
    assert (got["shops_active"], got["shops_affected"], got["shops_paying_more"]) == (3, 2, 2)
    # Fee 90,000; VAT inside 11,739; collection 1,350.
    assert got["now"]["net_revenue_paisa"] == 90_000 - 11_739 - 1_350
    # Fee 108,000; VAT 14,087; collection 1,620.
    assert got["draft"]["net_revenue_paisa"] == 108_000 - 14_087 - 1_620
    # Unmetered, ecomsbd carries every unit: 440 SMS × 35 + 160 calls × 55, three months.
    assert got["now"]["benefit_cost_paisa"] == (440 * 35 + 160 * 55) * 3
    # Metered: 200 + 40 SMS, 50 + 20 calls.
    assert got["draft"]["benefit_cost_paisa"] == (240 * 35 + 70 * 55) * 3


@pytest.mark.parametrize("locale", ["en", "bn"])
def test_the_notice_names_the_fee_and_the_day(locale: str) -> None:
    params = {"old_fee_bps": 1000, "new_fee_bps": 1250, "date": "2027-02-01", "creator": False}
    title, text = render(NotificationKind.PRICING_CHANGED, params, locale) or ("", "")
    assert {"en": "1 February 2027", "bn": "১ ফেব্রুয়ারি ২০২৭"}[locale] in title
    vat = {"en": "to 12.5%, VAT included.", "bn": "১২.৫%, ভ্যাট সহ।"}[locale]
    assert {"en": "10%", "bn": "১০%"}[locale] in text and vat in text
    same = render(NotificationKind.PRICING_CHANGED, {**params, "new_fee_bps": 1000}, locale)
    assert same is not None and "%" not in same[1]
    # Metering begins (D1): the free month is named, and a creator is not told about it.
    free = {**params, "new_fee_bps": 1000, "sms": 50, "calls": 20}
    metered = render(NotificationKind.PRICING_CHANGED, free, locale)
    fifty, twenty = {"en": ("50", "20"), "bn": ("৫০", "২০")}[locale]
    assert metered is not None and fifty in metered[1] and twenty in metered[1]
    other = render(NotificationKind.PRICING_CHANGED, {**free, "creator": True}, locale)
    assert other is not None and fifty not in other[1]
    if locale == "bn":
        assert not any(ch.isascii() and ch.isdigit() for ch in metered[1])


@pytest.mark.parametrize(
    ("locale", "change", "want"),
    [
        (
            "en",
            {"date": "2027-02-01"},
            "From 1 February 2027, ecomsbd keeps 2.5% of each withdrawal, VAT included. "
            "Nothing is taken when a shop pays you directly.",
        ),
        (
            "bn",
            {"date": "2027-02-01"},
            "১ ফেব্রুয়ারি ২০২৭ থেকে ecomsbd ব্যালেন্স থেকে টাকা তুললে ২.৫% ফি কাটা হবে, ভ্যাট সহ। "
            "দোকান সরাসরি টাকা দিলে কোনো ফি নেই।",
        ),
        (
            "en",
            {"old_payout_fee_bps": 250, "new_payout_fee_bps": 0},
            "ecomsbd now keeps nothing of a withdrawal. "
            "Nothing is taken when a shop pays you directly.",
        ),
        (
            "bn",
            {"old_payout_fee_bps": 250, "new_payout_fee_bps": 0},
            "ecomsbd ব্যালেন্স থেকে টাকা তুললে কোনো ফি নেই। দোকান সরাসরি টাকা দিলে কোনো ফি নেই।",
        ),
    ],
)
def test_the_withdrawal_fee_has_its_own_sentence(
    locale: str, change: dict[str, Any], want: str
) -> None:
    same = {"old_fee_bps": 0, "new_fee_bps": 0, "date": None, "creator": True}
    params = {**same, "old_payout_fee_bps": 0, "new_payout_fee_bps": 250, **change}
    _, text = render(NotificationKind.PRICING_CHANGED, params, locale) or ("", "")
    assert text == want
    # A shop is never told about it, and a notice stored before the fee still reads.
    for other in ({**params, "creator": False}, same):
        _, text = render(NotificationKind.PRICING_CHANGED, other, locale) or ("", "")
        assert text and "%" not in text and "withdraw" not in text and "তুললে" not in text


_PLANS = [
    {"name_en": "Growth", "name_bn": "গ্রোথ", "price_paisa": 49_900, "fee_bps": 700},
    {"name_en": "Pro", "name_bn": "প্রো", "price_paisa": 149_900, "fee_bps": 500},
]


@pytest.mark.parametrize("locale", ["en", "bn"])
def test_the_plans_line_names_the_fee(locale: str) -> None:
    """The plans line never starts with "it": the fee is named, with or without a fee change."""
    same = {"old_fee_bps": 1000, "new_fee_bps": 1000, "date": "", "creator": False, "plans": _PLANS}
    _, text = render(NotificationKind.PRICING_CHANGED, same, locale) or ("", "")
    want = {
        "en": "Plans lower the ecomsbd fee from 10%: Growth (৳499) to 7%, Pro (৳1,499) to 5%. "
        "The workstation stays free.",
        "bn": "প্ল্যানে ecomsbd ফি ১০% থেকে কমে: গ্রোথ (৳৪৯৯) নিলে ৭%, প্রো (৳১,৪৯৯) নিলে ৫%। "
        "ওয়ার্কস্টেশন সবার জন্য ফ্রি থাকবে।",
    }
    assert text == want[locale]
    later = {**same, "new_fee_bps": 1500, "date": "2027-01-01", "sms": 50, "calls": 20}
    _, text = render(NotificationKind.PRICING_CHANGED, later, locale) or ("", "")
    want = {
        "en": "Growth (৳499) brings the fee to 7%, Pro (৳1,499) to 5%. The workstation stays free.",
        "bn": "গ্রোথ (৳৪৯৯) নিলে ফি ৭%, প্রো (৳১,৪৯৯) নিলে ৫%। ওয়ার্কস্টেশন সবার জন্য ফ্রি থাকবে।",
    }
    assert text.endswith(want[locale]) and "brings it" not in text
    assert {"en": "from 10% to 15%", "bn": "১০% থেকে ১৫%"}[locale] in text


def test_no_price_number_lives_outside_the_seed() -> None:
    """Every fee comes from the book or a deal's snapshot (working rules, D6)."""
    literal = re.compile(
        r"""(?x) \b (?:\w+_)? fee_bps (?:_\w+)? ["']? \s* (?::\s*int\s*)? [=:] \s*
            (?:Field\(\s*default\s*=\s*)? [1-9]"""
    )
    # Plans: a plan's or a pack's price is a number of the book too.
    prices = re.compile(
        r"""(?x) \b price (?:_monthly|_yearly)? _paisa ["']? \s* (?::\s*int\s*)? [=:] \s*
            (?:Field\(\s*default\s*=\s*)? [1-9]"""
    )
    old_names = re.compile(
        r"market_fee_bps_|market_promo_fee|hire_fee_(seller|creator)_bps|fee_bps_for"
    )
    #: The creator's pay for a rejected draft: not ecomsbd's fee.
    allowed = {
        ("core/config.py", "hire_kill_fee_bps"),
        # What Google keeps of a Play subscription: a cost, never charged (reports only).
        ("pricing/schema.py", "play_fee_bps"),
        # Synthetic load-test deals (a creator's price, not ecomsbd's).
        ("capacity/bench.py", '"price_paisa"'),
        ("capacity/hires.py", '"price_paisa"'),
    }
    found = []
    for path in APP.rglob("*.py"):
        name = path.relative_to(APP).as_posix()
        if name == "pricing/seed.py":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            hit = literal.search(line) or prices.search(line) or old_names.search(line)
            if hit and not any(name == where and what in line for where, what in allowed):
                found.append(f"{name}:{number}: {line.strip()}")
    assert found == []


# ------------------------------------------------------------------- service ---


async def _service(db: Any, settings: Any) -> PricingService:
    return PricingService(db, settings, actor="Tester")


@pytest.mark.usefixtures("clean_book")
async def test_worse_needs_seven_days_better_may_start_now(settings: Any) -> None:
    async with system_session("test: publish") as db:
        service = await _service(db, settings)
        await service.create_draft(body(seller_fee_bps=1200))
        with pytest.raises(ConflictError):
            await service.create_draft(None)
        for soon in (None, utc_now() + timedelta(days=6, hours=23)):
            with pytest.raises(ValidationError) as caught:
                await service.publish(effective_from=soon, reason="costs went up")
            assert caught.value.details["reason"] == "notice"
            assert caught.value.details["worse"] == ["seller_fee_bps"]
        start = utc_now() + timedelta(days=7, minutes=1)
        raised = await service.publish(effective_from=start, reason="costs went up")
        assert (raised.number, raised.state) == (3, "SCHEDULED")

    # Prices follow the clock, not the state.
    async with system_session("test: read") as db:
        assert (await active(db)).number == 2
        assert (await active(db, start + timedelta(seconds=1))).number == 3
        assert (await active(db, utc_now() - timedelta(days=400))).number == 1

    async with system_session("test: lower") as db:
        service = await _service(db, settings)
        await service.create_draft(body(seller_fee_bps=900))
        with pytest.raises(ConflictError) as clash:
            await service.publish(effective_from=None, reason="a lower fee")
        assert clash.value.details["reason"] == "scheduled_exists"
        lower = await service.publish(
            effective_from=None, reason="a lower fee", replace_scheduled=True
        )
        assert (lower.number, lower.state) == (4, "ACTIVE")

    # The cache was dropped at commit: no minute of the old price here.
    async with system_session("test: read again") as db:
        assert (await fee_rates.current(db)).seller_fee_bps == 900
        assert (await active(db, start + timedelta(seconds=1))).number == 4
        rows = await db.execute(sa.select(PricingVersion.number, PricingVersion.state))
        states = {row.number: row.state for row in rows}
        assert states == {1: "RETIRED", 2: "RETIRED", 3: "RETIRED", 4: "ACTIVE"}

    # Going back to 10 % is a rise again, so it needs notice as well.
    async with system_session("test: rollback") as db:
        service = await _service(db, settings)
        with pytest.raises(ValidationError):
            await service.rollback(2, effective_from=None, reason="back to normal")
        back = await service.rollback(
            2, effective_from=utc_now() + timedelta(days=8), reason="back to normal"
        )
        assert (back.number, back.state, back.body) == (5, "SCHEDULED", V2_BODY)
    async with system_session("test: audit") as db:
        audits = await db.scalars(
            sa.select(AuditLog.reason).where(AuditLog.action == "admin.pricing_published")
        )
        assert {"costs went up", "a lower fee", "back to normal"} <= set(audits)


@pytest.mark.usefixtures("clean_book")
async def test_a_published_body_never_changes(settings: Any) -> None:
    with pytest.raises(ValueError, match="never changes"):
        async with system_session("test: edit a published version") as db:
            row = await db.get(PricingVersion, V2_ID)
            assert row is not None
            row.body = body(seller_fee_bps=1)


async def _handle(topic: OutboxTopic) -> int:
    async with system_session("test: handlers") as db:
        events = list(
            await db.scalars(sa.select(OutboxEvent).where(OutboxEvent.topic == str(topic)))
        )
        # A handler opens its own session: SQLite wants this one closed first.
        await db.execute(
            sa.delete(OutboxEvent).where(OutboxEvent.id.in_([event.id for event in events]))
        )
    for event in events:
        async with system_session("test: handler") as db:
            await HANDLERS[event.topic](db, event)
    return len(events)


async def _price_notices(tenant_id: uuid.UUID) -> list[Notification]:
    with use_context(tenant_id=tenant_id):
        async with system_session("test: notices") as db:
            rows = await db.scalars(
                sa.select(Notification)
                .where(
                    Notification.tenant_id == tenant_id,
                    Notification.kind == "PRICING_CHANGED",
                )
                .order_by(Notification.created_at)
            )
            return list(rows)


@pytest.mark.usefixtures("clean_book")
async def test_a_withdrawal_fee_needs_notice_and_only_creators_hear_of_it(
    client: AsyncClient,
    settings: Any,
    market_flags: Any,  # noqa: F811
) -> None:
    deal = await _deal(client)
    shop_id, creator_id = (uuid.UUID(deal[who]["tenant_id"]) for who in ("shop", "creator"))
    async with system_session("test: a withdrawal fee") as db:
        service = await _service(db, settings)
        await service.create_draft(body(payout_fee_bps=250))
        with pytest.raises(ValidationError) as caught:
            await service.publish(effective_from=utc_now() + timedelta(days=6), reason="too soon")
        assert caught.value.details["reason"] == "notice"
        assert caught.value.details["worse"] == ["payout_fee_bps"]
        start = utc_now() + timedelta(days=7, minutes=1)
        await service.publish(effective_from=start, reason="withdrawals open")
    reset_site_config_cache()
    pricing = (await client.get("/v1/public/site-config")).json()["pricing"]
    assert pricing["payout_fee_bps"] == 0 and pricing["next"]["payout_fee_bps"] == 250
    # The static site turns to the next version by itself on its day: all it prints is there.
    for key in ("creator_fee_bps", "benefits", "ad_bonus", "packs"):
        assert pricing["next"][key] == pricing[key]

    assert await _handle(OutboxTopic.PRICING_PUBLISHED) == 1
    await jobs.send_pricing_notices()
    (told,) = await _price_notices(creator_id)
    assert "keeps 2.5% of each withdrawal" in told.body
    assert await _price_notices(shop_id) == []

    async with system_session("test: the day has come") as db:
        await db.execute(
            sa.update(PricingVersion)
            .where(PricingVersion.number == 3)
            .values(effective_from=utc_now() - timedelta(seconds=5))
        )
    assert await jobs.pricing_activate() == 3
    reset_site_config_cache()
    pricing = (await client.get("/v1/public/site-config")).json()["pricing"]
    assert pricing["payout_fee_bps"] == 250 and pricing["next"] is None
    # No other fee moved with it.
    assert (pricing["seller_fee_bps"], pricing["creator_fee_bps"]) == (1000, 0)


@pytest.mark.usefixtures("clean_book")
async def test_a_scheduled_version_begins_and_tells_the_shops(
    client: AsyncClient,
    settings: Any,
    market_flags: Any,  # noqa: F811
) -> None:
    deal = await _deal(client)
    shop_id = uuid.UUID(deal["shop"]["tenant_id"])
    async with system_session("test: schedule") as db:
        service = await _service(db, settings)
        await service.create_draft(body(seller_fee_bps=800))
        await service.publish(effective_from=utc_now() + timedelta(days=1), reason="cheaper")
        assert await activate_due(db) is None

    async def notices(tenant_id: uuid.UUID) -> list[str]:
        return [row.title for row in await _price_notices(tenant_id)]

    assert await _handle(OutboxTopic.PRICING_PUBLISHED) == 1
    assert await jobs.send_pricing_notices() >= 1
    (first,) = await notices(shop_id)
    assert first.startswith("New prices from ")

    async with system_session("test: the day has come") as db:
        await db.execute(
            sa.update(PricingVersion)
            .where(PricingVersion.number == 3)
            .values(effective_from=utc_now() - timedelta(seconds=5))
        )
    assert await jobs.pricing_activate() == 3
    assert await jobs.pricing_activate() is None
    async with system_session("test: read") as db:
        assert (await fee_rates.current(db)).number == 3
    await _handle(OutboxTopic.PRICING_PUBLISHED)
    await jobs.send_pricing_notices()
    assert await notices(shop_id) == [first, "ecomsbd prices have changed"]
    # The creator fee did not change, so creators heard nothing.
    async with system_session("test: creators") as db:
        creators = sa.select(Tenant.id).where(Tenant.kind == "CREATOR")
        told = await db.scalar(
            sa.select(sa.func.count())
            .select_from(OutboxEvent)
            .where(OutboxEvent.topic == "pricing.notice", OutboxEvent.tenant_id.in_(creators))
        )
        assert told == 0
        await db.execute(sa.delete(OutboxEvent).where(OutboxEvent.topic == "pricing.notice"))


@pytest.mark.usefixtures("clean_book")
async def test_the_first_of_january_notice_never_starves_the_other_jobs(
    settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2. 1 January, 00:04 in Dhaka: the scheduled version begins and 500 shops are told,
    on one connection, with room for the other jobs, once each, even after a crash."""
    from app.common.outbox import claim_batch
    from app.db.session import get_engine
    from app.pricing.seed import plans_later, plans_now

    shops = [uuid.uuid4() for _ in range(500)]
    other = uuid.uuid4()
    async with system_session("test: 500 shops") as db:
        # Shops of other tests in this database would be told too.
        await db.execute(sa.delete(OutboxEvent).where(OutboxEvent.topic == "pricing.notice"))
        db.add_all(Tenant(id=shop, name=f"Shop {n}") for n, shop in enumerate(shops))
        service = await _service(db, settings)
        await service.create_draft(plans_later(plans_now(body())))
        await service.publish(effective_from=utc_now() + timedelta(days=8), reason="D1")
        await db.flush()
        await db.execute(sa.delete(OutboxEvent).where(OutboxEvent.topic == "pricing.published"))
        await db.execute(
            sa.update(PricingVersion)
            .where(PricingVersion.number == 3)
            .values(effective_from=utc_now() - timedelta(minutes=4))
        )
    assert await jobs.pricing_activate() == 3

    out = {"now": 0, "most": 0}

    def taken(*_: Any) -> None:
        out["now"] += 1
        out["most"] = max(out["most"], out["now"])

    def returned(*_: Any) -> None:
        out["now"] -= 1

    pool = get_engine(settings).sync_engine.pool
    pauses: list[int] = []

    async def pause(seconds: float) -> None:
        """Between two batches nothing is held, and another job can claim its work."""
        assert seconds == jobs.NOTICE_PAUSE_SECONDS
        pauses.append(out["now"])
        if len(pauses) == 1:
            async with system_session("test: another job") as db:
                (claimed,) = await claim_batch(db, worker_id="another", batch_size=1)
                assert claimed.id == other
                claimed.status = "DONE"
        if len(pauses) == 4:
            raise RuntimeError("the worker is killed")

    sa.event.listen(pool, "checkout", taken)
    sa.event.listen(pool, "checkin", returned)
    try:
        # The fan-out runs in the dispatcher's own session.
        async with system_session("test: dispatch") as db:
            event = await db.scalar(
                sa.select(OutboxEvent).where(OutboxEvent.topic == "pricing.published")
            )
            assert event is not None
            await HANDLERS[event.topic](db, event)
            event.status = "DONE"
            # Due before anything another test left behind.
            due = utc_now() - timedelta(days=9000)
            db.add(OutboxEvent(id=other, topic="tenant.created", payload={}, available_at=due))
        monkeypatch.setattr(jobs.asyncio, "sleep", pause)
        with pytest.raises(RuntimeError, match="killed"):
            await jobs.send_pricing_notices()
        # And once more in the middle of a batch: nothing of that batch is kept.
        written = jobs._write_notices

        async def cut_off(*args: Any, **kwargs: Any) -> None:
            await written(*args, **kwargs)
            raise RuntimeError("the worker is killed")

        monkeypatch.setattr(jobs, "_write_notices", cut_off)
        with pytest.raises(RuntimeError, match="killed"):
            await jobs.send_pricing_notices()
        monkeypatch.setattr(jobs, "_write_notices", written)
        pauses.extend([0] * 10)  # past the scripted kill
        await jobs.send_pricing_notices()
        assert await jobs.send_pricing_notices() == 0
    finally:
        sa.event.remove(pool, "checkout", taken)
        sa.event.remove(pool, "checkin", returned)
    assert out["most"] == 1
    assert set(pauses) == {0}

    async with system_session("test: read") as db:
        told = (
            await db.execute(
                sa.select(Notification.tenant_id, sa.func.count(), sa.func.max(Notification.title))
                .where(Notification.kind == "PRICING_CHANGED", Notification.tenant_id.in_(shops))
                .group_by(Notification.tenant_id)
            )
        ).all()
        assert len(told) == len(shops)
        assert {(count, title) for _shop, count, title in told} == {
            (1, "ecomsbd prices have changed")
        }
        left = await db.scalar(
            sa.select(sa.func.count())
            .select_from(OutboxEvent)
            .where(OutboxEvent.topic == "pricing.notice", OutboxEvent.status != "DONE")
        )
        assert left == 0
        for model in (Notification, OutboxEvent):
            await db.execute(sa.delete(model).where(model.tenant_id.in_(shops)))
        await db.execute(sa.delete(Tenant).where(Tenant.id.in_(shops)))


# --------------------------------------------------------------------- deals ---


@pytest.mark.usefixtures("clean_book")
async def test_a_deal_keeps_the_rate_it_was_made_under(
    client: AsyncClient,
    db: Any,
    settings: Any,
    market_flags: Any,  # noqa: F811
) -> None:
    deal = await _deal(client)
    contract_id = uuid.UUID(str(deal["contract"]["id"]))

    async def contract() -> MarketContract:
        async with system_session("test: contract") as sdb:
            row = await sdb.get(MarketContract, contract_id)
            assert row is not None
            return row

    made = await contract()
    assert (made.pricing_version_id, made.seller_fee_bps, made.creator_fee_bps) == (V2_ID, 1000, 0)

    async with system_session("test: a lower fee") as sdb:
        service = await _service(sdb, settings)
        await service.create_draft(body(seller_fee_bps=500))
        await service.publish(effective_from=None, reason="a lower fee")

    code = deal["contract"]["promo_code"]["code"]
    order = (await _order(client, deal, code=code)).json()["order"]
    await _ship_and_finish(db, settings, deal, order["id"], ConsignmentStatus.DELIVERED)
    (commission,) = await _commissions(order["id"])
    # Plans (§1.5 rule 2): each delivered order pays the lower of the stored rate and the
    # shop's plan rate that day; the contract keeps what it stored.
    assert (commission.commission_paisa, commission.fee_bps, commission.fee_paisa) == (
        10_000,
        500,
        500,
    )
    assert (await contract()).seller_fee_bps == 1000

    # A row of the previous build has no rates: the book of the day it began decides.
    async with system_session("test: an old row") as sdb:
        row = await sdb.get(MarketContract, contract_id)
        assert row is not None
        row.seller_fee_bps = None
        assert await fee_rates.contract_fee_bps(sdb, row) == 500
        row.started_at = utc_now() - timedelta(days=400)
        # The old book's 20 % is higher than today's 5 %: the lower one.
        assert await fee_rates.contract_fee_bps(sdb, row) == 500
        await sdb.rollback()


# ---------------------------------------------------------------------- http ---


@pytest.mark.usefixtures("clean_book")
async def test_the_public_quote(client: AsyncClient) -> None:
    got = await client.get("/v1/fees/quote", params={"amount": 185_000, "type": "HIRE"})
    assert got.status_code == 200, got.text
    assert "max-age=60" in got.headers["cache-control"]
    answer = got.json()
    assert (answer["creator_paisa"], answer["fee_paisa"], answer["seller_total_paisa"]) == (
        185_000,
        18_500,
        203_500,
    )
    assert answer["vat_included"] is True and answer["pricing_version"] == 2
    for bad in ({"amount": 0}, {"amount": 100_000_001}, {"amount": 5, "type": "GIFT"}, {}):
        assert (await client.get("/v1/fees/quote", params=bad)).status_code == 422


@pytest.mark.usefixtures("clean_book")
async def test_the_admin_drafts_previews_publishes(
    client: AsyncClient,
    admin_client: Any,  # noqa: F811
) -> None:
    base, head = "/v1/admin/pricing", admin_header()
    assert (await client.get(f"{base}/active")).status_code in (401, 403)
    now = (await client.get(f"{base}/active", headers=head)).json()
    assert (now["number"], now["body"]["seller_fee_bps"]) == (2, 1000)
    assert (await client.post(f"{base}/draft/preview", headers=head)).status_code == 404  # no draft

    made = await client.post(f"{base}/draft", json={}, headers=head)
    assert made.status_code == 201
    assert PriceBody.model_validate(made.json()["body"]) == PriceBody.model_validate(V2_BODY)
    bad = await client.put(f"{base}/draft", json={"body": body(seller_fee_bps=9999)}, headers=head)
    assert bad.status_code == 422
    edited = await client.put(
        f"{base}/draft", json={"body": body(seller_fee_bps=700)}, headers=head
    )
    assert edited.json()["body"]["seller_fee_bps"] == 700
    # The migration wrote version 2 without a notice: it can be sent once.
    told = await client.post(f"{base}/announce", json={"reason": "launch"}, headers=head)
    assert told.status_code == 200 and told.json()["number"] == 2
    again = await client.post(f"{base}/announce", json={"reason": "launch"}, headers=head)
    assert again.status_code == 409 and again.json()["details"]["reason"] == "announced"
    preview = (await client.post(f"{base}/draft/preview", headers=head)).json()
    assert preview["needs_notice"] is False and preview["notice_days"] == 7
    assert [c["key"] for c in preview["changes"]] == ["seller_fee_bps"]
    assert preview["draft"]["tau"] < preview["now"]["tau"]

    assert (
        await client.post(f"{base}/draft/publish", json={}, headers=head)
    ).status_code == 422  # a reason is required
    done = await client.post(f"{base}/draft/publish", json={"reason": "launch month"}, headers=head)
    assert done.status_code == 200, done.text
    assert (done.json()["number"], done.json()["state"]) == (3, "ACTIVE")
    back = await client.post(
        f"{base}/rollback", json={"to_version": 2, "reason": "undo"}, headers=head
    )
    assert back.status_code == 422 and back.json()["details"]["reason"] == "notice"
    listed = (await client.get(f"{base}/versions", headers=head)).json()["items"]
    assert [row["number"] for row in listed] == [3, 2, 1]

    config = (await client.get("/v1/public/site-config")).json()
    assert config["pricing"]["version"] == 3 and config["pricing"]["seller_fee_bps"] == 700
    assert config["fees"]["market_seller_bps"] == {"free": 700, "starter": 700, "pro": 700}


async def test_recent_use_reads_every_source(settings: Any) -> None:
    async with system_session("test: preview") as db:
        with allow_cross_tenant("test"):
            for use in await recent_use(db, utc_now()):
                assert min(use.deals_paisa, use.deals, use.sms, use.calls) >= 0
