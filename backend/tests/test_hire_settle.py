"""V6 WP-H3.4: settlement and money (spec §2.3, §2.6, §2.7, H4, Appendix A.1; gate G-H3).

On fake platform readings: a CPM hire settles at day 7 exactly as A.1 (৳6,345 gross,
৳5,076 now, ৳1,269 held) and at +30 days its holdback is released (−5.2 %) or reduced
to ৳1,080 (−14.9 %); a post removed after settling keeps the holdback for a dispute;
a draft rejected after the last round pays the kill fee; a DIRECT hire ends with a
FINAL milestone and its fee on the monthly invoice; UGC settles on the hand-over.
The market ledger stays balanced throughout.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.core.clock import utc_now
from app.core.config import get_settings
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.hires.disputes import HireDisputes
from app.hires.models import Hire, HireDeliverable, HireSettlement
from app.hires.money import HireMoney, kill_fee_base
from app.market.deal_models import Party
from app.market_ledger.fees import FeeInvoiceService
from app.metrics.models import FlagCode, MetricFlag, MetricSnapshot
from app.metrics.retention import run_retention
from app.metrics.snapshots import SnapshotService
from app.social.fakes import FakePlatform, FakeVideo
from app.tenants.models import Tenant
from tests.hire_support import (  # noqa: F401
    creator_fee_fixture,
    hire_fakes_fixture,
    set_flags,
    unprotected_on_fixture,
)
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import ready_creator
from tests.test_hire_deliverables import _due, _funded, _prove, _video_id
from tests.test_hires import _deliver, _id, _notices, _offer_body, _system
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_sponsored import _balances, _invariants_ok
from tests.test_market_supply import _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")

CPM = {"model": "CPM", "rate_per_1000_paisa": 15_000, "cap_paisa": 800_000}


def test_kill_fee_is_a_share_of_the_flat_part() -> None:
    assert kill_fee_base({"model": "FLAT", "price_paisa": 400_000}) == 400_000
    plus = {
        "model": "FLAT_PLUS_CPM",
        "base_paisa": 100_000,
        "rate_per_1000_paisa": 1,
        "cap_paisa": 900_000,
    }
    assert kill_fee_base(plus) == 100_000
    assert kill_fee_base(CPM) == 0


async def _published(
    client: AsyncClient,
    shop: dict[str, Any],
    yt: FakePlatform,
    **changes: Any,
) -> tuple[dict[str, Any], dict[str, Any], FakeVideo]:
    """A funded hire whose post passed the live check (MEASURING)."""
    creator = await ready_creator(client)
    channel = await _prove(client, creator, yt)
    hire = await _funded(client, shop, creator, **changes)
    studio, shop_h = auth_header(creator), auth_header(shop)
    path = f"/v1/hires/{hire['id']}"
    sent = await client.post(f"{path}/drafts", json={"url": "https://drive.test/d"}, headers=studio)
    await client.post(f"{path}/drafts/{sent.json()['deliverable']['id']}/approve", headers=shop_h)
    video_id = _video_id()
    video = yt.add_video(video_id, channel, views=500, likes=30)
    posted = await client.post(
        f"{path}/publish",
        json={"url": f"https://youtu.be/{video_id}", "disclosure": True},
        headers=studio,
    )
    assert posted.status_code == 200, posted.text
    assert (await _due(utc_now() + timedelta(hours=2)))["live_ok"] >= 1
    return creator, hire, video


async def _published_at(hire_id: str) -> datetime:
    async with system_session("test: published at") as db:
        row = await db.scalar(
            sa.select(HireDeliverable).where(HireDeliverable.hire_id == uuid.UUID(hire_id))
        )
        assert row is not None and row.published_at is not None
        return row.published_at


async def _read(now: datetime) -> None:
    async with system_session("test: readings") as db:
        await SnapshotService(db, get_settings()).run_due(now)


async def _settle(now: datetime) -> dict[str, int]:
    async with system_session("test: hires settle") as db:
        return await HireMoney(db, get_settings()).run_due(now)


async def _maybe(hire_id: str) -> HireSettlement | None:
    async with system_session("test: settlement or none") as db:
        return await db.scalar(
            sa.select(HireSettlement).where(HireSettlement.hire_id == uuid.UUID(hire_id))
        )


async def _record(hire_id: str) -> HireSettlement:
    async with system_session("test: settlement") as db:
        row = await db.scalar(
            sa.select(HireSettlement).where(HireSettlement.hire_id == uuid.UUID(hire_id))
        )
        assert row is not None
        return row


@pytest.mark.usefixtures("escrow_on", "creator_fee")
async def test_a_cpm_hire_settles_and_rechecks_exactly_as_appendix_a1(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = hire_fakes["youtube"]
    shop = await _seller(client)
    outcomes: dict[str, Any] = {}
    for case, v30 in (("released", 40_100), ("reduced", 36_000), ("removed", None)):
        creator, hire, video = await _published(client, shop, yt, terms=CPM)
        published = await _published_at(hire["id"])
        before = await _balances(_id(creator))
        seller_before = await _balances(_id(shop))

        video.views = 42_300
        await _read(published + timedelta(days=7, minutes=1))
        # Other tests' hires share this database: assert on this hire's own record.
        await _settle(published + timedelta(days=6))
        assert await _maybe(hire["id"]) is None  # not yet
        assert (await _settle(published + timedelta(days=7, minutes=2)))["settled"] >= 1
        record = await _record(hire["id"])
        # A.1: ৳150 per 1,000, cap ৳8,000, 42,300 views → ৳6,345; ৳1,269 held; ৳5,076 now.
        assert (record.gross_paisa, record.holdback_paisa, record.payable_now_paisa) == (
            634_500,
            126_900,
            507_600,
        )
        assert (record.fee_seller_paisa, record.fee_creator_paisa) == (63_450, 25_380)
        assert record.views_settle == 42_300
        creator_after = await _balances(_id(creator))
        seller_after = await _balances(_id(shop))
        assert creator_after["CREATOR_AVAILABLE"] - before.get("CREATOR_AVAILABLE", 0) == 482_220
        # The unused cap (৳1,655) and its fee (৳165.50) go back to the wallet; ৳1,269 stays held.
        assert seller_after["SELLER_WALLET"] - seller_before["SELLER_WALLET"] == 165_500 + 16_550
        assert seller_after["SELLER_RESERVE"] - seller_before["SELLER_RESERVE"] == -(
            880_000 - 126_900
        )
        await _invariants_ok()
        path = f"/v1/hires/{hire['id']}"
        mine = (await client.get(path, headers=auth_header(shop))).json()
        theirs = (await client.get(path, headers=auth_header(creator))).json()
        assert mine["state"] == "SETTLED"
        assert mine["settlement"]["fee_paisa"] == 63_450
        assert theirs["settlement"]["net_now_paisa"] == 482_220
        assert theirs["settlement"]["fee_paisa"] == 25_380
        assert "fees" not in {s["step"] for s in theirs["settlement"]["explain"]}
        assert "total_paisa" not in theirs
        await _settle(published + timedelta(days=8))  # once only: same record, same entries
        assert (await _record(hire["id"])).id == record.id

        if v30 is None:
            # Taken down after settling: missing at the recheck reading, gone a day later.
            video.available = False
            await _read(published + timedelta(days=30, minutes=1))
            await _settle(published + timedelta(days=30, minutes=2))
            assert (await _record(hire["id"])).recheck_state is None  # inside the fix window
            await _read(published + timedelta(days=31, minutes=2))
            assert (await _settle(published + timedelta(days=31, minutes=3)))["rechecked"] >= 1
        else:
            video.views = v30
            await _read(published + timedelta(days=30, minutes=1))
            assert (await _settle(published + timedelta(days=30, minutes=2)))["rechecked"] >= 1
        record = await _record(hire["id"])
        outcomes[case] = (record.recheck_state, record.released_holdback_paisa)
        after = await _balances(_id(creator))
        if case == "released":
            assert (
                after["CREATOR_AVAILABLE"] - creator_after["CREATOR_AVAILABLE"] == 126_900 - 6_345
            )
        elif case == "reduced":
            # V30 = 36,000 (−14.9 %): ৳1,269 × 36,000 / 42,300 = ৳1,080; ৳189 + its fee back.
            assert (
                after["CREATOR_AVAILABLE"] - creator_after["CREATOR_AVAILABLE"] == 108_000 - 5_400
            )
            assert record.holdback_refund_paisa == 18_900 + 1_890
            async with system_session("test: recheck flag") as db:
                flag = await db.scalar(
                    sa.select(MetricFlag).where(
                        MetricFlag.hire_id == uuid.UUID(hire["id"]),
                        MetricFlag.code == FlagCode.RECHECK_DROP,
                    )
                )
            assert flag is not None and flag.state == "UPHELD"
        else:
            gone = (await client.get(f"/v1/hires/{hire['id']}", headers=auth_header(shop))).json()
            assert gone["state"] == "DISPUTED" and gone["reserved_paisa"] == 126_900
        await _invariants_ok()
    assert outcomes == {
        "released": ("RELEASED", 126_900),
        "reduced": ("REDUCED", 108_000),
        "removed": ("HELD_FOR_DISPUTE", 0),
    }
    await _deliver(shop)
    assert {"HIRE_SETTLED", "HIRE_HOLDBACK_RELEASED"} <= set(await _notices(_id(shop)))


@pytest.mark.usefixtures("escrow_on", "creator_fee")
async def test_a_rejected_draft_pays_the_kill_fee_and_ugc_settles_on_hand_over(
    client: AsyncClient,
) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    shop_h, studio = auth_header(shop), auth_header(creator)
    hire = await _funded(client, shop, creator)
    path = f"/v1/hires/{hire['id']}"
    seller_before, creator_before = await _balances(_id(shop)), await _balances(_id(creator))
    did = ""
    for n in range(3):
        sent = await client.post(
            f"{path}/drafts", json={"url": f"https://drive.test/{n}"}, headers=studio
        )
        did = sent.json()["deliverable"]["id"]
        if n < 2:
            early = await client.post(f"{path}/drafts/{did}/reject", json={}, headers=shop_h)
            assert early.json()["details"]["reason"] == "revisions_left"
            await client.post(
                f"{path}/drafts/{did}/request-revision",
                json={"note": "Show it closer"},
                headers=shop_h,
            )
    assert (
        await client.post(f"{path}/drafts/{did}/reject", json={}, headers=studio)
    ).status_code == 403
    killed = await client.post(
        f"{path}/drafts/{did}/reject", json={"reason": "Not what we asked"}, headers=shop_h
    )
    view = killed.json()
    assert (view["state"], view["deliverable"]["state"]) == ("CANCELLED", "REJECTED"), killed.text
    assert view["settlement"]["kill_fee_paisa"] == 120_000  # 30 % of ৳4,000
    assert view["timeline"][-1]["event"] == "KILL_FEE"
    seller_after, creator_after = await _balances(_id(shop)), await _balances(_id(creator))
    # Kill fee ৳1,200 + seller fee ৳120 kept; ৳3,080 of the ৳4,400 reserve goes back.
    assert seller_after["SELLER_WALLET"] - seller_before["SELLER_WALLET"] == 440_000 - 132_000
    assert seller_after["SELLER_RESERVE"] - seller_before["SELLER_RESERVE"] == -440_000
    assert (
        creator_after["CREATOR_AVAILABLE"] - creator_before.get("CREATOR_AVAILABLE", 0) == 114_000
    )
    await _invariants_ok()
    await _deliver(shop)
    assert "HIRE_KILL_FEE" in await _notices(_id(creator))

    ugc_creator = await ready_creator(client)
    ugc = await _funded(
        client,
        shop,
        ugc_creator,
        format="UGC_ASSET",
        platform=None,
        terms={"model": "FLAT", "price_paisa": 200_000, "licence": "ORGANIC_90D"},
    )
    upath, ustudio = f"/v1/hires/{ugc['id']}", auth_header(ugc_creator)
    sent = await client.post(
        f"{upath}/drafts", json={"url": "https://drive.test/u"}, headers=ustudio
    )
    await client.post(f"{upath}/drafts/{sent.json()['deliverable']['id']}/approve", headers=shop_h)
    await _settle(utc_now())
    assert await _maybe(ugc["id"]) is None  # files not handed over yet
    await client.post(f"{upath}/files", json={"url": "https://drive.test/final"}, headers=ustudio)
    assert (await _settle(utc_now()))["settled"] >= 1
    record = await _record(ugc["id"])
    assert (record.gross_paisa, record.holdback_paisa, record.recheck_state) == (
        200_000,
        0,
        "NOTHING_HELD",
    )
    assert (await client.get(upath, headers=ustudio)).json()["state"] == "SETTLED"
    await _invariants_ok()


@pytest.mark.usefixtures("unprotected_on")
async def test_a_direct_hire_ends_with_a_final_milestone_and_an_invoiced_fee(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = hire_fakes["youtube"]
    shop = await _seller(client)
    await _system(
        sa.update(Tenant)
        .where(Tenant.id == _id(shop))
        .values(created_at=utc_now() - timedelta(days=40))
    )
    creator = await ready_creator(client)
    await _system(
        sa.update(CreatorProfile).where(CreatorProfile.tenant_id == _id(creator)).values(level=2)
    )
    channel = await _prove(client, creator, yt)
    shop_h, studio = auth_header(shop), auth_header(creator)
    made = await client.post(
        "/v1/hires",
        json=await _offer_body(creator, accept_unprotected=True, advance_bps=2500),
        headers=shop_h,
    )
    path = f"/v1/hires/{made.json()['id']}"
    accepted = (
        await client.post(f"{path}/accept", json={"accept_unprotected": True}, headers=studio)
    ).json()
    advance = accepted["milestones"][0]["id"]
    await client.post(f"{path}/milestones/{advance}/paid", json={"trx_ref": "TRX1"}, headers=shop_h)
    await client.post(
        f"{path}/milestones/{advance}/received", json={"received": True}, headers=studio
    )
    sent = await client.post(f"{path}/drafts", json={"url": "https://drive.test/d"}, headers=studio)
    await client.post(f"{path}/drafts/{sent.json()['deliverable']['id']}/approve", headers=shop_h)
    video_id = _video_id()
    yt.add_video(video_id, channel, views=900)
    await client.post(
        f"{path}/publish",
        json={"url": f"https://youtu.be/{video_id}", "disclosure": True},
        headers=studio,
    )
    await _due(utc_now() + timedelta(hours=2))
    hire_id = made.json()["id"]
    published = await _published_at(hire_id)
    assert (await _settle(published + timedelta(days=7, minutes=5)))["settled"] >= 1
    record = await _record(hire_id)
    # Nothing held: ৳4,000 owed, ৳1,000 advance confirmed → FINAL ৳3,000; fee ৳400 invoiced.
    assert (record.holdback_paisa, record.direct_fee_paisa, record.fee_creator_paisa) == (
        0,
        40_000,
        0,
    )
    view = (await client.get(path, headers=shop_h)).json()
    final = next(m for m in view["milestones"] if m["kind"] == "FINAL")
    assert (final["amount_paisa"], final["state"], final["i_pay"]) == (300_000, "DUE", True)
    await client.post(
        f"{path}/milestones/{final['id']}/paid", json={"trx_ref": "TRX2"}, headers=shop_h
    )
    got = await client.post(
        f"{path}/milestones/{final['id']}/received", json={"received": True}, headers=studio
    )
    assert got.json()["timeline"][-1]["event"] == "FINAL_RECEIVED"
    month = (record.settled_at + timedelta(hours=6)).strftime("%Y-%m")
    async with system_session("test: fee invoice") as db:
        service = FeeInvoiceService(db, get_settings())
        assert _id(shop) in await service.sellers_with_fees(month)
        invoice = await service.issue(_id(shop), month, now=utc_now())
    assert invoice is not None and invoice.amount_paisa >= 40_000
    await _invariants_ok()
    # Unprotected: nothing held, so the recheck holds nothing either.
    assert (await _settle(published + timedelta(days=30, minutes=5)))["rechecked"] >= 1
    assert (await _record(hire_id)).recheck_state == "NOTHING_HELD"


@pytest.mark.usefixtures("escrow_on")
async def test_a_cpm_amount_waits_for_an_api_reading(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop = await _seller(client)
    creator, hire, _ = await _published(client, shop, hire_fakes["youtube"], terms=CPM)
    published = await _published_at(hire["id"])
    # Only the +1 h live check was read: nothing near day 7, so nothing settles.
    counts = await _settle(published + timedelta(days=7, minutes=5))
    assert counts["waiting"] >= 1 and await _maybe(hire["id"]) is None
    view = (await client.get(f"/v1/hires/{hire['id']}", headers=auth_header(creator))).json()
    assert (view["state"], view["settlement"]) == ("MEASURING", None)
    await _invariants_ok()


# ------------------------------------------- YouTube's 30 days and the money ---


async def _expire(now: datetime, *, dry_run: bool = False) -> dict[str, int]:
    settings = get_settings().model_copy(update={"youtube_snapshot_expiry_dry_run": dry_run})
    async with system_session("test: retention") as db:
        return await run_retention(db, settings, now)


async def _readings(hire_id: str) -> int:
    async with system_session("test: readings left") as db:
        found = await db.scalar(
            sa.select(sa.func.count(MetricSnapshot.id)).where(
                MetricSnapshot.hire_id == uuid.UUID(hire_id)
            )
        )
    return int(found or 0)


async def _hold(hire_id: str, held: bool) -> None:
    async with system_session("test: integrity hold") as db:
        await db.execute(
            sa.update(HireDeliverable)
            .where(HireDeliverable.hire_id == uuid.UUID(hire_id))
            .values(integrity_hold=held)
        )


@pytest.mark.usefixtures("escrow_on", "creator_fee")
async def test_old_youtube_readings_wait_for_the_recheck_and_then_go(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator, hire, video = await _published(
        client, await _seller(client), hire_fakes["youtube"], terms=CPM
    )
    published = await _published_at(hire["id"])
    video.views = 42_300
    await _read(published + timedelta(days=7, minutes=1))
    await _settle(published + timedelta(days=7, minutes=2))
    # Support looks at a view spike for longer than YouTube's numbers may be kept.
    await _hold(hire["id"], True)
    video.views = 40_100
    await _read(published + timedelta(days=30, minutes=1))
    assert (await _expire(published + timedelta(days=65)))["youtube_held"] >= 1
    await _hold(hire["id"], False)
    await _settle(published + timedelta(days=66))
    record = await _record(hire["id"])
    assert (record.recheck_state, record.released_holdback_paisa) == ("RELEASED", 126_900)

    # Decided: counted first, deleted only when that is turned on. What was paid stays.
    kept = await _readings(hire["id"])
    assert kept > 0
    assert (await _expire(published + timedelta(days=67), dry_run=True))["youtube_due"] >= kept
    assert await _readings(hire["id"]) == kept
    balances = await _balances(_id(creator))
    await _expire(published + timedelta(days=67))
    assert await _readings(hire["id"]) == 0
    after = await _record(hire["id"])
    assert (after.quote, after.recheck, after.gross_paisa) == (
        record.quote,
        record.recheck,
        634_500,
    )
    assert await _balances(_id(creator)) == balances
    view = await client.get(f"/v1/hires/{hire['id']}", headers=auth_header(creator))
    assert view.status_code == 200 and view.json()["settlement"]["views_settle"] == 42_300
    await _invariants_ok()


@pytest.mark.usefixtures("escrow_on", "creator_fee")
async def test_a_long_dispute_still_settles_on_the_settle_days_youtube_views(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    _, hire, video = await _published(
        client, await _seller(client), hire_fakes["youtube"], terms=CPM
    )
    published = await _published_at(hire["id"])
    video.views = 42_300
    await _read(published + timedelta(days=7, minutes=1))
    async with system_session("test: dispute") as db:
        row = await db.get(Hire, uuid.UUID(hire["id"]))
        assert row is not None
        dispute = await HireDisputes(db, get_settings()).open(
            row, side=Party.SELLER, kind="METRICS", summary="These views look wrong", user_id=None
        )
    await _expire(published + timedelta(days=60))
    async with system_session("test: dispute over") as db:
        disputes = HireDisputes(db, get_settings())
        row = await db.get(Hire, uuid.UUID(hire["id"]))
        assert row is not None
        assert (await disputes.suggestion(row, dispute))["release_paisa"] == 634_500
        await disputes.resolve(
            dispute.id,
            outcome="REJECTED",
            note="The views are real",
            admin_label="test",
            release_paisa=None,
            resume=True,
        )
    await _settle(published + timedelta(days=61))
    record = await _record(hire["id"])
    assert (record.views_settle, record.gross_paisa) == (42_300, 634_500)
    await _invariants_ok()
