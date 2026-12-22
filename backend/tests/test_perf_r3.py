"""R3 speed (audit 2026-12-22, E1): what the slow screens may ask the database.

Every statement is a round trip of ~180 ms (300 ms with the small CPU) from the API to the
database, so the number of statements is the speed. The process caches are on, as in
production: a first call fills the Pricing Book and the flags, the second is counted.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient

from app.auth import principal_cache
from app.db.session import get_engine
from app.main import create_app, warm_up
from tests.test_auth_flow import auth_header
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
        # 4 with nobody to show; the signals of the creators found are 4 more, for any number.
        ("/creators/explore", 8),
        ("/analytics/insights/overview", 16),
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
