"""V6 WP-H0.2: the pure hire settlement engine (spec §2.3, H4, Appendix A.1).

Table-driven: every expected amount is computed here independently with
``Fraction`` floors, never by calling the engine's own helpers.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime, timedelta
from fractions import Fraction

import pytest

from app.hires.settlement import (
    AWAITING_READING,
    Clicks,
    SettleContext,
    Snapshot,
    recheck,
    recheck_due,
    settle,
    views_at,
)
from app.hires.terms import (
    CpaTerms,
    CpcTerms,
    CpmTerms,
    FlatPlusCpmTerms,
    FlatTerms,
    HybridTerms,
    parse_terms,
    ugc_price_paisa,
)
from app.market.terms import TermsV1

PUB = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
NO_CLICKS = Clicks()


def ctx(**kw: object) -> SettleContext:
    base: dict[str, object] = {"published_at": PUB, "seller_fee_bps": 1000, "creator_fee_bps": 500}
    base.update(kw)
    return SettleContext(**base)  # type: ignore[arg-type]


def floor(numerator: int, denominator: int) -> int:
    return math.floor(Fraction(numerator, denominator))


def fee(amount: int, bps: int) -> int:
    """ecomsbd's fee rounds half up; every other share rounds down."""
    return floor(2 * amount * bps + 10_000, 20_000)


def at_day(days: float, views: int, level: str = "L1") -> Snapshot:
    return Snapshot(read_at=PUB + timedelta(days=days), views=views, source_level=level)


# --------------------------------------------------------------- A.1 ---


def test_appendix_a1_cpm_settles_exactly() -> None:
    terms = CpmTerms(rate_per_1000_paisa=15_000, cap_paisa=800_000)
    snaps = [at_day(1, 9_000), at_day(3, 30_000), at_day(7, 42_300)]
    s = settle(terms, snaps, NO_CLICKS, [], context=ctx())
    assert s.state == "SETTLED"
    assert s.gross_paisa == 634_500  # ৳6,345
    assert s.holdback_paisa == 126_900  # ৳1,269
    assert s.payable_now_paisa == 507_600  # ৳5,076
    assert s.refund_seller_paisa == 800_000 - 634_500
    released = recheck(terms, s, [*snaps, at_day(30, 40_100)], context=ctx())
    assert released.state == "RELEASED"
    assert released.released_paisa == 126_900
    assert released.refund_seller_paisa == 0
    reduced = recheck(terms, s, [*snaps, at_day(30, 36_000)], context=ctx())
    assert reduced.state == "REDUCED"
    assert reduced.released_paisa == 108_000  # ৳1,080
    assert reduced.refund_seller_paisa == 18_900


# --------------------------------------------------------- CPM grid ---

CPM_RATES = [100, 15_000, 25_000, 99_999, 123_457]
CPM_VIEWS = [0, 1, 999, 42_300, 1_000_000, 7_777_777]
CPM_CAPS = [1, 500_000, 800_000, 10_000_000]


@pytest.mark.parametrize("rate", CPM_RATES)
@pytest.mark.parametrize("views", CPM_VIEWS)
@pytest.mark.parametrize("cap", CPM_CAPS)
def test_cpm_grid(rate: int, views: int, cap: int) -> None:
    terms = CpmTerms(rate_per_1000_paisa=rate, cap_paisa=cap)
    s = settle(terms, [at_day(7, views)], NO_CLICKS, [], context=ctx())
    gross = min(cap, floor(rate * views, 1000))
    holdback = floor(gross * 2000, 10_000) if gross else 0
    assert (s.gross_paisa, s.holdback_paisa) == (gross, holdback)
    assert s.payable_now_paisa == gross - holdback
    assert s.fee_seller_paisa == fee(gross, 1000)
    assert s.fee_creator_paisa == fee(gross - holdback, 500)
    assert s.refund_seller_paisa == cap - gross
    assert s.fee_seller_refund_paisa == fee(cap, 1000) - s.fee_seller_paisa
    assert s.gross_paisa <= cap


# ------------------------------------------------- FLAT + CPM grid ---


@pytest.mark.parametrize("base", [1_000, 300_000])
@pytest.mark.parametrize("threshold", [0, 10_000, 50_000])
@pytest.mark.parametrize("views", [0, 9_999, 10_001, 50_000, 2_000_000])
@pytest.mark.parametrize("cap", [300_000, 900_000])
def test_flat_plus_cpm_grid(base: int, threshold: int, views: int, cap: int) -> None:
    terms = FlatPlusCpmTerms(
        base_paisa=base, rate_per_1000_paisa=12_000, threshold_views=threshold, cap_paisa=cap
    )
    s = settle(terms, [at_day(7, views)], NO_CLICKS, [], context=ctx())
    above = max(0, views - threshold)
    gross = base + min(cap - base, floor(12_000 * above, 1000))
    assert s.gross_paisa == gross
    assert s.gross_paisa <= cap
    assert s.holdback_paisa == floor(gross * 2000, 10_000)


# --------------------------------------------------------- CPC grid ---


@pytest.mark.parametrize(
    ("total", "bots", "rate", "cap", "expected"),
    [
        (0, 0, 500, 100_000, 0),
        (10, 0, 500, 100_000, 5_000),
        (10, 3, 500, 100_000, 3_500),
        (10, 10, 500, 100_000, 0),
        (10, 50, 500, 100_000, 0),  # more bots than clicks: never negative
        (300, 0, 500, 100_000, 100_000),  # capped
        (300, 100, 500, 100_000, 100_000),
        (199, 0, 500, 100_000, 99_500),
        (201, 1, 500, 100_000, 100_000),
        (1, 0, 1, 1, 1),
        (7, 2, 333, 10_000, 1_665),
        (1_000_000, 999_999, 1_200, 5_000_000, 1_200),
    ],
)
def test_cpc_excludes_bots_and_caps(
    total: int, bots: int, rate: int, cap: int, expected: int
) -> None:
    terms = CpcTerms(rate_per_click_paisa=rate, cap_paisa=cap)
    s = settle(terms, [], Clicks(total=total, bots=bots), [], context=ctx())
    assert s.gross_paisa == expected
    assert s.holdback_paisa == 0  # ecomsbd-tracked clicks: nothing for a platform to remove
    assert s.payable_now_paisa == expected
    assert s.clicks_verified == max(0, total - bots)


# ----------------------------------------------------------- FLAT ---


@pytest.mark.parametrize("price", [1, 99, 300_000, 1_234_567])
@pytest.mark.parametrize("settle_days", [7, 14, 30])
def test_flat_live_on_settle_day(price: int, settle_days: int) -> None:
    terms = FlatTerms(price_paisa=price, settle_days=settle_days)
    s = settle(terms, [], NO_CLICKS, [], context=ctx())
    assert s.gross_paisa == price
    assert s.holdback_paisa == floor(price * 2000, 10_000)
    assert s.refund_seller_paisa == 0


@pytest.mark.parametrize(
    ("removed_days", "settle_days", "expected_gross"),
    [(1, 7, 0), (6.9, 7, 0), (7.1, 7, 300_000), (13, 14, 0), (15, 14, 300_000), (29, 30, 0)],
)
def test_flat_removed_before_the_settle_day_pays_nothing(
    removed_days: float, settle_days: int, expected_gross: int
) -> None:
    terms = FlatTerms(price_paisa=300_000, settle_days=settle_days)
    removed = PUB + timedelta(days=removed_days)
    s = settle(terms, [], NO_CLICKS, [], context=ctx(removed_at=removed))
    assert s.gross_paisa == expected_gross
    assert s.removed_early is (expected_gross == 0)
    if s.removed_early:
        assert s.holdback_paisa == 0
        assert s.refund_seller_paisa == 300_000
        assert s.fee_seller_refund_paisa == 30_000


@pytest.mark.parametrize(
    ("licence", "expected"),
    [
        ("ORGANIC_90D", 200_000),
        ("PAID_ADS_90D", 300_000),
        ("PAID_ADS_1Y", 400_000),
        ("PERPETUAL", 600_000),
    ],
)
def test_ugc_licence_multiplier_and_full_price_on_approval(licence: str, expected: int) -> None:
    price = ugc_price_paisa(200_000, licence)
    assert price == expected
    terms = FlatTerms(price_paisa=price, licence=licence)
    s = settle(terms, [], NO_CLICKS, [], context=ctx(published_at=None, ugc=True))
    assert (s.gross_paisa, s.holdback_paisa, s.payable_now_paisa) == (expected, 0, expected)


def test_ugc_rounding_is_exact_on_odd_paisa() -> None:
    assert ugc_price_paisa(333, "PAID_ADS_90D") == 499  # 499.5 floored
    assert ugc_price_paisa(1, "PERPETUAL") == 3


# ------------------------------------------------- snapshot choice ---


@pytest.mark.parametrize(
    ("snaps", "expected"),
    [
        ([at_day(6.5, 100), at_day(7, 200)], 200),  # newest at the settle day
        ([at_day(6.5, 100)], 100),  # inside the 24 h window
        ([at_day(5, 100), at_day(8, 300)], 300),  # missed: first after, never interpolated
        ([at_day(5, 100), at_day(8, 300), at_day(9, 400)], 300),
        ([at_day(7, 999, "L0"), at_day(6.9, 150)], 150),  # creator-reported ignored
        ([at_day(7, 999, "L3"), at_day(7.5, 170)], 170),
        ([at_day(7, 500, "L2")], 500),  # creator-connected API counts
        ([at_day(6.99, 100), at_day(6.5, 50)], 100),  # order of rows does not matter
    ],
)
def test_views_at_settle_day(snaps: list[Snapshot], expected: int) -> None:
    due = PUB + timedelta(days=7)
    found = views_at(snaps, due)
    assert found is not None and found.views == expected


@pytest.mark.parametrize(
    "snaps",
    [[], [at_day(7, 999, "L0")], [at_day(3, 100), at_day(5.9, 200)], [at_day(9, 10, "L3")]],
)
def test_cpm_without_an_api_reading_waits(snaps: list[Snapshot]) -> None:
    terms = CpmTerms(rate_per_1000_paisa=15_000, cap_paisa=800_000)
    s = settle(terms, snaps, NO_CLICKS, [], context=ctx())
    assert s.state == AWAITING_READING
    assert s.gross_paisa == 0 and s.payable_now_paisa == 0
    assert s.funded_paisa == 800_000


def test_screenshots_never_settle_cpm_even_when_higher() -> None:
    terms = CpmTerms(rate_per_1000_paisa=10_000, cap_paisa=10_000_000)
    snaps = [at_day(7, 1_000_000, "L0"), at_day(7, 10_000, "L1")]
    assert settle(terms, snaps, NO_CLICKS, [], context=ctx()).gross_paisa == 100_000


# -------------------------------------------------- CPM removal ---


@pytest.mark.parametrize(
    ("snaps", "removed_days", "expected"),
    [
        ([at_day(1, 10_000), at_day(3, 20_000)], 4, 300_000),
        ([at_day(1, 10_000), at_day(3, 20_000), at_day(5, 99_000)], 4, 300_000),
        ([], 2, 0),
        ([at_day(1, 0)], 2, 0),
    ],
)
def test_cpm_removed_early_pays_views_until_removal(
    snaps: list[Snapshot], removed_days: float, expected: int
) -> None:
    terms = CpmTerms(rate_per_1000_paisa=15_000, cap_paisa=800_000)
    s = settle(
        terms, snaps, NO_CLICKS, [], context=ctx(removed_at=PUB + timedelta(days=removed_days))
    )
    assert s.state == "SETTLED" and s.removed_early
    assert s.gross_paisa == expected and s.holdback_paisa == 0


def test_flat_plus_cpm_removed_early_drops_the_flat_part() -> None:
    terms = FlatPlusCpmTerms(
        base_paisa=200_000, rate_per_1000_paisa=10_000, threshold_views=5_000, cap_paisa=900_000
    )
    s = settle(
        terms, [at_day(2, 25_000)], NO_CLICKS, [], context=ctx(removed_at=PUB + timedelta(days=3))
    )
    assert s.gross_paisa == 200_000  # CPM part only: 20,000 × ৳100/1,000
    assert s.holdback_paisa == 0


# ---------------------------------------------------- guarantees ---


@pytest.mark.parametrize(
    ("views", "met", "expected"),
    [
        (50_000, True, 500_000),
        (60_000, True, 600_000),
        (20_000, False, 200_000),
        (0, False, 0),
        (49_999, False, 499_990),
    ],
)
def test_min_guarantee_missed_pays_pro_rata(views: int, met: bool, expected: int) -> None:
    terms = CpmTerms(rate_per_1000_paisa=10_000, cap_paisa=600_000, min_guarantee_views=50_000)
    s = settle(terms, [at_day(7, views)], NO_CLICKS, [], context=ctx())
    assert s.gross_paisa == expected
    step = next(e for e in s.explain if e["step"] == "guarantee")
    assert step["met"] is met
    assert step["shortfall_views"] == max(0, 50_000 - views)


# --------------------------------------------------- holdback ---


@pytest.mark.parametrize(("integrity", "expected"), [(False, 126_900), (True, 317_250)])
def test_view_spike_extends_the_holdback_to_half(integrity: bool, expected: int) -> None:
    terms = CpmTerms(rate_per_1000_paisa=15_000, cap_paisa=800_000)
    s = settle(terms, [at_day(7, 42_300)], NO_CLICKS, [], context=ctx(integrity_hold=integrity))
    assert s.holdback_paisa == expected
    assert s.payable_now_paisa == 634_500 - expected


@pytest.mark.parametrize("bps", [0, 1, 1_999, 2_000, 5_000])
def test_holdback_share_is_configurable_and_floored(bps: int) -> None:
    terms = FlatTerms(price_paisa=123_457)
    s = settle(terms, [], NO_CLICKS, [], context=ctx(holdback_bps=bps))
    assert s.holdback_paisa == floor(123_457 * bps, 10_000)


# ----------------------------------------------------- recheck ---


@pytest.mark.parametrize(
    ("v_settle", "v_recheck", "state", "released"),
    [
        (42_300, 42_300, "RELEASED", 126_900),
        (42_300, 50_000, "RELEASED", 126_900),  # views grew
        (42_300, 38_070, "RELEASED", 126_900),  # exactly −10 %: not "fell more than 10 %"
        (42_300, 38_069, "REDUCED", floor(126_900 * 38_069, 42_300)),
        (42_300, 36_000, "REDUCED", 108_000),
        (42_300, 0, "REDUCED", 0),
        (10_000, 8_999, "REDUCED", floor(20_000 * 8_999, 10_000)),
        (10_000, 9_000, "RELEASED", 20_000),
    ],
)
def test_recheck_drop_rule(v_settle: int, v_recheck: int, state: str, released: int) -> None:
    terms = CpmTerms(
        rate_per_1000_paisa=15_000 if v_settle == 42_300 else 10_000, cap_paisa=10_000_000
    )
    s = settle(terms, [at_day(7, v_settle)], NO_CLICKS, [], context=ctx())
    r = recheck(terms, s, [at_day(7, v_settle), at_day(30, v_recheck)], context=ctx())
    assert r.state == state
    assert r.released_paisa == released
    assert r.released_paisa + r.refund_seller_paisa == s.holdback_paisa
    assert r.fee_creator_paisa == fee(released, 500)


def test_recheck_waits_for_an_api_reading() -> None:
    terms = CpmTerms(rate_per_1000_paisa=15_000, cap_paisa=800_000)
    s = settle(terms, [at_day(7, 42_300)], NO_CLICKS, [], context=ctx())
    r = recheck(terms, s, [at_day(7, 42_300), at_day(30, 1, "L0")], context=ctx())
    assert r.state == AWAITING_READING and r.released_paisa == 0


def test_cpm_removed_before_the_recheck_is_held_for_the_dispute() -> None:
    terms = CpmTerms(rate_per_1000_paisa=15_000, cap_paisa=800_000)
    s = settle(terms, [at_day(7, 42_300)], NO_CLICKS, [], context=ctx())
    r = recheck(terms, s, [at_day(7, 42_300)], context=ctx(removed_at=PUB + timedelta(days=20)))
    assert r.state == "HELD_FOR_DISPUTE"
    assert r.released_paisa == 0 and r.refund_seller_paisa == 0


@pytest.mark.parametrize(
    ("removed_days", "min_live", "state"),
    [
        (None, 30, "RELEASED"),
        (29, 30, "REFUNDED"),
        (31, 30, "RELEASED"),
        (45, 60, "REFUNDED"),
        (61, 60, "RELEASED"),
        (8, 30, "REFUNDED"),
    ],
)
def test_flat_live_recheck(removed_days: float | None, min_live: int, state: str) -> None:
    terms = FlatTerms(price_paisa=500_000, min_live_days=min_live)
    s = settle(terms, [], NO_CLICKS, [], context=ctx())
    removed = PUB + timedelta(days=removed_days) if removed_days is not None else None
    r = recheck(terms, s, [], context=ctx(removed_at=removed))
    assert r.state == state
    if state == "REFUNDED":
        assert (r.released_paisa, r.refund_seller_paisa) == (0, 100_000)
        assert r.fee_seller_refund_paisa == 10_000
    else:
        assert (r.released_paisa, r.refund_seller_paisa) == (100_000, 0)


@pytest.mark.parametrize(
    ("settle_days", "min_live", "expected_day"),
    [(7, 30, 30), (14, 30, 30), (30, 30, 60), (7, 45, 45), (30, 90, 90)],
)
def test_recheck_day(settle_days: int, min_live: int, expected_day: int) -> None:
    terms = FlatTerms(price_paisa=1, settle_days=settle_days, min_live_days=min_live)
    assert recheck_due(terms, PUB) == PUB + timedelta(days=expected_day)
    cpm = CpmTerms(rate_per_1000_paisa=1, cap_paisa=1, settle_days=settle_days)
    assert recheck_due(cpm, PUB) == PUB + timedelta(days=30 if settle_days < 30 else 60)


def test_nothing_held_releases_nothing() -> None:
    terms = CpcTerms(rate_per_click_paisa=100, cap_paisa=1_000)
    s = settle(terms, [], Clicks(total=5), [], context=ctx())
    r = recheck(terms, s, [], context=ctx())
    assert (r.state, r.released_paisa, r.refund_seller_paisa) == ("RELEASED", 0, 0)


# -------------------------------------------------- hybrid + CPA ---

V5_TERMS = TermsV1(rate_bps=1000)


@pytest.mark.parametrize(
    ("orders", "cpa"), [([], 0), ([10_000], 10_000), ([10_000, 2_500, 1], 12_501), ([0, -5], 0)]
)
def test_hybrid_adds_the_cpa_part_paid_by_the_v5_contract(orders: list[int], cpa: int) -> None:
    terms = HybridTerms(base=FlatTerms(price_paisa=300_000), cpa=CpaTerms(commission=V5_TERMS))
    s = settle(terms, [], NO_CLICKS, orders, context=ctx())
    assert s.gross_paisa == 300_000  # the hire's own money
    assert s.cpa_paisa == cpa  # the V5 commission engine's amounts, reported only
    assert s.funded_paisa == 300_000


def test_cpa_only_hire_funds_nothing_and_settles_nothing_itself() -> None:
    terms = CpaTerms(commission=V5_TERMS)
    s = settle(terms, [], NO_CLICKS, [5_000, 7_000], context=ctx())
    assert (s.gross_paisa, s.funded_paisa, s.fee_seller_paisa, s.cpa_paisa) == (0, 0, 0, 12_000)


def test_hybrid_with_cpm_base_reads_views_on_the_hire_settle_day() -> None:
    terms = HybridTerms(
        settle_days=14,
        base=CpmTerms(rate_per_1000_paisa=10_000, cap_paisa=1_000_000, settle_days=7),
        cpa=CpaTerms(commission=V5_TERMS),
    )
    assert terms.base.settle_days == 14
    s = settle(terms, [at_day(7, 90_000), at_day(14, 50_000)], NO_CLICKS, [1_000], context=ctx())
    assert s.gross_paisa == 500_000 and s.cpa_paisa == 1_000


# --------------------------------------------------------- fees ---


@pytest.mark.parametrize("seller_bps", [1000, 800, 500])
@pytest.mark.parametrize("gross_views", [0, 33_333, 100_000])
def test_seller_fee_per_plan_and_refund_of_the_unused_cap(
    seller_bps: int, gross_views: int
) -> None:
    terms = CpmTerms(rate_per_1000_paisa=7_000, cap_paisa=500_000)
    s = settle(
        terms, [at_day(7, gross_views)], NO_CLICKS, [], context=ctx(seller_fee_bps=seller_bps)
    )
    gross = min(500_000, floor(7_000 * gross_views, 1000))
    assert s.fee_funded_paisa == fee(500_000, seller_bps)
    assert s.fee_seller_paisa == fee(gross, seller_bps)
    assert s.fee_seller_paisa + s.fee_seller_refund_paisa == s.fee_funded_paisa
    assert s.gross_paisa + s.refund_seller_paisa == s.funded_paisa


# ------------------------------------------------- property check ---


def test_random_settlements_balance() -> None:
    rng = random.Random(6)
    for _ in range(400):
        kind = rng.choice(["FLAT", "CPM", "FLAT_PLUS_CPM", "CPC"])
        cap = rng.randint(1, 5_000_000)
        raw: dict[str, object]
        if kind == "FLAT":
            raw = {"model": "FLAT", "price_paisa": cap}
        elif kind == "CPM":
            raw = {"model": "CPM", "rate_per_1000_paisa": rng.randint(1, 50_000), "cap_paisa": cap}
        elif kind == "FLAT_PLUS_CPM":
            raw = {
                "model": "FLAT_PLUS_CPM",
                "base_paisa": rng.randint(1, cap),
                "rate_per_1000_paisa": rng.randint(1, 50_000),
                "threshold_views": rng.randint(0, 100_000),
                "cap_paisa": cap,
            }
        else:
            raw = {"model": "CPC", "rate_per_click_paisa": rng.randint(1, 2_000), "cap_paisa": cap}
        raw["settle_days"] = rng.choice([7, 14, 30])
        terms = parse_terms(raw)
        v_settle = rng.randint(0, 3_000_000)
        snaps = [at_day(terms.settle_days, v_settle)]
        c = ctx(seller_fee_bps=rng.choice([1000, 800, 500]), integrity_hold=rng.random() < 0.2)
        s = settle(
            terms,
            snaps,
            Clicks(total=rng.randint(0, 9_000), bots=rng.randint(0, 900)),
            [],
            context=c,
        )
        assert 0 <= s.gross_paisa <= s.funded_paisa
        assert s.payable_now_paisa + s.holdback_paisa == s.gross_paisa
        assert s.gross_paisa + s.refund_seller_paisa == s.funded_paisa
        assert s.fee_seller_paisa + s.fee_seller_refund_paisa == s.fee_funded_paisa
        v_recheck = rng.randint(0, 3_000_000)
        r = recheck(terms, s, [*snaps, at_day(90, v_recheck)], context=c)
        if r.state in ("RELEASED", "REDUCED", "REFUNDED"):
            assert r.released_paisa + r.refund_seller_paisa == s.holdback_paisa
            assert 0 <= r.released_paisa <= s.holdback_paisa
