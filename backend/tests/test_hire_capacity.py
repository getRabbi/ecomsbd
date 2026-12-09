"""V6 WP-H6.5: quota and load (spec §1.4, Appendix A.5).

``metrics_snapshot`` against the real YouTube adapter on a recorded transport: 120 due
posts cost three units (50 ids a call) from the snapshot share; with the share used up
nothing is read and nothing estimated, the posts wait for tomorrow. The projection
holds A.5's arithmetic and says where the portfolio share runs out.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.capacity.hires import HireActivity, main, project, readings_per_post, youtube
from app.common.cache import get_cache
from app.core.clock import business_date, utc_now
from app.core.config import get_settings
from app.db.session import system_session
from app.hires.models import Hire, HireDeliverable
from app.metrics.models import MetricSnapshot
from app.metrics.snapshots import SnapshotService
from app.social import registry
from app.social.fakes import FakePlatform
from app.social.quota import PURPOSE_BUDGETS, QuotaBucket
from app.social.youtube import YouTubePublic
from tests.hire_support import hire_fakes_fixture  # noqa: F401
from tests.test_hire_settle import CPM, _published
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_supply import _seller, market_flags  # noqa: F401
from tests.test_social_youtube import Recorder, _settings

# -------------------------------------------------------------- projection ---


def test_appendix_a5_and_the_portfolio_share() -> None:
    # A FLAT/CPM post: +1 h, days 1-7 (the settle day is day 7) and the recheck at 37.
    assert readings_per_post() == 9
    y = youtube(HireActivity(live=1000, channels=500))
    # A.5: 1,000 live posts, a handful of readings each, far inside 3,000 units.
    assert y["readings_per_day"] == round(1000 * 9 / 37)
    assert y["snapshot_units_per_day"] <= 48 * 5 < PURPOSE_BUDGETS["snapshots"]
    # One unit reads 50 posts: the share reads 150,000 a day.
    assert y["max_live_posts"] == 3000 * 50 * 37 // 9
    assert (y["channels_per_night"], y["portfolio_every_nights"]) == (500, 1)
    many = youtube(HireActivity(live=1000, channels=2000))
    # Three units a channel and 500 left for the day's channel adds: 500 a night.
    assert (many["channels_per_night"], many["portfolio_every_nights"]) == (500, 4)
    assert many["portfolio_units_per_night"] == PURPOSE_BUDGETS["portfolio"] - 500


def test_v6_growth_is_small_next_to_v5() -> None:
    report = project(HireActivity())
    assert 0 < report["database"]["mb_per_day"] < 2.0
    assert set(report["database"]["tables"]) >= {"metric_snapshots", "hire_events", "hires"}


def test_the_cli_takes_assumptions(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--live", "200", "--set", "settle_days=14"]) == 0
    out = capsys.readouterr().out
    assert "readings/day" in out and "| hires |" in out
    with pytest.raises(SystemExit):
        main(["--set", "nonsense=1"])


# ------------------------------------------------------------ the real job ---


@pytest.fixture
def youtube_api() -> Iterator[Recorder]:
    """The real adapter on a recorded transport; switched on by :func:`_real`."""
    recorder = Recorder()
    yield recorder
    registry.override("youtube", FakePlatform("youtube"))  # type: ignore[arg-type]


def _real(recorder: Recorder) -> None:
    import httpx

    http = httpx.AsyncClient(transport=httpx.MockTransport(recorder))
    registry.override("youtube", YouTubePublic(_settings(), http=http))


async def _copies(hire_id: str, n: int) -> list[uuid.UUID]:
    """``n`` copies of a measured hire, each with its own post due for a reading now."""
    skip = {"id", "bid_id", "created_at", "updated_at"}
    due = utc_now() - timedelta(minutes=5)
    out = []
    async with system_session("test: many live posts") as db:
        hire = await db.get(Hire, uuid.UUID(hire_id))
        post = await db.scalar(
            sa.select(HireDeliverable).where(HireDeliverable.hire_id == uuid.UUID(hire_id))
        )
        assert hire is not None and post is not None
        post.next_reading_at = due
        base = {c.key: getattr(post, c.key) for c in HireDeliverable.__mapper__.columns}
        for i in range(n - 1):
            copy = Hire(
                **{
                    c.key: getattr(hire, c.key)
                    for c in Hire.__mapper__.columns
                    if c.key not in skip
                }
            )
            db.add(copy)
            await db.flush()
            ref: dict[str, Any] = {**(post.content_ref or {}), "content_id": f"cap{i:08d}"}
            db.add(
                HireDeliverable(
                    **{
                        k: v
                        for k, v in base.items()
                        if k not in skip | {"hire_id", "content_ref", "next_reading_at"}
                    },
                    hire_id=copy.id,
                    content_ref=ref,
                    next_reading_at=due,
                )
            )
            out.append(copy.id)
    return [uuid.UUID(hire_id), *out]


async def _readings(ids: list[uuid.UUID]) -> int:
    async with system_session("test: readings") as db:
        return int(
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(MetricSnapshot)
                .where(MetricSnapshot.hire_id.in_(ids))
            )
            or 0
        )


@pytest.mark.usefixtures("market_flags", "escrow_on")
async def test_snapshots_take_one_unit_per_fifty_posts_and_wait_when_the_share_is_gone(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform], youtube_api: Recorder
) -> None:
    shop = await _seller(client)
    _creator, hire, _video = await _published(client, shop, hire_fakes["youtube"], terms=CPM)
    ids = await _copies(hire["id"], 120)
    _real(youtube_api)
    before = await _readings(ids)
    await get_cache().delete(f"social:quota:youtube:snapshots:{business_date().isoformat()}")
    async with system_session("test: metrics_snapshot") as db:
        counts = await SnapshotService(db, get_settings()).run_due()
    calls = [r for r in youtube_api.requests if r.url.path.endswith("/videos")]
    ours = [r for r in calls if any(i.startswith("cap") for i in r.url.params["id"].split(","))]
    assert len(ours) == math.ceil(119 / 50) or len(ours) == math.ceil(120 / 50)
    assert all(len(r.url.params["id"].split(",")) <= 50 for r in calls)
    assert counts["read"] >= 120 and await _readings(ids) == before + 120
    used = await QuotaBucket("youtube", get_settings()).take(0, purpose="snapshots")
    assert used == len(calls)

    # The share is used up: nothing read, nothing estimated, the posts wait.
    async with system_session("test: due again") as db:
        await db.execute(
            sa.update(HireDeliverable)
            .where(HireDeliverable.hire_id.in_(ids))
            .values(next_reading_at=utc_now() - timedelta(minutes=1))
        )
    key = f"social:quota:youtube:snapshots:{business_date().isoformat()}"
    await get_cache().set(key, str(PURPOSE_BUDGETS["snapshots"]), ttl_seconds=3600)
    youtube_api.requests.clear()
    async with system_session("test: metrics_snapshot, no quota") as db:
        empty = await SnapshotService(db, get_settings()).run_due()
    assert youtube_api.requests == [] and empty["read"] == 0 and empty["waiting"] >= 120
    assert await _readings(ids) == before + 120
    await get_cache().delete(key)


def test_every_v6_cron_is_benched() -> None:
    import re
    from pathlib import Path

    from app.capacity import bench

    source = (Path(__file__).resolve().parents[1] / "app" / "worker" / "main.py").read_text(
        encoding="utf-8"
    )
    v6 = set(re.findall(r"# V6[^\n]*\n\s*cron\(\s*([a-z_]+)", source))
    assert len(v6) == 11 and v6 <= set(bench.JOBS)
    assert set(bench.SOCIAL_JOBS) <= v6


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_the_nightly_sync_leaves_units_for_the_days_channel_adds() -> None:
    from app.creator_profiles.jobs import UNITS_PER_CHANNEL, portfolio_sync
    from app.social.quota import PORTFOLIO_RESERVE_UNITS

    key = f"social:quota:youtube:portfolio:{business_date().isoformat()}"
    almost = PURPOSE_BUDGETS["portfolio"] - PORTFOLIO_RESERVE_UNITS - UNITS_PER_CHANNEL + 1
    await get_cache().set(key, str(almost), ttl_seconds=3600)
    try:
        report = await portfolio_sync()
    finally:
        await get_cache().delete(key)
    assert report["channels"] == 0 and report["stopped"] in ("QUOTA_RESERVE", None)
