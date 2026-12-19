"""Fees program P4: the promotions engine, codes, the review queue and the numbers.

* one promotion per deal, the one that leaves the lowest fee; ties go automatic, referral, code;
* the discount is set aside, then used or given back, and the ledger adds up to the budget;
* limits hold per person (one phone, two shops), under two deals at the same moment, and a
  shop linked to its creator gets nothing;
* a held use pays the normal fee and gets the difference back when an admin clears it.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from pydantic import SecretStr, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import RateLimiter
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import utc_now
from app.core.config import get_settings
from app.core.errors import ConflictError, RateLimitedError
from app.credits.models import SmsCreditPack
from app.db.session import system_session
from app.pricing.schema import PriceBody
from app.pricing.seed import V2_BODY
from app.promotions.codes import normalise, random_code
from app.promotions.engine import Candidate, Deal, Promotions, in_holdout, to_bps
from app.promotions.models import (
    LedgerKind,
    Promotion,
    PromotionClaim,
    PromotionLedger,
    PromotionPhone,
    PromotionStatus,
)
from app.promotions.offers import CodeContext, OfferService
from app.promotions.people import links, person_key
from app.promotions.schema import PromotionBody
from app.promotions.service import PromotionService, end_finished
from app.promotions.stats import economics, lift, stats, wilson
from app.tenants.models import Tenant, TenantUser
from app.users.models import User
from tests.test_entitlements import _tenant

BPS = 1000


@pytest.fixture(autouse=True)
def _pepper(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "promo_phone_pepper", SecretStr("q" * 40))


def promo_body(kind: str = "WELCOME_DEAL", **changes: Any) -> PromotionBody:
    now = utc_now()
    base: dict[str, Any] = {
        "type": kind,
        "name_en": "Test offer",
        "name_bn": "পরীক্ষা",
        "rule_en": "A test",
        "rule_bn": "পরীক্ষা",
        "audience": {"kind": "ALL"},
        "benefit": {"kind": "FEE_SET_BPS", "bps": 0, "cap_paisa": 50_000},
        "valid_from": now - timedelta(days=1),
        "valid_to": now + timedelta(days=30),
        "max_redemptions": 100,
        "per_shop_limit": 1,
        "budget_paisa": 1_000_000,
        "advertised": False,
        "holdout_bps": 0,
    }
    return PromotionBody.model_validate({**base, **changes})


async def _running(db: AsyncSession, kind: str = "WELCOME_DEAL", **changes: Any) -> Promotion:
    service = PromotionService(db, get_settings(), actor="test")
    row = await service.create(promo_body(kind, **changes))
    if kind == "COUPON":
        await service.add_code(row.id, random_code("T"))
    return await service.move(row.id, "activate")


async def _person(db: AsyncSession, tenant_id: uuid.UUID, phone: str) -> uuid.UUID:
    """The shop's owner, with this phone proved."""
    user = User(phone_search_hmac=uuid.uuid4().hex)
    db.add(user)
    await db.flush()
    db.add(TenantUser(tenant_id=tenant_id, user_id=user.id, role="OWNER", is_active=True))
    db.add(
        PromotionPhone(
            tenant_id=tenant_id,
            user_id=user.id,
            person_key=person_key(get_settings(), phone),
            last2=phone[-2:],
            code_hash="x",
            code_expires_at=utc_now(),
            verified_at=utc_now(),
        )
    )
    await db.flush()
    return user.id


async def _claim(db: AsyncSession, promotion: Promotion, tenant_id: uuid.UUID) -> PromotionClaim:
    row = PromotionClaim(
        tenant_id=tenant_id,
        promotion_id=promotion.id,
        claim_key=f"test:{uuid.uuid4()}",
        expires_at=utc_now() + timedelta(days=5),
    )
    db.add(row)
    await db.flush()
    return row


def _hire(amount: int | None = 200_000, creator: uuid.UUID | None = None) -> Deal:
    return Deal("HIRE", amount, creator_tenant_id=creator, id=uuid.uuid4())


async def _ledger(db: AsyncSession, promotion: Promotion) -> dict[str, int]:
    rows = await db.execute(
        sa.select(PromotionLedger.kind, sa.func.sum(PromotionLedger.amount_paisa))
        .where(PromotionLedger.promotion_id == promotion.id)
        .group_by(PromotionLedger.kind)
    )
    return {kind: int(paisa) for kind, paisa in rows.tuples()}


async def _adds_up(db: AsyncSession, promotion: Promotion) -> int:
    """The budget counter repeats what the ledger says."""
    await db.refresh(promotion)
    book = await _ledger(db, promotion)
    known = sum(book.get(k, 0) for k in ("RESERVE", "HOLD", "GRANT")) - book.get("RELEASE", 0)
    assert promotion.used_paisa == known, book
    return promotion.used_paisa


def some_phone() -> str:
    return f"017{uuid.uuid4().int % 10**8:08d}"


# ======================================================================= pure


@pytest.mark.parametrize(
    ("raw", "wanted"),
    [
        ("eid-২০২৬", "E1D2026"),
        ("EID 2026", "E1D2026"),
        (" hello ", "HE110"),
        ("O0o0O", "00000"),
        ("abc", None),
        ("way-too-long-code", None),
        ("ABC!DE", None),
        (None, None),
    ],
)
def test_a_code_reads_the_same_however_it_is_typed(raw: str | None, wanted: str | None) -> None:
    assert normalise(raw) == wanted


def test_made_codes_have_no_look_alikes() -> None:
    for _ in range(200):
        code = random_code("EAD")
        assert code.startswith("EAD") and not set(code) & set("01OIL") and normalise(code) == code


def test_the_comparison_group_is_stable_and_about_the_right_size() -> None:
    promotion = uuid.uuid4()
    shops = [uuid.uuid4() for _ in range(4000)]
    group = {shop for shop in shops if in_holdout(promotion, shop, 1000)}
    assert group == {shop for shop in shops if in_holdout(promotion, shop, 1000)}
    assert 300 < len(group) < 500
    # A larger group keeps everybody who was in it; another promotion draws its own.
    assert group <= {shop for shop in shops if in_holdout(promotion, shop, 2000)}
    assert group != {shop for shop in shops if in_holdout(uuid.uuid4(), shop, 1000)}
    assert not any(in_holdout(promotion, shop, 0) for shop in shops)


def test_the_wilson_interval_and_the_lift_match_known_values() -> None:
    low, high = wilson(10, 100)
    assert (round(low, 4), round(high, 4)) == (0.0552, 0.1744)
    assert wilson(0, 0) == (0.0, 1.0)
    # Newcombe (1998), table II, method 10, example (a): 56/70 against 48/80.
    small = lift((56, 70), (48, 80))
    assert small["enough_data"] is False and "lift" not in small
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.promotions.stats.MIN_ARM", 70)
        found = lift((56, 70), (48, 80))
    assert (found["lift"], found["low"], found["high"]) == (0.2, 0.0524, 0.3339)


def test_the_simulation_matches_the_hand_calculation() -> None:
    prices = PriceBody.model_validate(V2_BODY)
    seen = economics(promo_body(), prices, median_paisa=200_000, deals=30)
    assert seen["cost_per_use_paisa"] == 20_000 and seen["estimate"] is False
    assert abs(seen["break_even_paisa"] - 234_000) < 1_000
    assert seen["worst_case_paisa"] == 1_000_000
    # Too few deals to know the usual size: the cap, and it says so.
    guess = economics(promo_body(), prices, median_paisa=200_000, deals=29)
    assert guess["cost_per_use_paisa"] == 50_000 and guess["estimate"] is True


def test_the_console_shows_these_numbers() -> None:
    """``apps/web/tests/admin-promos.test.mjs`` checks the math panel against this file."""
    path = Path(__file__).parents[2] / "apps/web/tests/fixtures/promotion-math.json"
    prices = PriceBody.model_validate(V2_BODY)
    sms = {"kind": "CREDIT_GRANT", "sms": 100}
    cases = [(promo_body(), 30), (promo_body(), 3), (promo_body("COUPON", benefit=sms), 30)]
    wanted = [economics(body, prices, median_paisa=200_000, deals=deals) for body, deals in cases]
    assert [case["answer"] for case in json.loads(path.read_text(encoding="utf-8"))] == wanted


@pytest.mark.parametrize(
    "changes",
    [
        {"valid_to": utc_now() + timedelta(days=300)},
        {"advertised": True, "holdout_bps": 500},
        {"budget_paisa": 0},
        {"benefit": {"kind": "CREDIT_GRANT", "sms": 10}},
        {"audience": {"kind": "NEW_SHOPS"}},
        {"type": "AD_BONUS"},
        {"type": "FEE_HOLIDAY"},
        {"type": "REFERRAL"},
        {"type": "COUPON", "per_shop_limit": 2},
    ],
)
def test_a_promotion_without_its_limits_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        promo_body(**changes)


def test_a_benefit_never_raises_the_fee_and_ties_have_an_order() -> None:
    assert to_bps({"kind": "FEE_SET_BPS", "bps": 1500}, 1000) == 1000
    assert to_bps({"kind": "FEE_PERCENT_OFF", "percent": 50}, 1000) == 500
    assert to_bps({"kind": "CREDIT_GRANT"}, 1000) is None
    rows = [Promotion(type=kind) for kind in ("COUPON", "REFERRAL", "FEE_HOLIDAY", "WELCOME_DEAL")]
    assert [Candidate(row, 0, 1).order for row in rows] == [2, 1, 0, 0]


# ===================================================================== engine


async def test_a_deal_gets_one_promotion_the_best_and_ties_go_in_order(
    system_db: AsyncSession,
) -> None:
    db, engine = system_db, Promotions(system_db, get_settings())
    shop = await _tenant(db, "Best Of")
    await _person(db, shop, some_phone())
    welcome = await _running(db)
    reward = await _running(db, "REFERRAL", conditions={"trigger_min_paisa": 100_000})
    coupon = await _running(db, "COUPON")
    claims = [await _claim(db, row, shop) for row in (coupon, reward)]

    found, _ = await engine.candidates(shop, _hire(), bps=BPS, now=utc_now())
    assert [c.promotion.id for c in found] == [welcome.id, reward.id, coupon.id]
    assert {c.discount_paisa for c in found} == {20_000}

    better = await _running(
        db, "COUPON", benefit={"kind": "FEE_SET_BPS", "bps": 0, "cap_paisa": 90_000}
    )
    await _claim(db, better, shop)
    # Above the first caps the larger code wins, alone.
    use = await engine.reserve(shop, _hire(1_000_000), bps=BPS)
    assert use is not None and use.promotion_id == better.id and use.reserved_paisa == 90_000
    assert [await _adds_up(db, p) for p in (welcome, reward, coupon, better)] == [0, 0, 0, 90_000]
    # The next deals take the others one by one, then nothing is left.
    order = []
    for _ in range(4):
        use = await engine.reserve(shop, _hire(), bps=BPS)
        order.append(use.promotion_id if use else None)
    assert order == [welcome.id, reward.id, coupon.id, None]
    for claim in claims:
        await db.refresh(claim)
        assert claim.used_at is not None


async def test_a_deal_settles_for_less_is_rechecked_or_called_off(system_db: AsyncSession) -> None:
    db, engine = system_db, Promotions(system_db, get_settings())
    promotion = await _running(db, "COUPON")
    shop = await _tenant(db, "Part Paid")
    claim = await _claim(db, promotion, shop)
    deal = _hire(400_000)
    assert deal.id is not None
    use = await engine.reserve(shop, deal, bps=BPS)
    assert use is not None and await _adds_up(db, promotion) == 40_000

    # Called off: as if the code was never used.
    await engine.release("HIRE", deal.id)
    await engine.release("HIRE", deal.id)
    await db.refresh(promotion)
    await db.refresh(claim)
    assert (use.state, claim.used_at, promotion.redemption_count) == ("RELEASED", None, 0)
    assert await _adds_up(db, promotion) == 0

    # A CPM hire: the cap was reserved, half of it was earned, a recheck lowers that again.
    cpm = _hire(400_000)
    assert cpm.id is not None
    use = await engine.reserve(shop, cpm, bps=BPS)
    assert use is not None
    await engine.settle("HIRE", cpm.id, 200_000, bps=BPS)
    assert (use.state, use.consumed_paisa) == ("CONSUMED", 20_000)
    assert await _adds_up(db, promotion) == 20_000
    await engine.settle("HIRE", cpm.id, 200_000, bps=BPS)
    await engine.settle("HIRE", cpm.id, 150_000, bps=BPS)
    assert use.consumed_paisa == 15_000 and await _adds_up(db, promotion) == 15_000
    assert (await _ledger(db, promotion))["CONSUME"] == 20_000  # written once
    await engine.release("HIRE", cpm.id)  # too late: it settled
    assert use.state == "CONSUMED"


async def test_a_commission_contract_saves_until_its_cap(system_db: AsyncSession) -> None:
    db, engine = system_db, Promotions(system_db, get_settings())
    promotion = await _running(db, "COUPON")
    shop = await _tenant(db, "Contract Cap")
    await _claim(db, promotion, shop)
    contract = uuid.uuid4()
    use = await engine.reserve(shop, Deal("COMMISSION", None, id=contract), bps=BPS)
    assert use is not None and use.reserved_paisa == 50_000
    first, second, third = (uuid.uuid4() for _ in range(3))
    assert await engine.take(contract, first, 300_000, bps=BPS) == (30_000, promotion.id)
    # The order came back: the next ones get that room. Taking it back again adds nothing.
    await engine.give_back(contract, first, 30_000)
    await engine.give_back(contract, first, 30_000)
    assert await _adds_up(db, promotion) == 50_000
    assert await engine.take(contract, second, 400_000, bps=BPS) == (40_000, promotion.id)
    assert await engine.take(contract, third, 400_000, bps=BPS) == (10_000, promotion.id)
    assert await engine.take(contract, uuid.uuid4(), 400_000, bps=BPS) == (0, None)
    assert use.state == "CONSUMED" and await _adds_up(db, promotion) == 50_000

    # Another contract whose window ends unused gives everything back.
    other = await _tenant(db, "Contract Window")
    claim = await _claim(db, promotion, other)
    late = uuid.uuid4()
    await engine.reserve(other, Deal("COMMISSION", None, id=late), bps=BPS)
    assert await engine.close_windows(utc_now() + timedelta(days=6)) >= 1
    assert await engine.take(late, uuid.uuid4(), 400_000, bps=BPS) == (0, None)
    await db.refresh(claim)
    assert claim.used_at is None and await _adds_up(db, promotion) == 50_000


async def test_one_person_with_two_shops_gets_one_welcome(system_db: AsyncSession) -> None:
    db, engine = system_db, Promotions(system_db, get_settings())
    promotion = await _running(db)
    one, two = await _tenant(db, "Person One"), await _tenant(db, "Person Two")
    best, locked = await engine.preview(one, _hire(), bps=BPS)
    assert best is None and locked is not None and locked.reason == "VERIFY_PHONE"
    phone = some_phone()
    await _person(db, one, phone)
    await _person(db, two, f"+88{phone[:5]}-{phone[5:]}")
    assert await engine.reserve(one, _hire(), bps=BPS) is not None
    _, refused = await engine.candidates(two, _hire(), bps=BPS, now=utc_now())
    assert [r.reason for r in refused] == ["USED"]
    assert await engine.reserve(two, _hire(), bps=BPS) is None
    # The first account is deleted: its proof goes, the use still counts.
    await db.execute(sa.delete(PromotionPhone).where(PromotionPhone.tenant_id == one))
    assert await engine.reserve(two, _hire(), bps=BPS) is None
    third = await _tenant(db, "Somebody Else")
    await _person(db, third, some_phone())
    assert await engine.reserve(third, _hire(), bps=BPS) is not None
    await db.refresh(promotion)
    assert promotion.redemption_count == 2


async def test_a_holiday_stops_at_the_shops_own_cap(system_db: AsyncSession) -> None:
    db, engine = system_db, Promotions(system_db, get_settings())
    await _running(
        db,
        "FEE_HOLIDAY",
        per_shop_limit=20,
        conditions={"shop_cap_paisa": 60_000, "days_after_signup": 7},
    )
    shop = await _tenant(db, "Holiday")
    await _person(db, shop, some_phone())
    saved = []
    for _ in range(3):
        use = await engine.reserve(shop, _hire(400_000), bps=BPS)
        saved.append(use.reserved_paisa if use else 0)
    assert saved == [40_000, 20_000, 0]
    late = await _tenant(db, "Too Late")
    await _person(db, late, some_phone())
    (await db.get_one(Tenant, late)).created_at = utc_now() - timedelta(days=8)
    await db.flush()
    assert await engine.reserve(late, _hire(), bps=BPS) is None


async def test_a_shop_linked_to_its_creator_gets_nothing(system_db: AsyncSession) -> None:
    db, engine = system_db, Promotions(system_db, get_settings())
    promotion = await _running(db)
    shop, creator = await _tenant(db, "Linked Shop"), await _tenant(db, "Linked Creator")
    stranger = await _tenant(db, "Stranger")
    user = await _person(db, shop, some_phone())
    assert await links(db, get_settings(), shop, creator, now=utc_now()) == []
    db.add(TenantUser(tenant_id=creator, user_id=user, role="PACKER", is_active=True))
    await db.flush()
    assert await links(db, get_settings(), shop, creator, now=utc_now()) == ["OWNER", "PHONE"]
    assert await engine.preview(shop, _hire(creator=creator), bps=BPS) == (None, None)
    assert await engine.reserve(shop, _hire(creator=creator), bps=BPS) is None
    assert await _adds_up(db, promotion) == 0
    assert await engine.reserve(shop, _hire(creator=stranger), bps=BPS) is not None


async def test_the_comparison_group_pays_the_normal_fee_and_is_noted_once(
    system_db: AsyncSession,
) -> None:
    db, engine = system_db, Promotions(system_db, get_settings())
    promotion = await _running(db, holdout_bps=5000)
    shop = await _tenant(db, "Compared")
    while not in_holdout(promotion.id, shop, 5000):
        shop = await _tenant(db, "Compared")
    await _person(db, shop, some_phone())
    assert await engine.preview(shop, _hire(), bps=BPS) == (None, None)
    for _ in range(2):
        assert await engine.reserve(shop, _hire(), bps=BPS) is None
    seen = await stats(db, promotion, utc_now())
    assert (seen["uses"], seen["cost_paisa"]) == (0, 0)
    assert seen["lift"]["holdout_shops"] == 1 and seen["lift"]["enough_data"] is False


async def test_two_deals_at_one_moment_cannot_take_the_last_of_a_budget(settings: Any) -> None:
    async with system_session("test: a small budget") as db:
        shops = [await _tenant(db, f"Race {i}") for i in range(2)]
        promotion = await _running(db, "COUPON", budget_paisa=30_000)
        for shop in shops:
            await _claim(db, promotion, shop)
        promotion_id = promotion.id

    async def take(shop: uuid.UUID) -> bool:
        async with system_session("test: one of two deals") as db:
            return await Promotions(db, get_settings()).reserve(shop, _hire(), bps=BPS) is not None

    assert sorted(await asyncio.gather(*(take(shop) for shop in shops))) == [False, True]
    async with system_session("test: after the race") as db:
        row = await db.get_one(Promotion, promotion_id)
        assert (row.status, row.redemption_count) == ("EXHAUSTED", 1)
        assert await _adds_up(db, row) == 20_000
        told = await db.scalars(
            sa.select(OutboxEvent.payload).where(
                OutboxEvent.topic == str(OutboxTopic.PROMOTION_CHANGED)
            )
        )
        events = [p["event"] for p in told if p["promotion_id"] == str(promotion_id)]
        assert events == ["EXHAUSTED"]


async def test_a_held_use_is_paid_back_when_cleared_and_freed_when_refused(
    system_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    db, engine = system_db, Promotions(system_db, get_settings())
    service = PromotionService(db, get_settings(), actor="reviewer")

    async def rate(*_: Any) -> int:
        return BPS

    monkeypatch.setattr(PromotionService, "_deal_bps", rate)  # these deals have no own row
    promotion = await _running(db)
    creator = await _tenant(db, "Busy Creator")
    uses = []
    for i in range(8):
        shop = await _tenant(db, f"Young {i}")
        await _person(db, shop, some_phone())
        use = await engine.reserve(shop, _hire(creator=creator), bps=BPS)
        assert use is not None
        uses.append(use)
    assert [use.state for use in uses] == ["RESERVED"] * 5 + ["HELD"] * 3
    assert uses[5].flags == {"creator_young_shop_deals": 5}
    settled, waiting, refused = uses[5:]

    # It settled at the normal fee first: the whole discount comes back as a credit.
    await engine.settle("HIRE", settled.deal_id, 200_000, bps=BPS)
    assert (settled.state, settled.consumed_paisa) == ("HELD", 0)
    await service.decide(settled.id, clear=True, reason="a real shop")
    assert (settled.state, settled.credited_paisa, settled.credited_to) == (
        "CONSUMED",
        20_000,
        "INVOICE",
    )
    # Cleared before it settles: paid back then.
    await service.decide(waiting.id, clear=True, reason="a real shop")
    assert (waiting.state, waiting.credited_paisa) == ("RESERVED", 0)
    await engine.settle("HIRE", waiting.deal_id, 100_000, bps=BPS)
    assert (waiting.state, waiting.credited_paisa) == ("CONSUMED", 10_000)
    await service.decide(refused.id, clear=False, reason="same people")
    assert (refused.state, refused.credited_paisa) == ("RELEASED", 0)
    with pytest.raises(ConflictError):
        await service.decide(refused.id, clear=True, reason="again")
    assert await _adds_up(db, promotion) == 5 * 20_000 + 20_000 + 10_000
    book = await _ledger(db, promotion)
    assert (book["HOLD"], book["CLEAR"]) == (60_000, 40_000)


async def test_the_ledger_is_append_only_and_offers_end_by_the_clock(
    system_db: AsyncSession,
) -> None:
    db = system_db
    promotion = await _running(db, "COUPON")
    shop = await _tenant(db, "Ledger")
    await _claim(db, promotion, shop)
    await Promotions(db, get_settings()).reserve(shop, _hire(), bps=BPS)
    await end_finished(db, utc_now())
    await db.refresh(promotion)
    assert promotion.status == PromotionStatus.ACTIVE
    assert await end_finished(db, utc_now() + timedelta(days=31)) >= 1
    await db.refresh(promotion)
    assert promotion.status == PromotionStatus.ENDED
    row = await db.scalar(
        sa.select(PromotionLedger).where(PromotionLedger.promotion_id == promotion.id)
    )
    assert row is not None and row.kind == LedgerKind.RESERVE
    row.amount_paisa = 1
    with pytest.raises(ValueError, match="append-only"):
        await db.flush()


# ====================================================================== codes


async def test_a_code_says_exactly_what_is_wrong(system_db: AsyncSession) -> None:
    db = system_db
    service = PromotionService(db, get_settings(), actor="test")
    offers = OfferService(db, get_settings(), limiter=RateLimiter())
    shop = await _tenant(db, "Code Shop")
    deal = CodeContext("DEAL", "HIRE", 200_000)  # type: ignore[arg-type]

    async def coupon(name: str, **changes: Any) -> Promotion:
        row = await service.create(promo_body("COUPON", **changes))
        await service.add_code(row.id, name)
        return row

    async def answer(code: str, context: CodeContext = deal) -> str:
        found = await offers.check(shop, code, context, client_ip=str(shop))
        assert found.message_en and found.message_bn
        return found.result

    tag = random_code()[:5]
    good = await coupon(f"{tag}A")
    assert await answer(f"{tag}A") == "UNKNOWN"  # a draft is nobody's business
    await service.move(good.id, "activate")
    assert await answer(f"{tag.lower()}-a") == "OK"
    assert (await offers.check(shop, f"{tag}A", deal, client_ip=None)).saved_paisa == 20_000
    assert await answer(f"{tag}A", CodeContext("WORKSTATION")) == "OTHER_PLACE"
    await service.move(good.id, "pause")
    assert await answer(f"{tag}A") == "NOT_RUNNING"
    await service.move(good.id, "resume")
    small = await coupon(f"{tag}B", conditions={"min_deal_paisa": 300_000})
    other = await coupon(f"{tag}C", audience={"kind": "DISTRICTS", "districts": ["Sylhet"]})
    kind = await coupon(f"{tag}D", conditions={"deal_types": ["SPONSOR"]})
    later = await coupon(f"{tag}E", valid_from=utc_now() + timedelta(days=2))
    gone = await coupon(f"{tag}F")
    for row in (small, other, kind, later, gone):
        await service.move(row.id, "activate")
    await service.move(gone.id, "end")
    wanted = {
        "B": "MIN_DEAL",
        "C": "AUDIENCE",
        "D": "DEAL_TYPE",
        "E": "NOT_STARTED",
        "F": "ENDED",
    }
    assert {end: await answer(f"{tag}{end}") for end in wanted} == wanted

    # Applied: kept for the next deal, the same answer again, then used.
    for _ in range(2):
        assert (await offers.apply(shop, f"{tag}A", deal, client_ip=None)).result == "OK"
    assert await Promotions(db, get_settings()).reserve(shop, _hire(), bps=BPS) is not None
    assert await answer(f"{tag}A") == "USED"
    (mine,) = [i for i in (await offers.mine(shop))["used"] if i["id"] == good.id]
    assert mine["name_en"] == "Test offer"


async def test_a_bulk_code_gives_credit_to_one_shop(system_db: AsyncSession) -> None:
    db = system_db
    service = PromotionService(db, get_settings(), actor="test")
    offers = OfferService(db, get_settings(), limiter=RateLimiter())
    gift = await service.create(
        promo_body("COUPON", benefit={"kind": "CREDIT_GRANT", "sms": 100, "valid_days": 30})
    )
    with pytest.raises(ConflictError):
        await service.move(gift.id, "activate")  # no code yet
    codes = await service.make_codes(gift.id, count=50, prefix="FB", channel="facebook")
    assert len({row.code_normalised for row in codes}) == 50
    await service.move(gift.id, "activate")
    one, two = await _tenant(db, "Credit One"), await _tenant(db, "Credit Two")
    place = CodeContext("WORKSTATION")
    done = await offers.apply(one, codes[0].code, place, client_ip=None)
    assert (done.result, done.sms) == ("APPLIED", 100)
    assert (await offers.apply(one, codes[0].code, place, client_ip=None)).result == "USED"
    assert (await offers.apply(two, codes[0].code, place, client_ip=None)).result == "TAKEN"
    pack = await db.scalar(sa.select(SmsCreditPack).where(SmsCreditPack.tenant_id == one))
    assert pack is not None and pack.granted_by == "promotion"
    cost = PriceBody.model_validate(V2_BODY).cost_basis.sms_paisa * 100
    assert await _adds_up(db, gift) == cost


async def test_guessing_codes_is_stopped(system_db: AsyncSession) -> None:
    offers = OfferService(system_db, get_settings(), limiter=RateLimiter())
    place, network = CodeContext("WORKSTATION"), str(uuid.uuid4())
    for number in range(5):
        shop = await _tenant(system_db, f"Guesser {number}")
        for _ in range(10):
            wrong = await offers.check(shop, "WRONG99", place, client_ip=network)
            assert wrong.result == "UNKNOWN"
        with pytest.raises(RateLimitedError) as caught:
            await offers.check(shop, "WRONG99", place, client_ip=str(number))
        assert "ভুল কোড" in str(caught.value.message_bn)
    # A sixth shop on that network is stopped at once.
    fresh = await _tenant(system_db, "Guesser 6")
    with pytest.raises(RateLimitedError):
        await offers.check(fresh, "WRONG99", place, client_ip=network)
