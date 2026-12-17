"""Listings L-1: with-product (B1), WEBSITE + brief (B2), requirements (B3),
the seller's creators and performance (B4, B5) and /go for WEBSITE (B6)."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

from app.db.session import system_session
from app.market.listing_extras import clean_requirements, requirement_checks
from app.products.models import Product
from tests.test_auth_flow import auth_header
from tests.test_market_deals import _go, _live, _ready, _take
from tests.test_market_supply import (  # noqa: F401  (fixture)
    _listing,
    _seller,
    market_flags,
)

pytestmark = pytest.mark.usefixtures("market_flags")

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


async def _with_product(
    client: AsyncClient, shop: dict[str, Any], files: list[Any] | None = None, **fields: Any
) -> Any:
    data = {
        "name": "Jamdani Saree",
        "price_paisa": 250_000,
        "category": "womens-fashion",
        "description_en": "Handwoven in Narayanganj",
        "description_bn": "নারায়ণগঞ্জের হাতে বোনা",
        **fields,
    }
    return await client.post(
        "/v1/market/listings/with-product",
        data={"data": json.dumps(data)},
        files=files or None,
        headers=auth_header(shop),
    )


async def _products(tenant_id: Any) -> list[Product]:
    async with system_session("test: products") as db:
        return list(
            (
                await db.scalars(
                    sa.select(Product).where(Product.tenant_id == uuid.UUID(str(tenant_id)))
                )
            ).all()
        )


# ------------------------------------------------------------------ units ---


def test_requirements_are_validated_and_empty_means_none() -> None:
    assert clean_requirements({}) == {}
    assert clean_requirements({"niches": [], "platforms": [], "min_followers": 0}) == {}
    rule = clean_requirements(
        {"niches": ["kids"], "platforms": ["FACEBOOK"], "min_followers": "5000", "min_level": 2}
    )
    assert rule == {
        "niches": ["kids"],
        "platforms": ["FACEBOOK"],
        "min_followers": 5000,
        "min_level": 2,
    }
    # The older auto-approve shape still saves as it was.
    assert clean_requirements({"min_level": 3, "districts": ["Dhaka"]}) == {
        "min_level": 3,
        "districts": ["Dhaka"],
    }
    for bad in ({"niches": ["no-such"]}, {"platforms": ["MYSPACE"]}, {"min_level": 9}, {"x": 1}):
        with pytest.raises(Exception) as caught:
            clean_requirements(bad)
        assert getattr(caught.value, "status_code", 422) == 422

    checks = requirement_checks(
        rule, niches=["kids", "beauty-skincare"], level=1, channels=[("FACEBOOK_PAGE", 12_000)]
    )
    assert {c["key"]: c["ok"] for c in checks} == {
        "niches": True,
        "platforms": True,
        "min_followers": True,
        "min_level": False,
    }


# --------------------------------------------------------------------- B1 ---


async def test_with_product_makes_product_and_listing_together(client: AsyncClient) -> None:
    shop = await _seller(client)
    made = await _with_product(client, shop)
    assert made.status_code == 201, made.text
    listing = made.json()
    assert listing["status"] == "DRAFT" and listing["category"] == "womens-fashion"
    assert listing["title_bn"] is None and listing["description_bn"] == "নারায়ণগঞ্জের হাতে বোনা"
    assert listing["display_price_paisa"] == 250_000 and listing["terms"]["basis"] == "PERCENT"

    [product] = await _products(shop["tenant_id"])
    assert str(product.id) == str(listing["product_id"])
    assert product.name == "Jamdani Saree" and product.stock_tracking_enabled is False
    # A normal product: the Workstation's catalogue lists it.
    listed = await client.get("/v1/products", headers=auth_header(shop))
    assert any(p["id"] == str(product.id) for p in listed.json()["items"])

    # A refused photo (or no storage) stores nothing at all.
    bad = await _with_product(
        client, shop, files=[("images", ("a.gif", b"GIF89a" + b"0" * 20, "image/gif"))]
    )
    assert bad.status_code == 422 and bad.json()["details"]["field"] == "image"
    no_storage = await _with_product(client, shop, files=[("images", ("a.png", PNG, "image/png"))])
    assert no_storage.status_code >= 400
    assert len(await _products(shop["tenant_id"])) == 1

    wrong = await _with_product(client, shop, category="weapons")
    assert wrong.status_code == 422
    short = await _with_product(client, shop, name="ab")
    assert short.status_code == 422 and short.json()["details"]["field"] == "name"
    assert len(await _products(shop["tenant_id"])) == 1


# --------------------------------------------------------------------- B2 ---


async def test_website_destination_needs_https_and_brief_is_cleaned(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _listing(client, shop)
    url = f"/v1/market/listings/{listing['id']}"
    headers = auth_header(shop)

    missing = await client.patch(url, json={"destination": "WEBSITE"}, headers=headers)
    assert missing.status_code == 422
    assert missing.json()["details"]["field"] == "destination_url"
    plain = await client.patch(
        url,
        json={"destination": "WEBSITE", "destination_url": "http://shop.example.com/p/1"},
        headers=headers,
    )
    assert plain.status_code == 422
    ok = await client.patch(
        url,
        json={
            "destination": "WEBSITE",
            "destination_url": "https://facebook.com/noor/posts/123",
            "brief": {
                "points": ["  Soft cotton ", "Eid colours", ""],
                "do": "Show the fabric close up",
                "dont": None,
                "hashtags": "eid, #cotton  panjabi",
            },
        },
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["destination"] == "WEBSITE"
    assert body["destination_url"] == "https://facebook.com/noor/posts/123"
    assert body["brief"] == {
        "points": ["Soft cotton", "Eid colours"],
        "do": "Show the fabric close up",
        "dont": None,
        "hashtags": ["#eid", "#cotton", "#panjabi"],
    }
    too_many = await client.patch(
        url, json={"brief": {"points": ["a", "b", "c", "d"]}}, headers=headers
    )
    assert too_many.status_code == 422
    # The website link is per deal, never the shop's default.
    default = await client.patch(
        "/v1/market/settings", json={"default_destination": "WEBSITE"}, headers=headers
    )
    assert default.status_code == 422


# --------------------------------------------------------------------- B3 ---


async def test_requirements_gate_take_and_show_the_seller_a_match(client: AsyncClient) -> None:
    shop = await _seller(client)
    # The ready creator: niches mens-fashion/beauty-skincare/kids, Facebook 12,000, level 1.
    creator = await _ready(client)
    other = await _ready(client, "Second Creator")

    strict = await _live(
        client, shop, auto_approve={"platforms": ["TIKTOK"], "min_followers": 1000}
    )
    refused = await _take(client, creator, strict)
    assert refused.status_code == 403, refused.text
    assert refused.json()["details"]["reason"] == "requirements"
    assert refused.json()["details"]["unmet"] == ["platforms"]
    standing = await client.get(
        f"/v1/market/listings/{strict['id']}/me", headers=auth_header(creator)
    )
    assert standing.status_code == 200, standing.text
    qualify = {c["key"]: c["ok"] for c in standing.json()["qualify"]}
    assert qualify == {"platforms": False, "min_followers": True}
    assert standing.json()["hold_days"] == 10 and standing.json()["notice_days"] == 7

    fits = await _live(client, shop, auto_approve={"niches": ["kids"], "platforms": ["FACEBOOK"]})
    taken = await _take(client, creator, fits)
    assert taken.status_code in (200, 201), taken.text

    # APPROVAL: everyone may apply, nobody is approved by the rule, the seller sees the match.
    approval = await _live(
        client, shop, deal_mode="APPROVAL", auto_approve={"min_followers": 50_000}
    )
    for who in (creator, other):
        applied = await client.post(
            f"/v1/market/listings/{approval['id']}/apply",
            json={"note": "I post daily"},
            headers=auth_header(who),
        )
        assert applied.status_code in (200, 201), applied.text
    apps = (
        await client.get("/v1/market/applications?state=PENDING", headers=auth_header(shop))
    ).json()["items"]
    mine = [a for a in apps if a["listing"]["id"] == approval["id"]]
    assert len(mine) == 2 and all(a["state"] == "PENDING" for a in mine)
    assert all(a["requirements"]["ok"] is False for a in mine)
    assert all(a["requirements"]["unmet"] == ["min_followers"] for a in mine)


# ----------------------------------------------------------------- B4, B5 ---


async def test_seller_sees_each_creator_and_performance(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    contract = (await _take(client, creator, listing)).json()

    creators = await client.get(
        f"/v1/market/listings/{listing['id']}/creators", headers=auth_header(shop)
    )
    assert creators.status_code == 200, creators.text
    [row] = creators.json()["items"]
    assert row["id"] == contract["id"] and row["promo_code"]["code"]
    assert row["links"][0]["path"].startswith("/go/")
    assert row["counterpart"]["handle"] == creator["handle"]
    assert row["stats"] == {"orders": 0, "delivered": 0, "earned_paisa": 0}

    perf = await client.get(
        f"/v1/market/listings/{listing['id']}/performance?weeks=4", headers=auth_header(shop)
    )
    assert perf.status_code == 200, perf.text
    body = perf.json()
    assert len(body["weeks"]) == 4 and len(body["order_hours"]) == 24
    assert body["totals"] == {"clicks_30d": 0, "orders": 0, "delivered": 0, "earned_paisa": 0}

    # Another shop (and a creator) cannot read them.
    stranger = await _seller(client)
    hidden = await client.get(
        f"/v1/market/listings/{listing['id']}/creators", headers=auth_header(stranger)
    )
    assert hidden.status_code == 404
    as_creator = await client.get(
        f"/v1/market/listings/{listing['id']}/performance", headers=auth_header(creator)
    )
    assert as_creator.status_code == 403


# --------------------------------------------------------------------- B6 ---


async def test_go_sends_website_deals_to_the_shops_page(
    client: AsyncClient, settings, monkeypatch
) -> None:
    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_link_hmac_key", SecretStr("l" * 40))
    shop = await _seller(client)
    page = "https://noorfashion.com.bd/products/panjabi"
    listing = await _live(client, shop, destination="WEBSITE", destination_url=page)
    creator = await _ready(client)
    contract = (await _take(client, creator, listing)).json()

    went = await _go(client, contract["links"][0]["code"])
    assert went.status_code == 200, went.text
    assert went.json() == {
        "kind": "REDIRECT",
        "url": page,
        "handle": creator["handle"],
        "promo_code": contract["promo_code"]["code"],
    }
    perf = await client.get(
        f"/v1/market/listings/{listing['id']}/performance", headers=auth_header(shop)
    )
    assert perf.json()["totals"]["clicks_30d"] == 1

    from app.common.outbox import OutboxTopic
    from tests.test_market_deals import _events, _handle

    for event in await _events(shop["tenant_id"], OutboxTopic.MARKET_LISTING_CHANGED):
        await _handle(event)
    public = await client.get(f"/v1/public/market/deals/{listing['slug']}")
    assert public.status_code == 200, public.text
    assert public.json()["order_on"] == {"kind": "WEBSITE", "url": page}


async def test_an_order_for_a_product_added_with_its_listing_ships_and_returns(
    client: AsyncClient,
) -> None:
    """Q-3: such a product does not track stock, and its order could not be shipped."""
    shop = await _seller(client)
    headers = auth_header(shop)
    listing = (await _with_product(client, shop)).json()
    created = await client.post(
        "/v1/orders",
        json={
            "phone": "01700000091",
            "customer_name": "Karim",
            "address": "House 3, Road 4, Mirpur, Dhaka",
            "district": "Dhaka",
            "items": [
                {"product_id": listing["product_id"], "quantity": 1, "unit_price_paisa": 250_000}
            ],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    shipped = await client.post(
        f"/v1/consignments/orders/{created.json()['order']['id']}/dispatch",
        json={"provider": "manual"},
        headers=headers,
    )
    assert shipped.status_code in (200, 201), shipped.text
    parcel = shipped.json()["id"]
    returned = await client.post(
        f"/v1/consignments/{parcel}/outcome", json={"status": "RETURNED"}, headers=headers
    )
    assert returned.status_code == 200, returned.text
    received = await client.post(
        f"/v1/consignments/{parcel}/return-receipt",
        json={"decision": "RESTOCK_ALL"},
        headers=headers,
    )
    assert received.status_code == 200, received.text
