"""QA-01: the quantity a shopper typed on the order form is the quantity saved.

The form itself is covered in ``apps/web/tests/numbers.test.mjs``; here the
signed post goes through Intake, the draft and the seller's confirm.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

from app.chat_orders import jobs as chat_jobs
from app.chat_orders.models import ChatOrderDraft
from app.common.feature_flags import FeatureFlag, FlagKey
from app.db.session import system_session
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _post_landing
from tests.test_market_supply import _listing, _seller, market_flags  # noqa: F401  (fixture)


@pytest.fixture
async def landing_on(
    market_flags: None,  # noqa: F811 - the fixture, requested by name
    settings: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[None]:
    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_link_hmac_key", SecretStr("l" * 40))
    key = str(FlagKey.MARKET_LANDING_ORDERS_ENABLED)
    async with system_session("test: landing flag") as db:
        await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == key))
        db.add(FeatureFlag(key=key, enabled=True, rollout_percentage=100))
    try:
        yield
    finally:
        async with system_session("test: landing flag off") as db:
            await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == key))


async def _drafts(tenant_id: Any) -> list[ChatOrderDraft]:
    async with system_session("test: landing drafts") as db:
        return list(
            (
                await db.scalars(
                    sa.select(ChatOrderDraft).where(
                        ChatOrderDraft.tenant_id == uuid.UUID(str(tenant_id)),
                        ChatOrderDraft.capture_source == "MARKET_LANDING",
                    )
                )
            ).all()
        )


# A product whose own name holds a count or a size must not change the quantity.
@pytest.mark.parametrize(
    ("product", "quantity"),
    [("Jamdani Saree", 3), ("Cotton Panjabi", 20), ("Soap 2 pcs pack", 3), ("Gift box x2", 5)],
)
async def test_the_order_holds_the_quantity_the_shopper_typed(
    client: AsyncClient, landing_on: None, product: str, quantity: int
) -> None:
    shop = await _seller(client)
    headers = auth_header(shop)
    listing = await _listing(client, shop, name=product)
    live = await client.post(f"/v1/market/listings/{listing['id']}/publish", headers=headers)
    assert live.json()["status"] == "ACTIVE", live.text

    placed = await _post_landing(
        client,
        {
            "listing_slug": live.json()["slug"],
            "name": "Shirin Akter",
            "phone": "01700000061",
            "address": "House 9, Road 2, Dhanmondi",
            "district": "Dhaka",
            "items": [{"quantity": quantity}],
        },
        ip=f"203.0.113.{100 + quantity}",
    )
    assert placed.status_code == 201, placed.text
    await chat_jobs.process_chat_messages()

    [draft] = await _drafts(shop["tenant_id"])
    [item] = draft.items
    assert (item["name"], item["quantity"]) == (product, quantity)
    assert (item.get("match") or {}).get("product_id") == str(listing["product_id"])
    assert draft.cod_amount_paisa == 100_000 * quantity

    # The seller confirms what the draft shows.
    saved = await client.post(
        f"/v1/chat-orders/{draft.id}/confirm",
        json={
            "phone": "01700000061",
            "address": "House 9, Road 2, Dhanmondi, Dhaka",
            "items": [
                {
                    "product_id": item["match"]["product_id"],
                    "quantity": item["quantity"],
                    "unit_price_paisa": item["match"]["unit_price_paisa"],
                }
            ],
        },
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    order = await client.get(f"/v1/orders/{saved.json()['order']['id']}", headers=headers)
    assert [line["quantity"] for line in order.json()["items"]] == [quantity]


async def test_the_server_refuses_a_quantity_the_form_should_not_send(
    client: AsyncClient, landing_on: None
) -> None:
    shop = await _seller(client)
    listing = await _listing(client, shop)
    live = await client.post(
        f"/v1/market/listings/{listing['id']}/publish", headers=auth_header(shop)
    )
    for index, quantity in enumerate((0, -1, 21, 1.5, "", "৩", "3 pcs", None)):
        refused = await _post_landing(
            client,
            {
                "listing_slug": live.json()["slug"],
                "name": "Shirin Akter",
                "phone": "01700000062",
                "address": "House 9, Road 2, Dhanmondi",
                "district": "Dhaka",
                "items": [{"quantity": quantity}],
            },
            ip=f"198.51.100.{index + 1}",
        )
        assert refused.status_code == 422, (quantity, refused.text)
        assert refused.json()["details"]["fields"] == ["items"]
    await chat_jobs.process_chat_messages()
    assert await _drafts(shop["tenant_id"]) == []
