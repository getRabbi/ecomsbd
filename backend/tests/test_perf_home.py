"""Seller Home (Q-7): its reads stay few, however many deals and creators a shop has.

Every statement is a ~180 ms round trip from the API to the database, and Home sends
about fifteen reads at once over five connections. Each test counts a read's own
statements (the sign-in's are measured on a read that does nothing else).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.chat_orders.models import ChatIdentity, ChatOrderDraft
from app.consignments.models import Consignment, ConsignmentStatus
from app.core.clock import utc_now
from app.db.session import get_engine, system_session
from app.discovery import recommend
from app.integrations.models import IntegrationConnection
from app.orders.models import Order
from app.tenants.models import TenantUser
from tests.test_auth_flow import auth_header
from tests.test_discovery_api import _deal
from tests.test_market_analytics import _days_ago, _seed
from tests.test_market_attribution import _deal as _deal_with_creator
from tests.test_market_attribution import _order
from tests.test_market_deals import _live, _ready, _take
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("market_flags")


@pytest.fixture
def reads(settings: Any) -> Iterator[list[str]]:
    seen: list[str] = []
    engine = get_engine(settings).sync_engine

    def record(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        # Feature flags come from the process cache in production (off in tests).
        if statement.lstrip().upper().startswith(("SELECT", "WITH")) and (
            "FROM feature_flags" not in statement
        ):
            seen.append(statement)

    sa.event.listen(engine, "after_cursor_execute", record)
    yield seen
    sa.event.remove(engine, "after_cursor_execute", record)


async def _get(client: AsyncClient, reads: list[str], shop: Any, path: str) -> tuple[Any, int]:
    reads.clear()
    answer = await client.get(f"/v1{path}", headers=auth_header(shop))
    assert answer.status_code == 200, answer.text
    return answer.json(), len(reads)


async def test_lists_cost_the_same_for_one_row_or_three(
    client: AsyncClient, reads: list[str]
) -> None:
    shop = await _seller(client)
    creator = await _ready(client)
    first = await _live(client, shop)
    assert (await _take(client, creator, first)).status_code < 300
    _, listings_one = await _get(client, reads, shop, "/market/listings")
    _, contracts_one = await _get(client, reads, shop, "/market/contracts")
    for _ in range(2):
        another = await _live(client, shop)
        assert (await _take(client, creator, another)).status_code < 300

    listings, n = await _get(client, reads, shop, "/market/listings")
    assert n == listings_one and len(listings["items"]) == 3
    assert all(row["terms"] for row in listings["items"])
    contracts, n = await _get(client, reads, shop, "/market/contracts")
    assert n == contracts_one and len(contracts["items"]) == 3
    # Each contract keeps its own link and code.
    links = {row["links"][0]["code"] for row in contracts["items"]}
    codes = {row["promo_code"]["code"] for row in contracts["items"]}
    assert len(links) == 3 and len(codes) == 3


async def test_recommended_without_a_listing_is_the_newest_live_deal(
    client: AsyncClient,
) -> None:
    shop = await _seller(client)
    url = "/v1/discovery/creators/recommended"
    none = (await client.get(url, headers=auth_header(shop))).json()
    assert none["listing_id"] is None and none["items"] == []
    await _deal(client, shop)
    newest = await _deal(client, shop)
    creator = await _ready(client)
    body = (await client.get(url, headers=auth_header(shop))).json()
    assert body["listing_id"] == newest["id"]
    asked = await client.get(url, params={"listing_id": newest["id"]}, headers=auth_header(shop))
    assert asked.json() == body
    assert creator["handle"] in [row["handle"] for row in body["items"]]


async def test_creator_pool_is_kept_but_the_deal_is_read_fresh(
    client: AsyncClient, settings: Any, reads: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    shop = await _seller(client)
    listing = await _deal(client, shop)
    creator, other = await _ready(client), await _ready(client)
    monkeypatch.setattr(type(settings), "read_cache_ttl", property(lambda _: 30))
    monkeypatch.setattr(recommend, "_POOL", None)
    path = f"/discovery/creators/recommended?listing_id={listing['id']}"

    body, cold = await _get(client, reads, shop, path)
    assert {creator["handle"], other["handle"]} <= {row["handle"] for row in body["items"]}
    again, warm = await _get(client, reads, shop, path)
    assert again == body and warm <= cold - 4
    # A creator who takes the deal leaves the next answer at once, pool or not.
    assert (await _take(client, creator, listing)).status_code < 300
    after, _ = await _get(client, reads, shop, path)
    assert creator["handle"] not in {row["handle"] for row in after["items"]}
    # Another shop ranks from the same pool with its own scores: no shared picks.
    assert recommend._POOL is not None
    assert all(not p.chips and not p.score for p in recommend._POOL[1].creators)


async def test_overview_in_three_reads_with_the_same_numbers(
    client: AsyncClient, reads: list[str]
) -> None:
    deal = await _deal_with_creator(client)
    shop = deal["shop"]
    _, base = await _get(client, reads, shop, "/early-access")  # sign-in and one read
    await _seed(
        deal,
        [
            {"at": _days_ago(1), "status": "DELIVERED", "commission": 1_000},
            {"at": _days_ago(2), "status": "RETURNED", "commission": 0},
            {"at": _days_ago(9), "status": "DELIVERED", "commission": 700},
        ],
    )
    body, n = await _get(client, reads, shop, "/market/seller/overview?days=7")
    assert n <= base - 1 + 3
    assert (body["current"]["orders"], body["current"]["delivered"]) == (2, 1)
    assert body["current"]["delivery_rate_bps"] == 5000
    assert body["previous"]["orders"] == 1
    assert len(body["series"]) == 7 and sum(p["orders"] for p in body["series"]) == 2
    assert body["team_size"] == 1 and uuid.UUID(body["best"]["creator_tenant_id"])


async def test_today_is_home_in_fewer_reads(client: AsyncClient, reads: list[str]) -> None:
    shop = await _seller(client)
    home, many = await _get(client, reads, shop, "/analytics/home")
    today, few = await _get(client, reads, shop, "/analytics/today")
    assert few <= many - 2
    assert today == {key: home[key] for key in today}


async def _as_lists_count(client: AsyncClient, shop: Any) -> dict[str, int]:
    """Home's numbers the way the page used to make them, from the lists themselves."""

    async def items(path: str) -> list[dict[str, Any]]:
        answer = await client.get(f"/v1{path}", headers=auth_header(shop))
        assert answer.status_code == 200, answer.text
        body = answer.json()
        return body if isinstance(body, list) else body["items"]

    orders = await items("/orders?via_creator=true&status=CONFIRMED&limit=50")
    contracts = await items("/market/contracts")
    chats = (await client.get("/v1/chat-orders/summary", headers=auth_header(shop))).json()
    listings = await items("/market/listings")
    samples = await items("/market/sample-requests?state=PENDING")
    asked = len(await items("/market/applications?state=PENDING")) + len(samples)
    claims = await items("/market/attribution-claims?state=PENDING")
    return {
        "to_ship": sum(o["fulfillment_state"] == "NOT_BOOKED" for o in orders),
        "to_check": chats["ready"] + chats["needs_info"],
        "requests": len(await items("/market/applications?state=PENDING")),
        "unread": sum(t["unread"] for t in await items("/market/threads")),
        "couriers": len(await items("/couriers/accounts")),
        "contracts": len(contracts),
        "creators": len({c["counterpart"]["handle"] for c in contracts if c["status"] != "ENDED"}),
        "hires": 0,
        "listings": len(listings),
        # Seller final: the tabs of Work.
        "asked": asked + len(claims),
        "live": sum(row["status"] == "ACTIVE" for row in listings),
        "jobs": 0,
        "invites": sum(i["state"] == "PENDING" for i in await items("/market/invites")),
        "work": asked,
        "payments": len(await items("/market/statements?state=OPEN,OVERDUE")),
    }


async def test_home_counts_are_the_lists_counted_in_one_read(
    client: AsyncClient, reads: list[str]
) -> None:
    deal = await _deal_with_creator(client)
    shop, creator = deal["shop"], deal["creator"]
    tenant = uuid.UUID(str(shop["tenant_id"]))
    code = deal["contract"]["promo_code"]["code"]
    made = [await _order(client, deal, code=code, phone=f"0170000004{i}") for i in range(4)]
    ids = [uuid.UUID(r.json()["order"]["id"]) for r in made]

    # The same creator on a second deal, one who left, and one who asks to join a third.
    assert (await _take(client, creator, await _live(client, shop))).status_code < 300
    left = await _ready(client)
    taken = (await _take(client, left, await _live(client, shop))).json()
    ended = await client.post(
        f"/v1/market/contracts/{taken['id']}/end",
        json={"reason": "No time"},
        headers=auth_header(left),
    )
    assert ended.status_code == 200, ended.text
    asks = await _live(client, shop, deal_mode="APPROVAL")
    applied = await client.post(
        f"/v1/market/listings/{asks['id']}/apply",
        json={},
        headers=auth_header(await _ready(client)),
    )
    assert applied.status_code == 201, applied.text
    invited = await client.post(
        "/v1/market/invites",
        json={"listing_id": asks["id"], "handle": left["handle"]},
        headers=auth_header(shop),
    )
    assert invited.status_code == 201, invited.text
    chat = await client.post(
        "/v1/market/threads",
        json={"listing_id": deal["listing"]["id"]},
        headers=auth_header(creator),
    )
    for text in ("Kobe pathaben?", "Ar koyta ache?"):
        sent = await client.post(
            f"/v1/market/threads/{chat.json()['id']}/messages",
            json={"body": text},
            headers=auth_header(creator),
        )
        assert sent.status_code == 201, sent.text

    async with system_session("test: home counts") as db:
        old, new = utc_now() - timedelta(hours=2), utc_now() - timedelta(hours=1)
        await db.execute(sa.update(Order).where(Order.id.in_(ids)).values(status="CONFIRMED"))
        for order, status, at in [
            (ids[1], ConsignmentStatus.CANCELLED, old),  # booked again after a cancelled parcel
            (ids[1], ConsignmentStatus.BOOKED, new),
            (ids[2], ConsignmentStatus.CANCELLED, new),  # cancelled: can go out again
            (ids[3], ConsignmentStatus.BOOKED, new),
        ]:
            ref = uuid.uuid4().hex
            row = Consignment(tenant_id=tenant, order_id=order, merchant_reference=ref)
            row.status, row.created_at = str(status), at
            db.add(row)
        source = IntegrationConnection(
            tenant_id=tenant, provider="MESSENGER", name="Page", created_by=uuid.uuid4()
        )
        db.add(source)
        await db.flush()
        buyer = ChatIdentity(
            tenant_id=tenant,
            connection_id=source.id,
            provider="MESSENGER",
            external_key=uuid.uuid4().hex,
            external_id_enc="x",
            account_ref="page",
        )
        db.add(buyer)
        await db.flush()
        for state in ("READY_FOR_REVIEW", "NEEDS_INFO", "NEEDS_INFO", "IGNORED"):
            db.add(
                ChatOrderDraft(
                    tenant_id=tenant,
                    connection_id=source.id,
                    identity_id=buyer.id,
                    provider="MESSENGER",
                    status=state,
                    first_message_at=new,
                    last_message_at=new,
                )
            )

    _, base = await _get(client, reads, shop, "/early-access")  # sign-in and one read
    counts, n = await _get(client, reads, shop, "/market/seller/counts")
    assert n == base
    assert counts == await _as_lists_count(client, shop)
    assert counts == {
        "to_ship": 2,
        "to_check": 3,
        "requests": 1,
        "unread": 2,
        "couriers": 0,
        "contracts": 3,
        "creators": 1,
        "hires": 0,
        "listings": counts["listings"],
        "invites": 1,
        # Seller final: the menu's two numbers (one request on Work; nothing to pay yet).
        "work": 1,
        "payments": 0,
        "asked": 1,
        "live": counts["listings"],
        "jobs": 0,
    }
    assert counts["listings"] >= 3

    # Another shop sees none of it, a creator may not ask, and a role gets only its own numbers.
    other = (await _get(client, reads, await _seller(client), "/market/seller/counts"))[0]
    assert set(other.values()) == {0}
    refused = await client.get("/v1/market/seller/counts", headers=auth_header(creator))
    assert refused.status_code == 403
    async with system_session("test: home counts, a viewer") as db:
        await db.execute(
            sa.update(TenantUser).where(TenantUser.tenant_id == tenant).values(role="VIEWER")
        )
    seen = (await _get(client, reads, shop, "/market/seller/counts"))[0]
    assert (seen["to_check"], seen["couriers"], seen["requests"]) == (0, 0, 1)
