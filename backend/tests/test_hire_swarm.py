"""V6 WP-H4: swarm campaigns (spec §5, H12, §2.10.7).

One brief, one fixed FLAT price, N slots: ``slots × (price + fee)`` is reserved when
it opens; a qualified creator joins and is hired and funded at once; a slot given back
while the intake is open goes back to the campaign; unfilled slots are refunded when
the intake ends. Never an auction: bids are refused. The ledger stays balanced.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.feature_flags import FeatureFlag, FlagKey
from app.common.outbox import OutboxEvent, OutboxTopic
from app.db.session import system_session
from app.hire_campaigns.brief import Brief, problems
from app.hire_campaigns.models import SWARM_TABLES, HireCampaign
from app.hire_campaigns.service import campaigns_due
from app.realtime.topics import TABLE_TOPICS
from app.worker.jobs import HANDLERS
from tests.conftest_commerce import grant_plan
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import ready_creator, submit
from tests.test_hire_campaigns import NOW, _post, brief
from tests.test_hires import _id, _notices
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_sponsored import _balances, _deposit, _invariants_ok
from tests.test_market_supply import _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")

PRICE = 200_000
#: PRO: 5 % seller fee on each slot.
SLOT_COST = PRICE + PRICE * 1000 // 10_000


def swarm(slots: int | None = 3, **changes: Any) -> dict[str, Any]:
    shape: dict[str, Any] = {
        "pricing_mode": "SWARM",
        "pricing_models": ["FLAT"],
        "fixed_terms": {"model": "FLAT", "price_paisa": PRICE},
        "slots": slots,
        "budget_paisa": (slots or 1) * PRICE,
        "per_creator_max_paisa": PRICE,
        "items": [{"format": "SHORT_VIDEO", "platforms": ["youtube", "tiktok"]}],
    }
    return brief(**{**shape, **changes})


@pytest_asyncio.fixture
async def swarm_on() -> Any:
    key = str(FlagKey.HIRE_SWARM_ENABLED)
    await set_flags([key])
    try:
        yield
    finally:
        async with system_session("test cleanup: swarm flag") as db:
            await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == key))


def _why(body: dict[str, Any]) -> set[tuple[str, str]]:
    return {(p["field"], p["reason"]) for p in problems(Brief.model_validate(body), now=NOW)}


def test_a_swarm_is_one_fixed_price_times_its_slots() -> None:
    assert _why(swarm()) == set()
    assert ("slots", "required") in _why(swarm(slots=None))
    assert ("budget_paisa", "swarm_slots_times_price") in _why(swarm(budget_paisa=700_000))
    two = swarm(items=[{"format": "SHORT_VIDEO", "platforms": ["youtube"]}] * 2)
    assert ("items", "swarm_one_item") in _why(two)
    cpm = swarm(
        pricing_models=["CPM"],
        fixed_terms={"model": "CPM", "rate_per_1000_paisa": 10_000, "cap_paisa": PRICE},
    )
    assert ("fixed_terms", "swarm_flat_only") in _why(cpm)  # H12: never views-priced
    assert ("slots", "swarm_only") in _why(brief(slots=3))
    assert SWARM_TABLES == ("swarm_slots",) and TABLE_TOPICS["swarm_slots"]


async def _campaign(row_id: str) -> HireCampaign:
    async with system_session("test: swarm campaign") as db:
        row = await db.get(HireCampaign, uuid.UUID(row_id))
        assert row is not None
        return row


async def _deliver_all(tenant_id: uuid.UUID) -> None:
    topics = [str(t) for t in (OutboxTopic.HIRE_CAMPAIGN_CHANGED, OutboxTopic.HIRE_CHANGED)]
    async with system_session("test: swarm events") as db:
        events = (
            await db.scalars(
                sa.select(OutboxEvent)
                .where(OutboxEvent.topic.in_(topics), OutboxEvent.tenant_id == tenant_id)
                .order_by(OutboxEvent.created_at)
            )
        ).all()
    for event in events:
        async with system_session("test: swarm handler") as db:
            await HANDLERS[event.topic](db, event)


async def _join(client: AsyncClient, creator: dict[str, Any], campaign_id: str, **body: Any) -> Any:
    return await client.post(
        f"/v1/opportunities/{campaign_id}/join",
        json={"platform": "youtube", **body},
        headers=auth_header(creator),
    )


@pytest.mark.usefixtures("escrow_on", "swarm_on")
async def test_creators_join_a_funded_swarm_and_free_slots_reopen(client: AsyncClient) -> None:
    shop = await _seller(client)
    shop_h = auth_header(shop)
    made = await _post(client, shop, swarm())
    publish = f"/v1/hire/campaigns/{made['id']}/publish"
    free_plan = await client.post(publish, headers=shop_h)
    assert free_plan.status_code in (402, 403), free_plan.text  # swarm is a PRO feature
    await grant_plan(shop["tenant_id"], "pro")
    short = await client.post(publish, headers=shop_h)
    assert short.json()["code"] == "MARKET_INSUFFICIENT_BALANCE", short.text
    await _deposit(client, shop, 3 * SLOT_COST + 50_000)
    opened = await client.post(publish, headers=shop_h)
    assert opened.status_code == 200, opened.text
    money = opened.json()["swarm"]
    assert money["slots"] == 3 and money["funded_paisa"] == 3 * SLOT_COST
    assert money["unassigned_paisa"] == 3 * SLOT_COST and money["fee_bps"] == 1000
    wallet = await _balances(_id(shop))
    assert (wallet["SELLER_WALLET"], wallet["SELLER_RESERVE"]) == (50_000, 3 * SLOT_COST)

    a, b, c, d = [await ready_creator(client, name) for name in ("Asha", "Bina", "Chumki", "Dina")]
    seen = await client.get(f"/v1/opportunities/{made['id']}", headers=auth_header(a))
    assert seen.json()["swarm"] == {
        "slots": 3,
        "slots_filled": 0,
        "slots_left": 3,
        "slot_price_paisa": PRICE,
    }
    bid = await submit(client, a, made, terms=None)
    assert bid.status_code == 409 and bid.json()["details"]["reason"] == "join_instead"
    wrong = await _join(client, a, made["id"], platform="instagram")
    assert wrong.status_code == 422 and wrong.json()["details"]["reason"] == "not_in_brief"

    joined = await _join(client, a, made["id"])
    assert joined.status_code == 201, joined.text
    hire = joined.json()["hire"]
    assert (hire["state"], hire["source"], hire["campaign_id"]) == ("FUNDED", "SWARM", made["id"])
    assert hire["link_code"] and joined.json()["slot"]["position"] == 1
    again = await _join(client, a, made["id"])
    assert again.status_code == 409 and again.json()["details"]["reason"] == "joined"
    second = await _join(client, b, made["id"], platform="tiktok")
    assert second.status_code == 201, second.text
    assert (await _join(client, c, made["id"])).status_code == 201
    full = await _join(client, d, made["id"])
    assert full.status_code == 409 and full.json()["details"]["reason"] == "slots_full"
    assert (await _campaign(made["id"])).swarm_pool_paisa == 0

    # Bina gives the slot back before a draft: the money returns to the campaign.
    back = await client.post(
        f"/v1/hires/{second.json()['hire']['id']}/cancel", json={}, headers=auth_header(b)
    )
    assert back.status_code == 200 and back.json()["state"] == "CANCELLED", back.text
    row = await _campaign(made["id"])
    assert (row.slots_filled, row.swarm_pool_paisa) == (2, SLOT_COST)
    assert (await _balances(_id(shop)))["SELLER_WALLET"] == 50_000  # not refunded: reopened
    assert (await _join(client, d, made["id"])).status_code == 201

    slots = await client.get(f"/v1/hire/campaigns/{made['id']}/slots", headers=shop_h)
    states = sorted((s["state"], s["handle"]) for s in slots.json()["items"])
    assert [s for s, _h in states] == ["FILLED", "FILLED", "FILLED", "RELEASED"]
    assert {h for _s, h in states} == {a["handle"], b["handle"], c["handle"], d["handle"]}
    outsider = await client.get(
        f"/v1/hire/campaigns/{made['id']}/slots", headers=auth_header(await _seller(client))
    )
    assert outsider.status_code == 404
    await _deliver_all(_id(shop))
    assert (await _notices(_id(shop))).count("HIRE_JOINED") == 4
    assert "HIRE_FUNDED" in await _notices(_id(a))
    await _invariants_ok()


@pytest.mark.usefixtures("escrow_on", "swarm_on")
async def test_unfilled_slots_go_back_when_the_intake_ends(client: AsyncClient) -> None:
    shop = await _seller(client)
    await grant_plan(shop["tenant_id"], "pro")
    await _deposit(client, shop, 8 * SLOT_COST)
    shop_h = auth_header(shop)
    first = await _post(client, shop, swarm(slots=4))
    assert (
        await client.post(f"/v1/hire/campaigns/{first['id']}/publish", headers=shop_h)
    ).status_code == 200
    creator = await ready_creator(client, "Eva")
    assert (await _join(client, creator, first["id"])).status_code == 201
    # The intake ends at apply_until: three empty slots and their fees come back.
    async with system_session("test: campaigns due") as db:
        await campaigns_due(db, (await _campaign(first["id"])).apply_until + timedelta(minutes=1))
    row = await _campaign(first["id"])
    assert (row.state, row.swarm_pool_paisa, row.swarm_refunded_paisa) == (
        "RUNNING",
        0,
        3 * SLOT_COST,
    )
    assert (await _balances(_id(shop)))["SELLER_WALLET"] == 8 * SLOT_COST - SLOT_COST

    # Closed early with nobody in: everything comes back at once.
    second = await _post(client, shop, swarm(slots=2))
    assert (
        await client.post(f"/v1/hire/campaigns/{second['id']}/publish", headers=shop_h)
    ).status_code == 200
    closed = await client.post(f"/v1/hire/campaigns/{second['id']}/close", headers=shop_h)
    assert closed.json()["swarm"]["refunded_paisa"] == 2 * SLOT_COST
    late = await _join(client, await ready_creator(client, "Fima"), second["id"])
    assert late.status_code == 404  # no longer open
    await _deliver_all(_id(shop))
    assert (await _notices(_id(shop))).count("CAMPAIGN_SLOTS_REFUNDED") == 2
    await _invariants_ok()


async def test_swarm_needs_its_flag(client: AsyncClient) -> None:
    shop = await _seller(client)
    await grant_plan(shop["tenant_id"], "pro")
    made = await _post(client, shop, swarm())
    off = await client.post(f"/v1/hire/campaigns/{made['id']}/publish", headers=auth_header(shop))
    assert off.status_code == 403 and off.json()["code"] == "HIRE_DISABLED"
