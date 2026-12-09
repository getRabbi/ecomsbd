"""V6 WP-H5.3: the Value Score of a bid (spec §4.3, Appendix A.3) and the CELF team
suggestion (§4.5, A.4), the latter against brute force on every random case."""

from __future__ import annotations

import math
import random
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import AsyncClient

from app.db.session import system_session
from app.discovery.hire import value as value_module
from app.discovery.hire.models import CreatorMetricModel
from app.discovery.hire.team import (
    GUARANTEE,
    Candidate,
    _greedy,
    brute_force,
    celf,
    overlap,
    team_value,
)
from app.discovery.hire.value import (
    Offer,
    Rates,
    Record,
    expected_cost,
    records,
    reliability,
    score_offers,
    value_of,
)
from app.discovery.scoring import wilson_lower_bound
from app.hires.models import Hire, HireDeliverable, HireEvent
from app.hires.terms import parse_terms
from tests.conftest_commerce import grant_plan
from tests.hire_support import hire_fakes_fixture  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import open_campaign, ready_creator, submit
from tests.test_market_supply import _seller, market_flags  # noqa: F401

RATES = Rates(ctr=0.01, conversion=0.05, delivered=0.8)


def _flat(taka: int) -> Any:
    return parse_terms({"model": "FLAT", "price_paisa": taka * 100})


def _prediction(p25: int, median: int | None = None) -> dict[str, Any]:
    middle = median if median is not None else p25 * 2
    return {"p25": p25, "median": middle, "content": {"p25": p25, "median": middle}}


# ------------------------------------------------------------- value score ---


def test_appendix_a3(monkeypatch: pytest.MonkeyPatch) -> None:
    known = {60: 0.92, 50: 0.80, 40: 0.70}
    monkeypatch.setattr(value_module, "reliability", lambda r: (known[r.handed_in], False))
    offers = [
        Offer("a", _flat(5_000), _prediction(40_000), Record(handed_in=60)),
        Offer("b", _flat(3_000), _prediction(18_000), Record(handed_in=50)),
        Offer("c", _flat(8_000), _prediction(90_000), Record(handed_in=40)),
    ]
    scores = score_offers("AWARENESS", offers, RATES)
    assert {k: round(s.score, 1) for k, s in scores.items()} == {"a": 7.4, "b": 4.8, "c": 7.9}
    assert {k: s.rank for k, s in scores.items()} == {"c": 1, "a": 2, "b": 3}
    assert scores["c"].badges == ["BEST_VALUE", "MOST_REACH"]
    assert scores["a"].badges == ["SAFEST"] and scores["b"].badges == []


def test_reliability_is_a_floor_for_new_creators_only() -> None:
    assert reliability(Record()) == (0.5, True)
    # One perfect hire must not rank below none.
    assert reliability(Record(handed_in=1)) == (0.5, True)
    r, new = reliability(Record(handed_in=40, late=2, removed=1, failed=1))
    assert not new
    assert r == pytest.approx(wilson_lower_bound(38, 40) * wilson_lower_bound(39, 41))
    bad, new = reliability(Record(handed_in=5, late=5, failed=5))
    assert bad < 0.1 and not new


def test_the_objective_decides_the_value_and_unknowns_have_no_score() -> None:
    assert value_of("AWARENESS", 1_000, RATES, None) == 1_000
    assert value_of("TRAFFIC", 1_000, RATES, None) == pytest.approx(10)
    assert value_of("SALES", 10_000, RATES, 25_000) == pytest.approx(4 * 250)
    assert value_of("SALES", 10_000, RATES, None) == pytest.approx(4)
    cpa = parse_terms({"model": "CPA", "commission": {"rate_bps": 800}})
    offers = [
        Offer("unproven", _flat(1_000), None, Record()),
        Offer("commission", cpa, _prediction(9_000), Record()),  # no price to divide by
        Offer("only", _flat(1_000), _prediction(5_000), Record()),
    ]
    scores = score_offers("AWARENESS", offers, RATES)
    assert set(scores) == {"only"} and scores["only"].badges == []  # nothing to compare with
    assert scores["only"].as_dict()["new"] is True


def test_unknown_rates_keep_the_order_and_leave_per_click_prices_unscored() -> None:
    """No seed prior (spec §4.2, 2026-12-09): a rate without 30 data points is ``None``.
    It is the same for every bid of one brief, so leaving it out keeps the order."""
    blind = Rates(ctr=None, conversion=None, delivered=0.8)
    assert value_of("TRAFFIC", 1_000, blind, None) == 1_000
    assert value_of("SALES", 10_000, blind, 25_000) == pytest.approx(10_000 * 0.8 * 250)
    offers = [
        Offer("a", _flat(5_000), _prediction(40_000), Record(handed_in=60)),
        Offer("b", _flat(3_000), _prediction(18_000), Record(handed_in=50)),
        Offer("c", _flat(8_000), _prediction(90_000), Record(handed_in=40)),
    ]
    for objective in ("TRAFFIC", "SALES"):
        known = score_offers(objective, offers, RATES)
        unknown = score_offers(objective, offers, blind)
        assert {k: s.rank for k, s in unknown.items()} == {k: s.rank for k, s in known.items()}
    cpc = parse_terms({"model": "CPC", "rate_per_click_paisa": 500, "cap_paisa": 100_000})
    per_click = Offer("click", cpc, _prediction(9_000), Record())
    assert "click" in score_offers("TRAFFIC", [*offers, per_click], RATES)
    assert "click" not in score_offers("TRAFFIC", [*offers, per_click], blind)


def test_a_cap_is_not_a_price() -> None:
    """The unused cap comes back (§2.10.7), so CPM and CPC cost rate × the count."""
    cpm = parse_terms({"model": "CPM", "rate_per_1000_paisa": 15_000, "cap_paisa": 800_000})
    assert expected_cost(cpm, 10_000, 0) == 150_000
    assert expected_cost(cpm, 1_000_000, 0) == 800_000
    cpc = parse_terms({"model": "CPC", "rate_per_click_paisa": 500, "cap_paisa": 100_000})
    assert expected_cost(cpc, 0, 100) == 50_000
    mixed = parse_terms(
        {
            "model": "FLAT_PLUS_CPM",
            "base_paisa": 100_000,
            "rate_per_1000_paisa": 10_000,
            "cap_paisa": 300_000,
        }
    )
    assert expected_cost(mixed, 5_000, 0) == 150_000
    assert expected_cost(_flat(700), 10**9, 0) == 70_000


# -------------------------------------------------------------------- team ---


def _random_pool(rng: random.Random, n: int) -> list[Candidate]:
    return [
        Candidate(
            id=f"c{i:02d}",
            creator=f"t{i:02d}",
            value=rng.lognormvariate(8, 1.2),
            price_paisa=rng.randint(1, 1_000) * 1_000,
            platform=rng.choice(["youtube", "tiktok", "instagram"]),
            niches=tuple(rng.sample(["kids", "food", "tech", "beauty"], rng.randint(0, 2))),
            districts=tuple(rng.sample(["Dhaka", "Sylhet", "Khulna"], rng.randint(0, 2))),
        )
        for i in range(n)
    ]


def test_overlap_runs_from_nothing_to_half_of_the_smaller() -> None:
    a = Candidate("a", "a", 1_000, 1, "youtube", ("kids",), ("Dhaka",))
    same = Candidate("b", "b", 600, 1, "youtube", ("kids",), ("Dhaka",))
    other = Candidate("c", "c", 600, 1, "tiktok", ("food",), ("Sylhet",))
    niche = Candidate("d", "d", 600, 1, "tiktok", ("kids",), ("Sylhet",))
    unknown = Candidate("e", "e", 600, 1, "tiktok")
    assert overlap(a, same) == pytest.approx(0.5)
    assert overlap(a, niche) == pytest.approx(0.5 / 3)
    assert overlap(a, other) == pytest.approx(0) and overlap(a, unknown) == pytest.approx(0)
    assert team_value([a]) == pytest.approx(1_000)


def test_the_objective_is_monotone_and_submodular() -> None:
    """What the CELF guarantee needs, on random chains S ⊆ T and a newcomer."""
    rng = random.Random(7)
    for _ in range(300):
        pool = _random_pool(rng, 8)
        newcomer, rest = pool[0], pool[1:]
        big = rng.sample(rest, rng.randint(1, 7))
        small = rng.sample(big, rng.randint(0, len(big)))
        to_big = team_value([*big, newcomer]) - team_value(big)
        to_small = team_value([*small, newcomer]) - team_value(small)
        assert to_big >= -1e-6
        assert to_small >= to_big - 1e-6


def test_celf_against_brute_force_on_every_random_case() -> None:
    assert pytest.approx(0.5 * (1 - 1 / math.e)) == GUARANTEE
    rng = random.Random(20261209)
    ratios = []
    for case in range(240):
        pool = _random_pool(rng, 12 if case % 24 == 0 else rng.randint(1, 9))
        budget = rng.randint(100_000, 2_500_000)
        best, team = brute_force(pool, budget), celf(pool, budget)
        assert team.price_paisa <= budget
        assert len(set(team.ids)) == len(team.ids)
        assert team.value <= best.value + 1e-6
        if best.value > 0:
            assert team.value >= GUARANTEE * best.value, case
            ratios.append(team.value / best.value)
    assert len(ratios) > 200 and sum(ratios) / len(ratios) > 0.95  # near the optimum in practice


def test_the_better_greedy_wins_and_laziness_changes_nothing() -> None:
    # Value per taka alone takes the crumb and cannot afford the big one any more.
    crumb = Candidate("crumb", "x", 20, 100)
    big = Candidate("big", "y", 1_000, 10_000)
    assert celf([crumb, big], 10_000).ids == ("big",)
    rng = random.Random(3)
    for _ in range(60):
        pool, budget = _random_pool(rng, 25), rng.randint(500_000, 4_000_000)
        for per_taka in (True, False):
            lazy, evaluations = _greedy(
                [c for c in pool if c.price_paisa <= budget], budget, per_taka=per_taka
            )
            plain: list[Candidate] = []
            left, remaining = budget, list(pool)
            while remaining := [c for c in remaining if c.price_paisa <= left]:
                base = team_value(plain)

                def gain(c: Candidate, base: float = base) -> float:
                    worth = team_value([*plain, c]) - base  # noqa: B023 - used at once
                    return worth / c.price_paisa if per_taka else worth  # noqa: B023

                pick = max(remaining, key=gain)
                plain.append(pick)
                left -= pick.price_paisa
                remaining.remove(pick)
            assert team_value(lazy) == pytest.approx(team_value(plain))
            assert evaluations <= 25 * (len(lazy) + 1)
    assert celf([], 1_000).ids == () and celf([big], 10).ids == ()


# --------------------------------------------------------------------- API ---


def _uid(workspace: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(str(workspace["tenant_id"]))


async def _model(creator: dict[str, Any], median: int) -> None:
    mu, sigma = math.log(median), 0.4
    async with system_session("test: a view model") as db:
        db.add(
            CreatorMetricModel(
                creator_tenant_id=_uid(creator),
                platform="youtube",
                tier="youtube:MICRO:kids",
                followers=20_000,
                n=8,
                mu_e6=CreatorMetricModel.scaled(mu),
                sigma_e6=CreatorMetricModel.scaled(sigma),
                p10_views=1,
                p25_views=1,
                median_views=median,
                p75_views=1,
                p90_views=1,
                computed_at=datetime.now(UTC),
            )
        )


async def _hires(shop: dict[str, Any], creator: dict[str, Any], outcomes: list[str]) -> None:
    """Finished hires as rows: ``ok``, ``late``, ``removed``, ``rejected``,
    ``creator_left``, ``late_cancel`` and ``seller_left`` (not the creator's fault)."""
    now = datetime.now(UTC)
    party = {"seller_tenant_id": _uid(shop), "creator_tenant_id": _uid(creator)}
    async with system_session("test: finished hires") as db:
        for outcome in outcomes:
            gone = outcome in ("creator_left", "late_cancel", "seller_left")
            hire = Hire(
                **party,
                source="CUSTOM",
                state="CANCELLED" if gone else "SETTLED",
                title="Review",
                format="DEDICATED_VIDEO",
                platform="youtube",
                terms={"model": "FLAT", "price_paisa": 100_000},
                pricing_model="FLAT",
                funding_paisa=100_000,
                seller_fee_bps=800,
                seller_fee_paisa=8_000,
                creator_fee_bps=500,
                protection="ESCROW",
                respond_by=now,
                draft_due_at=now,
                started_at=now,
                ended_by={"creator_left": "CREATOR"}.get(outcome, "SELLER") if gone else None,
            )
            db.add(hire)
            await db.flush()
            handed = outcome in ("ok", "late", "removed")
            db.add(
                HireDeliverable(
                    **party,
                    hire_id=hire.id,
                    format="DEDICATED_VIDEO",
                    platform="youtube",
                    state="REJECTED" if outcome == "rejected" else "LIVE" if handed else "DRAFTING",
                    published_at=now if handed else None,
                    published_late=outcome == "late",
                    removed_at=now if outcome == "removed" else None,
                )
            )
            if outcome == "late_cancel":
                db.add(
                    HireEvent(
                        **party,
                        hire_id=hire.id,
                        event="LATE_CANCELLED",
                        actor="SELLER",
                        to_state="CANCELLED",
                    )
                )


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_the_bid_table_ranks_and_suggests_a_team(client: AsyncClient) -> None:
    shop, other_shop = await _seller(client), await _seller(client)
    await grant_plan(str(shop["tenant_id"]), "starter")
    campaign = await open_campaign(client, shop)
    steady, risky = await ready_creator(client, "Steady"), await ready_creator(client, "Risky")
    plain = await ready_creator(client, "Unproven")
    await _model(steady, 40_000)
    await _model(risky, 50_000)
    await _hires(other_shop, steady, ["ok"] * 20)
    mixed = ["ok"] * 4 + ["late", "removed", "rejected", "creator_left", "late_cancel"]
    await _hires(other_shop, risky, [*mixed, "seller_left"])
    async with system_session("test: the counts") as db:
        counted = await records(db, [_uid(steady), _uid(risky), _uid(plain)])
    assert counted[_uid(steady)] == Record(handed_in=20)
    # The seller walking away is not the creator's failure.
    assert counted[_uid(risky)] == Record(handed_in=6, late=1, removed=1, failed=3)
    assert counted[_uid(plain)] == Record()

    for creator, price in ((steady, 400_000), (risky, 400_000), (plain, 100_000)):
        made = await submit(client, creator, campaign, price=price)
        assert made.status_code == 201, made.text
    path, headers = f"/v1/hire/campaigns/{campaign['id']}", auth_header(shop)

    async def table(sort: str) -> list[dict[str, Any]]:
        got = await client.get(f"{path}/bids", params={"sort": sort}, headers=headers)
        assert got.status_code == 200, got.text
        return list(got.json()["items"])

    ranked = await table("value")
    names = [b["creator"]["handle"] for b in ranked]
    assert names == [steady["handle"], risky["handle"], plain["handle"]]
    best, second, unknown = (b["value"] for b in ranked)
    assert best["rank"] == 1 and best["badges"] == ["BEST_VALUE", "SAFEST"]
    assert best["on_time"] == {"done": 20, "of": 20} and not best["new"]
    assert second["badges"] == ["MOST_REACH"] and second["reliability"] < best["reliability"]
    assert best["expected_cost_paisa"] == 400_000
    p25 = ranked[0]["prediction"]["p25"]
    assert best["views_per_taka"] == pytest.approx(p25 / 4_000, abs=0.01)
    assert unknown is None  # no verified videos: no score, last, still in the table
    assert (await table("views"))[0]["creator"]["handle"] == risky["handle"]
    assert (await table("price"))[0]["creator"]["handle"] == plain["handle"]
    assert (await table("newest"))[0]["creator"]["handle"] == plain["handle"]
    bad = await client.get(f"{path}/bids", params={"sort": "magic"}, headers=headers)
    assert bad.status_code == 422

    async def team(**params: Any) -> dict[str, Any]:
        got = await client.get(f"{path}/team-suggestion", params=params, headers=headers)
        assert got.status_code == 200, got.text
        return dict(got.json())

    both = await team()
    assert both["budget_paisa"] == 5_000_000 and both["total_paisa"] == 800_000
    assert {m["handle"] for m in both["members"]} == {steady["handle"], risky["handle"]}
    assert both["left_paisa"] == 4_200_000
    assert both["open_bids"] == 3 and both["scored_bids"] == 2
    assert 0 < both["overlap_bps"] <= 5_000  # the same platform and niche
    one = await team(budget=500_000)
    assert [m["handle"] for m in one["members"]] == [steady["handle"]]
    assert (await team(budget=100))["members"] == []

    # A declined bid leaves the ranking and the team.
    await client.post(f"/v1/hire/bids/{ranked[0]['id']}/decline", json={}, headers=headers)
    after = await table("value")
    assert after[0]["creator"]["handle"] == risky["handle"] and after[0]["value"]["badges"] == []
    assert [m["handle"] for m in (await team())["members"]] == [risky["handle"]]

    # Sealed (H2): no creator and no other shop reads the scores or the team.
    for who, status in ((steady, 403), (other_shop, 404)):
        for tail in ("bids", "team-suggestion"):
            shut = await client.get(f"{path}/{tail}", headers=auth_header(who))
            assert shut.status_code == status, tail
