"""V6 WP-H3.5: hire disputes, the live campaign dashboard, AI script and review notes
(spec §2.4, §2.6, §4.6, §5, §6.1, §6.4).

A rule that sends a hire to DISPUTED opens its dispute on the seller's behalf; a seller
opens one about the post, either side about the readings; the money stays frozen;
support decides with the hire's own money (or sends it back to where it was); the V5
routes cannot open or resolve a hire dispute. The dashboard adds up views, clicks,
orders and spend per hire. The AI helpers fill strict schemas and are metered.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import timedelta

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import ValidationError

from app.ai_usage.models import AiUsage
from app.common.feature_flags import FeatureFlag, FlagKey
from app.core.clock import utc_now
from app.core.config import get_settings
from app.db.session import system_session
from app.disputes.models import MarketDispute
from app.disputes.service import DisputeService
from app.hires.ai import ReviewNotesV1, ScriptV1
from app.hires.dashboard import per_unit
from app.hires.models import Hire, HireSettlement
from app.market.ai import FakeMarketAiClient, set_market_ai_client
from app.market.deal_models import MarketTrackingLink
from app.social.fakes import FakePlatform
from tests.hire_support import creator_fee_fixture, hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_admin import BOOTSTRAP_TOKEN, admin_client  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import open_campaign, ready_creator, submit
from tests.test_hire_deliverables import _due, _funded, _prove, _video_id
from tests.test_hire_settle import _published, _published_at, _settle
from tests.test_hires import _deliver, _id, _notices
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_sponsored import _balances, _deposit, _invariants_ok
from tests.test_market_supply import _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes", "escrow_on")
ADMIN = {"X-Admin-Token": BOOTSTRAP_TOKEN}

SCRIPT = {
    "duration_s": 30,
    "hook": "Eid-er panjabi ekhono kenen ni? Call 01711-223344",
    "lines": [
        {"start_s": 0, "end_s": 3, "text": "ঈদের পাঞ্জাবি এখনো কেনেননি?"},
        {"start_s": 3, "end_s": 20, "text": "নরম সুতি কাপড়, গরমেও আরাম।"},
        {"start_s": 20, "end_s": 30, "text": "কোড RIMA10 দিয়ে অর্ডার করুন।"},
    ],
    "cta_bn": "লিংকে ক্লিক করে অর্ডার করুন",
    "disclosure_bn": "এটি একটি পেইড পার্টনারশিপ।",
}
REVIEW = {
    "notes": ["Show the collar up close at the start", "Say the price once, clearly"],
    "summary": "Two small changes before it goes live.",
}


@pytest_asyncio.fixture
async def ai_on() -> AsyncIterator[None]:
    key = str(FlagKey.HIRE_AI_HELPERS_ENABLED)
    await set_flags([key])
    try:
        yield
    finally:
        async with system_session("test cleanup: hire ai flag") as db:
            await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == key))


@pytest.fixture
def fake() -> Iterator[FakeMarketAiClient]:
    client = FakeMarketAiClient(
        lambda system, user: dict(SCRIPT) if "script" in system.lower() else dict(REVIEW)
    )
    restore = set_market_ai_client(client)
    try:
        yield client
    finally:
        restore()


def test_schemas_and_unit_costs() -> None:
    assert ScriptV1.model_validate(SCRIPT).duration_s == 30
    for bad in (
        {**SCRIPT, "lines": [{"start_s": 0, "end_s": 40, "text": "too long"}] * 2},
        {
            **SCRIPT,
            "lines": [
                {"start_s": 5, "end_s": 9, "text": "ab"},
                {"start_s": 4, "end_s": 8, "text": "cd"},
            ],
        },
        {**SCRIPT, "duration_s": 45},
        {**SCRIPT, "extra": 1},
    ):
        with pytest.raises(ValidationError):
            ScriptV1.model_validate(bad)
    assert ReviewNotesV1.model_validate(REVIEW).notes[0].startswith("Show")
    with pytest.raises(ValidationError):
        ReviewNotesV1.model_validate({**REVIEW, "notes": ["ok"]})
    assert per_unit(634_500, 42_300, 1000) == 15_000  # A.1: ৳150 per 1,000 views
    assert per_unit(100, 0) is None


async def _dispute(hire_id: str) -> MarketDispute:
    async with system_session("test: hire dispute") as db:
        row = await db.scalar(
            sa.select(MarketDispute)
            .where(MarketDispute.hire_id == uuid.UUID(hire_id))
            .order_by(MarketDispute.created_at.desc())
        )
        assert row is not None
        return row


@pytest.mark.usefixtures("admin_client")
async def test_an_unfixed_post_opens_a_dispute_and_support_refunds_the_seller(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = hire_fakes["youtube"]
    shop, creator = await _seller(client), await ready_creator(client)
    channel = await _prove(client, creator, yt)
    hire = await _funded(client, shop, creator)
    shop_h, studio = auth_header(shop), auth_header(creator)
    path = f"/v1/hires/{hire['id']}"
    sent = await client.post(f"{path}/drafts", json={"url": "https://drive.test/d"}, headers=studio)
    await client.post(f"{path}/drafts/{sent.json()['deliverable']['id']}/approve", headers=shop_h)
    video_id = _video_id()
    clip = yt.add_video(video_id, channel, views=10)
    await client.post(
        f"{path}/publish",
        json={"url": f"https://youtu.be/{video_id}", "disclosure": True},
        headers=studio,
    )
    clip.available = False
    await _due(utc_now() + timedelta(hours=2))
    await _due(utc_now() + timedelta(hours=30))
    view = (await client.get(path, headers=studio)).json()
    assert view["state"] == "DISPUTED"
    assert (
        view["dispute"]["kind"],
        view["dispute"]["opened_by_side"],
        view["dispute"]["support_opened"],
    ) == (
        "NOT_PUBLISHED",
        "SELLER",
        True,
    )
    # The V5 routes neither open nor resolve a hire dispute.
    async with system_session("test: v5 guards") as db:
        v5 = DisputeService(db, get_settings())
        with pytest.raises(Exception, match="hire"):
            await v5.resolve(
                uuid.UUID(view["dispute"]["id"]), outcome="UPHELD", note="x", admin_label="t"
            )
        with pytest.raises(Exception, match="hire"):
            await v5.open(
                _id(shop),
                kind="NOT_PUBLISHED",
                summary="The post is gone",
                contract_id=uuid.uuid4(),
            )

    listed = (await client.get("/v1/admin/hire-disputes", headers=ADMIN)).json()["items"]
    mine = next(i for i in listed if i["hire_id"] == hire["id"])
    assert mine["suggestion"]["release_paisa"] == 0 and mine["reserved_paisa"] == 440_000
    # It is decided with the hire's money, so the list of deal disputes leaves it out.
    deals = await client.get(
        "/v1/admin/market/disputes", params={"state": mine["state"]}, headers=ADMIN
    )
    assert mine["id"] not in [row["id"] for row in deals.json()["items"]]
    seller_before = await _balances(_id(shop))
    decided = await client.post(
        f"/v1/admin/hire-disputes/{mine['id']}/resolve",
        json={"outcome": "UPHELD", "note": "Never went live", "release_paisa": 0},
        headers=ADMIN,
    )
    assert decided.status_code == 200, decided.text
    after = (await client.get(path, headers=shop_h)).json()
    assert (after["state"], after["dispute"]["state"], after["reserved_paisa"]) == (
        "RESOLVED",
        "RESOLVED",
        0,
    )
    seller_after = await _balances(_id(shop))
    assert seller_after["SELLER_WALLET"] - seller_before["SELLER_WALLET"] == 440_000
    await _invariants_ok()
    again = await client.post(
        f"/v1/admin/hire-disputes/{mine['id']}/resolve",
        json={"outcome": "UPHELD", "note": "again"},
        headers=ADMIN,
    )
    assert again.status_code == 409
    await _deliver(shop)
    assert "HIRE_DISPUTE_RESOLVED" in await _notices(_id(creator))


@pytest.mark.usefixtures("admin_client", "creator_fee")
async def test_a_seller_dispute_freezes_the_money_until_support_splits_or_resumes(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = hire_fakes["youtube"]
    shop = await _seller(client)
    shop_h = auth_header(shop)
    creator, hire, video = await _published(client, shop, yt)
    path = f"/v1/hires/{hire['id']}"
    studio = auth_header(creator)
    refused = await client.post(
        f"{path}/disputes",
        json={"kind": "DELIVERABLE_QUALITY", "summary": "Not what we agreed"},
        headers=studio,
    )
    assert refused.status_code == 422  # a creator disputes readings, not quality
    opened = await client.post(
        f"{path}/disputes",
        json={
            "kind": "DELIVERABLE_QUALITY",
            "summary": "The segment is 5 seconds, not 30; call 01711-223344",
        },
        headers=shop_h,
    )
    assert opened.status_code == 201, opened.text
    assert opened.json()["state"] == "DISPUTED"
    assert "223344" not in opened.json()["dispute"]["summary"]
    twice = await client.post(
        f"{path}/disputes",
        json={"kind": "METRICS", "summary": "Views look odd here"},
        headers=shop_h,
    )
    assert twice.status_code == 409
    published = await _published_at(hire["id"])
    video.views = 30_000
    await _settle(published + timedelta(days=8))
    async with system_session("test: frozen") as db:
        frozen = await db.scalar(
            sa.select(HireSettlement).where(HireSettlement.hire_id == uuid.UUID(hire["id"]))
        )
    assert frozen is None  # nothing settles while disputed

    listed = (await client.get("/v1/admin/hire-disputes", headers=ADMIN)).json()["items"]
    mine = next(i for i in listed if i["hire_id"] == hire["id"])
    assert mine["suggestion"]["basis"] in ("SETTLE", "AWAITING_READING")
    creator_before = await _balances(_id(creator))
    split = await client.post(
        f"/v1/admin/hire-disputes/{mine['id']}/resolve",
        json={
            "outcome": "PARTIAL",
            "note": "Half: the segment was short",
            "release_paisa": 200_000,
        },
        headers=ADMIN,
    )
    assert split.json()["release_paisa"] == 200_000, split.text
    view = (await client.get(path, headers=shop_h)).json()
    assert (view["state"], view["settlement"]["kind"], view["reserved_paisa"]) == (
        "RESOLVED",
        "DISPUTE",
        0,
    )
    creator_after = await _balances(_id(creator))
    assert (
        creator_after["CREATOR_AVAILABLE"] - creator_before.get("CREATOR_AVAILABLE", 0) == 190_000
    )
    await _invariants_ok()

    # Readings questioned, support finds nothing: the hire goes back to measuring.
    other, second, _ = await _published(client, shop, yt)
    second_path = f"/v1/hires/{second['id']}"
    await client.post(
        f"{second_path}/disputes",
        json={"kind": "METRICS", "summary": "Views jumped overnight"},
        headers=auth_header(other),
    )
    listed = (await client.get("/v1/admin/hire-disputes", headers=ADMIN)).json()["items"]
    theirs = next(i for i in listed if i["hire_id"] == second["id"])
    back = await client.post(
        f"/v1/admin/hire-disputes/{theirs['id']}/resolve",
        json={"outcome": "REJECTED", "note": "Normal growth", "resume": True},
        headers=ADMIN,
    )
    assert back.status_code == 200, back.text
    resumed = (await client.get(second_path, headers=shop_h)).json()
    assert resumed["state"] == "MEASURING"
    assert resumed["timeline"][-1]["event"] == "DISPUTE_RESOLVED"


async def test_the_campaign_dashboard_adds_up_each_hire(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = hire_fakes["youtube"]
    shop = await _seller(client)
    shop_h = auth_header(shop)
    campaign = await open_campaign(client, shop)
    creator = await ready_creator(client)
    channel = await _prove(client, creator, yt)
    bid = (await submit(client, creator, campaign, price=300_000)).json()
    hired = (await client.post(f"/v1/hire/bids/{bid['id']}/accept", json={}, headers=shop_h)).json()
    await _deposit(client, shop, 330_000)
    path = f"/v1/hires/{hired['id']}"
    funded = await client.post(f"{path}/fund", headers=shop_h)
    assert funded.json()["state"] == "FUNDED", funded.text
    studio = auth_header(creator)
    sent = await client.post(f"{path}/drafts", json={"url": "https://drive.test/d"}, headers=studio)
    await client.post(f"{path}/drafts/{sent.json()['deliverable']['id']}/approve", headers=shop_h)
    # The brief's publish window opens in two weeks: open it now for the test.
    async with system_session("test: publish window") as db:
        await db.execute(
            sa.update(Hire).where(Hire.id == uuid.UUID(hired["id"])).values(publish_from=None)
        )
    video_id = _video_id()
    yt.add_video(video_id, channel, views=12_000)
    posted = await client.post(
        f"{path}/publish",
        json={"url": f"https://youtu.be/{video_id}", "disclosure": True},
        headers=studio,
    )
    assert posted.status_code == 200, posted.text
    await _due(utc_now() + timedelta(hours=2))
    async with system_session("test: link counters") as db:
        await db.execute(
            sa.update(MarketTrackingLink)
            .where(MarketTrackingLink.hire_id == uuid.UUID(hired["id"]))
            .values(clicks_total=130, clicks_human=110)
        )
    board = await client.get(f"/v1/hire/campaigns/{campaign['id']}/dashboard", headers=shop_h)
    assert board.status_code == 200, board.text
    (row,) = board.json()["items"]
    assert (row["views"], row["views_level"], row["clicks_human"], row["committed_paisa"]) == (
        12_000,
        "L1",
        110,
        330_000,
    )
    assert row["per_1000_views_paisa"] == 330_000 * 1000 // 12_000
    assert board.json()["totals"]["hires"] == 1 and row["creator"]
    outsider = await _seller(client)
    gone = await client.get(
        f"/v1/hire/campaigns/{campaign['id']}/dashboard", headers=auth_header(outsider)
    )
    assert gone.status_code == 404
    assert (
        await client.get(f"/v1/hire/campaigns/{campaign['id']}/dashboard", headers=studio)
    ).status_code == 403


@pytest.mark.usefixtures("ai_on")
async def test_ai_script_and_review_notes_fill_schemas_and_are_metered(
    client: AsyncClient, fake: FakeMarketAiClient
) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    hire = await _funded(client, shop, creator)
    shop_h, studio = auth_header(shop), auth_header(creator)
    script = await client.post(
        "/v1/ai/script", json={"hire_id": hire["id"], "duration_s": 30}, headers=studio
    )
    body = script.json()
    assert body["available"] is True, body
    assert "223344" not in body["draft"]["hook"] and len(body["draft"]["lines"]) == 3
    wrong = await client.post(
        "/v1/ai/script", json={"hire_id": hire["id"], "duration_s": 60}, headers=studio
    )
    assert wrong.json() == {"available": False}  # the answer was for 30 s
    early = await client.post(
        "/v1/ai/review-notes",
        json={"hire_id": hire["id"], "feedback": "collar not visible"},
        headers=shop_h,
    )
    assert early.status_code == 409  # no draft to review yet
    path = f"/v1/hires/{hire['id']}"
    await client.post(f"{path}/drafts", json={"url": "https://drive.test/d"}, headers=studio)
    notes = await client.post(
        "/v1/ai/review-notes",
        json={"hire_id": hire["id"], "feedback": "collar not visible, price said twice"},
        headers=shop_h,
    )
    assert notes.json()["draft"]["notes"][0].startswith("Show the collar"), notes.text
    outsider = await ready_creator(client)
    stolen = await client.post(
        "/v1/ai/script", json={"hire_id": hire["id"]}, headers=auth_header(outsider)
    )
    assert stolen.status_code == 404
    async with system_session("test: ai usage") as db:
        purposes = {
            row.purpose
            for row in (
                await db.scalars(
                    sa.select(AiUsage).where(AiUsage.tenant_id.in_([_id(shop), _id(creator)]))
                )
            ).all()
        }
    assert {"hire_script", "hire_review"} <= purposes
    assert len(fake.calls) >= 3
