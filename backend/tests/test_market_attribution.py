"""V5 Phase M3: attribution, the commission engine and state machine, holds,
integrity and profit.

* WP-M3.2 ``compute()``: hand-checked cases plus a generated grid of 400+
  cases (partial delivery, discount allocation, tiers, caps, bonus, FIXED,
  zero base, fee and TDS) checked against the §3.5 rules and invariants
  (allocations sum exactly; no paisa is created or lost).
* WP-M3.1 ``rules.decide`` v1 for every precedence and window case; code
  detection; composer code, seller tag (lock at BOOKED), claims, chat-text
  code on a draft, the landing form → draft → confirm (LANDING).
* WP-M3.3 TRACKED → PENDING → EARNED (hold) → RELEASABLE with the fake
  courier through the consignment service; returns before delivery, after
  delivery before release (VOID) and after release (clawback); partial
  delivery with and without item counts; replays add nothing; the profit
  snapshot shows the commission and fee; the fan-out enqueues the outcome.
* WP-M3.4 Kaplan-Meier on synthetic data (censoring), integrity rules
  (self-purchase VOID, customer burst hold), Beta Monte Carlo, review score.
"""

from __future__ import annotations

import itertools
import random
import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.market.jobs  # noqa: F401  (handlers + consumers, as the worker does)
from app.attribution.codes import detect_codes, normalize_code
from app.attribution.models import AttributionMethod, MarketOrderAttribution
from app.attribution.rules import FIELD, TEXT, Candidate, decide
from app.commissions.engine import Line, ListingScope, allocate, compute
from app.commissions.hold import hold_from_observations, kaplan_meier, zone_of
from app.commissions.integrity import beta_exceed_probability, is_return_anomaly, review_score
from app.commissions.models import (
    CommissionState,
    MarketCommission,
    MarketCommissionAdjustment,
    MarketCommissionTransition,
)
from app.commissions.service import CommissionService
from app.common.feature_flags import FeatureFlag, FlagKey
from app.common.outbox import OutboxEvent, OutboxTopic
from app.consignments.models import Consignment, ConsignmentStatus
from app.core.clock import DHAKA, utc_now
from app.core.context import use_context
from app.db.session import system_session
from app.market.terms import TermsTier, TermsV1
from app.profit.models import ProfitSnapshot
from tests.test_auth_flow import auth_header
from tests.test_market_deals import _live, _ready, _take
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)

LANDING_TEST_KEY = "l" * 40


async def _post_landing(
    client: AsyncClient,
    body: dict[str, Any],
    *,
    ip: str = "203.0.113.9",
    key: str = LANDING_TEST_KEY,
) -> Any:
    """The web route's post (WP-M7.1 follow-up D3): the form plus the visitor's
    address, signed with ``MARKET_LINK_HMAC_KEY``."""
    import json

    from app.market.links import signature_header

    raw = json.dumps({**body, "ip": ip})
    return await client.post(
        "/v1/public/market/landing-orders",
        content=raw,
        headers={
            "content-type": "application/json",
            "x-market-signature": signature_header(key, f"landing.{raw}"),
        },
    )


T0 = datetime(2026, 12, 10, 12, 0)


# ====================================================================== engine


def _t(**fields: Any) -> TermsV1:
    return TermsV1.model_validate({"basis": "PERCENT", "rate_bps": 1000, **fields})


SCOPE = ListingScope(product_id="p1")


def test_engine_worked_example_and_hand_cases() -> None:
    one = [Line("a", "p1", None, 100_000, 1)]
    quote = compute(_t(), one, {"a": 1}, scope=SCOPE, fee_bps=2000)
    assert (quote.base_paisa, quote.commission_paisa, quote.fee_paisa) == (100_000, 10_000, 2_000)
    assert quote.net_to_creator_paisa == 10_000 and quote.seller_cost_paisa == 12_000

    # Partial: 1 of 2 delivered, with a ৳100 order discount allocated over both lines.
    two = [Line("a", "p1", None, 50_000, 2), Line("b", "p2", None, 50_000, 1)]
    quote = compute(_t(), two, {"a": 1, "b": 1}, scope=SCOPE, order_discount_paisa=10_000)
    # line a value 100,000 of 150,000 → allocation 6,667 (largest remainder); half delivered.
    assert quote.base_paisa == 50_000 - 6_667 // 2
    assert quote.commission_paisa == quote.base_paisa * 1000 // 10_000

    # WHOLE_ORDER counts every line.
    whole = compute(_t(scope="WHOLE_ORDER"), two, {"a": 2, "b": 1}, scope=SCOPE)
    assert whole.base_paisa == 150_000 and whole.commission_paisa == 15_000

    # Tiers: the highest reached by the count before this parcel; never retroactive.
    tiered = _t(tiers=[TermsTier(min_delivered_in_month=5, rate_bps=1200)])
    assert compute(tiered, one, {"a": 1}, scope=SCOPE, delivered_in_month_before=4).rate_bps == 1000
    assert compute(tiered, one, {"a": 1}, scope=SCOPE, delivered_in_month_before=5).rate_bps == 1200

    # New-customer bonus, then the cap on commission + bonus (the bonus gives way).
    bonus = compute(
        _t(new_customer_bonus_paisa=5_000), one, {"a": 1}, scope=SCOPE, is_new_customer=True
    )
    assert bonus.bonus_paisa == 5_000 and bonus.total_paisa == 15_000
    capped = compute(
        _t(new_customer_bonus_paisa=5_000, cap_paisa_per_order=12_000),
        one,
        {"a": 1},
        scope=SCOPE,
        is_new_customer=True,
    )
    assert (capped.commission_paisa, capped.bonus_paisa) == (10_000, 2_000)

    # FIXED per delivered unit.
    fixed = compute(
        TermsV1.model_validate({"basis": "FIXED", "fixed_paisa_per_unit": 3_000}),
        [Line("a", "p1", None, 40_000, 3)],
        {"a": 2},
        scope=SCOPE,
    )
    assert fixed.commission_paisa == 6_000 and fixed.delivered_units == 2

    # Variant scope, zero base, TDS.
    variant_scope = ListingScope(product_id="p1", variant_ids=("v1",))
    other_variant = [Line("a", "p1", "v2", 100_000, 1)]
    assert (
        compute(_t(), other_variant, {"a": 1}, scope=variant_scope).void_reason
        == "NO_ELIGIBLE_ITEMS"
    )
    assert compute(_t(), one, {"a": 0}, scope=SCOPE).void_reason == "NO_ELIGIBLE_ITEMS"
    taxed = compute(_t(), one, {"a": 1}, scope=SCOPE, fee_bps=1500, tds_bps=500)
    assert taxed.tds_paisa == 500 and taxed.net_to_creator_paisa == 9_500
    assert taxed.fee_paisa == 1_500 and taxed.seller_cost_paisa == 11_500


def _grid() -> list[tuple[Any, ...]]:
    """400+ combinations of the §3.5 inputs."""
    prices = (99_00, 1_000_00, 2_499_00)
    quantities = ((1,), (2, 1), (3, 2, 1))
    discounts = (0, 7_77, 50_00)
    delivered_share = ("all", "first_half", "none_of_last")
    bases = ("PERCENT", "FIXED")
    extras = ("plain", "tier", "cap_bonus")
    return list(itertools.product(prices, quantities, discounts, delivered_share, bases, extras))


@pytest.mark.parametrize("case", _grid())
def test_engine_grid_follows_the_rules(case: tuple[Any, ...]) -> None:
    price, quantities, discount, share, basis, extra = case
    lines = [
        Line(f"l{i}", "p1" if i != 1 else "p2", None, price + i * 1_00, qty)
        for i, qty in enumerate(quantities)
    ]
    delivered: dict[str, int] = {}
    for i, line in enumerate(lines):
        if share == "all":
            delivered[line.key] = line.quantity
        elif share == "first_half":
            delivered[line.key] = (line.quantity + 1) // 2
        else:
            delivered[line.key] = 0 if i == len(lines) - 1 else line.quantity
    fields: dict[str, Any] = {"basis": basis}
    if basis == "PERCENT":
        fields["rate_bps"] = 1000
    else:
        fields["fixed_paisa_per_unit"] = 3_000
    if extra == "tier" and basis == "PERCENT":
        fields["tiers"] = [{"min_delivered_in_month": 2, "rate_bps": 1300}]
    if extra == "cap_bonus":
        fields["new_customer_bonus_paisa"] = 2_000
        fields["cap_paisa_per_order"] = 9_000
    terms = TermsV1.model_validate(fields)
    quote = compute(
        terms,
        lines,
        delivered,
        scope=SCOPE,
        order_discount_paisa=discount,
        delivered_in_month_before=3,
        is_new_customer=True,
        fee_bps=2000,
        tds_bps=300,
    )
    shares = allocate(discount, [line.value_paisa for line in lines])
    assert sum(shares) == min(discount, sum(line.value_paisa for line in lines))
    expected_base = 0
    units = 0
    for line, alloc in zip(lines, shares, strict=True):
        qd = delivered[line.key]
        if line.product_id == "p1" and qd:
            expected_base += line.unit_price_paisa * qd - alloc * qd // line.quantity
            units += qd
    if expected_base <= 0:
        assert quote.void_reason == "NO_ELIGIBLE_ITEMS" and quote.total_paisa == 0
        return
    assert quote.base_paisa == expected_base and quote.delivered_units == units
    if basis == "PERCENT":
        rate = 1300 if extra == "tier" else 1000
        commission = expected_base * rate // 10_000
    else:
        commission = 3_000 * units
    bonus = 2_000 if extra == "cap_bonus" else 0
    if extra == "cap_bonus" and commission + bonus > 9_000:
        commission, bonus = (9_000, 0) if commission >= 9_000 else (commission, 9_000 - commission)
    assert (quote.commission_paisa, quote.bonus_paisa) == (commission, bonus)
    total = commission + bonus
    assert quote.fee_paisa == (total * 2000 + 5_000) // 10_000  # half up
    assert quote.tds_paisa == total * 300 // 10_000
    assert quote.net_to_creator_paisa + quote.tds_paisa == total
    assert quote.seller_cost_paisa == total + quote.fee_paisa


def test_allocation_never_creates_or_loses_a_paisa() -> None:
    rng = random.Random(7)
    for _ in range(300):
        weights = [rng.randint(0, 50_000) for _ in range(rng.randint(1, 6))]
        total = rng.randint(0, 80_000)
        shares = allocate(total, weights)
        assert sum(shares) == min(total, sum(weights))
        assert all(0 <= s <= w for s, w in zip(shares, weights, strict=True))
    assert allocate(100, [100, 100, 100]) == [34, 33, 33]
    assert allocate(100, [1, 1, 1]) == [1, 1, 1]  # never more than a line is worth
    assert allocate(0, [5, 5]) == [0, 0] and allocate(10, [0, 0]) == [0, 0]


# ======================================================================= rules

C1, C2, C3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def _c(method: AttributionMethod, contract: uuid.UUID, **kw: Any) -> Candidate:
    return Candidate(method, contract, **kw)


@pytest.mark.parametrize(
    ("candidates", "expected"),
    [
        ([], None),
        ([_c(AttributionMethod.SELLER_TAG, C1)], C1),
        ([_c(AttributionMethod.CODE, C2, origin=TEXT), _c(AttributionMethod.SELLER_TAG, C1)], C2),
        (
            [
                _c(AttributionMethod.CODE, C1, origin=TEXT, position=9),
                _c(AttributionMethod.CODE, C2, origin=TEXT, position=2),
            ],
            C2,
        ),
        (
            [
                _c(AttributionMethod.CODE, C1, origin=TEXT, position=0),
                _c(AttributionMethod.CODE, C2, origin=FIELD),
            ],
            C2,
        ),
        (
            [
                _c(AttributionMethod.LANDING, C1, clicked_at=T0 - timedelta(days=2)),
                _c(AttributionMethod.CODE, C3, origin=TEXT),
            ],
            C3,
        ),
        (
            [
                _c(AttributionMethod.LANDING, C1, clicked_at=T0 - timedelta(days=2)),
                _c(AttributionMethod.SELLER_TAG, C2),
            ],
            C1,
        ),
        (
            [
                _c(AttributionMethod.LANDING, C1, clicked_at=T0 - timedelta(days=8)),
                _c(AttributionMethod.SELLER_TAG, C2),
            ],
            C2,
        ),
        (
            [
                _c(
                    AttributionMethod.REF_LINK,
                    C1,
                    clicked_at=T0 - timedelta(days=20),
                    window_days=30,
                )
            ],
            C1,
        ),
        (
            [
                _c(AttributionMethod.REF_LINK, C1, clicked_at=T0 - timedelta(days=3)),
                _c(AttributionMethod.LANDING, C2, clicked_at=T0 - timedelta(hours=2)),
            ],
            C2,
        ),
        ([_c(AttributionMethod.LANDING, C1, clicked_at=T0 + timedelta(hours=1))], None),
        ([_c(AttributionMethod.LANDING, C1, clicked_at=None)], None),
        ([_c(AttributionMethod.CLAIM, C1)], None),
    ],
)
def test_rule_v1_precedence_and_windows(
    candidates: list[Candidate], expected: uuid.UUID | None
) -> None:
    decision = decide(candidates, order_at=T0)
    assert (decision.contract_id if decision else None) == expected
    if decision is not None:
        assert decision.rule_version == 1


def test_codes_are_found_only_as_this_shops_tokens() -> None:
    codes = frozenset({"RIMA10", "TANIA", "EID24"})
    assert detect_codes("code rima-10 dilam", codes) == [("RIMA10", 5)]
    assert detect_codes("RIMA 10 and tania", codes) == [("RIMA10", 0), ("TANIA", 12)]
    assert detect_codes("eid২৪ offer", codes) == [("EID24", 0)]
    assert detect_codes("PRIMA10 xRIMA10", codes) == []
    assert detect_codes("anything", frozenset()) == []
    assert normalize_code(" rima-১০ ") == "RIMA10"


# ================================================================= hold, maths


def test_kaplan_meier_with_censoring_and_the_default() -> None:
    # 3 returns among 5 parcels; two censored at day 4 and 10.
    curve = kaplan_meier([(2, True), (4, False), (5, True), (10, False), (12, True)])
    assert [t for t, _ in curve] == [2, 5, 12]
    assert curve[0][1] == pytest.approx(4 / 5)
    assert curve[1][1] == pytest.approx(4 / 5 * (1 - 1 / 3))
    assert curve[2][1] == pytest.approx(0.0)

    rng = random.Random(3)
    data = [(rng.randint(1, 14), True) for _ in range(40)] + [(30, False)] * 220
    method, days = hold_from_observations(data, default_days=10, min_days=7, max_days=21)
    assert method == "KM" and 7 <= days <= 14
    few = data[:150]
    assert hold_from_observations(few, default_days=10, min_days=7, max_days=21) == ("DEFAULT", 10)
    late = [(40, True)] * 40 + [(60, False)] * 200
    assert hold_from_observations(late, default_days=10, min_days=7, max_days=21) == ("KM", 21)
    assert zone_of("Dhaka") == "INSIDE_DHAKA" and zone_of("Sylhet") == "OUTSIDE_DHAKA"


def test_integrity_maths_is_deterministic() -> None:
    first = beta_exceed_probability(8, 12, 0.3)
    assert first == beta_exceed_probability(8, 12, 0.3)
    assert first > 0.95
    assert is_return_anomaly(8, 12, 0.15) is True
    assert is_return_anomaly(2, 12, 0.15) is False
    assert is_return_anomaly(9, 9, 0.1) is False  # n < 10
    assert review_score(
        burst=False, return_anomaly=False, orders_24h=0, new_creator=False, bot_click_share=0
    ) == pytest.approx(1 / (1 + 2.718281828**3), rel=1e-3)
    assert (
        review_score(
            burst=True, return_anomaly=True, orders_24h=10, new_creator=True, bot_click_share=0.5
        )
        > 0.9
    )


# ================================================================ integration


async def _deal(client: AsyncClient, *, terms: dict[str, Any] | None = None) -> dict[str, Any]:
    shop = await _seller(client)
    listing = await _live(client, shop, terms=terms)
    creator = await _ready(client)
    contract = (await _take(client, creator, listing)).json()
    return {"shop": shop, "listing": listing, "creator": creator, "contract": contract}


async def _order(
    client: AsyncClient,
    deal: dict[str, Any],
    *,
    code: str | None = None,
    qty: int = 1,
    phone: str = "01700000031",
) -> Any:
    return await client.post(
        "/v1/orders",
        json={
            "phone": phone,
            "customer_name": "Karim",
            "address": "House 3, Road 4, Mirpur, Dhaka",
            "district": "Dhaka",
            "items": [
                {
                    "product_id": deal["listing"]["product_id"],
                    "quantity": qty,
                    "unit_price_paisa": 100_000,
                }
            ],
            "creator_code": code,
        },
        headers=auth_header(deal["shop"]),
    )


async def _commissions(order_id: str) -> list[MarketCommission]:
    async with system_session("test: commissions") as db:
        return list(
            (
                await db.scalars(
                    sa.select(MarketCommission)
                    .where(MarketCommission.order_id == uuid.UUID(order_id))
                    .order_by(MarketCommission.created_at)
                )
            ).all()
        )


def _services(db: Any) -> Any:
    from app.consignments.service import ConsignmentService
    from app.ledger.service import LedgerService
    from app.money.service import ReceivableService

    ledger = LedgerService(db)
    return ConsignmentService(db, receivables=ReceivableService(db, ledger=ledger))


async def _ship_and_finish(
    db: Any,
    settings: Any,
    deal: dict[str, Any],
    order_id: str,
    status: ConsignmentStatus,
    items: Any = None,
) -> Consignment:
    from app.consignments.service import DeliveryOutcome

    tenant = uuid.UUID(str(deal["shop"]["tenant_id"]))
    with use_context(tenant_id=tenant):
        consignments = _services(db)
        parcel = await consignments.dispatch_manual(uuid.UUID(order_id))
        await CommissionService(db, settings).sync(uuid.UUID(order_id))
        await db.commit()
        outcome = DeliveryOutcome(status=status, items=items or [])
        parcel = await consignments.record_outcome(parcel.id, outcome)
        await CommissionService(db, settings).sync(uuid.UUID(order_id))
        await db.commit()
    return parcel


@pytest.mark.usefixtures("market_flags")
async def test_composer_code_to_earned_and_releasable(client: AsyncClient, db, settings) -> None:
    deal = await _deal(client)
    promo = deal["contract"]["promo_code"]["code"]
    unknown = await _order(client, deal, code="NOPE99")
    assert unknown.status_code == 422 and unknown.json()["details"]["field"] == "creator_code"

    created = await _order(client, deal, code=promo.lower())
    assert created.status_code == 201, created.text
    order_id = created.json()["order"]["id"]
    line = await client.get(
        f"/v1/market/orders/{order_id}/attribution", headers=auth_header(deal["shop"])
    )
    attribution = line.json()["attribution"]
    assert (
        attribution["method"] == "CODE"
        and attribution["creator"]["handle"] == deal["creator"]["handle"]
    )
    (tracked,) = await _commissions(order_id)
    assert tracked.state == "TRACKED"
    assert (
        tracked.expected_quote["commission_paisa"] == 10_000 and tracked.expected_quote["estimate"]
    )

    listed = await client.get("/v1/orders?via_creator=true", headers=auth_header(deal["shop"]))
    assert [o["id"] for o in listed.json()["items"]] == [order_id]
    assert listed.json()["items"][0]["creator_handle"] == deal["creator"]["handle"]
    mine = (
        await client.get("/v1/market/attributions", headers=auth_header(deal["creator"]))
    ).json()
    item = mine["items"][0]
    assert item["order_number"] == created.json()["order"]["order_number"]
    assert item["district"] == "Dhaka" and item["items"] == [{"name": "Cotton Panjabi", "qty": 1}]
    assert "phone" not in str(item) and "Karim" not in str(item) and "Mirpur" not in str(item)

    parcel = await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    (earned,) = await _commissions(order_id)
    assert earned.state == "EARNED" and earned.consignment_id == parcel.id
    assert (earned.commission_paisa, earned.fee_bps, earned.fee_paisa) == (10_000, 1000, 1_000)
    assert earned.net_to_creator_paisa == 10_000 and earned.hold_days == 10
    assert earned.hold_until is not None
    async with system_session("test: lock") as sdb:
        row = await sdb.scalar(
            sa.select(MarketOrderAttribution).where(
                MarketOrderAttribution.order_id == uuid.UUID(order_id)
            )
        )
        assert row is not None and row.locked_at is not None
        snapshot = await sdb.scalar(
            sa.select(ProfitSnapshot).where(
                ProfitSnapshot.consignment_id == parcel.id, ProfitSnapshot.is_current.is_(True)
            )
        )
        assert snapshot is not None
        assert (snapshot.creator_commission_paisa, snapshot.market_fee_paisa) == (10_000, 1_000)
        transitions = (
            await sdb.scalars(
                sa.select(MarketCommissionTransition.to_state)
                .where(MarketCommissionTransition.commission_id == earned.id)
                .order_by(MarketCommissionTransition.occurred_at)
            )
        ).all()
        assert list(transitions) == ["TRACKED", "PENDING", "EARNED"]

    # A replayed outcome changes nothing.
    tenant = uuid.UUID(str(deal["shop"]["tenant_id"]))
    with use_context(tenant_id=tenant):
        await CommissionService(db, settings).sync(uuid.UUID(order_id))
        await db.commit()
    async with system_session("test: replay") as sdb:
        count = await sdb.scalar(
            sa.select(sa.func.count())
            .select_from(MarketCommissionTransition)
            .where(MarketCommissionTransition.commission_id == earned.id)
        )
        assert count == 3
        moved = await CommissionService(sdb, settings).release_due(utc_now() + timedelta(days=11))
        assert moved >= 1
    (releasable,) = await _commissions(order_id)
    assert releasable.state == "RELEASABLE"

    summary = (
        await client.get("/v1/market/earnings/summary", headers=auth_header(deal["creator"]))
    ).json()
    assert summary["buckets"]["due"]["amount_paisa"] == 10_000
    # Not on a weekly list yet: said apart, with the day the next list closes.
    assert summary["eligible"] == {"count": 1, "amount_paisa": 10_000}
    closes = datetime.fromisoformat(summary["next_statement_at"]).astimezone(DHAKA)
    assert (closes.weekday(), closes.hour) == (4, 10)
    assert timedelta(0) < closes - utc_now() <= timedelta(days=7)
    detail = (
        await client.get(
            f"/v1/market/commissions/{releasable.id}", headers=auth_header(deal["creator"])
        )
    ).json()
    assert [t["to"] for t in detail["transitions"]] == [
        "TRACKED",
        "PENDING",
        "EARNED",
        "RELEASABLE",
    ]
    assert "fee_paisa" not in detail  # the creator never sees the seller's fee

    # market.commission.changed: earning moments and the seller's first sale.
    async with system_session("test: events") as sdb:
        events = (
            await sdb.scalars(
                sa.select(OutboxEvent).where(
                    OutboxEvent.topic == str(OutboxTopic.MARKET_COMMISSION_CHANGED),
                    OutboxEvent.tenant_id == tenant,
                )
            )
        ).all()
    from app.worker.jobs import HANDLERS

    for event in events:
        async with system_session("test: handler") as sdb:
            await HANDLERS[event.topic](sdb, event)
    from app.notifications.models import Notification

    async with system_session("test: notes") as sdb:
        creator_events = {
            n.payload["params"]["event"]
            for n in (
                await sdb.scalars(
                    sa.select(Notification).where(
                        Notification.tenant_id == uuid.UUID(str(deal["creator"]["tenant_id"]))
                    )
                )
            ).all()
        }
        seller_events = {
            n.payload["params"]["event"]
            for n in (
                await sdb.scalars(
                    sa.select(Notification).where(
                        Notification.tenant_id == tenant,
                        Notification.kind == "MARKET_DEAL_UPDATE",
                    )
                )
            ).all()
        }
    assert {"ATTRIBUTED", "EARNED", "RELEASABLE"} <= creator_events
    assert "FIRST_SALE" in seller_events


@pytest.mark.usefixtures("market_flags")
async def test_returns_cancels_and_partial_deliveries(client: AsyncClient, db, settings) -> None:
    deal = await _deal(client)
    promo = deal["contract"]["promo_code"]["code"]

    rto = (await _order(client, deal, code=promo)).json()["order"]["id"]
    await _ship_and_finish(db, settings, deal, rto, ConsignmentStatus.RETURNED)
    (voided,) = await _commissions(rto)
    assert voided.state == "VOID" and voided.void_reason == "CONSIGNMENT_RETURNED"

    partial = (await _order(client, deal, code=promo, qty=2, phone="01700000032")).json()["order"][
        "id"
    ]
    from app.consignments.service import DeliveryOutcome, ItemOutcome

    tenant = uuid.UUID(str(deal["shop"]["tenant_id"]))
    with use_context(tenant_id=tenant):
        consignments = _services(db)
        parcel = await consignments.dispatch_manual(uuid.UUID(partial))
        await db.commit()
        item = parcel.items[0]
        parcel = await consignments.record_outcome(
            parcel.id,
            DeliveryOutcome(
                status=ConsignmentStatus.PARTIAL_DELIVERED,
                items=[ItemOutcome(consignment_item_id=item.id, qty_delivered=1, qty_returned=1)],
            ),
        )
        await CommissionService(db, settings).sync(uuid.UUID(partial))
        await db.commit()
    (half,) = await _commissions(partial)
    assert half.state == "EARNED" and half.base_paisa == 100_000 and half.commission_paisa == 10_000

    # After delivery, before release: a return makes it VOID.
    early = (await _order(client, deal, code=promo, phone="01700000033")).json()["order"]["id"]
    parcel = await _ship_and_finish(db, settings, deal, early, ConsignmentStatus.DELIVERED)
    with use_context(tenant_id=tenant):
        row = await db.get(Consignment, parcel.id)
        row.status = str(ConsignmentStatus.RETURN_REQUESTED)
        await db.flush()
        await CommissionService(db, settings).sync(uuid.UUID(early))
        await db.commit()
    (back,) = await _commissions(early)
    assert back.state == "VOID" and back.void_reason == "POST_DELIVERY_RETURN"

    # After release (a statement, M4): a clawback row, the state stays.
    late = (await _order(client, deal, code=promo, phone="01700000034")).json()["order"]["id"]
    parcel = await _ship_and_finish(db, settings, deal, late, ConsignmentStatus.DELIVERED)
    (earned,) = await _commissions(late)
    async with system_session("test: statemented") as sdb:
        found = await sdb.get(MarketCommission, earned.id)
        found.state = "STATEMENTED"
    with use_context(tenant_id=tenant):
        row = await db.get(Consignment, parcel.id)
        row.status = str(ConsignmentStatus.RETURNED)
        await db.flush()
        await CommissionService(db, settings).sync(uuid.UUID(late))
        await db.commit()
    (kept,) = await _commissions(late)
    assert kept.state == "STATEMENTED"
    async with system_session("test: clawback") as sdb:
        adjustment = await sdb.scalar(
            sa.select(MarketCommissionAdjustment).where(
                MarketCommissionAdjustment.commission_id == kept.id
            )
        )
        assert adjustment is not None and adjustment.direction == "DEBIT_CREATOR"
        assert adjustment.amount_paisa == 10_000 and adjustment.state == "OPEN"

    # A cancelled order voids a TRACKED commission.
    cancel = (await _order(client, deal, code=promo, phone="01700000035")).json()["order"]
    response = await client.patch(
        f"/v1/orders/{cancel['id']}",
        json={"status": "CANCELLED", "cancellation_reason": "customer"},
        headers=auth_header(deal["shop"]),
    )
    assert response.status_code == 200, response.text
    with use_context(tenant_id=tenant):
        await CommissionService(db, settings).sync(uuid.UUID(cancel["id"]))
        await db.commit()
    (gone,) = await _commissions(cancel["id"])
    assert gone.state == "VOID" and gone.void_reason == "ORDER_CANCELLED"


@pytest.mark.usefixtures("market_flags")
async def test_partial_without_item_counts_waits(client: AsyncClient, db, settings) -> None:
    deal = await _deal(client)
    order_id = (
        await _order(client, deal, code=deal["contract"]["promo_code"]["code"], qty=2)
    ).json()["order"]["id"]
    tenant = uuid.UUID(str(deal["shop"]["tenant_id"]))
    with use_context(tenant_id=tenant):
        parcel = await _services(db).dispatch_manual(uuid.UUID(order_id))
        await db.commit()
        row = await db.get(Consignment, parcel.id)
        row.status = str(ConsignmentStatus.PARTIAL_DELIVERED)
        row.delivered_at = utc_now()
        row.needs_quantity_resolution = True
        await db.flush()
        await CommissionService(db, settings).sync(uuid.UUID(order_id))
        await db.commit()
    (waiting,) = await _commissions(order_id)
    assert waiting.state == "PENDING" and waiting.pending_reason == "PARTIAL_ITEMS_UNKNOWN"


@pytest.mark.usefixtures("market_flags")
async def test_seller_tag_lock_and_claims(client: AsyncClient, db, settings) -> None:
    deal = await _deal(client)
    shop, creator = deal["shop"], deal["creator"]
    order = (await _order(client, deal)).json()["order"]
    tagged = await client.post(
        "/v1/market/attributions",
        json={"order_id": order["id"], "contract_id": deal["contract"]["id"]},
        headers=auth_header(shop),
    )
    assert tagged.status_code == 201 and tagged.json()["method"] == "SELLER_TAG"
    again = await client.post(
        "/v1/market/attributions",
        json={"order_id": order["id"], "contract_id": deal["contract"]["id"]},
        headers=auth_header(shop),
    )
    assert again.json()["details"]["reason"] == "attributed"

    booked = (await _order(client, deal, phone="01700000036")).json()["order"]
    with use_context(tenant_id=uuid.UUID(str(shop["tenant_id"]))):
        await _services(db).dispatch_manual(uuid.UUID(booked["id"]))
        await db.commit()
    locked = await client.post(
        "/v1/market/attributions",
        json={"order_id": booked["id"], "contract_id": deal["contract"]["id"]},
        headers=auth_header(shop),
    )
    assert locked.json()["details"]["reason"] == "locked"

    # A claim for an order with no attribution: the seller approves it.
    free = (await _order(client, deal, phone="01700000037")).json()["order"]
    claim = await client.post(
        "/v1/market/attribution-claims",
        json={
            "contract_id": deal["contract"]["id"],
            "order_number": free["order_number"],
            "note": "my post",
        },
        headers=auth_header(creator),
    )
    assert claim.status_code == 201, claim.text
    queue = (await client.get("/v1/market/attribution-claims", headers=auth_header(shop))).json()
    assert queue["items"][0]["creator_handle"] == creator["handle"]
    decided = await client.post(
        f"/v1/market/attribution-claims/{claim.json()['id']}/decide",
        json={"approve": True},
        headers=auth_header(shop),
    )
    assert decided.status_code == 200 and decided.json()["state"] == "APPROVED"
    line = await client.get(
        f"/v1/market/orders/{free['id']}/attribution", headers=auth_header(shop)
    )
    assert line.json()["attribution"]["method"] == "CLAIM"
    # Claiming an attributed order is declined by the rule, not guessed.
    second = await client.post(
        "/v1/market/attribution-claims",
        json={"contract_id": deal["contract"]["id"], "order_number": order["order_number"]},
        headers=auth_header(creator),
    )
    refused = await client.post(
        f"/v1/market/attribution-claims/{second.json()['id']}/decide",
        json={"approve": True},
        headers=auth_header(shop),
    )
    assert refused.json()["details"]["reason"] == "attributed"

    # A third workspace sees none of it.
    outsider = await _seller(client)
    hidden = await client.get(
        f"/v1/market/orders/{order['id']}/attribution", headers=auth_header(outsider)
    )
    assert hidden.json()["attribution"] is None or hidden.status_code == 404


@pytest.mark.usefixtures("market_flags")
async def test_self_purchase_is_void_and_bursts_are_held(client: AsyncClient, db, settings) -> None:
    from tests.test_auth_flow import sign_in
    from tests.test_market_supply import _onboard

    shop = await _seller(client)
    listing = await _live(client, shop)
    session = await sign_in(client, "01700000077")
    made = await client.post(
        "/v1/creators", json={"display_name": "Self"}, headers=auth_header(session)
    )
    assert made.status_code == 201, made.text
    creator = {**session, **made.json()}
    await _onboard(client, creator, f"self{uuid.uuid4().hex[:6]}")
    contract = (await _take(client, creator, listing)).json()
    deal = {"shop": shop, "listing": listing, "creator": creator, "contract": contract}
    promo = contract["promo_code"]["code"]

    # The creator's own number on the order: no commission (same keyed HMAC).
    self_order = (await _order(client, deal, code=promo, phone="01700000077")).json()["order"]["id"]
    (row,) = await _commissions(self_order)
    assert row.state == "VOID" and row.void_reason == "SELF_PURCHASE"

    # More than 3 attributed orders from one customer in 7 days: held for review.
    ids = [
        (await _order(client, deal, code=promo, phone="01700000041")).json()["order"]["id"]
        for _ in range(4)
    ]
    rows = [(await _commissions(i))[0] for i in ids]
    assert [r.integrity_hold for r in rows] == [False, False, False, True]
    assert rows[-1].integrity_reason == "CUSTOMER_BURST"


@pytest.mark.usefixtures("market_flags")
async def test_chat_code_and_landing_form_reach_the_draft(
    client: AsyncClient, db, settings, monkeypatch
) -> None:
    from pydantic import SecretStr

    import tests.test_chat_orders as chat_tests
    from app.chat_orders import jobs as chat_jobs
    from app.chat_orders.models import ChatOrderDraft

    page = chat_tests._account_id()
    monkeypatch.setattr(chat_tests, "PAGE", page)
    live = chat_tests.live_settings()
    monkeypatch.setattr(live, "meta_app_id", "app")
    monkeypatch.setattr(live, "meta_app_secret", SecretStr("meta-secret"))
    monkeypatch.setattr(live, "meta_webhook_verify_token", SecretStr("verify-me"))
    _drafts, _send_chat = chat_tests._drafts, chat_tests._send_chat

    deal = await _deal(client)
    shop = deal["shop"]
    promo = deal["contract"]["promo_code"]["code"]
    await chat_tests._connect(shop, "MESSENGER", page)
    await _send_chat(
        client, ["Cotton Panjabi lagbe 1ta", f"code {promo}", "01712345678", "Mirpur 10, Dhaka"]
    )
    (draft,) = await _drafts(shop)
    assert draft.promo_code == promo
    confirmed = await client.post(
        f"/v1/chat-orders/{draft.id}/confirm",
        json={
            "phone": "01712345678",
            "address": "Mirpur 10, Dhaka",
            "items": [
                {
                    "product_id": deal["listing"]["product_id"],
                    "quantity": 1,
                    "unit_price_paisa": 100_000,
                }
            ],
        },
        headers=auth_header(shop),
    )
    assert confirmed.status_code == 200, confirmed.text
    order_id = confirmed.json()["order"]["id"]
    line = await client.get(f"/v1/market/orders/{order_id}/attribution", headers=auth_header(shop))
    assert line.json()["attribution"]["method"] == "CODE"
    assert line.json()["attribution"]["code"] == promo

    # The landing form: Intake capture → draft carrying the link → LANDING.
    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_link_hmac_key", SecretStr("l" * 40))
    async with system_session("test: landing flag") as sdb:
        await sdb.execute(
            sa.delete(FeatureFlag).where(
                FeatureFlag.key == str(FlagKey.MARKET_LANDING_ORDERS_ENABLED)
            )
        )
        sdb.add(
            FeatureFlag(
                key=str(FlagKey.MARKET_LANDING_ORDERS_ENABLED), enabled=True, rollout_percentage=100
            )
        )
    try:
        code = deal["contract"]["links"][0]["code"]
        body = {
            "listing_slug": deal["listing"]["slug"],
            "link_code": code,
            "name": "Shirin Akter",
            "phone": "01700000051",
            "address": "House 9, Road 2, Dhanmondi",
            "district": "Dhaka",
            "items": [{"quantity": 1}],
        }
        # The shopper's /go click first (D1: the attribution copies it).
        from tests.test_market_deals import _go

        assert (await _go(client, code)).status_code == 200
        trap = await _post_landing(client, {**body, "hp": "bot"})
        assert trap.status_code == 201
        placed = await _post_landing(client, body)
        assert placed.status_code == 201, placed.text
        await chat_jobs.process_chat_messages()
        async with system_session("test: landing draft") as sdb:
            drafts = (
                await sdb.scalars(
                    sa.select(ChatOrderDraft).where(
                        ChatOrderDraft.tenant_id == uuid.UUID(str(shop["tenant_id"])),
                        ChatOrderDraft.capture_source == "MARKET_LANDING",
                    )
                )
            ).all()
        assert len(drafts) == 1 and drafts[0].attribution_link_code == code
        landed = await client.post(
            f"/v1/chat-orders/{drafts[0].id}/confirm",
            json={
                "phone": "01700000051",
                "address": "House 9, Road 2, Dhanmondi, Dhaka",
                "items": [
                    {
                        "product_id": deal["listing"]["product_id"],
                        "quantity": 1,
                        "unit_price_paisa": 100_000,
                    }
                ],
            },
            headers=auth_header(shop),
        )
        assert landed.status_code == 200, landed.text
        line = await client.get(
            f"/v1/market/orders/{landed.json()['order']['id']}/attribution",
            headers=auth_header(shop),
        )
        assert line.json()["attribution"]["method"] == "LANDING"
        # WP-M7.1 follow-up D1: the evidence holds the click (time, hashed
        # address, browser family, bot flag), so the click row may be pruned.
        async with system_session("test: landing evidence") as sdb:
            evidence = await sdb.scalar(
                sa.select(MarketOrderAttribution.evidence).where(
                    MarketOrderAttribution.order_id == uuid.UUID(landed.json()["order"]["id"])
                )
            )
        click = evidence["click"]
        assert evidence["link_code"] == code
        assert set(click) == {"id", "at", "ip_hash", "ua_family", "is_bot"}
        assert click["is_bot"] is False and len(click["ip_hash"]) == 32
        assert "203.0.113" not in str(evidence)
    finally:
        async with system_session("test: landing flag off") as sdb:
            await sdb.execute(
                sa.delete(FeatureFlag).where(
                    FeatureFlag.key == str(FlagKey.MARKET_LANDING_ORDERS_ENABLED)
                )
            )


@pytest.mark.usefixtures("market_flags")
async def test_the_fan_out_enqueues_one_outcome_for_an_attributed_parcel(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    order_id = (await _order(client, deal, code=deal["contract"]["promo_code"]["code"])).json()[
        "order"
    ]["id"]
    await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    async with system_session("test: outcomes") as sdb:
        outcomes = (
            await sdb.scalars(
                sa.select(OutboxEvent).where(
                    OutboxEvent.topic == str(OutboxTopic.MARKET_ORDER_OUTCOME)
                )
            )
        ).all()
        mine = [e for e in outcomes if e.payload.get("order_id") == order_id]
        assert [e.payload["new_status"] for e in mine] == ["DELIVERED"]
        from app.worker.jobs import HANDLERS

        await HANDLERS[str(OutboxTopic.MARKET_ORDER_OUTCOME)](sdb, mine[0])  # replay: no change
    (row,) = await _commissions(order_id)
    assert row.state == CommissionState.EARNED
