"""V6 WP-H5.2: price benchmarks, the seed table, the creator's bid advisor and the
seller's budget advisor (spec §4.2).

Pure maths first (seeds, shrinkage, the 30-hire rule, fair ranges, acceptance
hints, Beta rates), then the nightly job on settled hires and both advisors
through the API.
"""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.creator_profiles.jobs import sync_channel
from app.db.session import system_session
from app.discovery.hire.advice import bid_advice
from app.discovery.hire.models import CreatorMetricModel
from app.discovery.hire.prices import (
    ANY,
    MIN_SETTLED,
    Band,
    Cell,
    SettledCpm,
    acceptance,
    beta_rate,
    cell_rows,
    choose_band,
    fair_range,
    load_seeds,
    parse_seeds,
    percentile,
    price_benchmarks,
)
from app.discovery.hire.viewmodels import write_models
from app.hires.models import Hire, HireSettlement
from app.social.fakes import FakePlatform
from app.social.port import PLATFORM_CODES
from tests.conftest_commerce import grant_plan
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_admin import BOOTSTRAP_TOKEN, admin_client  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import _ready
from tests.test_hire_bids import open_campaign, ready_creator
from tests.test_market_supply import _seller, market_flags  # noqa: F401

A2 = [12_000, 18_500, 9_400, 25_000, 15_200, 31_000, 11_800, 17_600]


# ------------------------------------------------------------------- seeds ---


def test_the_seed_table_loads_and_answers_every_platform() -> None:
    seeds = load_seeds()
    assert seeds.status == "PLACEHOLDER"  # the operator confirms them (spec §10)
    assert seeds.cpm_for("youtube", "DEDICATED_VIDEO", "MICRO").median == 15_000  # A.1
    assert seeds.cpm_for("youtube", "SHORT_VIDEO", "NANO").median == 5_000  # format first
    assert seeds.cpm_for("youtube", "GIVEAWAY", "NANO").median == 18_000  # then the tier
    assert seeds.cpm_for("facebook_page", "GIVEAWAY", "MID").median == 8_000
    for platform in PLATFORM_CODES:
        band = seeds.cpm_for(platform, "DEDICATED_VIDEO", "MID")
        assert 0 < band.p25 <= band.median <= band.p75
    assert 0 < seeds.ctr_mean_bps < 10_000 and seeds.conversion_weight > 0


@pytest.mark.parametrize(
    ("row", "problem"),
    [
        ({"platform": "myspace", "format": "*", "tier": "*"}, "unknown platform"),
        ({"platform": "youtube", "format": "BILLBOARD", "tier": "*"}, "unknown format"),
        ({"platform": "youtube", "format": "*", "tier": "GIANT"}, "unknown tier"),
        ({"platform": "youtube", "format": "*", "tier": "*", "p25": 900}, "p25 <= median"),
        ({"platform": "*", "format": "*", "tier": "*"}, "twice"),
    ],
)
def test_a_broken_seed_table_is_refused(row: dict[str, Any], problem: str) -> None:
    base = {"platform": "*", "format": "*", "tier": "*", "p25": 1, "median": 2, "p75": 3}
    raw = {
        "schema": 1,
        "ctr": {"mean_bps": 40, "weight": 1},
        "conversion": {"mean_bps": 200, "weight": 1},
        "cpm": [base, {"p25": 100, "median": 200, "p75": 300, **row}],
    }
    with pytest.raises(ValueError, match=problem):
        parse_seeds(raw)
    with pytest.raises(ValueError, match="required"):
        parse_seeds({**raw, "cpm": [{**base, "platform": "youtube"}]})


# ----------------------------------------------------------- benchmarks ---


def _cpm(n: int, value: float, tier: str = "MICRO", niche: str = "kids") -> list[SettledCpm]:
    return [SettledCpm("youtube", "DEDICATED_VIDEO", tier, niche, value) for _ in range(n)]


def test_cells_shrink_towards_the_platform_format_median() -> None:
    assert percentile([1, 2, 3, 4], 0.25) == pytest.approx(1.75)
    rows = _cpm(20, 10_000, niche="food") + _cpm(5, 20_000)
    cells = {c.key: c for c in cell_rows(rows)}
    pf = cells[("youtube", "DEDICATED_VIDEO", ANY, ANY)]
    assert (pf.n, pf.median, pf.raw_median) == (25, 10_000, 10_000)
    kids = cells[("youtube", "DEDICATED_VIDEO", "MICRO", "kids")]
    # (n·m_cell + 10·m_pf) / (n + 10) = (5·20,000 + 10·10,000) / 15
    assert (kids.n, kids.raw_median, kids.median) == (5, 20_000, 13_333)
    assert kids.p25 == kids.p75 == 13_333  # the band scales with the median
    band = cells[("youtube", "DEDICATED_VIDEO", "MICRO", ANY)]
    assert band.n == 25 and band.raw_median == 10_000


def test_thirty_settled_hires_before_a_cell_answers() -> None:
    seeds = load_seeds()

    def cells_of(rows: list[SettledCpm]) -> dict[tuple[str, str, str, str], Cell]:
        return {c.key: c for c in cell_rows(rows)}

    few = cells_of(_cpm(MIN_SETTLED - 1, 30_000))
    seed = choose_band(few, seeds, "youtube", "DEDICATED_VIDEO", "MICRO", "kids")
    assert seed.source == "SEED" and seed.median == 15_000 and seed.n == MIN_SETTLED - 1
    enough = cells_of(_cpm(MIN_SETTLED, 30_000))
    got = choose_band(enough, seeds, "youtube", "DEDICATED_VIDEO", "MICRO", "kids")
    assert got.source == "SETTLED" and got.n == MIN_SETTLED
    assert got.median == round((30 * 30_000 + 10 * 30_000) / 40)
    # The niche has 12; the band has 30 (other niches too): the band answers.
    mixed = cells_of(_cpm(12, 20_000) + _cpm(18, 20_000, niche="food"))
    band = choose_band(mixed, seeds, "youtube", "DEDICATED_VIDEO", "MICRO", "kids")
    assert band.source == "SETTLED" and band.n == 12 and band.median == 20_000


def test_fair_range_and_acceptance_hints() -> None:
    a1 = Band(10_000, 15_000, 22_000, "SEED", 0)
    # A.2's creator (12,883 typical views) at A.1's ৳150 per 1,000, to the nearest ৳10.
    assert fair_range(12_883, a1) == {
        "low_paisa": 129_000,
        "mid_paisa": 193_000,
        "high_paisa": 283_000,
    }
    assert fair_range(3, a1)["low_paisa"] == 1_000  # never below ৳10
    inside = [(0.9, i < 4) for i in range(10)]
    above = [(1.8, i < 1) for i in range(9)]
    hint = acceptance(inside + above, high_ratio=1.47)
    assert hint == {"inside": {"hired": 4, "decided": 10, "rate_bps": 4_000}, "above": None}
    assert acceptance(inside[:9], high_ratio=1.47) is None
    assert beta_rate(40, 20_000, 0, 0) == pytest.approx(0.004)
    assert beta_rate(40, 20_000, 300, 20_000) == pytest.approx((80 + 300) / 40_000)


# --------------------------------------------------- the job and the API ---


async def _settle_hires(seller: dict[str, Any], creator: dict[str, Any], n: int) -> None:
    """``n`` settled instagram story hires of one creator (rows, not the whole flow)."""
    now = datetime.now(UTC)
    seller_id, creator_id = (
        uuid.UUID(str(seller["tenant_id"])),
        uuid.UUID(str(creator["tenant_id"])),
    )
    async with system_session("test: settled hires for benchmarks") as db:
        db.add(
            CreatorMetricModel(
                creator_tenant_id=creator_id,
                platform="instagram",
                tier="instagram:MICRO:kids",
                prior_key=None,
                followers=20_000,
                n=5,
                mu_e6=CreatorMetricModel.scaled(math.log(10_000)),
                sigma_e6=500_000,
                p10_views=5_000,
                p25_views=7_000,
                median_views=10_000,
                p75_views=14_000,
                p90_views=19_000,
                computed_at=now,
            )
        )
        for i in range(n):
            hire = Hire(
                seller_tenant_id=seller_id,
                creator_tenant_id=creator_id,
                source="CUSTOM",
                state="SETTLED",
                title="Story set",
                format="STORY_SET",
                platform="instagram",
                terms={"model": "FLAT", "price_paisa": 100_000},
                pricing_model="FLAT",
                funding_paisa=100_000,
                seller_fee_bps=800,
                seller_fee_paisa=8_000,
                creator_fee_bps=500,
                protection="ESCROW",
                respond_by=now,
                draft_due_at=now,
            )
            db.add(hire)
            await db.flush()
            db.add(
                HireSettlement(
                    seller_tenant_id=seller_id,
                    creator_tenant_id=creator_id,
                    hire_id=hire.id,
                    kind="SETTLED",
                    protection="ESCROW",
                    settled_at=now,
                    quote={},
                    gross_paisa=100_000,
                    views_settle=20_000 + 1_000 * i,  # CPM ৳5.00 … ৳4.08 per 1,000
                    clicks_verified=100,
                )
            )


@pytest.mark.usefixtures("admin_client", "market_flags", "hire_fakes")
async def test_benchmarks_from_settled_hires(client: AsyncClient) -> None:
    shop = await _seller(client)
    creator = await ready_creator(client, "Benchmarked")
    await _settle_hires(shop, creator, MIN_SETTLED)
    report = await price_benchmarks()
    assert report["cells"] >= 3 and report["answering"] >= 3
    answer = await client.get(
        "/v1/admin/hire-campaigns/benchmarks", headers={"X-Admin-Token": BOOTSTRAP_TOKEN}
    )
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["seeds"]["status"] == "PLACEHOLDER" and body["min_settled"] == MIN_SETTLED
    cells = {
        (c["platform"], c["format"], c["tier"], c["niche"]): c
        for c in body["cells"]
        if c["platform"] == "instagram" and c["format"] == "STORY_SET"
    }
    exact = cells[("instagram", "STORY_SET", "MICRO", "kids")]
    assert exact["settled_hires"] >= MIN_SETTLED and exact["answers"]
    cpms = sorted(100_000 * 1000 / (20_000 + 1_000 * i) for i in range(MIN_SETTLED))
    middle = (cpms[14] + cpms[15]) / 2
    if exact["settled_hires"] == MIN_SETTLED:  # only this test's hires in the cell
        assert exact["raw_median_paisa"] == round(middle)
    async with system_session("test: the creator's advice") as db:
        advice = await bid_advice(
            db, uuid.UUID(str(creator["tenant_id"])), "STORY_SET", "instagram"
        )
        assert advice["cpm"]["source"] == "SETTLED"
        assert (
            advice["fair"]["mid_paisa"]
            == round(10_000 * advice["cpm"]["median_paisa"] / 1000 / 1000) * 1000
        )
        # No API, no views: nothing to price per view (H3).
        none = await bid_advice(
            db, uuid.UUID(str(creator["tenant_id"])), "OVERLAY_CORNER", "facebook_profile"
        )
        assert none["cpm"] is None and none["fair"] is None


async def _modelled_creator(client: AsyncClient, fakes: dict[str, FakePlatform]) -> dict[str, Any]:
    creator, _handle, tail = await _ready(client, fakes, videos=0)
    for n, views in enumerate(A2):
        fakes["youtube"].add_video(
            f"{tail[:9]}q{n}",
            creator["channel"],
            views=views,
            likes=40,
            title=f"Video {n}",
            published_at=datetime.now(UTC) - timedelta(days=20 + n),
        )
    await sync_channel(uuid.UUID(creator["channel_row"]))
    async with system_session("test: fit") as db:
        await write_models(db)
    await client.patch(
        "/v1/hire-settings", json={"adult_attested": True}, headers=auth_header(creator)
    )
    return creator


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_a_creator_sees_a_fair_range_for_their_own_channel(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator = await _modelled_creator(client, hire_fakes)
    shop = await _seller(client)
    campaign = await open_campaign(
        client, shop, items=[{"format": "MIDROLL_SEGMENT", "platforms": ["youtube"]}]
    )
    path = f"/v1/opportunities/{campaign['id']}/advice"
    got = await client.get(path, params={"platform": "youtube"}, headers=auth_header(creator))
    assert got.status_code == 200, got.text
    advice = got.json()
    assert advice["item_id"] == campaign["items"][0]["id"]
    assert advice["cpm"]["source"] == "SEED" and advice["seeds_status"] == "PLACEHOLDER"
    seed = load_seeds().cpm_for("youtube", "MIDROLL_SEGMENT", "MICRO")
    assert advice["cpm"]["median_paisa"] == seed.median
    content = advice["prediction"]["content"]["median"]
    assert advice["fair"] == fair_range(content, Band(seed.p25, seed.median, seed.p75, "SEED", 0))
    assert advice["fair"]["low_paisa"] < advice["fair"]["mid_paisa"] < advice["fair"]["high_paisa"]
    # Nothing about any other creator, and the platform must be the brief's.
    assert "creator_tenant_id" not in got.text
    wrong = await client.get(path, params={"platform": "tiktok"}, headers=auth_header(creator))
    assert wrong.status_code == 422
    # A creator without verified videos gets the band and no range.
    plain = await ready_creator(client, "Unproven")
    bare = (
        await client.get(path, params={"platform": "youtube"}, headers=auth_header(plain))
    ).json()
    assert bare["prediction"] is None and bare["fair"] is None and bare["cpm"]["source"] == "SEED"
    # The brief must be one the creator may read.
    await grant_plan(str(shop["tenant_id"]), "starter")  # Free = one open brief
    hidden = await open_campaign(client, shop, visibility="INVITE_ONLY")
    shut = await client.get(
        f"/v1/opportunities/{hidden['id']}/advice",
        params={"platform": "youtube"},
        headers=auth_header(creator),
    )
    assert shut.status_code == 404


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_what_a_budget_buys(client: AsyncClient, hire_fakes: dict[str, FakePlatform]) -> None:
    await _modelled_creator(client, hire_fakes)
    shop = await _seller(client)
    headers = auth_header(shop)
    body = {
        "budget_paisa": 1_000_000,
        "format": "MIDROLL_SEGMENT",
        "platforms": ["youtube"],
        "category": "mens-fashion",
    }
    got = await client.post("/v1/hire/campaigns/advice", json=body, headers=headers)
    assert got.status_code == 200, got.text
    advice = got.json()
    assert advice["basis"] == "CREATORS" and advice["typical_price_paisa"] > 0
    assert advice["creators"] == min(advice["creators"], 1_000_000 // advice["typical_price_paisa"])
    views = advice["views"]
    if advice["creators"]:
        assert 0 < views["p10"] <= views["median"] <= views["p90"]
    rates = advice["rates"]
    assert 0 < rates["ctr_bps"] < 10_000 and 0 < rates["conversion_bps"] < 10_000
    for key in ("p10", "median", "p90"):
        assert advice["delivered_orders"][key] <= advice["orders"][key] <= advice["clicks"][key]
        assert advice["clicks"][key] <= views[key]
    again = await client.post("/v1/hire/campaigns/advice", json=body, headers=headers)
    assert again.json()["views"] == views  # the same answer for the same question

    # No models on a platform: the benchmark answers, labelled.
    async with system_session("test: no tiktok models") as db:
        await db.execute(
            sa.delete(CreatorMetricModel).where(CreatorMetricModel.platform == "tiktok")
        )
    tiktok = (
        await client.post(
            "/v1/hire/campaigns/advice",
            json={**body, "platforms": ["tiktok"], "format": "DEDICATED_VIDEO"},
            headers=headers,
        )
    ).json()
    seed = load_seeds().cpm_for("tiktok", "DEDICATED_VIDEO", ANY)
    assert tiktok["basis"] == "BENCHMARK" and tiktok["creators"] is None
    assert tiktok["views"]["median"] == round(1_000_000 * 1000 / seed.median)
    assert tiktok["views"]["p10"] < tiktok["views"]["median"] < tiktok["views"]["p90"]
    # UGC has no views of its own; a page without an API has none to count.
    ugc = await client.post(
        "/v1/hire/campaigns/advice", json={**body, "format": "UGC_ASSET"}, headers=headers
    )
    assert ugc.json()["views"] is None
    profile = await client.post(
        "/v1/hire/campaigns/advice",
        json={**body, "platforms": ["facebook_profile"]},
        headers=headers,
    )
    assert profile.json()["basis"] is None
    unknown = await client.post(
        "/v1/hire/campaigns/advice", json={**body, "format": "BILLBOARD"}, headers=headers
    )
    assert unknown.status_code == 422
    # A creator workspace cannot ask; the flag closes it.
    creator = await ready_creator(client, "Curious")
    refused = await client.post(
        "/v1/hire/campaigns/advice", json=body, headers=auth_header(creator)
    )
    assert refused.status_code == 403
    await set_flags(["hire_campaigns_enabled"], enabled=False)
    shut = await client.post("/v1/hire/campaigns/advice", json=body, headers=headers)
    assert shut.status_code == 403
