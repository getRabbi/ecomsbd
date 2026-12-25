"""V6 WP-H5.2: price benchmarks from market data, the creator's bid advisor and the
seller's budget advisor (spec §4.2; no seed table since 2026-12-09).

Pure maths first (terms → CPM, weights, shrinkage, the 30-data-point rule, fair
ranges, acceptance hints), then the nightly job on published rate cards, accepted
bids and settled hires, and both advisors through the API ("not enough data yet"
below 30 data points).
"""

from __future__ import annotations

import math
import uuid
from collections import Counter
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.discovery.hire.prices as prices_module
from app.creator_profiles.jobs import sync_channel
from app.db.session import system_session
from app.db.tenancy import allow_cross_tenant
from app.discovery.hire import advice as advice_module
from app.discovery.hire.advice import bid_advice
from app.discovery.hire.match import _fair
from app.discovery.hire.models import CreatorMetricModel, PriceBenchmark
from app.discovery.hire.prices import (
    ANY,
    MIN_DATA_POINTS,
    WEIGHTS,
    Band,
    Cell,
    DataPoint,
    _data_points,
    acceptance,
    cell_rows,
    choose_band,
    fair_range,
    percentile,
    price_benchmarks,
    terms_cpm,
)
from app.discovery.hire.service import load_factors, load_models, view_prediction
from app.discovery.hire.viewmodels import write_models
from app.hire_campaigns.models import HireCampaignBid
from app.hires.models import Hire, HireSettlement
from app.social.fakes import FakePlatform
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_admin import BOOTSTRAP_TOKEN, admin_client  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import FLAT, _ready
from tests.test_hire_bids import open_campaign, ready_creator, submit
from tests.test_market_supply import _seller, market_flags  # noqa: F401

A2 = [12_000, 18_500, 9_400, 25_000, 15_200, 31_000, 11_800, 17_600]


def _uid(workspace: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(str(workspace["tenant_id"]))


# ------------------------------------------------------------- no seeds ---


def test_there_is_no_seed_table() -> None:
    hires = Path(prices_module.__file__).resolve().parents[2] / "hires"
    assert (hires / "formats.yaml").exists() and not (hires / "price_seeds.yaml").exists()
    for gone in ("load_seeds", "parse_seeds", "Seeds", "beta_rate", "MIN_SETTLED"):
        assert not hasattr(prices_module, gone), gone
    assert MIN_DATA_POINTS == 30
    assert WEIGHTS == {"RATE_CARD": 1, "ACCEPTED_BID": 2, "SETTLED_HIRE": 3}


# ------------------------------------------------------ terms → a CPM ---


def test_a_price_becomes_a_cpm() -> None:
    flat = {"model": "FLAT", "price_paisa": 150_000}
    assert terms_cpm(flat, 10_000) == 15_000  # ৳1,500 for 10,000 views = ৳150 per 1,000
    assert terms_cpm(flat, None) is None and terms_cpm(flat, 0) is None  # no views, no CPM
    cpm = {"model": "CPM", "rate_per_1000_paisa": 12_000, "cap_paisa": 500_000}
    assert terms_cpm(cpm, None) == 12_000  # a rate is its own CPM
    # Flat ৳1,000 + ৳100 per 1,000 above 5,000 views, cap ৳2,000 (as settlement pays it).
    plus = {
        "model": "FLAT_PLUS_CPM",
        "base_paisa": 100_000,
        "rate_per_1000_paisa": 10_000,
        "threshold_views": 5_000,
        "cap_paisa": 200_000,
    }
    assert terms_cpm(plus, 10_000) == pytest.approx((100_000 + 50_000) * 1000 / 10_000)
    assert terms_cpm(plus, 100_000) == pytest.approx(200_000 * 1000 / 100_000)  # capped
    hybrid = {
        "model": "HYBRID",
        "base": flat,
        "cpa": {"model": "CPA", "commission": {"rate_bps": 800}},
    }
    assert terms_cpm(hybrid, 10_000) == 15_000  # the base part; the CPA part is V5's
    assert (
        terms_cpm({"model": "CPC", "rate_per_click_paisa": 500, "cap_paisa": 10_000}, 1e4) is None
    )
    ugc = {"model": "FLAT", "price_paisa": 150_000, "licence": "ORGANIC_90D"}
    assert terms_cpm(ugc, 10_000) is None  # a licence is not a price per view
    assert terms_cpm({"model": "BARTER"}, 10_000) is None and terms_cpm({}, 10_000) is None


# ----------------------------------------------------------- benchmarks ---


def _points(
    n: int, value: float, tier: str = "MICRO", niche: str = "kids", source: str = "SETTLED_HIRE"
) -> list[DataPoint]:
    return [DataPoint("youtube", "DEDICATED_VIDEO", tier, niche, value, source) for _ in range(n)]


def _cells(points: list[DataPoint]) -> dict[tuple[str, str, str, str], Cell]:
    return {c.key: c for c in cell_rows(points)}


def test_cells_shrink_towards_the_platform_format_median() -> None:
    assert percentile([1, 2, 3, 4], 0.25) == pytest.approx(1.75)
    cells = _cells(_points(20, 10_000, niche="food") + _points(5, 20_000))
    pf = cells[("youtube", "DEDICATED_VIDEO", ANY, ANY)]
    assert (pf.n, pf.median, pf.raw_median) == (25, 10_000, 10_000)
    kids = cells[("youtube", "DEDICATED_VIDEO", "MICRO", "kids")]
    # (n·m_cell + 10·m_pf) / (n + 10) = (5·20,000 + 10·10,000) / 15
    assert (kids.n, kids.raw_median, kids.median) == (5, 20_000, 13_333)
    assert kids.p25 == kids.p75 == 13_333  # the band scales with the median
    band = cells[("youtube", "DEDICATED_VIDEO", "MICRO", ANY)]
    assert band.n == 25 and band.raw_median == 10_000


def test_agreed_and_paid_prices_weigh_more_than_asking_prices() -> None:
    asking = _points(10, 20_000, source="RATE_CARD")
    paid = _cells(asking + _points(5, 10_000, source="SETTLED_HIRE"))
    pf = paid[("youtube", "DEDICATED_VIDEO", ANY, ANY)]
    # 10 asks × 1 against 5 hires × 3: the paid price is the median; n counts points.
    assert (pf.n, pf.raw_median) == (15, 10_000)
    agreed = _cells(asking + _points(5, 10_000, source="ACCEPTED_BID"))
    assert agreed[("youtube", "DEDICATED_VIDEO", ANY, ANY)].raw_median == 15_000  # 10 v 10
    plain = _cells(asking + _points(5, 10_000, source="RATE_CARD"))
    assert plain[("youtube", "DEDICATED_VIDEO", ANY, ANY)].raw_median == 20_000


def test_thirty_data_points_before_a_cell_answers() -> None:
    few = _cells(_points(MIN_DATA_POINTS - 1, 30_000))
    assert choose_band(few, "youtube", "DEDICATED_VIDEO", "MICRO", "kids") is None
    assert choose_band({}, "youtube", "DEDICATED_VIDEO", ANY, None) is None
    enough = _cells(_points(MIN_DATA_POINTS, 30_000))
    got = choose_band(enough, "youtube", "DEDICATED_VIDEO", "MICRO", "kids")
    assert got is not None and got.n == MIN_DATA_POINTS
    assert got.median == round((30 * 30_000 + 10 * 30_000) / 40)
    assert got.as_dict() == {
        "p25_paisa": got.p25,
        "median_paisa": got.median,
        "p75_paisa": got.p75,
        "data_points": MIN_DATA_POINTS,
    }
    # The niche has 12; the band has 30 (other niches too): the band answers with its 30.
    mixed = _cells(_points(12, 20_000) + _points(18, 20_000, niche="food"))
    band = choose_band(mixed, "youtube", "DEDICATED_VIDEO", "MICRO", "kids")
    assert band is not None and band.n == 30 and band.median == 20_000
    # Thirty points of any kind count: 10 asks, 10 agreed bids, 10 settled hires.
    kinds = _cells(
        _points(10, 9_000, source="RATE_CARD")
        + _points(10, 12_000, source="ACCEPTED_BID")
        + _points(10, 15_000)
    )
    assert choose_band(kinds, "youtube", "DEDICATED_VIDEO", "MICRO", "kids") is not None


def test_fair_range_and_acceptance_hints() -> None:
    a1 = Band(10_000, 15_000, 22_000, 30)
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


def test_no_fair_price_is_invented_without_a_cell() -> None:
    model = CreatorMetricModel(
        creator_tenant_id=uuid.uuid4(),
        platform="youtube",
        tier="youtube:MICRO:kids",
        followers=20_000,
        n=8,
        mu_e6=CreatorMetricModel.scaled(math.log(20_000)),
        sigma_e6=CreatorMetricModel.scaled(0.4),
        p10_views=1,
        p25_views=1,
        median_views=20_000,
        p75_views=1,
        p90_views=1,
        computed_at=datetime.now(UTC),
    )
    assert _fair(model, "DEDICATED_VIDEO", {}, {}) is None
    cells = _cells(_points(MIN_DATA_POINTS, 15_000))
    fair = _fair(model, "DEDICATED_VIDEO", {}, cells)
    assert fair is not None and fair["mid_paisa"] > 0


# ------------------------------------------------- benchmark cells in tests ---


async def set_cell(
    platform: str,
    fmt: str,
    n: int,
    p25: int,
    median: int,
    p75: int,
    *,
    tier: str = ANY,
    niche: str = ANY,
) -> None:
    """Write one benchmark cell as the nightly job would (tests that need a band)."""
    async with system_session("test: a benchmark cell") as db:
        row = await db.scalar(
            sa.select(PriceBenchmark).where(
                PriceBenchmark.platform == platform,
                PriceBenchmark.format == fmt,
                PriceBenchmark.tier == tier,
                PriceBenchmark.niche == niche,
            )
        )
        if row is None:
            row = PriceBenchmark(platform=platform, format=fmt, tier=tier, niche=niche)
            db.add(row)
        row.n = n
        row.cpm_p25_paisa, row.cpm_median_paisa, row.cpm_p75_paisa = p25, median, p75
        row.raw_median_paisa = median
        row.computed_at = datetime.now(UTC)


async def drop_cells(*pairs: tuple[str, str]) -> None:
    """Remove every cell of these (platform, format) pairs (derived rows: the job rewrites them)."""
    async with system_session("test: no benchmark cells") as db:
        for platform, fmt in pairs:
            await db.execute(
                sa.delete(PriceBenchmark).where(
                    PriceBenchmark.platform == platform, PriceBenchmark.format == fmt
                )
            )


# --------------------------------------------------- the job and the API ---


async def _model_row(creator: dict[str, Any], platform: str, tier: str, median: int) -> None:
    async with system_session("test: a view model for benchmarks") as db:
        db.add(
            CreatorMetricModel(
                creator_tenant_id=_uid(creator),
                platform=platform,
                tier=tier,
                prior_key=None,
                followers=20_000,
                n=5,
                mu_e6=CreatorMetricModel.scaled(math.log(median)),
                sigma_e6=500_000,
                p10_views=median // 2,
                p25_views=median * 7 // 10,
                median_views=median,
                p75_views=median * 14 // 10,
                p90_views=median * 19 // 10,
                computed_at=datetime.now(UTC),
            )
        )


async def _settle_hires(
    seller: dict[str, Any],
    creator: dict[str, Any],
    n: int,
    *,
    platform: str = "instagram",
    fmt: str = "STORY_SET",
) -> list[uuid.UUID]:
    """``n`` settled hires of one creator (rows, not the whole flow)."""
    now = datetime.now(UTC)
    ids = []
    async with system_session("test: settled hires for benchmarks") as db:
        for i in range(n):
            hire = Hire(
                seller_tenant_id=_uid(seller),
                creator_tenant_id=_uid(creator),
                source="CUSTOM",
                state="SETTLED",
                title="Story set",
                format=fmt,
                platform=platform,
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
            ids.append(hire.id)
            db.add(
                HireSettlement(
                    seller_tenant_id=_uid(seller),
                    creator_tenant_id=_uid(creator),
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
    return ids


async def _bid_state(bid_id: str, state: str, hire_id: uuid.UUID | None = None) -> None:
    async with system_session("test: a decided bid") as db:
        with allow_cross_tenant("test: decide a bid"):
            bid = await db.get(HireCampaignBid, uuid.UUID(bid_id))
            assert bid is not None
            bid.state = state
            bid.hire_id = hire_id
            await db.flush()


async def _rate_card(
    client: AsyncClient, creator: dict[str, Any], price: int, *, published: bool
) -> None:
    package = {
        **FLAT,
        "format": "DEDICATED_VIDEO",
        "platform": "youtube",
        "terms": {"model": "FLAT", "price_paisa": price},
    }
    card = await client.put(
        "/v1/rate-card",
        json={"published": published, "packages": [package]},
        headers=auth_header(creator),
    )
    assert card.status_code == 200, card.text


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_the_job_reads_rate_cards_accepted_bids_and_settled_hires(
    client: AsyncClient,
) -> None:
    niche = f"n{uuid.uuid4().hex[:8]}"  # only this test's creators are in these cells
    tier = f"youtube:MICRO:{niche}"
    shop = await _seller(client)
    asking, agreed, paid, declined, unpublished = [
        await ready_creator(client, name)
        for name in ("Asking", "Agreed", "Paid", "Declined", "Unpublished")
    ]
    for creator in (asking, agreed, paid, declined, unpublished):
        await _model_row(creator, "youtube", tier, 10_000)
    await _rate_card(client, asking, 150_000, published=True)
    await _rate_card(client, unpublished, 90_000, published=False)
    campaign = await open_campaign(client, shop)
    made = {}
    for creator, price in ((agreed, 200_000), (paid, 250_000), (declined, 400_000)):
        bid = await submit(client, creator, campaign, price=price)
        assert bid.status_code == 201, bid.text
        made[creator["handle"]] = bid.json()["id"]
    (paid_hire,) = await _settle_hires(shop, paid, 1, platform="youtube", fmt="DEDICATED_VIDEO")
    await _bid_state(made[agreed["handle"]], "ACCEPTED")
    await _bid_state(made[paid["handle"]], "ACCEPTED", paid_hire)  # counted once, as paid
    await _bid_state(made[declined["handle"]], "DECLINED")

    async with system_session("test: the market's prices") as db:
        with allow_cross_tenant("test: read every price"):
            points = [p for p in await _data_points(db) if p.niche == niche]
        models = await load_models(db, [_uid(asking), _uid(agreed)])
        factors = await load_factors(db)
    assert Counter(p.source for p in points) == {
        "RATE_CARD": 1,
        "ACCEPTED_BID": 1,
        "SETTLED_HIRE": 1,
    }
    assert {(p.platform, p.format, p.tier) for p in points} == {
        ("youtube", "DEDICATED_VIDEO", "MICRO")
    }
    by = {p.source: p.cpm for p in points}

    def views(creator: dict[str, Any]) -> float:
        got = view_prediction(models[(_uid(creator), "youtube")], "DEDICATED_VIDEO", factors)
        assert got is not None
        return float(got["content"]["median"])

    assert by["RATE_CARD"] == pytest.approx(150_000 * 1000 / views(asking))
    assert by["ACCEPTED_BID"] == pytest.approx(200_000 * 1000 / views(agreed))
    assert by["SETTLED_HIRE"] == pytest.approx(100_000 * 1000 / 20_000)

    report = await price_benchmarks()
    assert {"rate_cards", "accepted_bids", "settled_hires"} <= set(report)
    assert report["rate_cards"] >= 1 and report["accepted_bids"] >= 1
    async with system_session("test: the niche's cell") as db:
        cell = await db.scalar(
            sa.select(PriceBenchmark).where(
                PriceBenchmark.platform == "youtube",
                PriceBenchmark.format == "DEDICATED_VIDEO",
                PriceBenchmark.tier == "MICRO",
                PriceBenchmark.niche == niche,
            )
        )
    assert cell is not None and cell.n == 3  # three points: not an answer yet


@pytest.mark.usefixtures("admin_client", "market_flags", "hire_fakes")
async def test_benchmarks_from_settled_hires(client: AsyncClient) -> None:
    shop = await _seller(client)
    creator = await ready_creator(client, "Benchmarked")
    await _model_row(creator, "instagram", "instagram:MICRO:kids", 10_000)
    await _settle_hires(shop, creator, MIN_DATA_POINTS)
    report = await price_benchmarks()
    assert report["cells"] >= 3 and report["answering"] >= 3
    answer = await client.get(
        "/v1/admin/hire-campaigns/benchmarks", headers={"X-Admin-Token": BOOTSTRAP_TOKEN}
    )
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["min_data_points"] == MIN_DATA_POINTS and body["weights"] == WEIGHTS
    assert "seeds" not in body
    cells = {
        (c["platform"], c["format"], c["tier"], c["niche"]): c
        for c in body["cells"]
        if c["platform"] == "instagram" and c["format"] == "STORY_SET"
    }
    exact = cells[("instagram", "STORY_SET", "MICRO", "kids")]
    assert exact["data_points"] >= MIN_DATA_POINTS and exact["answers"]
    cpms = sorted(100_000 * 1000 / (20_000 + 1_000 * i) for i in range(MIN_DATA_POINTS))
    middle = (cpms[14] + cpms[15]) / 2
    if exact["data_points"] == MIN_DATA_POINTS:  # only this test's hires in the cell
        assert exact["raw_median_paisa"] == round(middle)
    async with system_session("test: the creator's advice") as db:
        advice = await bid_advice(db, _uid(creator), "STORY_SET", "instagram")
        assert advice["status"] == "OK" and advice["cpm"]["data_points"] >= MIN_DATA_POINTS
        assert "seeds_status" not in advice
        assert (
            advice["fair"]["mid_paisa"]
            == round(10_000 * advice["cpm"]["median_paisa"] / 1000 / 1000) * 1000
        )
        # No API, no views: nothing to price per view (H3).
        none = await bid_advice(db, _uid(creator), "OVERLAY_CORNER", "facebook_profile")
        assert none["status"] == "NO_API" and none["cpm"] is None and none["fair"] is None


async def test_test_accounts_set_no_prices(client: AsyncClient) -> None:
    from app.db.tenancy import allow_cross_tenant
    from app.discovery.hire.prices import _data_points
    from app.tenants.models import Tenant

    shop = await _seller(client)
    creator = await ready_creator(client, "Priced")

    async def points() -> int:
        async with system_session("test: price points") as db:
            with allow_cross_tenant("test: price points"):
                return len(await _data_points(db))

    before = await points()
    await _settle_hires(shop, creator, 2)
    assert await points() == before + 2
    async with system_session("test: a test creator") as db:
        await db.execute(sa.update(Tenant).where(Tenant.id == _uid(creator)).values(is_test=True))
        await db.commit()
    assert await points() == before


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


@pytest.fixture
async def own_cells() -> AsyncIterator[None]:
    """The advice tests decide their cells; whatever they wrote is removed after."""
    pairs = (("youtube", "MIDROLL_SEGMENT"), ("tiktok", "DEDICATED_VIDEO"))
    await drop_cells(*pairs)
    yield
    await drop_cells(*pairs)


@pytest.mark.usefixtures("market_flags", "hire_fakes", "own_cells")
async def test_a_creator_sees_a_fair_range_only_with_enough_data(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator = await _modelled_creator(client, hire_fakes)
    shop = await _seller(client)
    campaign = await open_campaign(
        client, shop, items=[{"format": "MIDROLL_SEGMENT", "platforms": ["youtube"]}]
    )
    path = f"/v1/opportunities/{campaign['id']}/advice"

    async def ask(who: dict[str, Any], platform: str = "youtube") -> Any:
        return await client.get(path, params={"platform": platform}, headers=auth_header(who))

    # No cell, then 29 data points: "not enough data yet" (the prediction is not a price).
    for n in (None, MIN_DATA_POINTS - 1):
        if n is not None:
            await set_cell("youtube", "MIDROLL_SEGMENT", n, 6_000, 9_000, 13_000)
        got = await ask(creator)
        assert got.status_code == 200, got.text
        thin = got.json()
        assert thin["status"] == "NOT_ENOUGH_DATA" and thin["min_data_points"] == MIN_DATA_POINTS
        assert thin["cpm"] is None and thin["fair"] is None and thin["acceptance"] is None
        assert thin["prediction"] is not None
    # Thirty: the band and the range.
    await set_cell("youtube", "MIDROLL_SEGMENT", MIN_DATA_POINTS, 6_000, 9_000, 13_000)
    advice = (await ask(creator)).json()
    assert advice["item_id"] == campaign["items"][0]["id"] and advice["status"] == "OK"
    assert advice["cpm"] == {
        "p25_paisa": 6_000,
        "median_paisa": 9_000,
        "p75_paisa": 13_000,
        "data_points": MIN_DATA_POINTS,
    }
    content = advice["prediction"]["content"]["median"]
    assert advice["fair"] == fair_range(content, Band(6_000, 9_000, 13_000, MIN_DATA_POINTS))
    assert advice["fair"]["low_paisa"] < advice["fair"]["mid_paisa"] < advice["fair"]["high_paisa"]
    # Nothing about any other creator, and the platform must be the brief's.
    assert "creator_tenant_id" not in str(advice)
    assert (await ask(creator, "tiktok")).status_code == 422
    # A creator without verified videos gets the band and no range.
    plain = await ready_creator(client, "Unproven")
    bare = (await ask(plain)).json()
    assert bare["status"] == "NO_PREDICTION" and bare["prediction"] is None
    assert bare["fair"] is None and bare["cpm"]["data_points"] == MIN_DATA_POINTS
    # The brief must be one the creator may read.
    hidden = await open_campaign(client, shop, visibility="INVITE_ONLY")
    shut = await client.get(
        f"/v1/opportunities/{hidden['id']}/advice",
        params={"platform": "youtube"},
        headers=auth_header(creator),
    )
    assert shut.status_code == 404


@pytest.mark.usefixtures("market_flags", "hire_fakes", "own_cells")
async def test_what_a_budget_buys_only_with_enough_data(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform], monkeypatch: pytest.MonkeyPatch
) -> None:
    creator = await _modelled_creator(client, hire_fakes)
    shop = await _seller(client)
    await _settle_hires(shop, creator, 1)  # one settled hire with verified clicks, at least
    headers = auth_header(shop)
    body = {
        "budget_paisa": 1_000_000,
        "format": "MIDROLL_SEGMENT",
        "platforms": ["youtube"],
        "category": "mens-fashion",
    }

    async def ask(**changes: Any) -> dict[str, Any]:
        got = await client.post(
            "/v1/hire/campaigns/advice", json={**body, **changes}, headers=headers
        )
        assert got.status_code == 200, got.text
        return dict(got.json())

    # No cell with 30 data points: nothing to show but "not enough data yet".
    await set_cell("youtube", "MIDROLL_SEGMENT", MIN_DATA_POINTS - 1, 6_000, 9_000, 13_000)
    thin = await ask()
    assert thin["status"] == "NOT_ENOUGH_DATA" and "seeds_status" not in thin
    assert thin["views"] is None and thin["creators"] is None and thin["clicks"] is None

    await set_cell("youtube", "MIDROLL_SEGMENT", MIN_DATA_POINTS, 6_000, 9_000, 13_000)
    # Clicks and orders need their own 30 data points: without them, views only.
    monkeypatch.setattr(advice_module, "MIN_DATA_POINTS", 10**9)
    views_only = await ask()
    assert views_only["status"] == "OK" and views_only["basis"] == "CREATORS"
    assert views_only["views"] is not None and views_only["cpm"]["data_points"] == MIN_DATA_POINTS
    assert views_only["clicks"] is None and views_only["orders"] is None
    assert views_only["delivered_orders"] is None
    assert views_only["rates"]["ctr_bps"] is None and views_only["rates"]["conversion_bps"] is None
    monkeypatch.setattr(advice_module, "MIN_DATA_POINTS", 1)
    advice = await ask()
    assert advice["typical_price_paisa"] > 0
    assert advice["creators"] == min(advice["creators"], 1_000_000 // advice["typical_price_paisa"])
    views = advice["views"]
    if advice["creators"]:
        assert 0 < views["p10"] <= views["median"] <= views["p90"]
    rates = advice["rates"]
    assert 0 < rates["ctr_bps"] < 10_000
    for key in ("p10", "median", "p90"):
        assert advice["clicks"][key] <= views[key]
        if rates["conversion_bps"] is not None:
            assert advice["delivered_orders"][key] <= advice["orders"][key] <= advice["clicks"][key]
    assert (await ask())["views"] == views  # the same answer for the same question
    monkeypatch.undo()

    # No models on a platform: the platform-format cell answers.
    async with system_session("test: no tiktok models") as db:
        await db.execute(
            sa.delete(CreatorMetricModel).where(CreatorMetricModel.platform == "tiktok")
        )
    tiktok_body = {"platforms": ["tiktok"], "format": "DEDICATED_VIDEO"}
    assert (await ask(**tiktok_body))["status"] == "NOT_ENOUGH_DATA"
    await set_cell("tiktok", "DEDICATED_VIDEO", MIN_DATA_POINTS, 2_500, 4_000, 6_000)
    tiktok = await ask(**tiktok_body)
    assert tiktok["basis"] == "BENCHMARK" and tiktok["creators"] is None
    assert tiktok["views"]["median"] == round(1_000_000 * 1000 / 4_000)
    assert tiktok["views"]["p10"] < tiktok["views"]["median"] < tiktok["views"]["p90"]
    # UGC has no views of its own; a page without an API has none to count.
    ugc = await ask(format="UGC_ASSET")
    assert ugc["status"] == "NO_VIEWS" and ugc["views"] is None
    profile = await ask(platforms=["facebook_profile"])
    assert profile["status"] == "NO_VIEWS" and profile["basis"] is None
    unknown = await client.post(
        "/v1/hire/campaigns/advice", json={**body, "format": "BILLBOARD"}, headers=headers
    )
    assert unknown.status_code == 422
    # A creator workspace cannot ask; the flag closes it.
    curious = await ready_creator(client, "Curious")
    refused = await client.post(
        "/v1/hire/campaigns/advice", json=body, headers=auth_header(curious)
    )
    assert refused.status_code == 403
    await set_flags(["hire_campaigns_enabled"], enabled=False)
    shut = await client.post("/v1/hire/campaigns/advice", json=body, headers=headers)
    assert shut.status_code == 403
