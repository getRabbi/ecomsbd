"""WP-M7.1 follow-up D1/D2: retention and the database size guard.

D1 (``app/market/retention.py``):
* the outbox loses only DONE rows processed more than 30 days ago, never
  pending, retrying, processing, failed or dead rows, nor the topics a producer
  probes later (``integration.issue_opened``);
* clicks go after 35 days once their attribution holds the click and the day's
  human clicks are in the daily counters; the contract's click totals and the
  "first click" notice do not depend on the rows;
* daily counters past 180 days become monthly totals: lifetime totals, the
  creator levels and the public storefront numbers are the same before and after;
* notifications go after 90 days, smart alerts (lifecycle rows) stay;
* money tables are never touched; batches, the time budget and dry run.

D2 (``app/discovery/budget.py``): the ops alert above SOFT and when the
measured growth reaches HARD within 90 days, once a day each.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.outbox import OutboxEvent, OutboxStatus
from app.core.clock import business_date, utc_now
from app.core.ids import new_id
from app.db.session import system_session
from app.discovery.models import DiscoveryItemDaily, DiscoveryItemMonthly
from app.market.deal_models import MarketLinkClick, MarketTrackingLink
from app.market.jobs import market_retention_prune
from app.market.retention import (
    PROTECTED_TABLES,
    PRUNED_TABLES,
    _clicks_to_keep,
    counter_totals,
)
from app.notifications.models import Notification
from tests.test_auth_flow import auth_header
from tests.test_market_deals import _go, _live, _ready, _take
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def retention(settings: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Patch both settings objects (the job reads ``get_settings()``)."""
    from app.core.config import get_settings

    targets = list({id(settings): settings, id(get_settings()): get_settings()}.values())

    def set_(**values: Any) -> None:
        for target in targets:
            for name, value in values.items():
                monkeypatch.setattr(target, name, value)

    return set_


@pytest.fixture
async def counters_cleanup() -> Any:
    """Entity ids whose counter rows a test wrote; removed afterwards, so later
    tests that rank creators or listings by counters see a clean table."""
    ids: list[uuid.UUID] = []
    yield ids
    if ids:
        async with system_session("test cleanup: counters") as db:
            for model in (DiscoveryItemDaily, DiscoveryItemMonthly):
                await db.execute(sa.delete(model).where(model.entity_id.in_(ids)))


# ------------------------------------------------------------- protected ---


def test_money_and_evidence_tables_are_never_pruned() -> None:
    import app.models  # noqa: F401
    from app.db.base import Base

    tables = set(Base.metadata.tables)
    assert tables >= PROTECTED_TABLES
    assert set(PRUNED_TABLES) <= tables
    assert not PROTECTED_TABLES & set(PRUNED_TABLES)
    source = (REPO / "backend" / "app" / "market" / "retention.py").read_text(encoding="utf-8")
    for name in (
        "MarketCommission",
        "MarketJournal",
        "MarketStatement",
        "MarketDispute",
        "MarketReview",
        "MarketFeeInvoice",
    ):
        assert f"delete({name}" not in source


# ------------------------------------------------------------------ outbox ---


def _event(topic: str, status: str, *, age_days: int, attempts: int = 0) -> OutboxEvent:
    at = utc_now() - timedelta(days=age_days)
    return OutboxEvent(
        id=new_id(),
        topic=topic,
        payload={},
        status=status,
        attempts=attempts,
        available_at=at,
        created_at=at,
        processed_at=at if status == OutboxStatus.DONE else None,
    )


async def test_outbox_loses_only_old_done_rows(retention: Any) -> None:
    retention(market_retention_dry_run=False)
    rows = {
        "done_old": _event("test.retention", OutboxStatus.DONE, age_days=31),
        "done_new": _event("test.retention", OutboxStatus.DONE, age_days=29),
        "pending_old": _event("test.retention", OutboxStatus.PENDING, age_days=60),
        "retrying_old": _event("test.retention", OutboxStatus.PENDING, age_days=60, attempts=4),
        "processing_old": _event("test.retention", OutboxStatus.PROCESSING, age_days=60),
        "failed_old": _event("test.retention", OutboxStatus.FAILED, age_days=60),
        "dead_old": _event("test.retention", OutboxStatus.DEAD, age_days=60),
        "kept_topic": _event("integration.issue_opened", OutboxStatus.DONE, age_days=400),
    }
    async with system_session("test: outbox rows") as db:
        db.add_all(rows.values())
    report = await market_retention_prune({}, dry_run=False)
    assert report["outbox"] >= 1 and report["dry_run"] == 0
    async with system_session("test: outbox left") as db:
        left = set(
            (
                await db.scalars(
                    sa.select(OutboxEvent.id).where(
                        OutboxEvent.id.in_([r.id for r in rows.values()])
                    )
                )
            ).all()
        )
    assert {name for name, row in rows.items() if row.id in left} == set(rows) - {"done_old"}


async def test_dry_run_counts_and_deletes_nothing(retention: Any) -> None:
    retention(market_retention_dry_run=True)
    row = _event("test.retention", OutboxStatus.DONE, age_days=45)
    async with system_session("test: dry run row") as db:
        db.add(row)
    report = await market_retention_prune({})
    assert report["dry_run"] == 1 and report["outbox"] >= 1
    async with system_session("test: dry run left") as db:
        assert await db.get(OutboxEvent, row.id) is not None


async def test_batches_and_the_time_budget(retention: Any) -> None:
    rows = [_event("test.retention", OutboxStatus.DONE, age_days=40) for _ in range(5)]
    async with system_session("test: batch rows") as db:
        db.add_all(rows)
    # No time left: the run stops before its first batch and says so.
    retention(market_retention_time_budget_seconds=0)
    stopped = await market_retention_prune({}, dry_run=False)
    assert stopped["stopped_early"] == 1 and stopped["outbox"] == 0
    # Batches of 2: every row still goes, a few statements at a time.
    retention(market_retention_time_budget_seconds=600, market_retention_batch_rows=2)
    report = await market_retention_prune({}, dry_run=False)
    assert report["outbox"] >= 5 and report["stopped_early"] == 0
    async with system_session("test: batch left") as db:
        left = await db.scalar(
            sa.select(sa.func.count()).where(OutboxEvent.id.in_([r.id for r in rows]))
        )
    assert left == 0


# ----------------------------------------------------------- notifications ---


async def test_notifications_go_after_90_days_smart_alerts_stay(
    client: AsyncClient, retention: Any
) -> None:
    shop = await _seller(client)
    tenant = uuid.UUID(str(shop["tenant_id"]))

    def note(age_days: int, subject: str = "") -> Notification:
        at = utc_now() - timedelta(days=age_days)
        return Notification(
            tenant_id=tenant,
            kind="MARKET_DEAL_UPDATE",
            severity="INFO",
            title="t",
            body="b",
            subject_key=subject,
            dedupe_key=f"retention-test:{uuid.uuid4()}",
            business_date=business_date(at=at),
            payload={},
            created_at=at,
        )

    old, recent, smart = note(91), note(89), note(400, subject="courier:STEADFAST")
    async with system_session("test: notifications") as db:
        db.add_all([old, recent, smart])
    await market_retention_prune({}, dry_run=False)
    async with system_session("test: notifications left") as db:
        left = set(
            (
                await db.scalars(
                    sa.select(Notification.id).where(
                        Notification.id.in_([old.id, recent.id, smart.id])
                    )
                )
            ).all()
        )
    assert left == {recent.id, smart.id}


# ------------------------------------------------------------------ clicks ---


class _FakeDb:
    def __init__(self, attributions: list[tuple[uuid.UUID, dict[str, Any]]]) -> None:
        self.attributions = attributions

    async def execute(self, _stmt: Any) -> Any:
        rows = self.attributions

        class _Result:
            def all(self) -> list[tuple[uuid.UUID, dict[str, Any]]]:
                return rows

        return _Result()


class _Row:
    def __init__(self, contract_id: uuid.UUID, code: str, age_days: float) -> None:
        self.id = uuid.uuid4()
        self.contract_id = contract_id
        self.code = code
        self.clicked_at = utc_now() - timedelta(days=age_days)


async def test_a_click_goes_only_once_its_attribution_holds_it() -> None:
    contract = uuid.uuid4()
    held, incomplete, legacy, outside, stranger = (
        _Row(contract, "ABC1234", 40),
        _Row(contract, "ABC1234", 41),
        _Row(contract, "ABC1234", 50),
        _Row(contract, "ABC1234", 90),
        _Row(uuid.uuid4(), "ZZZ9999", 40),
    )
    full = {
        "id": str(held.id),
        "at": held.clicked_at.isoformat(),
        "ip_hash": "h" * 32,
        "ua_family": "chrome",
        "is_bot": False,
    }
    db = _FakeDb(
        [
            # D1 evidence holding the click: it may go.
            (contract, {"link_code": "ABC1234", "click": full}),
            # Evidence naming a click without its fields: keep that click.
            (contract, {"link_code": "ABC1234", "click": {"id": str(incomplete.id)}}),
            # Looked, no click on record: nothing to keep.
            (contract, {"link_code": "ABC1234", "click": None}),
            # Made before D1: the link's clicks in the window before the order stay.
            (
                contract,
                {
                    "link_code": "ABC1234",
                    "clicked_at": (utc_now() - timedelta(days=45)).isoformat(),
                },
            ),
        ]
    )
    keep = await _clicks_to_keep(db, [held, incomplete, legacy, outside, stranger])
    assert keep == {incomplete.id, legacy.id}


@pytest.mark.usefixtures("market_flags")
async def test_clicks_go_after_35_days_and_the_counts_stay(
    client: AsyncClient, settings: Any, retention: Any, counters_cleanup: list[uuid.UUID]
) -> None:
    from pydantic import SecretStr

    retention(market_link_hmac_key=SecretStr("l" * 40))
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    contract = (await _take(client, creator, listing)).json()
    counters_cleanup += [uuid.UUID(listing["id"]), uuid.UUID(str(creator["tenant_id"]))]
    code = contract["links"][0]["code"]
    for ua in ("Mozilla/5.0 Chrome/120", "Mozilla/5.0 Chrome/120", "facebookexternalhit/1.1"):
        assert (await _go(client, code, ua=ua)).status_code == 200

    async def stats() -> dict[str, int]:
        view = await client.get(f"/v1/market/contracts/{contract['id']}", headers=auth_header(shop))
        assert view.status_code == 200, view.text
        return dict(view.json()["clicks"])

    before = await stats()
    assert before == {"total": 3, "human": 2}
    old_at = utc_now() - timedelta(days=40)
    old_day = business_date(at=old_at)
    async with system_session("test: age the clicks") as db:
        link_id = await db.scalar(
            sa.select(MarketTrackingLink.id).where(MarketTrackingLink.code == code)
        )
        clicks = (
            await db.scalars(sa.select(MarketLinkClick).where(MarketLinkClick.link_id == link_id))
        ).all()
        for click in clicks[:2]:
            click.clicked_at = old_at  # one human click stays recent
        aged_human = sum(1 for c in clicks[:2] if not c.is_bot)
    report = await market_retention_prune({}, dry_run=False)
    assert report["clicks"] >= 2

    async with system_session("test: clicks left") as db:
        left = (
            await db.scalars(sa.select(MarketLinkClick).where(MarketLinkClick.link_id == link_id))
        ).all()
        counter = await db.scalar(
            sa.select(DiscoveryItemDaily.clicks).where(
                DiscoveryItemDaily.day == old_day,
                DiscoveryItemDaily.entity_type == "LISTING",
                DiscoveryItemDaily.entity_id == uuid.UUID(listing["id"]),
                DiscoveryItemDaily.surface == "all",
            )
        )
    assert len(left) == 1 and left[0].clicked_at > old_at + timedelta(days=1)
    # The day's human clicks are in the daily counters (topped up: the test has
    # no event buffer, so the rollup never saw them).
    assert int(counter or 0) >= aged_human
    # The contract's click stats read the link totals: unchanged.
    assert await stats() == before
    # A new click on a contract whose old clicks are gone is not a "first click".
    from app.common.outbox import OutboxTopic
    from tests.test_market_deals import _events

    first = [
        e
        for e in await _events(shop["tenant_id"], OutboxTopic.MARKET_CONTRACT_CHANGED)
        if e.payload["event"] == "FIRST_CLICK"
    ]
    assert (await _go(client, code, ip="198.51.100.77")).status_code == 200
    again = [
        e
        for e in await _events(shop["tenant_id"], OutboxTopic.MARKET_CONTRACT_CHANGED)
        if e.payload["event"] == "FIRST_CLICK"
    ]
    assert len(first) == 1 and len(again) == 1


# ---------------------------------------------------------------- counters ---


@pytest.mark.usefixtures("nightly_state_rollback", "market_flags")  # creator_levels: every creator
async def test_daily_counters_become_monthly_and_totals_do_not_change(
    client: AsyncClient, retention: Any, counters_cleanup: list[uuid.UUID]
) -> None:
    from app.market.models import MarketPublicCreator
    from app.market.projections import sync_creator
    from app.reviews.nightly import creator_levels

    creator = await _ready(client)
    tenant = uuid.UUID(str(creator["tenant_id"]))
    listing = uuid.uuid4()
    counters_cleanup += [listing, tenant]
    today = business_date()
    days = [today - timedelta(days=d) for d in (400, 399, 370, 200, 181, 30, 1)]
    async with system_session("test: counters") as db:
        for i, day in enumerate(days, start=1):
            for entity_type, entity_id in (("LISTING", listing), ("CREATOR", tenant)):
                for surface in ("all", "for_you"):
                    db.add(
                        DiscoveryItemDaily(
                            day=day,
                            entity_type=entity_type,
                            entity_id=entity_id,
                            surface=surface,
                            impressions=10 * i,
                            opens=i,
                            clicks=i + 1,
                            delivered=i % 3,
                            returns=i % 2,
                            delivered_value_paisa=1_000 * i,
                        )
                    )

    async def snapshot() -> dict[str, Any]:
        async with system_session("test: lifetime") as db:
            lifetime = {
                "listing": await counter_totals(db, "LISTING", [listing]),
                "listing_for_you": await counter_totals(
                    db, "LISTING", [listing], surface="for_you"
                ),
                "creator": await counter_totals(db, "CREATOR", [tenant]),
            }
            levels = await creator_levels(db, utc_now())
            await sync_creator(db, tenant)
            public = await db.scalar(
                sa.select(MarketPublicCreator).where(MarketPublicCreator.id == tenant)
            )
            shown = (
                {
                    c.key: getattr(public, c.key)
                    for c in MarketPublicCreator.__table__.columns
                    if c.key not in {"id", "created_at", "updated_at", "synced_at"}
                }
                if public is not None
                else None
            )
        return {"lifetime": lifetime, "level": levels.get(str(tenant)), "public": shown}

    before = await snapshot()
    report = await market_retention_prune({}, dry_run=False)
    assert report["counters"] >= 20
    after = await snapshot()
    assert after == before
    async with system_session("test: counters left") as db:
        daily_days = set(
            (
                await db.scalars(
                    sa.select(DiscoveryItemDaily.day).where(DiscoveryItemDaily.entity_id == listing)
                )
            ).all()
        )
        months = set(
            (
                await db.scalars(
                    sa.select(DiscoveryItemMonthly.month).where(
                        DiscoveryItemMonthly.entity_id == listing
                    )
                )
            ).all()
        )
    cutoff = today - timedelta(days=180)
    assert daily_days == {d for d in days if d >= cutoff}
    assert months == {d.replace(day=1) for d in days if d < cutoff}
    # A second run changes nothing (the old days are gone, months stay).
    await market_retention_prune({}, dry_run=False)
    assert await snapshot() == before


# --------------------------------------------------------------------- D2 ---


async def test_size_guard_alerts_above_soft_and_before_the_hard_limit(
    settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from app.common.cache import get_cache
    from app.discovery import budget

    cache = get_cache()
    today = business_date()

    async def run_at(size: float, history: dict[date, float]) -> dict[str, Any]:
        async def measured(_db: Any) -> float:
            return size

        monkeypatch.setattr(budget, "database_size_mb", measured)
        await cache.set(
            budget.DB_SIZES_KEY,
            json.dumps({d.isoformat(): mb for d, mb in history.items()}),
            ttl_seconds=600,
        )
        return await budget.market_db_size_guard({})

    for code in (budget.ALERT_SOFT, budget.ALERT_PROJECTION):
        await cache.delete(budget.DB_ALERT_KEY.format(code=code, day=today.isoformat()))

    # 28 MB growing 0.5 MB/day: 844 days to HARD, no alert.
    calm = await run_at(28.0, {today - timedelta(days=d): 28.0 - 0.5 * d for d in (1, 2, 3)})
    assert calm["alerts"] == [] and calm["days_to_hard"] > 800
    # 300 MB growing 2 MB/day: HARD in 75 days (< 90) → the projection alert, once a day.
    near = {today - timedelta(days=d): 300.0 - 2 * d for d in (1, 2, 3, 4)}
    first = await run_at(300.0, near)
    assert first["alerts"] == [budget.ALERT_PROJECTION]
    assert 74 <= first["days_to_hard"] <= 76
    assert (await run_at(300.0, near))["alerts"] == []
    # Past 350 MB (SOFT): its own alert, even with no trend yet.
    soft = await run_at(360.0, {})
    assert soft["state"] == "SOFT" and budget.ALERT_SOFT in soft["alerts"]
    # Too few readings: no trend, no projection.
    assert budget.growth_mb_per_day({today.isoformat(): 30.0}, today=today) is None
    for code in (budget.ALERT_SOFT, budget.ALERT_PROJECTION):
        await cache.delete(budget.DB_ALERT_KEY.format(code=code, day=today.isoformat()))
    await cache.delete(budget.DB_SIZES_KEY)
    await cache.delete(budget.DB_STATE_KEY)
