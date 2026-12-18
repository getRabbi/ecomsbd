"""Network-first P5: the shop profile (a70001) a seller fills and creators see."""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient

from tests.conftest_commerce import signed_in_shop
from tests.hire_support import hire_fakes_fixture  # noqa: F401
from tests.test_admin import _provision_admin, admin_client  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import _ready
from tests.test_market_supply import market_flags  # noqa: F401
from tests.test_network_access import _decide, _phone

pytestmark = pytest.mark.usefixtures("admin_client", "market_flags", "hire_fakes")


async def test_shop_profile_saved_checked_and_shown_on_the_brand_card(
    client: AsyncClient, hire_fakes: Any
) -> None:
    shop = await signed_in_shop(client, _phone(), shop_name="Profile Shop")
    assert (await _decide(client, shop["tenant_id"], "approve")).status_code == 200
    headers = auth_header(shop)

    saved = await client.patch(
        "/v1/market/settings",
        json={
            "about_en": "  Cotton sarees from Tangail.  ",
            "about_bn": "টাঙ্গাইলের সুতি শাড়ি।",
            "shop_category": "Fashion",
            "facebook_page": "facebook.com/profileshop",
            "website": "profileshop.com.bd",
            "city": "Dhaka",
        },
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["about_en"] == "Cotton sarees from Tangail."
    assert body["facebook_page"] == "https://facebook.com/profileshop"
    assert body["website"] == "https://profileshop.com.bd"
    assert body["logo_set"] is False

    bad = await client.patch(
        "/v1/market/settings", json={"facebook_page": "https://example.com/x"}, headers=headers
    )
    assert bad.status_code == 422 and bad.json()["details"]["field"] == "facebook_page"
    cleared = await client.patch("/v1/market/settings", json={"city": "  "}, headers=headers)
    assert cleared.json()["city"] is None

    read = (await client.get("/v1/market/settings", headers=headers)).json()
    assert read["shop_category"] == "Fashion" and read["logo_url"] is None

    wrong_kind = await client.post(
        "/v1/market/settings/images/banner",
        files={"image": ("a.png", b"\x89PNG\r\n\x1a\n" + b"0" * 32, "image/png")},
        headers=headers,
    )
    assert wrong_kind.status_code == 422

    creator, _handle, _ = await _ready(client, hire_fakes)
    card = await client.get(f"/v1/network/brands/{shop['tenant_id']}", headers=auth_header(creator))
    assert card.status_code == 200, card.text
    seen = card.json()
    assert seen["about_bn"] == "টাঙ্গাইলের সুতি শাড়ি।"
    assert seen["shop_category"] == "Fashion" and seen["city"] is None
    assert seen["logo_url"] is None


async def test_a_new_shop_fills_the_verification_checklist_before_it_is_verified(
    client: AsyncClient,
) -> None:
    """The web form relies on this: `/me` hides market.manage, the API takes the edit."""
    shop = await signed_in_shop(client, _phone(), shop_name="Brand New Shop")
    headers = auth_header(shop)
    me = (await client.get("/v1/me", headers=headers)).json()
    assert me["market_available"] is False and "market.manage" not in me["permissions"]
    saved = await client.patch(
        "/v1/market/settings",
        json={"facebook_page": "facebook.com/brandnew", "whatsapp_number": "01700000001"},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    access = (await client.get("/v1/network/access", headers=headers)).json()
    assert access["verification"]["missing"] == ["logo"]


async def test_a_creator_sets_a_profile_photo(
    client: AsyncClient, hire_fakes: Any, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.common.object_storage import ObjectStorage
    from app.core.config import Settings

    stored: dict[str, bytes] = {}

    async def put(_self: Any, key: str, content: bytes, content_type: str = "") -> None:
        stored[key] = content

    async def link(_self: Any, key: str, *, expires_seconds: int = 600) -> str:
        return f"https://img.example.test/{key}"

    monkeypatch.setattr(Settings, "r2_configured", property(lambda _self: True))
    monkeypatch.setattr(ObjectStorage, "put", put)
    monkeypatch.setattr(ObjectStorage, "presigned_get_url", link)
    creator, _handle, _ = await _ready(client, hire_fakes)
    headers = auth_header(creator)
    url = "/v1/market/creator/profile/photo"

    text = await client.post(
        url, files={"image": ("a.png", b"not an image", "image/png")}, headers=headers
    )
    assert text.status_code == 422 and text.json()["details"]["field"] == "image"
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    saved = await client.post(url, files={"image": ("a.png", png, "image/png")}, headers=headers)
    assert saved.status_code == 200, saved.text
    assert list(stored.values()) == [png]
    read = (await client.get("/v1/market/creator/profile", headers=headers)).json()
    assert read["avatar_url"] == f"https://img.example.test/{next(iter(stored))}"
    access = (await client.get("/v1/network/access", headers=headers)).json()
    assert "photo" not in access["strength"]["missing"]
