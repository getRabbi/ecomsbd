"""R3 speed (audit 2026-12-22, E1): what the slow screens may ask the database.

Every statement is a round trip of ~180 ms (300 ms with the small CPU) from the API to the
database, so the number of statements is the speed. The process caches are on, as in
production: a first call fills the Pricing Book and the flags, the second is counted.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient

from app.auth import principal_cache
from app.db.session import get_engine
from app.main import create_app, warm_up
from app.social.fakes import FakePlatform
from tests.hire_support import hire_fakes_fixture  # noqa: F401  (fixture)
from tests.review_support import change, review
from tests.review_support import shop as reviewer
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import _project
from tests.test_creator_explore import _hireable
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)
from tests.test_promotions_api import welcome_on  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("market_flags")


@pytest.fixture
def statements(settings: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    monkeypatch.setattr(type(settings), "read_cache_ttl", property(lambda _: 30))
    principal_cache.clear()
    seen: list[str] = []
    engine = get_engine(settings).sync_engine

    def record(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        seen.append(statement)

    sa.event.listen(engine, "after_cursor_execute", record)
    yield seen
    sa.event.remove(engine, "after_cursor_execute", record)
    principal_cache.clear()


#: The sign-in's own reads (the ``/me`` caller cache is off for the tests' tokens).
SIGN_IN = ("auth_sessions", "FROM users", "FROM tenant_users JOIN tenants")


@pytest.mark.parametrize(
    ("path", "most"),
    [
        ("/billing/plan-options", 4),
        ("/promotions/mine", 5),
        ("/analytics/home", 5),
        ("/creators/explore", 4),
        ("/market/today", 4),
        ("/analytics/insights/overview", 8),
        ("/analytics/insights/cash", 7),
        ("/analytics/insights/customers", 3),
        ("/analytics/insights/inventory", 4),
        ("/billing/packs", 7),
        ("/billing/credits", 5),
        ("/billing/entitlements", 1),
        ("/network/access", 3),
        ("/network/founding", 3),
        ("/notifications/unread-count?app=network", 2),
        ("/notifications", 2),
        ("/me", 1),
        ("/fees/quote?amount=200000", 0),
    ],
)
async def test_a_slow_screen_stays_within_its_reads(
    client: AsyncClient,
    statements: list[str],
    welcome_on: uuid.UUID,  # noqa: F811
    path: str,
    most: int,
) -> None:
    shop = await _seller(client)
    first = await client.get(f"/v1{path}", headers=auth_header(shop))
    assert first.status_code == 200, first.text
    statements.clear()
    assert (await client.get(f"/v1{path}", headers=auth_header(shop))).status_code == 200
    own = [s for s in statements if not any(table in s for table in SIGN_IN)]
    assert len(own) <= most, "\n".join(own)


async def test_nothing_is_built_by_the_first_request(
    settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FastAPI builds a route's dependencies when a path is first matched: seconds of CPU,
    all of it at start-up (the 42 s plan options of the audit)."""
    app = create_app(settings)
    await warm_up(app, settings)

    def late(*_: Any, **__: Any) -> None:
        raise AssertionError("a route was built after the start")

    monkeypatch.setattr("fastapi.routing.get_dependant", late)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        for path in ("/v1/fees/quote?amount=200000", "/v1/billing/plan-options", "/v1/nothing"):
            assert (await client.get(path)).status_code in (200, 401, 404), path


async def test_the_signals_of_explore_are_read_once_for_every_shop_and_filter(
    client: AsyncClient,
    statements: list[str],
    monkeypatch: pytest.MonkeyPatch,
    hire_fakes: dict[str, FakePlatform],
) -> None:
    """Who is on the list is still read each time: a creator who left is gone at once."""
    from app.discovery.hire import match

    monkeypatch.setattr(match, "_SIGNALS", {})
    creator, handle = await _hireable(client, hire_fakes)
    one, two = await _seller(client), await _seller(client)

    async def explore(shop: dict[str, Any], query: str = "") -> list[str]:
        found = await client.get(f"/v1/creators/explore?{query}", headers=auth_header(shop))
        assert found.status_code == 200, found.text
        return [c["handle"] for c in found.json()["items"]]

    assert handle in await explore(one)
    statements.clear()
    assert handle in await explore(two)
    assert await explore(one, f"q={handle}") == [handle]
    # The review numbers come with the list itself, not in a read of their own.
    apart = [s for s in statements if "market_public_creators" not in s]
    assert not [s for s in apart if "creator_metric_models" in s or "discovery_" in s]

    await client.patch(
        "/v1/market/creator/profile",
        json={"storefront_enabled": False},
        headers=auth_header(creator),
    )
    await _project(creator)
    assert handle not in await explore(two)


async def test_the_review_lines_of_explore_are_read_once_and_kept_for_a_short_time(
    client: AsyncClient,
    statements: list[str],
    monkeypatch: pytest.MonkeyPatch,
    hire_fakes: dict[str, FakePlatform],
) -> None:
    """With a creator on the page, unlike the list of screens above when it runs alone."""
    from app.reviews import summary

    clock = 1_000.0
    monkeypatch.setattr(summary, "_LINES", {})
    monkeypatch.setattr(summary, "time", SimpleNamespace(monotonic=lambda: clock))
    creator, handle = await _hireable(client, hire_fakes)
    shop, who = auth_header(await _seller(client)), uuid.UUID(str(creator["tenant_id"]))

    async def line() -> dict[str, Any] | None:
        found = await client.get(f"/v1/creators/explore?q={handle}", headers=shop)
        assert [c["handle"] for c in found.json()["items"]] == [handle], found.text
        return found.json()["items"][0]["review"]

    author = await reviewer()
    assert await line() is None
    statements.clear()
    assert await line() is None
    own = [s for s in statements if not any(table in s for table in SIGN_IN)]
    assert len(own) <= 4, "\n".join(own)
    written = await review(author, who, text="Posted on the day we agreed")
    clock += 31
    assert (await line() or {})["text"] == "Posted on the day we agreed"
    await change(written, moderation_state="REMOVED")
    clock += 31
    assert await line() is None


async def test_a_request_the_person_left_is_not_logged_as_a_fault(
    settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api import middleware

    logged: list[int] = []
    monkeypatch.setattr(
        middleware.log, "info", lambda _, *, extra: logged.append(extra["status"]), raising=True
    )

    async def left(*_: Any) -> None:
        raise asyncio.CancelledError

    async def broken(*_: Any) -> None:
        raise ValueError

    scope = {"type": "http", "method": "GET", "path": "/v1/orders", "headers": [], "client": None}
    for app, fault in ((left, asyncio.CancelledError), (broken, ValueError)):
        with pytest.raises(fault):
            await middleware.RequestContextMiddleware(app, settings=settings)(
                dict(scope), None, None
            )
    assert logged == [499, 500]


async def test_the_top_of_both_homes_stays_within_its_reads(
    client: AsyncClient, statements: list[str]
) -> None:
    """With Today cards on, a match, a posted card and the lists of the day made already."""
    from app.common.feature_flags import FlagKey
    from tests.hire_support import set_flags
    from tests.test_discovery_api import _deal
    from tests.test_market_deals import _ready

    await set_flags([str(FlagKey.MARKET_TODAY_ENABLED)])
    try:
        shop, creator = await _seller(client), await _ready(client)
        await _deal(client, shop)
        await _project(creator)
        for who in (shop, creator):
            await client.get("/v1/market/today", headers=auth_header(who))
            statements.clear()
            answer = await client.get("/v1/market/today", headers=auth_header(who))
            assert answer.status_code == 200 and answer.json()["enabled"] is True
            assert answer.json()["matches"]["items"]
            # The tests' tokens write their session on every request, which empties the
            # memory of the switches; a real sign-in does not.
            outside = (*SIGN_IN, "FROM feature_flags")
            own = [s for s in statements if not any(table in s for table in outside)]
            assert len(own) <= 4, "\n".join(own)
    finally:
        await set_flags([str(FlagKey.MARKET_TODAY_ENABLED)], enabled=False)


async def test_a_budget_is_priced_in_one_set_of_reads(
    client: AsyncClient,
    statements: list[str],
    welcome_on: uuid.UUID,  # noqa: F811
    hire_fakes: dict[str, FakePlatform],
) -> None:
    """The shop's own quote for every price, with an offer running: not a read per creator."""
    _creator, _handle = await _hireable(client, hire_fakes)
    await _hireable(client, hire_fakes)
    head = auth_header(await _seller(client))
    path = "/v1/creators/budget?amount_paisa=1000000"
    await client.get(path, headers=head)
    statements.clear()
    answer = await client.get(path, headers=head)
    assert answer.status_code == 200 and len(answer.json()["items"]) >= 2, answer.text
    outside = (*SIGN_IN, "FROM feature_flags")
    own = [s for s in statements if not any(table in s for table in outside)]
    assert len(own) <= 6, "\n".join(own)
