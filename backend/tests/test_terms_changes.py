"""QA-03 and QA-04: editing a deal's terms, on a controlled clock.

The same terms again are no edit at all. A real edit is judged by one rule
(``ContractService.plan_terms``): the seller's preview shows it, the save
applies it, and the creator reads the same date.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.outbox import OutboxTopic
from app.core.clock import DHAKA, ensure_utc
from app.db.session import system_session
from app.market.deal_models import MarketContract, TermsOrigin
from app.market.terms import TermsChange, TermsV1, assess
from tests.test_auth_flow import auth_header
from tests.test_market_deals import _events, _handle, _live, _notifications, _ready, _take
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)

#: Half past midnight on 11 December in Dhaka, still the 10th in UTC.
NOON = datetime(2026, 12, 10, 18, 30, tzinfo=UTC)

RICH: dict[str, Any] = {
    "schema": 1,
    "scope": "WHOLE_ORDER",
    "basis": "PERCENT",
    "rate_bps": 1250,
    "fixed_paisa_per_unit": None,
    "tiers": [
        {"min_delivered_in_month": 10, "rate_bps": 1500},
        {"min_delivered_in_month": 20, "rate_bps": 1775},
    ],
    "cap_paisa_per_order": 20_050,
    "new_customer_bonus_paisa": 2_525,
    "customer_discount_bps": 550,
    "attribution_window_days": 14,
    "hold_days_override": 21,
    "samples_allowed": True,
    "valid_from": None,
    "valid_until": "2027-06-30T18:00:00Z",
    "eligibility": {"min_level": 1, "districts": ["Dhaka", "Khulna"]},
}


def _t(**fields: Any) -> TermsV1:
    return TermsV1.model_validate({"basis": "PERCENT", "rate_bps": 1000, **fields})


# ------------------------------------------------------------------- the rule --


@pytest.mark.parametrize(
    ("old", "new", "change", "worse", "better"),
    [
        # ৳100 becomes ৳90: the buyer's discount comes off the creator's base.
        (_t(), _t(customer_discount_bps=1000), "REDUCTION", {"commission"}, set()),
        (_t(customer_discount_bps=1000), _t(), "IMPROVEMENT", set(), {"commission"}),
        (_t(new_customer_bonus_paisa=5_000), _t(), "REDUCTION", {"bonus"}, set()),
        (_t(), _t(), "NEUTRAL", set(), set()),
        (_t(), _t(samples_allowed=True), "NEUTRAL", set(), set()),
        (_t(), _t(rate_bps=1200), "IMPROVEMENT", set(), {"commission"}),
        # Up in one part and down in another is a reduction, and both are named.
        (
            _t(),
            _t(rate_bps=1500, attribution_window_days=3),
            "REDUCTION",
            {"window"},
            {"commission"},
        ),
        # A higher rate that more than covers the discount: ৳120 less 10% is ৳108.
        (_t(), _t(rate_bps=1200, customer_discount_bps=1000), "IMPROVEMENT", set(), {"commission"}),
        (_t(), _t(cap_paisa_per_order=7_000), "REDUCTION", {"cap"}, set()),
        (
            _t(cap_paisa_per_order=7_000),
            _t(cap_paisa_per_order=9_000),
            "IMPROVEMENT",
            set(),
            {"cap"},
        ),
        # The cap binds before and after; the lower rate is still a lower rate.
        (
            _t(rate_bps=1200, cap_paisa_per_order=5_000),
            _t(cap_paisa_per_order=5_000),
            "REDUCTION",
            {"commission"},
            set(),
        ),
        (
            _t(tiers=[{"min_delivered_in_month": 10, "rate_bps": 1500}]),
            _t(),
            "REDUCTION",
            {"tiers"},
            set(),
        ),
        (
            _t(tiers=[{"min_delivered_in_month": 10, "rate_bps": 1500}]),
            _t(tiers=[{"min_delivered_in_month": 20, "rate_bps": 1500}]),
            "REDUCTION",
            {"tiers"},
            set(),
        ),
        # The tier's rate for everybody from the first order.
        (
            _t(tiers=[{"min_delivered_in_month": 10, "rate_bps": 1500}]),
            _t(rate_bps=1500),
            "IMPROVEMENT",
            set(),
            {"commission"},
        ),
        # Fixed pay does not move with the buyer's discount.
        (
            _t(basis="FIXED", rate_bps=None, fixed_paisa_per_unit=6_500),
            _t(
                basis="FIXED",
                rate_bps=None,
                fixed_paisa_per_unit=6_500,
                customer_discount_bps=1000,
            ),
            "NEUTRAL",
            set(),
            set(),
        ),
        (_t(scope="WHOLE_ORDER"), _t(), "REDUCTION", {"scope"}, set()),
        (_t(), _t(hold_days_override=30), "REDUCTION", {"hold"}, set()),
        (_t(), _t(eligibility={"min_level": 3}), "REDUCTION", {"level"}, set()),
        (_t(), _t(eligibility={"districts": ["Dhaka"]}), "REDUCTION", {"districts"}, set()),
    ],
)
def test_the_rule_names_what_moved(
    old: TermsV1, new: TermsV1, change: str, worse: set[str], better: set[str]
) -> None:
    found = assess(old, new, price_paisa=100_000)
    assert (str(found.change), set(found.worse), set(found.better)) == (change, worse, better)


def test_the_first_terms_are_new() -> None:
    assert assess(None, _t(), price_paisa=100_000).change is TermsChange.NEW


# ----------------------------------------------------------------- over the API --


@pytest.fixture
def at(monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], None]:
    """Set the clock the contracts read."""

    def move(moment: datetime) -> None:
        monkeypatch.setattr("app.market.contracts.utc_now", lambda: moment)

    move(NOON)
    return move


def _notice(settings: Any, monkeypatch: pytest.MonkeyPatch, days: int) -> None:
    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_terms_notice_days", days)


class Deal:
    """One live deal, its shop and a creator who took it."""

    def __init__(self, client: AsyncClient, shop: Any, listing: Any, creator: Any, contract: Any):
        self.client, self.shop, self.listing = client, shop, listing
        self.creator, self.contract = creator, contract
        self.path = f"/v1/market/listings/{listing['id']}"

    async def preview(self, terms: dict[str, Any]) -> dict[str, Any]:
        answer = await self.client.post(
            f"{self.path}/terms/preview", json=terms, headers=auth_header(self.shop)
        )
        assert answer.status_code == 200, answer.text
        return dict(answer.json())

    async def save(self, terms: dict[str, Any]) -> dict[str, Any]:
        answer = await self.client.put(
            f"{self.path}/terms", json=terms, headers=auth_header(self.shop)
        )
        assert answer.status_code == 200, answer.text
        return dict(answer.json())

    async def creator_sees(self) -> dict[str, Any]:
        answer = await self.client.get(
            f"/v1/market/contracts/{self.contract['id']}", headers=auth_header(self.creator)
        )
        assert answer.status_code == 200, answer.text
        return dict(answer.json())

    async def news(self) -> list[str]:
        """The terms events so far, oldest first."""
        events = await _events(self.shop["tenant_id"], OutboxTopic.MARKET_CONTRACT_CHANGED)
        return [e.payload["event"] for e in events if e.payload["event"].startswith("TERMS_")]


async def _deal(client: AsyncClient, terms: dict[str, Any]) -> Deal:
    shop = await _seller(client)
    listing = await _live(client, shop, terms=terms)
    creator = await _ready(client)
    taken = await _take(client, creator, listing)
    assert taken.status_code in (200, 201), taken.text
    return Deal(client, shop, listing, creator, taken.json())


def _when(value: str) -> datetime:
    return ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


P10 = {"basis": "PERCENT", "rate_bps": 1000}


@pytest.mark.usefixtures("market_flags")
async def test_an_edit_that_leaves_the_terms_alone_changes_nothing_in_them(
    client: AsyncClient,
) -> None:
    """QA-03: read, change the title and description, write everything back."""
    deal = await _deal(client, RICH)
    headers = auth_header(deal.shop)
    before = (await client.get(deal.path, headers=headers)).json()
    assert before["terms"] == RICH
    contract = await deal.creator_sees()

    edited = await client.patch(
        deal.path,
        json={"title_en": "Cotton Panjabi, new cut", "description_en": "Now in three sizes"},
        headers=headers,
    )
    assert edited.status_code == 200, edited.text
    saved = await deal.save(before["terms"])
    assert saved["terms_change"]["same"] is True

    after = (await client.get(deal.path, headers=headers)).json()
    assert after["title_en"] == "Cotton Panjabi, new cut"
    assert after["description_en"] == "Now in three sizes"
    assert after["terms"] == RICH
    assert after["terms_version"] == before["terms_version"]
    assert after["terms_history"] == before["terms_history"]
    now = await deal.creator_sees()
    assert (now["version"], now["terms"], now["pending_terms"]) == (contract["version"], RICH, None)
    assert await deal.news() == []

    # An intended edit of one field still works, and keeps every other one.
    moved = await deal.save({**before["terms"], "rate_bps": 1300})
    assert moved["terms"] == {**RICH, "rate_bps": 1300}
    assert moved["terms_version"] == before["terms_version"] + 1
    assert (await deal.creator_sees())["terms"] == {**RICH, "rate_bps": 1300}


@pytest.mark.usefixtures("market_flags")
@pytest.mark.parametrize(
    ("old", "new", "worse", "now_pays", "will_pay"),
    [
        (P10, {**P10, "customer_discount_bps": 1000}, ["commission"], 10_000, 9_000),
        ({**P10, "new_customer_bonus_paisa": 5_000}, P10, ["bonus"], 10_000, 10_000),
    ],
)
async def test_a_reduction_is_previewed_applied_and_shown_alike(
    client: AsyncClient,
    settings: Any,
    monkeypatch: pytest.MonkeyPatch,
    at: Callable[[datetime], None],
    old: dict[str, Any],
    new: dict[str, Any],
    worse: list[str],
    now_pays: int,
    will_pay: int,
) -> None:
    _notice(settings, monkeypatch, 14)
    deal = await _deal(client, old)
    due = NOON + timedelta(days=14)

    seen = await deal.preview(new)
    assert (seen["change"], seen["worse"], seen["notice_days"]) == ("REDUCTION", worse, 14)
    assert (seen["creators_waiting"], seen["creators_now"]) == (1, 0)
    assert _when(seen["effective_at"]) == due
    assert (seen["current_per_delivered_paisa"], seen["per_delivered_paisa"]) == (
        now_pays,
        will_pay,
    )
    # A preview saves nothing.
    assert (await deal.creator_sees())["pending_terms"] is None

    saved = await deal.save(new)
    assert {k: v for k, v in saved["terms_change"].items() if k != "same"} == {
        k: v for k, v in seen.items() if k in saved["terms_change"] and k != "same"
    }
    view = await deal.creator_sees()
    assert view["per_delivered_paisa"] == now_pays
    assert view["pending_per_delivered_paisa"] == will_pay
    assert _when(view["pending_effective_at"]) == due
    # The day everybody reads is Dhaka's: the 25th, not the 24th of UTC.
    assert due.astimezone(DHAKA).date().isoformat() == "2026-12-25"
    assert await deal.news() == ["TERMS_PENDING"]

    at(due - timedelta(seconds=1))
    assert (await deal.creator_sees())["per_delivered_paisa"] == now_pays
    at(due)
    view = await deal.creator_sees()
    assert (view["per_delivered_paisa"], view["pending_terms"]) == (will_pay, None)
    assert view["terms"]["new_customer_bonus_paisa"] == 0


@pytest.mark.usefixtures("market_flags")
async def test_without_a_notice_period_a_reduction_is_immediate_and_said(
    client: AsyncClient,
    settings: Any,
    monkeypatch: pytest.MonkeyPatch,
    at: Callable[[datetime], None],
) -> None:
    _notice(settings, monkeypatch, 0)
    deal = await _deal(client, P10)
    lower = {**P10, "customer_discount_bps": 1000}
    seen = await deal.preview(lower)
    assert (seen["change"], seen["notice_days"], seen["effective_at"]) == ("REDUCTION", 0, None)
    assert (seen["creators_now"], seen["creators_waiting"]) == (1, 0)
    await deal.save(lower)
    view = await deal.creator_sees()
    assert (view["per_delivered_paisa"], view["pending_terms"]) == (9_000, None)
    assert await deal.news() == ["TERMS_REDUCED"]
    for event in await _events(deal.shop["tenant_id"], OutboxTopic.MARKET_CONTRACT_CHANGED):
        if event.payload["event"] == "TERMS_REDUCED":
            await _handle(event)
    told = [n.title for n in await _notifications(deal.creator["tenant_id"])]
    assert "Terms changed" in told


@pytest.mark.usefixtures("market_flags")
async def test_neutral_and_better_edits_apply_at_once(
    client: AsyncClient, at: Callable[[datetime], None]
) -> None:
    deal = await _deal(client, P10)
    neutral = {**P10, "samples_allowed": True}
    seen = await deal.preview(neutral)
    assert (seen["change"], seen["effective_at"], seen["same"]) == ("NEUTRAL", None, False)
    await deal.save(neutral)
    assert (await deal.creator_sees())["terms"]["samples_allowed"] is True
    assert await deal.news() == []

    better = {**neutral, "rate_bps": 1200}
    assert (await deal.preview(better))["better"] == ["commission"]
    await deal.save(better)
    assert (await deal.creator_sees())["per_delivered_paisa"] == 12_000
    assert await deal.news() == ["TERMS_UPDATED"]


@pytest.mark.usefixtures("market_flags")
async def test_a_waiting_change_keeps_its_day(
    client: AsyncClient, at: Callable[[datetime], None]
) -> None:
    deal = await _deal(client, P10)
    await deal.save({**P10, "rate_bps": 800})
    due = _when((await deal.creator_sees())["pending_effective_at"])
    assert due == NOON + timedelta(days=7)

    # Three days on: an edit no worse than what the creator was told keeps the day.
    at(NOON + timedelta(days=3))
    for terms in ({**P10, "rate_bps": 800, "samples_allowed": True}, {**P10, "rate_bps": 900}):
        assert _when((await deal.preview(terms))["effective_at"]) == due
        await deal.save(terms)
        view = await deal.creator_sees()
        assert _when(view["pending_effective_at"]) == due
        assert view["pending_terms"]["rate_bps"] == terms["rate_bps"]
        assert view["per_delivered_paisa"] == 10_000
    assert await deal.news() == ["TERMS_PENDING", "TERMS_PENDING"]  # the neutral one says nothing

    # A worse one is new to the creator and gets a whole notice period.
    await deal.save({**P10, "rate_bps": 600})
    later = NOON + timedelta(days=10)
    assert _when((await deal.creator_sees())["pending_effective_at"]) == later

    # Back to what they have: nothing waits any more, and they hear it.
    await deal.save(P10)
    assert (await deal.creator_sees())["pending_terms"] is None
    assert (await deal.news())[-1] == "TERMS_UPDATED"


@pytest.mark.usefixtures("market_flags")
async def test_a_reduction_that_is_due_counts_before_anything_promotes_it(
    client: AsyncClient, at: Callable[[datetime], None]
) -> None:
    """The row still says 10%, the creator has 8%: 9% is better, not a reduction."""
    deal = await _deal(client, P10)
    await deal.save({**P10, "rate_bps": 800})
    at(NOON + timedelta(days=8))
    seen = await deal.preview({**P10, "rate_bps": 900})
    assert (seen["change"], seen["effective_at"]) == ("IMPROVEMENT", None)
    await deal.save({**P10, "rate_bps": 900})
    view = await deal.creator_sees()
    assert (view["per_delivered_paisa"], view["pending_terms"]) == (9_000, None)


@pytest.mark.usefixtures("market_flags")
async def test_negotiated_terms_are_never_touched(
    client: AsyncClient, at: Callable[[datetime], None]
) -> None:
    deal = await _deal(client, P10)
    async with system_session("test: a negotiated contract") as db:
        await db.execute(
            sa.update(MarketContract)
            .where(MarketContract.id == uuid.UUID(deal.contract["id"]))
            .values(terms_origin=TermsOrigin.PRIVATE)
        )
    for terms in ({**P10, "rate_bps": 800}, {**P10, "rate_bps": 2000}):
        seen = await deal.preview(terms)
        counts = (seen["creators_private"], seen["creators_now"], seen["creators_waiting"])
        assert counts == (1, 0, 0) and seen["effective_at"] is None
        await deal.save(terms)
        view = await deal.creator_sees()
        assert (view["terms"]["rate_bps"], view["pending_terms"]) == (1000, None)
    assert await deal.news() == []


@pytest.mark.usefixtures("market_flags")
async def test_the_preview_is_the_owners_and_says_what_would_be_refused(
    client: AsyncClient,
) -> None:
    deal = await _deal(client, P10)
    seen = await deal.preview({**P10, "rate_bps": 100})
    assert seen["problems"] == ["rate_bps_out_of_bounds", "commission_below_minimum"]
    path = f"{deal.path}/terms/preview"
    other = await _seller(client)
    assert (await client.post(path, json=P10, headers=auth_header(other))).status_code == 404
    refused = await client.post(path, json=P10, headers=auth_header(deal.creator))
    assert refused.status_code == 403
    bad = await client.post(path, json={"rate_bps": "x"}, headers=auth_header(deal.shop))
    assert bad.status_code == 422
