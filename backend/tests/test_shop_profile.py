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
