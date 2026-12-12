"""V6 WP-H6.2: Opportunities and Explore events on the V5 discovery pipeline
(spec §2.10.12): who may report what, dedupe, the rollup into the two V6 entity types,
the outbox's own events once each, and what the ranking does with them."""

from __future__ import annotations

import uuid
from collections import Counter
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.cache import get_cache
from app.common.feature_flags import FlagKey
from app.core.config import Settings
from app.db.session import system_session
from app.discovery.events import BUFFER_KEY, Event
from app.discovery.hire import signals
from app.discovery.hire.match import MIN_IMPRESSIONS, score_opening
from app.discovery.hire.signals import BRIEF, CREATOR, Counts
from app.discovery.models import COUNTER_COLUMNS, DiscoveryItemDaily, DiscoverySample
from app.discovery.rerank import needs_exposure
from app.discovery.rollup import fold
from app.discovery.scoring import Viewer
from app.discovery.vectors import fallback_sketch
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_admin import BOOTSTRAP_TOKEN, admin_client  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import open_campaign, ready_creator, submit
from tests.test_hire_match import NOW, _opening
from tests.test_hires import _deliver, _id, _offer_body
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_supply import _seller, market_flags  # noqa: F401

# -------------------------------------------------------------------- pure ---


def test_a_hire_line_survives_the_buffer_and_v5_lines_are_unchanged() -> None:
    line = Event(type="open", kind="h", at=1.0, surface="explore", slug="rima", entity=CREATOR)
    assert Event.loads(line.dumps()) == line
    v5 = Event(type="open", kind="c", at=1.0, listing="x", surface="for_you")
    assert '"et"' not in v5.dumps() and '"e"' not in v5.dumps()
    assert set(signals._COLUMN.values()) <= set(COUNTER_COLUMNS)
    assert all(len(surface) <= 16 for surface in signals.SURFACES)
    assert len(BRIEF) <= 16 and len(CREATOR) <= 16


def _scored(bids: int = 0, **seen: int) -> Any:
    viewer = Viewer(id="me", niches=("kids",), interest=fallback_sketch("kids"))
    return score_opening(
        viewer,
        _opening(bids=bids),
        fair=300_000,
        seller_lb=None,
        hired=0,
        decided=0,
        now=NOW,
        seen=Counts(**seen),
    )


def test_what_was_seen_moves_a_brief_and_half_a_count_does_not() -> None:
    base = _scored()
    liked = _scored(bids=4, impressions=40, opens=20)
    assert liked.p_open > base.p_open and liked.p_take > base.p_take
    assert liked.score > _scored(bids=4).score
    assert _scored(impressions=400, opens=2).score < base.score  # seen and passed over
    assert _scored(impressions=400, opens=200).p_take < base.p_take  # read, never answered
    # Two bids but no events (an app from before H6): successes alone change nothing.
    assert _scored(bids=2).p_open == base.p_open and _scored(bids=2).p_take == base.p_take
    assert _scored(bids=2, impressions=5, opens=1).p_take == base.p_take
    # A young brief is owed V5's minimum, or five bids, whichever comes first.
    for young, owed in ((_scored(), True), (_scored(bids=5), False)):
        young.item.live_hours = 10.0
        assert needs_exposure(young.item, min_impressions=MIN_IMPRESSIONS) is owed
    assert _scored(impressions=MIN_IMPRESSIONS).item.live_impressions == MIN_IMPRESSIONS
    assert _scored(bids=1).item.live_impressions == MIN_IMPRESSIONS // 5


# --------------------------------------------------------------------- flow ---


async def _send(client: AsyncClient, who: dict[str, Any], events: list[dict[str, Any]]) -> Any:
    return await client.post("/v1/hire/events", json={"events": events}, headers=auth_header(who))


async def _rollup(settings: Settings) -> None:
    """The five-minute job on what this test buffered."""
    lines = await get_cache().list_pop(BUFFER_KEY, 1000)
    events = [e for line in lines if (e := Event.loads(line)) is not None]
    async with system_session("test: hire rollup") as db:
        await fold(db, settings, events)


async def _counts(entity: str, key: uuid.UUID) -> dict[str, Counter[str]]:
    async with system_session("test: hire counters") as db:
        rows = await db.scalars(
            sa.select(DiscoveryItemDaily).where(
                DiscoveryItemDaily.entity_type == entity, DiscoveryItemDaily.entity_id == key
            )
        )
        return {
            r.surface: Counter({c: n for c in COUNTER_COLUMNS if (n := int(getattr(r, c) or 0))})
            for r in rows.all()
        }


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_a_creator_reports_briefs_a_shop_reports_creators(
    client: AsyncClient, settings: Settings
) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    campaign = await open_campaign(client, shop)
    feed = (await client.get("/v1/opportunities", headers=auth_header(creator))).json()
    assert feed["model_version"] == signals.VERSION and len(feed["request_id"]) == 20
    seen = {"type": "impression", "surface": "opportunities", "campaign_id": campaign["id"]}
    sent = await _send(
        client,
        creator,
        [
            {**seen, "id": "i1", "platform": "web"},
            {**seen, "id": "i1"},  # the same event again
            {**seen, "type": "open", "id": "o1"},
            {**seen, "type": "bid", "id": "b1"},  # the bid itself says so, not the client
            {**seen, "surface": "explore", "id": "e1"},  # a shop's list
            {**seen, "campaign_id": "not-an-id", "id": "x1"},
            {**seen, "campaign_id": str(uuid.uuid4()), "id": "ghost"},  # no such brief
        ],
    )
    assert sent.status_code == 200, sent.text
    assert sent.json() == {"accepted": 3, "duplicate": 1, "rejected": 3}
    look = {"type": "impression", "surface": "explore", "creator_handle": f"@{creator['handle']}"}
    from_shop = await _send(
        client,
        shop,
        [
            {**look, "id": "1"},
            {**look, "type": "open", "surface": "brief_creators", "id": "2"},
            {**look, "creator_handle": "nobody-here", "id": "3"},
            {**seen, "id": "4"},  # a creator's list
        ],
    )
    assert from_shop.json() == {"accepted": 3, "duplicate": 0, "rejected": 1}
    lines = await get_cache().list_length(BUFFER_KEY)
    assert lines == 6
    await _rollup(settings)

    brief = await _counts(BRIEF, uuid.UUID(campaign["id"]))
    assert brief == {
        "all": Counter(impressions=1, opens=1),
        "opportunities": Counter(impressions=1, opens=1),
    }
    person = await _counts(CREATOR, _id(creator))
    assert person["all"] == Counter(impressions=1, opens=1)
    assert person["explore"] == Counter(impressions=1)
    assert person["brief_creators"] == Counter(opens=1)
    async with system_session("test: no samples, nothing on V5's entities") as db:
        rows = await db.scalar(
            sa.select(sa.func.count())
            .select_from(DiscoverySample)
            .where(DiscoverySample.viewer_tenant_id.in_([_id(shop), _id(creator)]))
        )
        v5 = await db.scalar(
            sa.select(sa.func.count())
            .select_from(DiscoveryItemDaily)
            .where(
                DiscoveryItemDaily.entity_type.in_(("LISTING", "CREATOR")),
                DiscoveryItemDaily.entity_id.in_([_id(creator), uuid.UUID(campaign["id"])]),
            )
        )
        assert (rows, v5) == (0, 0)
        assert await signals.brief_counts(db, [uuid.UUID(campaign["id"])]) == {
            uuid.UUID(campaign["id"]): Counts(1, 1)
        }


@pytest.mark.usefixtures("admin_client", "market_flags", "hire_fakes", "escrow_on")
async def test_bids_invites_offers_and_hires_count_once(
    client: AsyncClient, settings: Settings
) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    studio, desk = auth_header(creator), auth_header(shop)
    campaign = await open_campaign(client, shop)
    invited = await client.post(
        f"/v1/hire/campaigns/{campaign['id']}/invites",
        json={"handles": [creator["handle"]]},
        headers=desk,
    )
    assert invited.status_code == 200, invited.text
    bid = await submit(client, creator, campaign)
    assert bid.status_code == 201, bid.text
    other = await ready_creator(client, "Declined")
    second = await submit(client, other, campaign)
    refused = await client.post(
        f"/v1/hire/bids/{second.json()['id']}/decline", json={}, headers=desk
    )
    assert refused.status_code == 200, refused.text
    hired = await client.post(f"/v1/hire/bids/{bid.json()['id']}/accept", json={}, headers=desk)
    assert hired.status_code == 201, hired.text
    direct = await client.post("/v1/hires", json=await _offer_body(other), headers=desk)
    assert direct.status_code == 201, direct.text
    no = await client.post(
        f"/v1/hires/{direct.json()['id']}/decline", json={}, headers=auth_header(other)
    )
    assert no.status_code == 200, no.text
    await _deliver(shop)
    await _deliver(shop)  # the outbox delivers at least once; a counter counts once
    await _rollup(settings)

    brief = (await _counts(BRIEF, uuid.UUID(campaign["id"])))["all"]
    assert brief == Counter(applies=2, takes=1, hides=1)
    assert (await _counts(CREATOR, _id(creator)))["all"] == Counter(applies=1, takes=1)
    assert (await _counts(CREATOR, _id(other)))["all"] == Counter(applies=1, hides=1)
    assert studio != desk
    page = await client.get(
        "/v1/admin/hire-campaigns/funnel?days=7", headers={"X-Admin-Token": BOOTSTRAP_TOKEN}
    )
    assert page.status_code == 200, page.text
    total = next(i for i in page.json()["items"] if (i["entity"], i["surface"]) == (BRIEF, "all"))
    assert total["asked"] >= 2 and total["hired"] >= 1 and total["declined"] >= 1


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_the_kill_switch_and_the_limit(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    creator = await ready_creator(client)
    monkeypatch.setattr("app.api.v1.hire_signals.EVENT_BATCHES_PER_MINUTE", 2)
    assert (await _send(client, creator, [])).status_code == 200
    assert (await _send(client, creator, [])).status_code == 200
    assert (await _send(client, creator, [])).status_code == 429
    # Events follow their lists (WP "Two personas" follow-up): the browsing kill switch
    # closes them, hire access does not.
    await set_flags([str(FlagKey.HIRE_ENABLED)], enabled=False)
    assert (await _send(client, creator, [])).status_code == 429  # let in, then limited
    await set_flags([str(FlagKey.CREATOR_EXPLORE_ENABLED)], enabled=False)
    off = await _send(client, creator, [])
    assert off.status_code == 403 and off.json()["code"] == "HIRE_DISABLED"


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_explore_pages_are_limited_per_shop(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop = await _seller(client)
    monkeypatch.setattr("app.api.v1.explore.EXPLORE_PER_MINUTE", 2)
    for _ in range(2):
        assert (
            await client.get("/v1/creators/explore", headers=auth_header(shop))
        ).status_code == 200
    limited = await client.get("/v1/creators/explore", headers=auth_header(shop))
    assert limited.status_code == 429
    other = await client.get("/v1/creators/explore", headers=auth_header(await _seller(client)))
    assert other.status_code == 200
