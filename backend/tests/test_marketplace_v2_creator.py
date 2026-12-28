"""Marketplace V2, M3: what Creator Home and the shop profile read. The creator's own
numbers in one read, what each deal brought, the shop behind a deal, and a shop's look at
its own profile."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.core.clock import utc_now
from app.db.session import get_engine, system_session
from app.discovery.models import DiscoveryEntityStats
from app.hires.models import Hire, HireMilestone
from app.market.deal_models import MarketInvite
from app.market.models import SellerMarketSettings
from app.market_ledger.models import MarketStatement
from tests.review_support import hire
from tests.test_auth_flow import auth_header
from tests.test_discovery_api import _deal as _public_deal
from tests.test_market_analytics import _days_ago, _seed
from tests.test_market_attribution import _deal
from tests.test_market_deals import _live, _ready
from tests.test_market_supply import _project, _seller, market_flags  # noqa: F401  (fixture)
from tests.test_marketplace_v2_reads import _approve

pytestmark = pytest.mark.usefixtures("market_flags")

COUNTS = "/v1/market/creator/counts"


def _id(who: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(str(who["tenant_id"]))


async def _read(client: AsyncClient, who: Any, path: str) -> Any:
    answer = await client.get(path, headers=auth_header(who))
    assert answer.status_code == 200, answer.text
    return answer.json()


@pytest.fixture
def reads(settings: Any) -> Iterator[list[str]]:
    seen: list[str] = []
    engine = get_engine(settings).sync_engine

    def record(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if statement.lstrip().upper().startswith(("SELECT", "WITH")) and (
            "FROM feature_flags" not in statement
        ):
            seen.append(statement)

    sa.event.listen(engine, "after_cursor_execute", record)
    yield seen
    sa.event.remove(engine, "after_cursor_execute", record)


async def test_what_waits_for_a_creator_is_one_read(client: AsyncClient, reads: list[str]) -> None:
    deal = await _deal(client)
    shop, creator = deal["shop"], deal["creator"]
    seller, me, now = _id(shop), _id(creator), utc_now()
    empty = await _read(client, await _ready(client), COUNTS)
    assert not any(empty.values())

    await _seed(
        deal,
        [
            {"at": _days_ago(0), "status": "PENDING", "commission": 0},
            {"at": _days_ago(6), "status": "DELIVERED", "commission": 700},
            {"at": _days_ago(8), "status": "DELIVERED", "commission": 700},  # last week's
        ],
    )
    thread = await client.post(
        "/v1/market/threads",
        json={"listing_id": deal["listing"]["id"]},
        headers=auth_header(creator),
    )
    sent = await client.post(
        f"/v1/market/threads/{thread.json()['id']}/messages",
        json={"body": "Shukrobar post korben?"},
        headers=auth_header(shop),
    )
    assert sent.status_code == 201, sent.text
    other = await _live(client, shop)
    soon = now + timedelta(days=1)
    await hire(seller, me, state="IN_PROGRESS", title="Later video")
    first = await hire(seller, me, state="REVISION_REQUESTED", title="First video")
    offered = await hire(seller, me, state="OFFERED")
    await hire(seller, me, state="OFFERED")  # nobody answered in time
    async with system_session("test: what waits") as db:
        for one, values in ((first, {"draft_due_at": now}), (offered, {"respond_by": soon})):
            await db.execute(sa.update(Hire).where(Hire.id == one).values(**values))
        await db.execute(
            sa.update(Hire)
            .where(Hire.title == "Later video", Hire.creator_tenant_id == me)
            .values(draft_due_at=soon)
        )
        both = {"seller_tenant_id": seller, "creator_tenant_id": me}
        for at in (soon, now - timedelta(days=1)):
            db.add(MarketInvite(**both, listing_id=uuid.UUID(other["id"]), expires_at=at))
        for weeks, state in enumerate(("OPEN", "PAID_MARKED")):
            end = now - timedelta(days=7 * weeks)
            db.add(
                MarketStatement(
                    **both,
                    period_start=end - timedelta(days=7),
                    period_end=end,
                    due_at=soon,
                    state=state,
                )
            )
        for kind, state in (("ADVANCE", "MARKED"), ("FINAL", "DUE"), ("RETURN", "MARKED")):
            db.add(
                HireMilestone(
                    **both, hire_id=first, kind=kind, state=state, amount_paisa=100, due_at=soon
                )
            )

    reads.clear()
    await _read(client, creator, "/v1/market/invites")
    counts = await _read(client, creator, COUNTS)
    assert counts.pop("draft_due_at")
    assert counts == {
        "orders_week": 2,
        "unread": 1,
        "unread_from": counts["unread_from"],
        "invites": 1,
        "contracts": 1,
        "hires": 4,
        "offers": 1,
        "drafts": 2,
        "draft_title": "First video",
        "statements": 1,
        "milestones": 1,
    }
    assert counts["unread_from"]
    assert sum("market_statements" in s for s in reads) == 1  # all of it in one statement

    # Another creator sees none of it, and a shop has its own read.
    assert not any((await _read(client, await _ready(client), COUNTS)).values())
    assert (await client.get(COUNTS, headers=auth_header(shop))).status_code == 403
    assert (await client.get(COUNTS)).status_code == 401


async def test_a_creator_sees_what_each_deal_brought(client: AsyncClient) -> None:
    deal = await _deal(client)
    await _seed(
        deal,
        [
            {"at": _days_ago(1), "status": "DELIVERED", "commission": 700},
            {"at": _days_ago(40), "status": "PARTIAL_DELIVERED", "commission": 700},
            {"at": _days_ago(2), "status": "RETURNED", "commission": 0},
        ],
    )
    [mine] = (await _read(client, deal["creator"], "/v1/market/contracts"))["items"]
    assert (mine["orders"], mine["delivered"]) == (3, 2)
    [theirs] = (await _read(client, deal["shop"], "/v1/market/contracts"))["items"]
    assert "orders" not in theirs  # a shop reads them per deal, with the money


async def test_a_deal_names_the_shop_whose_profile_opens(client: AsyncClient) -> None:
    shop, creator = await _seller(client), await _ready(client)
    listing = await _public_deal(client, shop)
    await _project(listing["id"])
    tenant = _id(shop)
    async with system_session("test: the shop's profile and numbers") as db:
        await db.execute(
            sa.update(SellerMarketSettings)
            .where(SellerMarketSettings.tenant_id == tenant)
            .values(city="Dhaka", shop_category="Fashion")
        )
        db.add(
            DiscoveryEntityStats(
                entity_type="SELLER",
                entity_id=str(tenant),
                params={"reviews": 2, "rating_avg": "4.5"},
            )
        )

    async def shops() -> list[Any]:
        feed = await _read(client, creator, "/v1/discovery/feed?surface=for_you")
        [one] = [i for i in feed["items"] if i.get("id") == listing["id"]]
        today = await _read(client, creator, "/v1/market/today")
        return [
            one["shop"],
            *(
                i["shop"]
                for i in today["matches"]["items"]
                if str(i["deal"]["id"]) == listing["id"]
            ),
        ]

    assert not any(await shops())  # not verified: creators cannot open its profile
    await _approve(shop)
    found = await shops()
    base = {"id": str(tenant), "city": "Dhaka", "category": "Fashion"}
    assert found[0] == {**base, "rating_avg": "4.5", "reviews": 2}
    assert all(item == base for item in found[1:])


async def test_a_skipped_deal_needs_no_reason(client: AsyncClient) -> None:
    shop, creator = await _seller(client), await _ready(client)
    listing = await _public_deal(client, shop)
    await _project(listing["id"])
    path, head = f"/v1/market/listings/{listing['id']}/hide", auth_header(creator)
    items = (await _read(client, creator, "/v1/market/today"))["matches"]["items"]
    assert str(items[0]["deal"]["id"]) == listing["id"] and not items[0]["passed"]
    where = {"surface": "matches", "request_id": items[0]["request_id"], "position": 1}
    assert (await client.post(path, json=where, headers=head)).json()["reason"] is None
    wrong = await client.post(path, json={**where, "reason": "BORED"}, headers=head)
    assert wrong.status_code == 422
    # Passed, and still in its place for the day.
    again = (await _read(client, creator, "/v1/market/today"))["matches"]["items"]
    assert [i["deal"]["id"] for i in again] == [i["deal"]["id"] for i in items]
    assert again[0]["passed"] is True


async def test_a_shop_sees_its_profile_as_a_creator_does(client: AsyncClient) -> None:
    shop, creator = await _seller(client), await _ready(client)
    listing = await _public_deal(client, shop)
    await _project(listing["id"])
    early = await _read(client, shop, "/v1/network/my-shop")  # before it is verified
    assert [d["id"] for d in early["deals"]] == [listing["id"]]
    tenant = await _approve(shop)
    seen = await _read(client, creator, f"/v1/network/brands/{tenant}")
    assert await _read(client, shop, "/v1/network/my-shop") == seen
    assert len(seen["since"]) == len("2026-12")
    # Its own and nobody else's: Brands stay the creators', and a creator has no shop.
    path = f"/v1/network/brands/{tenant}"
    assert (await client.get(path, headers=auth_header(shop))).status_code == 403
    refused = await client.get("/v1/network/my-shop", headers=auth_header(creator))
    assert refused.status_code == 403
