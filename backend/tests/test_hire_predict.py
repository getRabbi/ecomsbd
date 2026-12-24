"""V6 WP-H5.1: view prediction (spec §4.1, Appendix A.2), tiers and the bid table.

Pure maths first (posterior, tiers with back-off, format factors, day-7 readings),
then the nightly job on the test database and the seller's bid table, which now
carries P10–P90 of what each creator offers.
"""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.creator_profiles.jobs import sync_channel
from app.creator_profiles.models import PortfolioItem
from app.creator_profiles.service import apply_reading
from app.db.session import system_session
from app.discovery.hire.models import CreatorMetricModel
from app.discovery.hire.predict import (
    EXPOSURE,
    MIN_LEARNED,
    N0,
    Prior,
    Sample,
    band,
    build_priors,
    factors_for,
    posterior,
    prior_for,
    short_ratio,
    tier_key,
)
from app.discovery.hire.service import global_row
from app.discovery.hire.viewmodels import (
    TIERS_KEY,
    day7_value,
    nearest_day7,
    priors_from,
    write_models,
)
from app.hires.formats import get_formats
from app.social.fakes import FakePlatform
from tests.hire_support import hire_fakes_fixture, set_flags, set_level  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import _ready
from tests.test_hire_bids import open_campaign, submit
from tests.test_market_supply import _seller, market_flags  # noqa: F401

A2 = [12_000, 18_500, 9_400, 25_000, 15_200, 31_000, 11_800, 17_600]
NOW = datetime(2026, 12, 9, 6, 0, tzinfo=UTC)


def _logs(values: list[int]) -> list[float]:
    return [math.log(v) for v in values]


# ------------------------------------------------------------- posterior ---


def test_appendix_a2_prediction() -> None:
    prior = Prior("youtube:MICRO:mens-fashion", math.log(8_000), 0.5, 40, 5)
    fit = posterior(_logs(A2), prior)
    assert fit is not None and fit.n == 8
    # One lucky video does not inflate the advice: e^μ of the logs is 16,349.
    assert round(math.exp(sum(_logs(A2)) / 8)) == 16_349
    assert fit.median == 12_883
    # The Appendix rounds σ̂ by hand (0.401 vs 0.4007): the quantiles agree within 5 views.
    for got, spec in ((fit.p25, 9_832), (fit.p10, 7_709), (fit.p90, 21_531)):
        assert abs(got - spec) <= 5, (got, spec)
    assert fit.p10 < fit.p25 < fit.median < fit.p75 < fit.p90


def test_few_videos_borrow_the_tier_spread_and_none_borrow_nothing() -> None:
    prior = Prior("k", math.log(10_000), 0.6, 30, 4)
    two = posterior(_logs([20_000, 30_000]), prior)
    assert two is not None and two.sigma == 0.6
    mean = sum(_logs([20_000, 30_000])) / 2
    assert two.mu == pytest.approx((N0 * math.log(10_000) + 2 * mean) / (N0 + 2))
    assert posterior([], prior) is None  # a tier is never shown as the creator
    alone = posterior(_logs([5_000]), None)
    assert alone is not None and alone.median == 5_000 and alone.sigma == 0.8


def test_bands_and_tier_keys() -> None:
    assert [band(x) for x in (None, 9_999, 10_000, 49_999, 50_000, 200_000, 1_000_000)] == [
        "NANO",
        "NANO",
        "MICRO",
        "MICRO",
        "MID",
        "MACRO",
        "MEGA",
    ]
    assert tier_key("youtube", "MID", None) == "youtube:MID:*"


def _sample(creator: str, niche: str, followers: int, views: list[int]) -> Sample:
    return Sample(creator, "youtube", followers, niche, tuple(views))


def test_tier_priors_back_off_until_there_is_enough() -> None:
    rich = [_sample(f"c{i}", "kids", 20_000, [10_000] * 4) for i in range(3)]  # 12 videos, 3
    thin = [_sample("t1", "food", 20_000, [40_000] * 9)]  # 9 videos, 1 creator
    big = [_sample("b1", "food", 2_000_000, [900_000] * 3)]
    priors = build_priors([*rich, *thin, *big])
    assert "youtube:MICRO:kids" in priors and "youtube:MICRO:food" not in priors
    assert prior_for("youtube:MICRO:kids", priors).key == "youtube:MICRO:kids"  # type: ignore[union-attr]
    # food has one creator: the MICRO band (4 creators, 21 videos) stands in.
    backed = prior_for("youtube:MICRO:food", priors)
    assert backed is not None and backed.key == "youtube:MICRO:*" and backed.creators == 4
    # MEGA has one creator and three videos: only the platform prior is left.
    assert prior_for("youtube:MEGA:food", priors).key == "youtube:*:*"  # type: ignore[union-attr]
    assert prior_for("tiktok:MICRO:kids", priors) is None
    assert priors["youtube:MICRO:kids"].mu == pytest.approx(math.log(10_000))
    again = priors_from({"priors": {k: p.as_dict() for k, p in priors.items()}})
    assert again["youtube:*:*"].videos == priors["youtube:*:*"].videos


# --------------------------------------------------------------- formats ---


def test_every_format_has_an_exposure_share() -> None:
    assert set(EXPOSURE) == set(get_formats().codes())
    assert factors_for("UGC_ASSET", "youtube", {}) is None  # the seller posts it
    seg = factors_for("MIDROLL_SEGMENT", "youtube", {})
    assert seg is not None and seg.content == 1.0 and seg.placement == 0.6 and not seg.learned


def test_short_ratio_and_learned_factors_need_thirty() -> None:
    assert short_ratio([100] * 29, [1_000] * 40) is None
    assert short_ratio([300] * 30, [1_000] * 30) == pytest.approx(0.3)
    learned = {"youtube:SHORT": {"factor": 0.3, "n": 30}}
    short = factors_for("SHORT_VIDEO", "youtube", learned)
    assert short is not None and short.content == 0.3 and not short.learned
    few = {"youtube:DEDICATED_VIDEO": {"factor": 0.8, "n": MIN_LEARNED - 1}}
    assert factors_for("DEDICATED_VIDEO", "youtube", few).content == 1.0  # type: ignore[union-attr]
    enough = {"youtube:DEDICATED_VIDEO": {"factor": 0.8, "n": MIN_LEARNED}}
    found = factors_for("DEDICATED_VIDEO", "youtube", enough)
    assert found is not None and found.content == 0.8 and found.learned


# ------------------------------------------------------------- readings ---


def test_day7_readings() -> None:
    published = NOW - timedelta(days=30)
    assert day7_value(5_000, 4_000, published, NOW) == 4_000
    assert day7_value(5_000, None, published, NOW) == 5_000  # read ≥ 7 days after
    assert day7_value(5_000, None, NOW - timedelta(days=3), NOW) is None
    rows = [
        ("c", "youtube", "v1", 900, NOW + timedelta(days=6), NOW),
        ("c", "youtube", "v1", 1_000, NOW + timedelta(days=7, hours=2), NOW),
        ("c", "youtube", "v1", 1_500, NOW + timedelta(days=9), NOW),
        ("c", "youtube", "v2", 700, NOW + timedelta(days=12), NOW),  # nothing near day 7
    ]
    picked = nearest_day7(rows)
    assert [(r.content_id, r.views) for r in picked] == [("v1", 1_000)]


def test_portfolio_sync_keeps_the_first_day7_reading() -> None:
    row = PortfolioItem(views_d7=None, title=None, published_at=None)

    def read(age_days: float, views: int) -> None:
        apply_reading(
            row,
            SimpleNamespace(
                available=True,
                read_at=NOW,
                views=views,
                likes=1,
                comments=0,
                title="v",
                published_at=NOW - timedelta(days=age_days),
            ),
            "L1",
        )

    read(3, 100)
    assert row.views_d7 is None
    read(8, 800)
    assert row.views_d7 == 800 and row.views_d7_at == NOW
    read(9, 950)
    assert row.views_d7 == 800  # kept once set
    other = PortfolioItem(views_d7=None, title=None, published_at=None)
    apply_reading(
        other,
        SimpleNamespace(
            available=True,
            read_at=NOW,
            views=5,
            likes=0,
            comments=0,
            title=None,
            published_at=NOW - timedelta(days=20),
        ),
        "L1",
    )
    assert other.views_d7 is None  # 20 days old: a lifetime count, not day 7


# --------------------------------------------------- the job and the table ---


async def _models(tenant_id: str) -> list[CreatorMetricModel]:
    async with system_session("test: view models") as db:
        return list(
            (
                await db.scalars(
                    sa.select(CreatorMetricModel).where(
                        CreatorMetricModel.creator_tenant_id == uuid.UUID(tenant_id)
                    )
                )
            ).all()
        )


async def _fit() -> dict[str, Any]:
    async with system_session("test: fit view models") as db:
        report = await write_models(db)
        report["tiers_row"] = await global_row(db, TIERS_KEY)
    return report


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_nightly_models_fill_the_bid_table(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator, _handle, tail = await _ready(client, hire_fakes, videos=0)
    await set_level(creator, 2)  # the shop pays directly, without protected payment
    yt = hire_fakes["youtube"]
    for n, views in enumerate(A2):
        yt.add_video(
            f"{tail[:9]}p{n}",
            creator["channel"],
            views=views,
            likes=40,
            title=f"Video {n}",
            published_at=datetime.now(UTC) - timedelta(days=20 + n),
        )
    yt.add_video(  # two days old: waits for its day-7 reading
        f"{tail[:9]}new",
        creator["channel"],
        views=999_999,
        likes=1,
        title="New",
        published_at=datetime.now(UTC) - timedelta(days=2),
    )
    assert await sync_channel(uuid.UUID(creator["channel_row"])) == 9

    report = await _fit()
    assert report["models"] >= 1
    [model] = await _models(str(creator["tenant_id"]))
    assert model.platform == "youtube" and model.n == 8 and model.followers == 12_000
    assert model.tier.startswith("youtube:MICRO:")
    priors = priors_from(report["tiers_row"])
    expected = posterior(_logs(A2), prior_for(model.tier, priors))
    assert expected is not None
    assert (model.p10_views, model.median_views, model.p90_views) == (
        expected.p10,
        expected.median,
        expected.p90,
    )
    assert model.prior_key == prior_for(model.tier, priors).key  # type: ignore[union-attr]

    # The seller's bid table shows P10–P90 for what the creator offers.
    shop = await _seller(client)
    campaign = await open_campaign(
        client, shop, items=[{"format": "MIDROLL_SEGMENT", "platforms": ["youtube"]}]
    )
    await client.patch(
        "/v1/hire-settings", json={"adult_attested": True}, headers=auth_header(creator)
    )
    made = await submit(client, creator, campaign, price=400_000)
    assert made.status_code == 201, made.text
    table = await client.get(f"/v1/hire/campaigns/{campaign['id']}/bids", headers=auth_header(shop))
    [bid] = table.json()["items"]
    prediction = bid["prediction"]
    assert prediction["videos"] == 8 and prediction["exposure"] == 0.6
    assert prediction["content"]["median"] == model.median_views
    # Mid-roll: 60 % of the video's viewers see the segment.
    assert abs(prediction["median"] - round(model.median_views * 0.6)) <= 1
    assert prediction["p10"] < prediction["p25"] < prediction["median"] < prediction["p90"]
    assert "creator_tenant_id" not in str(prediction) and str(creator["tenant_id"]) not in str(
        table.json()
    )

    # Every reading gone (videos removed): the model goes too.
    async with system_session("test: the channel's videos disappear") as db:
        await db.execute(
            sa.update(PortfolioItem)
            .where(PortfolioItem.tenant_id == uuid.UUID(str(creator["tenant_id"])))
            .values(available=False)
        )
    await _fit()
    assert await _models(str(creator["tenant_id"])) == []
    table = await client.get(f"/v1/hire/campaigns/{campaign['id']}/bids", headers=auth_header(shop))
    assert table.json()["items"][0]["prediction"] is None


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_flags_still_gate_the_table(client: AsyncClient) -> None:
    shop = await _seller(client)
    campaign = await open_campaign(client, shop)
    await set_flags(["hire_campaigns_enabled"], enabled=False)
    shut = await client.get(f"/v1/hire/campaigns/{campaign['id']}/bids", headers=auth_header(shop))
    assert shut.status_code == 403
