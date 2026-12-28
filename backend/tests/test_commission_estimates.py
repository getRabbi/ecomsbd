"""QA-02: one commission estimate, and it is the settlement engine's.

The cases live in ``fixtures/commission_estimates.json``; the web's and the
phone's offline previews run the same file.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.attribution.service import customer_discount_paisa
from app.commissions.engine import Line, ListingScope, compute
from app.commissions.estimate import estimate, per_delivered_paisa
from app.db.session import system_session
from app.market.models import MarketPublicCreator, MarketPublicListing, MarketPublicSeller
from app.market.projections import rebuild_all
from app.market.terms import TermsV1
from tests.test_auth_flow import auth_header
from tests.test_market_deals import _live, _ready, _take
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)

CASES: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "fixtures/commission_estimates.json").read_text("utf8")
)["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_shared_cases(case: dict[str, Any]) -> None:
    terms = TermsV1.model_validate(case["terms"])
    expect = case["expect"]
    quote = estimate(
        terms,
        case["price_paisa"],
        units=case.get("units", 1),
        delivered_in_month_before=case.get("delivered_before", 0),
        is_new_customer=case.get("new_customer", False),
        fee_bps=case.get("fee_bps", 0),
        price_is_discounted=case.get("price_is_discounted", False),
    )
    assert quote.base_paisa == expect["base"]
    assert quote.commission_paisa == expect["commission"]
    assert quote.bonus_paisa == expect.get("bonus", 0)
    # The fee is the seller's, on top; the creator's gross is what they get.
    assert quote.fee_paisa == expect.get("fee", 0)
    assert quote.net_to_creator_paisa == quote.total_paisa
    assert quote.seller_cost_paisa == expect.get("seller_cost", quote.total_paisa)


@pytest.mark.parametrize("case", [c for c in CASES if not c.get("price_is_discounted")])
def test_an_estimate_is_what_the_delivered_order_pays(case: dict[str, Any]) -> None:
    """The order a buyer makes with the code: its discount, then the engine."""
    terms = TermsV1.model_validate(case["terms"])
    units = case.get("units", 1)
    item = SimpleNamespace(
        product_id="p1", variant_id=None, unit_price_paisa=case["price_paisa"], quantity=units
    )
    discount = customer_discount_paisa(terms, [item], product_id="p1", variant_ids=[])  # type: ignore[arg-type]
    settled = compute(
        terms,
        [Line("a", "p1", None, case["price_paisa"], units)],
        {"a": units},
        scope=ListingScope(product_id="p1"),
        order_discount_paisa=discount,
        delivered_in_month_before=case.get("delivered_before", 0),
        is_new_customer=case.get("new_customer", False),
    )
    assert settled.commission_paisa == case["expect"]["commission"]
    assert settled.bonus_paisa == case["expect"].get("bonus", 0)


@pytest.fixture
async def public_rows_as_before(client: AsyncClient) -> AsyncIterator[None]:
    """The rebuild publishes every live deal in the database the tests share. What it
    added goes again, or these deals lead the feeds that later tests read."""
    tables = (MarketPublicListing, MarketPublicCreator, MarketPublicSeller)
    async with system_session("test: public rows") as db:
        before = {table: set((await db.scalars(sa.select(table.id))).all()) for table in tables}
    yield
    async with system_session("test: public rows") as db:
        for table in tables:
            added = set((await db.scalars(sa.select(table.id))).all()) - before[table]
            await db.execute(sa.delete(table).where(table.id.in_(added)))


@pytest.mark.usefixtures("market_flags", "public_rows_as_before")
@pytest.mark.parametrize(
    ("terms", "paisa"),
    [
        ({"rate_bps": 1000}, 10_000),
        ({"rate_bps": 1000, "customer_discount_bps": 1000}, 9_000),
        ({"rate_bps": 1000, "cap_paisa_per_order": 7_000}, 7_000),
        ({"rate_bps": 1250}, 12_500),
        ({"basis": "FIXED", "fixed_paisa_per_unit": 6_500}, 6_500),
    ],
)
async def test_every_surface_says_the_same_amount(
    client: AsyncClient, terms: dict[str, Any], paisa: int
) -> None:
    """The ৳1,000 product of the report, from the seller's list to the public page."""
    shop = await _seller(client)
    listing = await _live(client, shop, terms={"basis": "PERCENT", **terms})
    creator = await _ready(client)
    assert listing["per_delivered_paisa"] == paisa
    mine = await client.get("/v1/market/listings", headers=auth_header(shop))
    assert [row["per_delivered_paisa"] for row in mine.json()["items"]] == [paisa]
    preview = await client.post(
        f"/v1/market/listings/{listing['id']}/terms/preview",
        json=listing["terms"],
        headers=auth_header(shop),
    )
    assert preview.json()["per_delivered_paisa"] == paisa

    # The projection behind the public page, the feed and the studio.
    async with system_session("test: refresh") as db:
        await rebuild_all(db)
    public = await client.get(f"/v1/public/market/deals/{listing['slug']}")
    assert public.status_code == 200, public.text
    assert public.json()["per_delivered_paisa"] == paisa
    shown = public.json()["commission"]
    assert shown["per_delivered_paisa"] == paisa
    assert shown["cap_paisa_per_order"] == terms.get("cap_paisa_per_order")
    studio = await client.get(f"/v1/market/listings/{listing['id']}", headers=auth_header(creator))
    assert studio.json()["per_delivered_paisa"] == paisa
    contract = await _take(client, creator, listing)
    assert contract.json()["per_delivered_paisa"] == paisa


@pytest.mark.usefixtures("market_flags", "public_rows_as_before")
async def test_the_nightly_refresh_corrects_a_stale_projection(client: AsyncClient) -> None:
    """Rows written before this change hold the undiscounted amount until the
    rebuild; running it twice changes nothing more."""
    import uuid

    shop = await _seller(client)
    listing = await _live(
        client, shop, terms={"basis": "PERCENT", "rate_bps": 1000, "customer_discount_bps": 1000}
    )
    async with system_session("test: an old row") as db:
        await rebuild_all(db)
        row = await db.get(MarketPublicListing, uuid.UUID(listing["id"]))
        assert row is not None
        row.per_delivered_paisa = 10_000
        row.commission_display = {
            k: v for k, v in row.commission_display.items() if k != "cap_paisa_per_order"
        } | {"per_delivered_paisa": 10_000}
        await db.flush()
    for _ in range(2):
        async with system_session("test: the nightly job") as db:
            await rebuild_all(db)
        public = (await client.get(f"/v1/public/market/deals/{listing['slug']}")).json()
        assert public["per_delivered_paisa"] == 9_000
        assert public["commission"]["per_delivered_paisa"] == 9_000


def test_the_limit_on_a_deal_is_still_measured_at_the_display_price() -> None:
    """§3.3: the ৳30 floor is "at the listing's display price", so a buyer
    discount alone cannot make a valid deal invalid."""
    from app.core.config import get_settings
    from app.market.terms import check_bounds

    terms = TermsV1.model_validate({"rate_bps": 1000, "customer_discount_bps": 1000})
    assert per_delivered_paisa(terms, 30_000) == 2_700
    assert check_bounds(terms, price_paisa=30_000, settings=get_settings()) == []


def test_a_window_date_does_not_matter_to_an_estimate() -> None:
    terms = TermsV1.model_validate(
        {"rate_bps": 1000, "valid_from": datetime(2027, 1, 1, tzinfo=UTC).isoformat()}
    )
    assert per_delivered_paisa(terms, 100_000) == 10_000
