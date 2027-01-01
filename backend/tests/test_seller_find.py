"""Seller final, S4: Find creators, a creator's page and the price of a job (D7 to D11)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.core.clock import utc_now
from app.creator_profiles.proof import measured, proof_view
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.hires.models import Hire
from app.market.models import MarketPublicCreator
from app.social.fakes import FakePlatform
from app.tenants.models import Tenant
from tests.hire_support import (  # noqa: F401  (fixtures)
    hire_fakes_fixture,
    unprotected_on_fixture,
)
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import FLAT, _project
from tests.test_creator_explore import _hireable
from tests.test_hire_bids import ready_creator
from tests.test_hires import _id, _offer_body, _system
from tests.test_market_analytics import _days_ago, _seed
from tests.test_market_attribution import _deal
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)
from tests.test_seller_home import _read

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")

EXPLORE = "/creators/explore"


def test_a_share_of_a_handful_is_never_shown() -> None:
    """D10: ten finished orders and three jobs, or nothing. The count is a band."""
    assert measured(delivered=9, failed=0, jobs=2, late=0) is None
    assert measured(delivered=8, failed=2, jobs=0, late=0) == {
        "arrive_bps": 8_000,
        "arrive_of": "10+",
    }
    assert measured(delivered=0, failed=0, jobs=3, late=1) == {
        "on_time_bps": 6_666,
        "on_time_of": None,
    }
    # A row written before the column still says what its record of jobs says.
    old = proof_view(None, {"on_time_bps": 9_600, "finished_band": "25+"})
    assert old == {
        "arrive_bps": None,
        "arrive_of": None,
        "on_time_bps": 9_600,
        "on_time_of": "25+",
    }


def _handles(answer: dict[str, Any]) -> list[str]:
    return [card["handle"] for card in answer["items"]]


async def test_working_with_you_new_here_and_following(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    deal = await _deal(client)
    shop, creator = deal["shop"], deal["creator"]
    await _project(creator)
    _, stranger = await _hireable(client, hire_fakes)
    await _seed(
        deal,
        [
            {"at": _days_ago(2), "status": "DELIVERED", "revenue": 120_000, "commission": 12_000},
            {"at": _days_ago(3), "status": "RETURNED"},
            {"at": _days_ago(40), "status": "DELIVERED"},
        ],
    )
    mine = await _read(client, shop, f"{EXPLORE}?working=true")
    assert _handles(mine) == [creator["handle"]] and mine["working"] == 1
    with_you = mine["items"][0]["with_you"]
    assert (with_you["delivered"], with_you["returned"], with_you["finished"]) == (1, 1, 2)
    assert with_you["sales_paisa"] == 120_000 and with_you["days"] == 30
    # The other lists do not carry the shop's own numbers, and know the count too.
    everyone = await _read(client, shop, f"{EXPLORE}?limit=48")
    assert everyone["working"] == 1 and all("with_you" not in c for c in everyone["items"])

    # A creator the shop works with stays on its list also without a photo (D7).
    profile = CreatorProfile.tenant_id == _id(creator)
    await _system(sa.update(CreatorProfile).where(profile).values(avatar_key=None))
    await _project(creator)
    assert creator["handle"] not in _handles(await _read(client, shop, f"{EXPLORE}?limit=48"))
    assert _handles(await _read(client, shop, f"{EXPLORE}?working=true")) == [creator["handle"]]
    another = await _seller(client)
    nobody = await _read(client, another, f"{EXPLORE}?working=true")
    assert (nobody["items"], nobody["working"]) == ([], 0)

    page = await _read(client, shop, f"/network/creators/{creator['handle']}")
    assert page["with_you"]["delivered"] == 1 and page["job"] is None
    assert (await _read(client, another, f"/network/creators/{creator['handle']}"))[
        "with_you"
    ] is None

    # New here: a profile that opened in the last two weeks.
    find = f"{EXPLORE}?new=true&q={stranger}"
    assert _handles(await _read(client, shop, find)) == [stranger]
    row = MarketPublicCreator.handle == stranger
    await _system(
        sa.update(MarketPublicCreator).where(row).values(created_at=utc_now() - timedelta(days=15))
    )
    assert _handles(await _read(client, shop, find)) == []

    assert _handles(await _read(client, shop, f"{EXPLORE}?following=true")) == []
    # What stands around the list does not change with its filters.
    empty = await _read(client, shop, f"{EXPLORE}?q=nobody-at-all")
    assert empty["items"] == [] and empty["format_prices"] == {}
    assert empty["all_prices"][FLAT["format"]] <= 300_000 and empty["all_niches"]


async def test_the_price_on_a_card_is_the_whole_sum(client: AsyncClient) -> None:
    """D8: the fee, its VAT and the best offer are in it, as the quote says."""
    shop = await _seller(client)
    several = await _read(client, shop, "/creators/totals?amounts=300000,555500,300000")
    for amount in (300_000, 555_500):
        quote = await _read(client, shop, f"/promotions/quote?type=HIRE&amount={amount}")
        assert several["items"][str(amount)] == quote["seller_total_paisa"] > amount
    for bad in ("0", "1,x", ",".join(str(n) for n in range(1, 62))):
        answer = await client.get(f"/v1/creators/totals?amounts={bad}", headers=auth_header(shop))
        assert answer.status_code == 422, bad


@pytest.mark.usefixtures("unprotected_on")
async def test_an_offer_with_another_sum_than_shown_is_not_sent(client: AsyncClient) -> None:
    creator = await ready_creator(client)
    await _project(creator)
    shop = await _seller(client)
    head = auth_header(shop)
    long_ago = utc_now() - timedelta(days=40)
    await _system(sa.update(Tenant).where(Tenant.id == _id(shop)).values(created_at=long_ago))
    await _system(
        sa.update(CreatorProfile).where(CreatorProfile.tenant_id == _id(creator)).values(level=2)
    )
    body = await _offer_body(creator, accept_unprotected=True)
    quote = (await client.post("/v1/hires/quote", json=body, headers=head)).json()
    assert (quote["accept_hours"], quote["review_hours"]) == (48, 72)
    shown = quote["total_paisa"]

    changed = await client.post("/v1/hires", json=body | {"total_paisa": shown - 1}, headers=head)
    assert changed.status_code == 409, changed.text
    assert changed.json()["details"] == {"reason": "quote_changed", "total_paisa": shown}
    async with system_session("test: no offer was made") as db:
        sent = sa.select(sa.func.count()).where(Hire.seller_tenant_id == _id(shop))
        assert await db.scalar(sent) == 0

    made = await client.post("/v1/hires", json=body | {"total_paisa": shown}, headers=head)
    assert made.status_code == 201, made.text
    page = await _read(client, shop, f"/network/creators/{creator['handle']}")
    assert (page["job"]["id"], page["job"]["state"]) == (made.json()["id"], "OFFERED")
    # An offer nobody took yet is not "working with you".
    assert (await _read(client, shop, f"{EXPLORE}?working=true"))["working"] == 0


async def test_creators_saved_from_a_match_are_with_the_saved_ones(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator, handle = await _hireable(client, hire_fakes)
    shop = await _seller(client)
    head = auth_header(shop)

    async def act(action: str) -> None:
        body = {"action": action, "creator_tenant_id": str(_id(creator))}
        answer = await client.post("/v1/discovery/seller/actions", json=body, headers=head)
        assert answer.status_code < 300, answer.text

    async def saved() -> list[str]:
        rows = (await _read(client, shop, "/shortlists"))["saved"]
        return [card["handle"] for card in rows]

    assert await saved() == []
    await act("save")
    assert await saved() == [handle]
    # In a list: once, not twice.
    made = await client.post("/v1/shortlists", json={"name": "Eid", "handle": handle}, headers=head)
    assert made.status_code == 201 and await saved() == []
    # Out of its last list: not saved any more, whatever the match said before.
    await client.delete(f"/v1/shortlists/{made.json()['id']}", headers=head)
    assert await saved() == []
    await act("save")
    assert await saved() == [handle]
    await act("unsave")
    assert await saved() == []
