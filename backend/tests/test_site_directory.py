"""WP-S2: the public creator directory (``GET /v1/public/market/creators``).

Published storefronts only, never a tenant id; channel numbers, prices and
badges only while the creator's hires are on; niche and platform filters.
"""

from __future__ import annotations

import uuid

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.feature_flags import FeatureFlag, FlagKey
from app.db.session import system_session
from app.social.fakes import FakePlatform
from app.tenants.models import Tenant
from tests.hire_support import hire_fakes_fixture  # noqa: F401
from tests.test_channel_profile import _project, _ready
from tests.test_market_supply import market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")


async def _find(client: AsyncClient, handle: str, **params: str) -> dict | None:
    offset = 0
    while True:
        response = await client.get(
            "/v1/public/market/creators", params={**params, "offset": str(offset)}
        )
        assert response.status_code == 200, response.text
        body = response.json()
        for item in body["items"]:
            if item["handle"] == handle:
                return item
        if body["next_offset"] is None:
            return None
        offset = body["next_offset"]


async def test_a_published_creator_is_listed_without_private_fields(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator, handle, _tail = await _ready(client, hire_fakes)
    await _project(creator)

    item = await _find(client, handle, sort="rising")
    assert item is not None
    assert set(item) == {
        "handle",
        "display_name",
        "avatar_urls",
        "niches",
        "level",
        "stats",
        "rate_from_paisa",
        "badges",
    }
    assert str(creator["tenant_id"]) not in str(item)
    youtube = [s for s in item["stats"] if s["platform"] == "youtube"]
    assert youtube and youtube[0]["verified"] is True and youtube[0]["followers"] == 12000

    assert await _find(client, handle, niche="kids") is not None
    assert await _find(client, handle, niche="no-such-niche") is None
    assert await _find(client, handle, platform="youtube", sort="rising") is not None


async def test_a_test_creator_has_no_public_page(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    """E5: not in the directory, and the link answers 404 like an unknown handle."""
    creator, handle, _tail = await _ready(client, hire_fakes)
    await _project(creator)
    pages = [
        f"/v1/public/market/creators/{handle}",
        f"/v1/public/creators/{handle}",
        f"/v1/public/creators/{handle}/videos",
    ]
    open_pages = [page for page in pages if (await client.get(page)).status_code == 200]
    assert pages[0] in open_pages and len(open_pages) > 1
    async with system_session("test: a test account") as db:
        await db.execute(
            sa.update(Tenant)
            .where(Tenant.id == uuid.UUID(str(creator["tenant_id"])))
            .values(is_test=True)
        )
    assert await _find(client, handle, sort="rising") is None
    for page in pages:
        assert (await client.get(page)).status_code == 404, page


async def test_numbers_disappear_when_hires_are_off(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator, handle, _tail = await _ready(client, hire_fakes)
    await _project(creator)
    async with system_session("test: hires off") as db:
        await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == str(FlagKey.HIRE_ENABLED)))
    item = await _find(client, handle, sort="rising")
    assert item is not None
    assert item["stats"] == [] and item["rate_from_paisa"] is None and item["badges"] == []
