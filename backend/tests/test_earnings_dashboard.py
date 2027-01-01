"""Creator Studio final, S2: the earnings chart, the links table and the activity list."""

from __future__ import annotations

import itertools
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.market.jobs  # noqa: F401  (handlers)
from app.commissions import dashboard
from app.commissions.dashboard import Range
from app.commissions.models import MarketCommission
from app.commissions.service import CommissionService
from app.consignments.models import ConsignmentStatus
from app.core.clock import DHAKA, business_date, utc_now
from app.db.session import system_session
from app.hires.models import Hire, HireMilestone
from app.market.deal_models import MarketLinkClick, MarketTrackingLink
from app.market_ledger.book import Line, release_lines
from app.market_ledger.models import AccountKind, Direction, EntryKind
from app.market_ledger.service import LedgerService
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _commissions, _deal, _order, _ship_and_finish
from tests.test_market_deals import _ready
from tests.test_market_money import _ids
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("market_flags")


def dhaka(day: date, hour: int = 12, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=DHAKA).astimezone(UTC)


async def _get(client: AsyncClient, who: dict[str, Any], path: str) -> dict[str, Any]:
    answer = await client.get(f"/v1/market/earnings/{path}", headers=auth_header(who))
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _earned(
    client: AsyncClient, db: Any, settings: Any, deal: dict[str, Any], phone: str, at: datetime
) -> MarketCommission:
    """A delivered order whose commission was earned at ``at``."""
    promo = deal["contract"]["promo_code"]["code"]
    created = await _order(client, deal, code=promo, phone=phone)
    assert created.status_code == 201, created.text
    order_id = created.json()["order"]["id"]
    await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    async with system_session("test: when it was earned") as sdb:
        await sdb.execute(
            sa.update(MarketCommission)
            .where(MarketCommission.order_id == uuid.UUID(order_id))
            .values(earned_at=at)
        )
    (row,) = await _commissions(order_id)
    assert row.net_to_creator_paisa > 0
    return row


async def _campaigns(deal: dict[str, Any], held: datetime, direct: datetime) -> uuid.UUID:
    """5,000 taka from money ecomsbd held (one hire), 2,000 paid straight by the shop."""
    seller, creator = _ids(deal)
    async with system_session("test: campaign money") as sdb:
        hires = [
            Hire(
                seller_tenant_id=seller,
                creator_tenant_id=creator,
                source="DIRECT",
                state="SETTLED",
                title=title,
                format="REEL",
                terms={},
                pricing_model="FLAT",
                funding_paisa=500_000,
                seller_fee_bps=0,
                seller_fee_paisa=0,
                creator_fee_bps=0,
                protection=protection,
                respond_by=held,
                draft_due_at=held,
            )
            for title, protection in (
                ("Weekend pack test", "ESCROW"),
                ("Tea film", "DIRECT_UNPROTECTED"),
            )
        ]
        sdb.add_all(hires)
        await sdb.flush()
        platform = await _platform(sdb)
        # The shop's money that is released, and what the creator owed before: no account may
        # be left below zero, other tests check the whole ledger.
        await LedgerService(sdb).post(
            EntryKind.DEPOSIT,
            f"test-fund:{hires[0].id}",
            [
                Line(platform, AccountKind.PLATFORM_CLEARING, Direction.DEBIT, 400_000),
                Line(creator, AccountKind.CREATOR_RECEIVABLE, Direction.DEBIT, 100_000),
                Line(seller, AccountKind.SELLER_WALLET, Direction.CREDIT, 500_000),
            ],
        )
        lines = release_lines(
            seller,
            creator,
            platform,
            reserved=0,
            net=500_000,
            tds=0,
            fee=0,
            receivable=100_000,
        )
        await LedgerService(sdb).post(
            EntryKind.HIRE_RELEASE,
            f"hire-release:{hires[0].id}",
            lines,
            ref_type="hire",
            ref_id=hires[0].id,
            occurred_at=held,
        )
        sdb.add_all(
            HireMilestone(
                hire_id=hires[1].id,
                seller_tenant_id=seller,
                creator_tenant_id=creator,
                kind=kind,
                amount_paisa=amount,
                state=state,
                due_at=direct,
                confirmed_at=direct if state == "CONFIRMED" else None,
            )
            for kind, amount, state in (
                ("ADVANCE", 200_000, "CONFIRMED"),
                ("FINAL", 300_000, "DUE"),
            )
        )
        return hires[0].id


async def _platform(sdb: Any) -> uuid.UUID:
    from app.core.config import get_settings
    from app.market_ledger.escrow import EscrowService

    return EscrowService(sdb, get_settings()).platform


# ======================================================================= pure


def test_the_buckets_cover_the_period_once_and_months_follow_the_calendar() -> None:
    today = date(2026, 12, 31)
    for period, count in ((Range.WEEK, 7), (Range.MONTH, 30), (Range.QUARTER, 13)):
        span = dashboard._span(period, today)
        assert span is not None and (span.last - span.first).days + 1 == int(period)
        buckets = dashboard._buckets(period, span)
        assert len(buckets) == count
        assert buckets[0].first == span.first and buckets[-1].last == today
        for one, two in itertools.pairwise(buckets):
            assert two.first == one.last + timedelta(days=1)
        assert span.back().last == span.first - timedelta(days=1)
    months = dashboard._buckets(Range.ALL, dashboard._Span(date(2026, 10, 17), today))
    assert [(m.first, m.last) for m in months] == [
        (date(2026, 10, 1), date(2026, 10, 31)),
        (date(2026, 11, 1), date(2026, 11, 30)),
        (date(2026, 12, 1), today),
    ]


# ===================================================================== series


async def test_an_empty_account_gets_zeros_and_nothing_to_compare(client: AsyncClient) -> None:
    creator = await _ready(client)
    for period, points in (("7", 7), ("30", 30), ("90", 13), ("all", 1)):
        view = await _get(client, creator, f"series?range={period}")
        assert len(view["points"]) == points and view["previous"] is None
        assert view["totals"] == {
            "campaign_paisa": 0,
            "commission_paisa": 0,
            "total_paisa": 0,
            "orders": 0,
        }
        assert view["top_links"] == []
    links = await _get(client, creator, "links?range=all")
    assert links["items"] == [] and links["totals"]["clicks"] == 0
    assert await _get(client, creator, "activity") == {"items": [], "next_cursor": None}
    refused = await client.get("/v1/market/earnings/series?range=5", headers=auth_header(creator))
    assert refused.status_code == 422


async def test_days_end_at_midnight_in_dhaka_and_totals_are_those_of_the_summary(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    today = business_date(at=utc_now())
    yesterday = today - timedelta(days=1)
    late = await _earned(client, db, settings, deal, "01700000141", dhaka(yesterday, 23, 59))
    early = await _earned(client, db, settings, deal, "01700000142", dhaka(today, 0, 0))
    view = await _get(client, deal["creator"], "series?range=7")
    by_day = {p["date"]: p for p in view["points"]}
    assert by_day[str(yesterday)]["commission_paisa"] == late.net_to_creator_paisa
    assert by_day[str(today)]["commission_paisa"] == early.net_to_creator_paisa
    assert (by_day[str(today)]["orders"], view["totals"]["orders"]) == (1, 2)
    assert view["bucket"] == "day" and view["previous"] is None
    (top,) = view["top_links"]
    assert top["delivered"] == 2 and top["title_en"]
    assert top["earned_paisa"] == view["totals"]["total_paisa"]

    summary = await _get(client, deal["creator"], "summary")
    whole = await _get(client, deal["creator"], "series?range=all")
    months = {m["month"]: m["earned_paisa"] for m in summary["months"]}
    assert sum(months.values()) == whole["totals"]["commission_paisa"]
    for point in whole["points"]:
        assert months[point["date"][:7]] == point["commission_paisa"]


async def test_campaign_money_counts_once_from_the_ledger_or_from_the_shop(
    client: AsyncClient,
) -> None:
    deal = await _deal(client)
    today = business_date(at=utc_now())
    await _campaigns(deal, dhaka(today - timedelta(days=2)), dhaka(today))
    view = await _get(client, deal["creator"], "series?range=30")
    by_day = {p["date"]: p["campaign_paisa"] for p in view["points"] if p["campaign_paisa"]}
    # What paid down an old debt was earned too; money that is only due was not.
    assert by_day == {str(today - timedelta(days=2)): 500_000, str(today): 200_000}
    assert view["totals"]["campaign_paisa"] == view["totals"]["total_paisa"] == 700_000

    items = (await _get(client, deal["creator"], "activity"))["items"]
    assert [(i["kind"], i["amount_paisa"], i["title_en"]) for i in items] == [
        ("CAMPAIGN", 200_000, "Tea film"),
        ("CAMPAIGN", 500_000, "Weekend pack test"),
    ]
    assert all(i["seller_name"] and i["hire_id"] for i in items)


async def test_the_period_before_needs_money_on_its_first_day_or_earlier(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    today = business_date(at=utc_now())
    old = await _earned(
        client, db, settings, deal, "01700000143", dhaka(today - timedelta(days=12))
    )
    assert (await _get(client, deal["creator"], "series?range=7"))["previous"] is None
    await _earned(client, db, settings, deal, "01700000144", dhaka(today - timedelta(days=13)))
    before = (await _get(client, deal["creator"], "series?range=7"))["previous"]
    assert before["from"] == str(today - timedelta(days=13)) and len(before["points"]) == 7
    assert before["totals"]["commission_paisa"] == 2 * old.net_to_creator_paisa
    # The month before is not known yet, and "all" has nothing before it.
    assert (await _get(client, deal["creator"], "series?range=30"))["previous"] is None
    assert (await _get(client, deal["creator"], "series?range=all"))["previous"] is None


async def test_a_return_and_a_clawback_leave_the_day_they_were_earned(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    today = business_date(at=utc_now())
    day = today - timedelta(days=3)
    kept = await _earned(client, db, settings, deal, "01700000145", dhaka(day))
    back = await _earned(client, db, settings, deal, "01700000146", dhaka(day))
    async with system_session("test: released, then returned") as sdb:
        service = CommissionService(sdb, settings)
        await service.release_due(utc_now() + timedelta(days=30))
    async with system_session("test: the clawback") as sdb:
        row = await sdb.get(MarketCommission, back.id)
        assert row is not None
        await CommissionService(sdb, settings).clawback(row, "POST_DELIVERY_RETURN")
    view = await _get(client, deal["creator"], "series?range=7")
    point = next(p for p in view["points"] if p["date"] == str(day))
    assert (point["commission_paisa"], point["orders"]) == (kept.net_to_creator_paisa, 1)
    assert view["top_links"][0]["earned_paisa"] == kept.net_to_creator_paisa
    links = await _get(client, deal["creator"], "links?range=all")
    assert links["totals"]["earned_paisa"] == kept.net_to_creator_paisa
    newest = (await _get(client, deal["creator"], "activity"))["items"][0]
    assert (newest["kind"], newest["state"]) == ("ADJUSTMENT", "CLAWBACK")
    assert newest["amount_paisa"] == -back.net_to_creator_paisa


# ====================================================================== links


async def test_a_link_shows_its_orders_to_the_end_and_nothing_of_a_customer(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    promo = deal["contract"]["promo_code"]["code"]
    earned = await _earned(client, db, settings, deal, "01700000147", utc_now())
    for phone, status in (("01700000148", ConsignmentStatus.RETURNED), ("01700000149", None)):
        created = await _order(client, deal, code=promo, phone=phone)
        order_id = created.json()["order"]["id"]
        if status is not None:
            await _ship_and_finish(db, settings, deal, order_id, status)
    view = await _get(client, deal["creator"], "links?range=30")
    (row,) = view["items"]
    figures = ("orders", "delivered", "returned", "on_the_way")
    assert [row[key] for key in figures] == [3, 1, 1, 1]
    assert row["earned_paisa"] == earned.net_to_creator_paisa
    assert row["code"] == promo and row["path"].startswith("/go/") and row["seller_name"]
    assert {key: view["totals"][key] for key in (*figures, "earned_paisa")} == {
        key: row[key] for key in (*figures, "earned_paisa")
    }

    activity = await _get(client, deal["creator"], "activity")
    assert sorted(i["kind"] for i in activity["items"]) == ["COMMISSION", "RETURNED"]
    returned = next(i for i in activity["items"] if i["kind"] == "RETURNED")
    assert returned["amount_paisa"] == 0 and returned["order_number"]
    told = json.dumps([view, activity, await _get(client, deal["creator"], "series?range=7")])
    for secret in ("Karim", "Mirpur", "01700000147", "1700000148"):
        assert secret not in told


async def test_clicks_are_counted_or_said_to_be_unknown(client: AsyncClient) -> None:
    deal = await _deal(client)
    seller, creator = _ids(deal)
    contract = uuid.UUID(deal["contract"]["id"])

    async def clicks(period: str) -> Any:
        view = await _get(client, deal["creator"], f"links?range={period}")
        assert view["totals"]["clicks"] == view["items"][0]["clicks"]
        return view["items"][0]["clicks"]

    async with system_session("test: clicks") as sdb:
        link = await sdb.scalar(
            sa.select(MarketTrackingLink).where(MarketTrackingLink.contract_id == contract)
        )
        assert link is not None
        link.clicks_human = 40
        for days, bot in ((0, False), (0, True), (3, False), (20, False)):
            sdb.add(
                MarketLinkClick(
                    seller_tenant_id=seller,
                    creator_tenant_id=creator,
                    link_id=link.id,
                    clicked_at=utc_now() - timedelta(days=days),
                    ip_hash=uuid.uuid4().hex,
                    ua_family="Chrome",
                    is_bot=bot,
                )
            )
    # Bots never count; a link made inside the 90 days has its own counter.
    assert [await clicks(p) for p in ("7", "30", "90", "all")] == [2, 3, 40, 40]
    async with system_session("test: an old link") as sdb:
        await sdb.execute(
            sa.update(MarketTrackingLink)
            .where(MarketTrackingLink.contract_id == contract)
            .values(created_at=utc_now() - timedelta(days=200))
        )
    assert [await clicks(p) for p in ("30", "90", "all")] == [3, None, 40]


# =================================================================== activity


async def test_the_list_goes_on_where_it_stopped_and_is_only_your_own(
    client: AsyncClient, db, settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    deal, other = await _deal(client), await _ready(client)
    today = business_date(at=utc_now())
    moment = dhaka(today - timedelta(days=1))
    # Two at the same moment: the page border must lose neither.
    rows = [
        await _earned(client, db, settings, deal, f"0170000015{n}", at)
        for n, at in enumerate((moment, moment, moment - timedelta(days=1)))
    ]
    monkeypatch.setattr(dashboard.activity, "__defaults__", (None, 1))
    seen, cursor = [], ""
    for _ in range(5):
        page = await _get(client, deal["creator"], f"activity{cursor}")
        seen += [item["id"] for item in page["items"]]
        if page["next_cursor"] is None:
            break
        cursor = f"?cursor={page['next_cursor']}"
    assert len(seen) == 3 and set(seen) == {str(row.id) for row in rows}
    assert seen[-1] == str(rows[2].id)
    refused = await client.get(
        "/v1/market/earnings/activity?cursor=nope", headers=auth_header(other)
    )
    assert refused.status_code == 422

    assert (await _get(client, other, "activity"))["items"] == []
    assert (await _get(client, other, "links?range=all"))["items"] == []
    assert (await _get(client, other, "series?range=all"))["totals"]["total_paisa"] == 0
    shop = await client.get("/v1/market/earnings/series", headers=auth_header(deal["shop"]))
    assert shop.status_code == 403


# ====================================================================== setup


async def test_the_setup_score_names_each_step_and_locks_the_blue_tick(
    client: AsyncClient,
) -> None:
    creator = await _ready(client)
    view = (await client.get("/v1/network/access", headers=auth_header(creator))).json()
    steps = {step["key"]: step for step in view["setup"]["steps"]}
    assert list(steps) == [key for key, _gain, _href in _setup_steps()]
    assert sum(step["gain"] for step in steps.values()) == 100
    assert view["setup"]["score"] == sum(s["gain"] for s in steps.values() if s["done"])
    # The intro switch is off here, so nobody is asked for a video that has no place.
    assert steps["intro_video"]["done"] and not steps["payout_method"]["done"]
    assert steps["name"]["done"] and steps["channel"]["href"] == "/studio/channels"
    assert "strength" in view and view["strength"]["score"] <= 100


def _setup_steps() -> tuple[tuple[str, int, str], ...]:
    from app.network.service import SETUP_STEPS

    return SETUP_STEPS
