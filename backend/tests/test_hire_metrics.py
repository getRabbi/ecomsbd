"""V6 WP-H3.3: metrics (spec §1.2 invariant 4, §1.4, §2.4, §2.6, §6.5).

The reading schedule, the integrity rules and the thinning rule as pure functions;
then on fake platform readings: the live check is the first snapshot, scheduled
readings follow (append-only, both parties read them, outsiders do not), a post
that disappears comes back or counts as removed (dispute), a view spike opens a flag
with a bounded hold that support clears, and old readings are thinned.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.core.clock import utc_now
from app.core.config import get_settings
from app.creator_profiles.models import PortfolioItem
from app.db.session import system_session
from app.hires.models import HireDeliverable
from app.metrics import integrity
from app.metrics.flags import FlagService
from app.metrics.models import METRIC_TABLES, MetricSnapshot, ReadingPurpose
from app.metrics.retention import keep_ids, run_retention
from app.metrics.schedule import schedule_for
from app.metrics.snapshots import SnapshotService
from app.realtime.topics import SILENT_TABLES
from app.social.fakes import FakePlatform, FakeVideo
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_admin import BOOTSTRAP_TOKEN, admin_client  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import ready_creator
from tests.test_hire_deliverables import _due, _funded, _prove, _video_id
from tests.test_hires import _deliver, _id, _notices
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_supply import _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes", "escrow_on")

T0 = datetime(2027, 1, 1, 12, tzinfo=UTC)
FLAT = {"model": "FLAT", "price_paisa": 100_000}


# ---------------------------------------------------------------- rules ---


def test_the_schedule_follows_the_settle_day_and_the_recheck() -> None:
    week = schedule_for(FLAT, T0)
    days = [round((t - T0) / timedelta(days=1), 3) for t in week.times]
    assert days == [round(1 / 24, 3), 1, 2, 3, 4, 5, 6, 7, 30]
    assert week.purpose(T0 + timedelta(hours=1)) == ReadingPurpose.LIVE_CHECK
    assert week.purpose(T0 + timedelta(days=7)) == ReadingPurpose.SETTLE
    assert week.purpose(T0 + timedelta(days=30)) == ReadingPurpose.RECHECK
    assert week.purpose(T0 + timedelta(days=3)) == ReadingPurpose.SCHEDULE
    assert week.next_after(T0 + timedelta(days=7, minutes=5)) == T0 + timedelta(days=30)
    assert week.next_after(T0 + timedelta(days=31)) is None

    month = schedule_for({**FLAT, "settle_days": 30}, T0)
    assert len([t for t in month.times if t <= T0 + timedelta(days=30)]) == 31  # +1 h, days 1-30
    assert month.recheck_at == T0 + timedelta(days=60)
    cpm = {"model": "CPM", "rate_per_1000_paisa": 100, "cap_paisa": 9_000, "settle_days": 14}
    assert schedule_for(cpm, T0).recheck_at == T0 + timedelta(days=30)


def _videos(n: int, views: int, likes: int, *, age_days: int = 10) -> list[dict[str, Any]]:
    return [
        {
            "views": views,
            "likes": likes,
            "comments": 0,
            "published_at": T0 - timedelta(days=age_days + i),
        }
        for i in range(n)
    ]


def test_integrity_rules_fire_only_with_a_baseline() -> None:
    base = integrity.baseline(_videos(10, 10_000, 500), T0)  # ~1,000 a day, 5 % engagement
    assert base.median_daily_views is not None and 500 < base.median_daily_views < 1_000
    assert base.engagement_p10 == pytest.approx(0.05)

    published = T0
    spike = [integrity.Reading(T0 + timedelta(hours=20), 60_000, 300, 0)]
    found = integrity.view_spike(published, spike, base)
    assert found is not None and found["gain_24h"] == 60_000
    engaged = [integrity.Reading(T0 + timedelta(hours=20), 60_000, 6_000, 0)]
    assert integrity.view_spike(published, engaged, base) is None  # normal engagement
    # A first reading days after publishing proves no 24-hour gain: no spike.
    slow = [integrity.Reading(T0 + timedelta(days=5), 60_000, 300, 0)]
    assert integrity.max_gain_24h(published, slow) == 0
    two = [
        integrity.Reading(T0 + timedelta(days=4), 50_000),
        integrity.Reading(T0 + timedelta(days=5), 52_000),
    ]
    assert integrity.max_gain_24h(published, two) == 2_000
    assert (
        integrity.view_spike(published, spike, integrity.baseline(_videos(2, 10_000, 500), T0))
        is None
    )

    varied = integrity.baseline(
        [
            {"views": 1_000, "likes": 40 + 2 * i, "comments": 0, "published_at": T0}
            for i in range(20)
        ],
        T0,
    )
    low = [integrity.Reading(T0, 10_000, 10, 0)]
    assert integrity.engagement_anomaly(low, varied) is not None
    assert integrity.engagement_anomaly([integrity.Reading(T0, 10_000, 500, 0)], varied) is None
    assert (
        integrity.engagement_anomaly([integrity.Reading(T0, 50, 0, 0)], varied) is None
    )  # too few views

    assert integrity.region_mismatch(0.2, wants_bd=True) is not None
    assert integrity.region_mismatch(0.2, wants_bd=False) is None
    assert integrity.region_mismatch(None, wants_bd=True) is None
    assert integrity.recheck_drop(42_300, 40_100, 1_000) is None  # A.1: -5.2 %
    assert integrity.recheck_drop(42_300, 36_000, 1_000) is not None  # -14.9 %
    assert integrity.recheck_drop(10_000, 9_000, 1_000) is None  # exactly -10 % is not a drop


def test_thinning_keeps_recent_weekly_and_settlement_readings() -> None:
    settle, recheck = T0 + timedelta(days=7), T0 + timedelta(days=30)
    ids = {}
    readings = []
    for day in range(0, 40):
        rid = uuid.uuid4()
        at = T0 + timedelta(days=day, hours=1)
        purpose = "SETTLE" if day == 7 else "RECHECK" if day == 30 else "SCHEDULE"
        ids[day] = rid
        readings.append((rid, at, purpose))
    now = T0 + timedelta(days=80)
    kept = keep_ids(readings, settle_at=settle, recheck_at=recheck, now=now)
    assert ids[7] in kept and ids[30] in kept  # protected purposes
    assert ids[6] in kept and ids[29] in kept  # the last reading before each day
    weeks = {r[1].isocalendar()[:2] for r in readings}
    assert len(kept) <= len(weeks) + 4 and len(kept) < len(readings)
    late = keep_ids(readings, settle_at=settle, recheck_at=recheck, now=T0 + timedelta(days=200))
    assert late == {ids[6], ids[7], ids[29], ids[30]}
    fresh = keep_ids(readings, settle_at=settle, recheck_at=recheck, now=T0 + timedelta(days=40))
    assert {ids[d] for d in range(11, 40)} <= fresh  # the last 30 days stay whole
    assert set(METRIC_TABLES) <= SILENT_TABLES


# ---------------------------------------------------------------- flows ---


async def _live_hire(
    client: AsyncClient, yt: FakePlatform, *, views: int = 100, likes: int = 5
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], FakeVideo, str]:
    shop, creator = await _seller(client), await ready_creator(client)
    channel = await _prove(client, creator, yt)
    hire = await _funded(client, shop, creator)
    studio, shop_h = auth_header(creator), auth_header(shop)
    path = f"/v1/hires/{hire['id']}"
    sent = await client.post(f"{path}/drafts", json={"url": "https://drive.test/d"}, headers=studio)
    await client.post(f"{path}/drafts/{sent.json()['deliverable']['id']}/approve", headers=shop_h)
    video_id = _video_id()
    video = yt.add_video(video_id, channel, views=views, likes=likes)
    posted = await client.post(
        f"{path}/publish",
        json={"url": f"https://youtu.be/{video_id}", "disclosure": True},
        headers=studio,
    )
    assert posted.status_code == 200, posted.text
    return shop, creator, hire, video, channel


async def _snapshots(hire_id: str) -> list[MetricSnapshot]:
    async with system_session("test: snapshots") as db:
        rows = await db.scalars(
            sa.select(MetricSnapshot)
            .where(MetricSnapshot.hire_id == uuid.UUID(hire_id))
            .order_by(MetricSnapshot.read_at)
        )
        return [*rows.all()]


async def _run(now: datetime) -> dict[str, int]:
    async with system_session("test: metrics snapshot") as db:
        return await SnapshotService(db, get_settings()).run_due(now)


async def _deliverable(hire_id: str) -> HireDeliverable:
    async with system_session("test: deliverable") as db:
        row = await db.scalar(
            sa.select(HireDeliverable).where(HireDeliverable.hire_id == uuid.UUID(hire_id))
        )
        assert row is not None
        return row


async def test_readings_follow_the_schedule_and_a_missing_post_ends_in_a_dispute(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = hire_fakes["youtube"]
    shop, creator, hire, video, _ = await _live_hire(client, yt, views=120)
    start = utc_now()
    assert (await _due(start + timedelta(hours=2)))["live_ok"] == 1
    (first,) = await _snapshots(hire["id"])
    assert (first.purpose, first.source_level, first.available, first.views) == (
        "LIVE_CHECK",
        "L1",
        True,
        120,
    )
    work = await _deliverable(hire["id"])
    assert work.next_reading_at is not None and work.published_at is not None
    assert work.next_reading_at - work.published_at == timedelta(days=1)

    # Other tests' posts share this database: assert on this hire's own readings.
    await _run(start + timedelta(hours=3))
    assert len(await _snapshots(hire["id"])) == 1  # nothing due yet
    video.views, video.likes = 900, 40
    await _run(start + timedelta(days=1, hours=1))
    assert len(await _snapshots(hire["id"])) == 2
    path = f"/v1/hires/{hire['id']}"
    for who in (creator, shop):
        listed = (await client.get(f"{path}/snapshots", headers=auth_header(who))).json()["items"]
        assert [(s["purpose"], s["views"], s["verified"]) for s in listed] == [
            ("LIVE_CHECK", 120, True),
            ("SCHEDULE", 900, True),
        ]
    metrics = (await client.get(path, headers=auth_header(shop))).json()["metrics"]
    assert (metrics["readings"], metrics["latest"]["views"], metrics["under_review"]) == (
        2,
        900,
        False,
    )
    outsider = await _seller(client)
    assert (await client.get(f"{path}/snapshots", headers=auth_header(outsider))).status_code == 404

    async with system_session("test: append-only") as db:
        row = await db.get(MetricSnapshot, first.id)
        assert row is not None
        row.views = 1
        with pytest.raises(ValueError, match="append-only"):
            await db.flush()
        await db.rollback()

    # Gone, back, gone for good.
    video.available = False
    assert (await _run(start + timedelta(days=2, hours=1)))["missing"] >= 1
    assert (await _deliverable(hire["id"])).missing_since is not None
    video.available = True
    assert (await _run(start + timedelta(days=3, hours=1)))["back"] >= 1
    assert (await _deliverable(hire["id"])).missing_since is None
    video.available = False
    assert (await _run(start + timedelta(days=4, hours=1)))["missing"] >= 1
    missing = await _deliverable(hire["id"])
    assert missing.next_reading_at is not None and missing.missing_since is not None
    assert missing.next_reading_at <= missing.missing_since + timedelta(hours=24)
    assert (await _run(start + timedelta(days=5, hours=2)))["removed"] >= 1
    gone = (await client.get(path, headers=auth_header(creator))).json()
    assert gone["state"] == "DISPUTED"
    assert [e["event"] for e in gone["timeline"]][-5:] == [
        "LIVE_CHECK_OK",
        "CONTENT_MISSING",
        "CONTENT_BACK",
        "CONTENT_MISSING",
        "CONTENT_REMOVED",
    ]
    assert gone["metrics"]["removed_at"] is not None
    readings = await _snapshots(hire["id"])
    assert [r.available for r in readings][-4:] == [False, True, False, False]
    await _deliver(shop)
    assert {"HIRE_CONTENT_MISSING", "HIRE_CONTENT_REMOVED"} <= set(await _notices(_id(creator)))


@pytest.mark.usefixtures("admin_client")
async def test_a_view_spike_opens_a_flag_and_support_clears_the_hold(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = hire_fakes["youtube"]
    _, creator, hire, video, _ = await _live_hire(client, yt, views=200, likes=10)
    async with system_session("test: the creator's baseline videos") as db:
        for n in range(10):
            db.add(
                PortfolioItem(
                    tenant_id=_id(creator),
                    platform="youtube",
                    content_id=f"base{n}{uuid.uuid4().hex[:6]}",
                    kind="video",
                    url="https://youtu.be/x",
                    published_at=utc_now() - timedelta(days=10 + n),
                    views=10_000,
                    likes=500,
                    comments=0,
                    source_level="L1",
                    source="SYNC",
                    available=True,
                )
            )
    start = utc_now()
    await _due(start + timedelta(hours=2))
    video.views, video.likes = 80_000, 200  # 80k in a day at 0.25 % engagement
    await _run(start + timedelta(days=1, hours=1))
    async with system_session("test: integrity") as db:
        counts = await FlagService(db, get_settings()).run_due(start + timedelta(days=1, hours=2))
    assert counts["flags"] >= 1 and counts["holds"] == 1
    async with system_session("test: integrity again") as db:
        again = await FlagService(db, get_settings()).run_due(start + timedelta(days=1, hours=3))
    assert again["flags"] == 0  # nothing new was read
    assert (await _deliverable(hire["id"])).integrity_hold is True
    view = (await client.get(f"/v1/hires/{hire['id']}", headers=auth_header(creator))).json()
    assert view["metrics"]["under_review"] is True
    assert view["timeline"][-1]["event"] == "UNDER_REVIEW"

    admin = {"X-Admin-Token": BOOTSTRAP_TOKEN}
    flags = (await client.get("/v1/admin/hire-metrics/flags", headers=admin)).json()["items"]
    spike = next(f for f in flags if f["hire_id"] == hire["id"] and f["code"] == "VIEW_SPIKE")
    assert spike["details"]["gain_24h"] >= 79_800
    decided = await client.post(
        f"/v1/admin/hire-metrics/flags/{spike['id']}/decide",
        json={"upheld": False, "note": "Channel went viral on a news site"},
        headers=admin,
    )
    assert decided.json()["state"] == "CLEARED", decided.text
    twice = await client.post(
        f"/v1/admin/hire-metrics/flags/{spike['id']}/decide",
        json={"upheld": True, "note": "again"},
        headers=admin,
    )
    assert twice.status_code == 409
    assert (await _deliverable(hire["id"])).integrity_hold is False
    nobody = await client.get("/v1/admin/hire-metrics/flags")
    assert nobody.status_code in (401, 403)


async def test_retention_thins_old_readings_only(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = hire_fakes["youtube"]
    _, _, hire, video, _ = await _live_hire(client, yt, views=10)
    start = utc_now()
    await _due(start + timedelta(hours=2))
    for day in range(1, 8):
        video.views = 10 + day * 100
        await _run(start + timedelta(days=day, hours=1))
    before = await _snapshots(hire["id"])
    assert len(before) == 8
    async with system_session("test: retention, nothing old") as db:
        assert (await run_retention(db, get_settings(), start + timedelta(days=20)))["deleted"] == 0
    async with system_session("test: retention, a year on") as db:
        counts = await run_retention(db, get_settings(), start + timedelta(days=365))
    after = await _snapshots(hire["id"])
    # The day before the settle day and the settle-day reading stay (other tests' posts
    # share this database, so the run may thin theirs too).
    assert len(after) == 2 and counts["deleted"] >= len(before) - len(after)
    assert any(r.purpose == "SETTLE" for r in after)
