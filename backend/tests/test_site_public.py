"""WP-S2: the public site's API.

* ``GET /v1/public/site-config``: three states (LIVE / EARLY_ACCESS /
  COMING_SOON) from global switches only, fees and plans from settings and
  the catalogue, couriers from their switches, counts withheld below k = 5,
  cached for a minute, nothing about any tenant.
* ``POST /v1/public/site-events``: anonymous, cookie-free, deduplicated per
  address, page and day, rate-limited, and always 204.
* ``GET /v1/public/market/creators``: published storefronts only, behind
  ``market_public_enabled``; channel numbers only while hires are on.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import date, timedelta

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

from app.common.feature_flags import FeatureFlag, FlagKey
from app.db.session import system_session
from app.entitlements.catalog import PlanCode, plan_catalog
from app.product_events.models import ProductEvent
from app.site.config import NOT_BUILT, reset_site_config_cache
from app.tenants.models import PLATFORM_TENANT_ID
from tests.hire_support import set_flags

SITE_KEYS = [
    str(key)
    for key in (
        FlagKey.MARKET_PUBLIC_ENABLED,
        FlagKey.MARKET_CREATOR_SIGNUP_ENABLED,
        FlagKey.MARKET_ESCROW_ENABLED,
        FlagKey.MARKET_DISPUTES_ENABLED,
        FlagKey.HIRE_ENABLED,
        FlagKey.HIRE_CAMPAIGNS_ENABLED,
        FlagKey.HIRE_DIRECT_ENABLED,
        FlagKey.HIRE_SWARM_ENABLED,
        FlagKey.HIRE_CPM_ENABLED,
        FlagKey.SOCIAL_YOUTUBE_ENABLED,
        FlagKey.SOCIAL_META_ENABLED,
        FlagKey.SOCIAL_TIKTOK_ENABLED,
        FlagKey.CREATOR_EXPLORE_ENABLED,
        FlagKey.STEADFAST_ENABLED,
        FlagKey.PATHAO_ENABLED,
        FlagKey.REDX_ENABLED,
        FlagKey.CARRYBEE_ENABLED,
        FlagKey.PRODUCT_EVENTS_ENABLED,
    )
]


async def _clear() -> None:
    async with system_session("test cleanup: site flags") as db:
        await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key.in_(SITE_KEYS)))
    reset_site_config_cache()


@pytest_asyncio.fixture
async def site_flags() -> AsyncIterator[None]:
    """Every switch the site reads starts off; the minute cache starts empty."""
    await _clear()
    try:
        yield
    finally:
        await _clear()


async def _config(client: AsyncClient) -> dict:
    reset_site_config_cache()
    response = await client.get("/v1/public/site-config")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"].startswith("public, s-maxage=60")
    return response.json()


@pytest.mark.usefixtures("site_flags")
async def test_nothing_on_means_early_access_or_coming_soon(client: AsyncClient, settings) -> None:
    body = await _config(client)
    for key, state in body["status"].items():
        assert state == ("COMING_SOON" if key in NOT_BUILT else "EARLY_ACCESS"), key
    assert {"escrow", "views_facebook", "views_instagram", "views_tiktok"} == NOT_BUILT
    assert body["market"] == {"public": False, "creator_signup": "CLOSED"}
    assert body["hire"]["enabled"] is False and body["money"]["escrow_live"] is False
    assert body["verified_platforms"] == [] and body["couriers"] == []
    assert body["counts"] == {"live_deals": None, "creators": None}
    assert body["billing"] == {
        "free_launch": settings.free_launch_mode,
        "purchases": settings.purchases_enabled,
    }


@pytest.mark.usefixtures("site_flags")
async def test_an_allowlist_reads_as_allowlist_while_sign_up_is_closed(
    client: AsyncClient, settings, monkeypatch
) -> None:
    import uuid

    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_creator_signup_allowlist", [uuid.uuid4()])
    assert (await _config(client))["market"]["creator_signup"] == "ALLOWLIST"


@pytest.mark.usefixtures("site_flags")
async def test_fees_and_plans_come_from_settings_and_the_catalogue(
    client: AsyncClient, settings, monkeypatch
) -> None:
    from app.core.config import get_settings

    # The API reads get_settings(), a new object once an earlier test reset the
    # settings cache: patch both (as the market_flags fixture does).
    both = list({id(settings): settings, id(get_settings()): get_settings()}.values())

    def _set(name: str, value: object) -> None:
        for target in both:
            monkeypatch.setattr(target, name, value)

    _set("market_fee_bps_starter", 1400)
    _set("market_promo_fee_bps", 500)
    _set("market_promo_fee_until", date.today() + timedelta(days=30))
    body = await _config(client)
    fees = body["fees"]
    assert fees["market_seller_bps"] == {
        "free": settings.market_fee_bps_free,
        "starter": 1400,
        "pro": settings.market_fee_bps_pro,
    }
    assert fees["hire_seller_bps"]["pro"] == settings.hire_fee_seller_bps_pro
    assert fees["hire_creator_bps"] == settings.hire_fee_creator_bps
    assert fees["market_creator_bps"] == 0
    assert fees["market_promo"]["bps"] == 500
    catalog = plan_catalog()
    assert [p["code"] for p in body["plans"]] == ["free", "starter", "pro"]
    for plan in body["plans"]:
        assert plan["monthly_price_paisa"] == catalog[PlanCode(plan["code"])].price_paisa
        assert plan["name"] == catalog[PlanCode(plan["code"])].name
    assert body["plans"][2]["limits"]["orders_monthly"] == -1

    _set("market_promo_fee_until", date.today() - timedelta(days=1))
    assert (await _config(client))["fees"]["market_promo"] is None


@pytest.mark.usefixtures("site_flags")
async def test_global_switches_make_features_live(client: AsyncClient) -> None:
    await set_flags(
        [
            str(FlagKey.MARKET_PUBLIC_ENABLED),
            str(FlagKey.MARKET_CREATOR_SIGNUP_ENABLED),
            str(FlagKey.HIRE_ENABLED),
            str(FlagKey.HIRE_CAMPAIGNS_ENABLED),
            str(FlagKey.HIRE_DIRECT_ENABLED),
            str(FlagKey.HIRE_CPM_ENABLED),
            str(FlagKey.SOCIAL_YOUTUBE_ENABLED),
            str(FlagKey.STEADFAST_ENABLED),
            str(FlagKey.PATHAO_ENABLED),
            # The DIRECT settlement mode keeps escrow off even with its flag on.
            str(FlagKey.MARKET_ESCROW_ENABLED),
        ]
    )
    body = await _config(client)
    status = body["status"]
    assert body["market"]["creator_signup"] == "OPEN"
    for key in (
        "commission",
        "delivered",
        "campaign",
        "direct",
        "flat",
        "cpc",
        "cpm",
        "views_youtube",
    ):
        assert status[key] == "LIVE", key
    assert status["swarm"] == "EARLY_ACCESS"
    assert status["escrow"] == "COMING_SOON" and body["money"]["escrow_live"] is False
    for key in ("views_facebook", "views_instagram", "views_tiktok"):
        assert status[key] == "COMING_SOON", key
    assert body["verified_platforms"] == ["youtube"]
    assert body["couriers"] == ["steadfast", "pathao"]


@pytest.mark.usefixtures("site_flags")
async def test_a_switch_on_for_one_workspace_is_still_early_access(client: AsyncClient) -> None:
    async with system_session("test: hire on for one workspace") as db:
        db.add(
            FeatureFlag(
                key=str(FlagKey.HIRE_ENABLED),
                tenant_id=PLATFORM_TENANT_ID,
                enabled=True,
                rollout_percentage=100,
            )
        )
    await set_flags([str(FlagKey.HIRE_CAMPAIGNS_ENABLED)])
    body = await _config(client)
    assert body["hire"]["enabled"] is False
    assert body["status"]["campaign"] == "EARLY_ACCESS"


@pytest.mark.usefixtures("site_flags")
async def test_cpm_is_not_live_without_a_verified_platform(client: AsyncClient) -> None:
    await set_flags([str(FlagKey.HIRE_ENABLED), str(FlagKey.HIRE_CPM_ENABLED)])
    body = await _config(client)
    assert body["hire"]["cpm"] is True
    assert body["status"]["cpm"] == "EARLY_ACCESS"


@pytest.mark.usefixtures("site_flags")
async def test_the_answer_is_cached_for_a_minute(client: AsyncClient) -> None:
    first = await _config(client)
    await set_flags([str(FlagKey.MARKET_PUBLIC_ENABLED)])
    cached = (await client.get("/v1/public/site-config")).json()
    assert cached == first
    assert (await _config(client))["market"]["public"] is True


@pytest.mark.usefixtures("site_flags")
async def test_counts_are_withheld_below_five(client: AsyncClient) -> None:
    await set_flags([str(FlagKey.MARKET_PUBLIC_ENABLED)])
    counts = (await _config(client))["counts"]
    for value in counts.values():
        assert value is None or value >= 5


@pytest.mark.usefixtures("site_flags")
async def test_no_tenant_or_secret_in_the_answer(client: AsyncClient) -> None:
    text = (await client.get("/v1/public/site-config")).text
    assert str(PLATFORM_TENANT_ID) not in text
    assert "tenant" not in text and "secret" not in text.lower()


# ----------------------------------------------------------- site events ---


@pytest_asyncio.fixture
async def beacon(settings, monkeypatch) -> AsyncIterator[None]:
    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_ip_hash_key", SecretStr("s" * 40))
    await set_flags([str(FlagKey.PRODUCT_EVENTS_ENABLED)])
    yield


async def _site_rows(name: str) -> list[ProductEvent]:
    async with system_session("test: read site events") as db:
        return list(
            (
                await db.scalars(
                    sa.select(ProductEvent).where(
                        ProductEvent.tenant_id == PLATFORM_TENANT_ID, ProductEvent.name == name
                    )
                )
            ).all()
        )


@pytest.mark.usefixtures("site_flags", "beacon")
async def test_a_beacon_counts_once_per_address_page_and_day(client: AsyncClient) -> None:
    before = len(await _site_rows("cta_click"))
    page = "explore"
    # A text/plain body, as navigator.sendBeacon sends it (no CORS preflight).
    body = f'{{"name": "cta_click", "role": "creator", "page": "{page}", "locale": "bn"}}'
    headers = {
        "content-type": "text/plain",
        "x-forwarded-for": f"203.0.113.{uuid.uuid4().int % 250}",
    }
    first = await client.post("/v1/public/site-events", content=body, headers=headers)
    assert first.status_code == 204 and "set-cookie" not in first.headers
    again = await client.post("/v1/public/site-events", content=body, headers=headers)
    assert again.status_code == 204
    rows = await _site_rows("cta_click")
    assert len(rows) == before + 1
    newest = max(rows, key=lambda row: row.occurred_at)
    assert newest.props == {"role": "creator", "page": page, "locale": "bn"}
    assert newest.user_id is None


@pytest.mark.usefixtures("site_flags", "beacon")
async def test_a_role_button_click_keeps_where_it_sits(client: AsyncClient) -> None:
    """WP-S2: ``cta_click`` carries hero | mobile_row | split | final | header."""
    before = {row.id for row in await _site_rows("cta_click")}
    headers = {
        "content-type": "text/plain",
        "x-forwarded-for": f"198.51.100.{uuid.uuid4().int % 250}",
    }

    def body(position: str) -> str:
        return (
            '{"name": "cta_click", "role": "seller", "page": "home", "locale": "en", '
            f'"position": "{position}"}}'
        )

    for position in ("hero", "hero", "final", "sidebar"):
        response = await client.post(
            "/v1/public/site-events", content=body(position), headers=headers
        )
        assert response.status_code == 204
    props = [row.props for row in await _site_rows("cta_click") if row.id not in before]
    # One row per position and day; an unknown position is stored without one.
    assert sorted(p.get("position") or "" for p in props) == ["", "final", "hero"]
    assert all(p["role"] == "seller" and p["page"] == "home" for p in props)


@pytest.mark.usefixtures("site_flags", "beacon")
async def test_a_bad_beacon_is_dropped_quietly(client: AsyncClient) -> None:
    before = len(await _site_rows("signup_completed"))
    for body in (
        "",
        "not json",
        '{"name": "signup_completed"}',
        '{"name": "landing_view"' + " " * 600 + "}",
    ):
        response = await client.post(
            "/v1/public/site-events", content=body, headers={"content-type": "text/plain"}
        )
        assert response.status_code == 204
    assert len(await _site_rows("signup_completed")) == before


@pytest.mark.usefixtures("site_flags", "beacon")
async def test_unknown_codes_are_not_stored(client: AsyncClient) -> None:
    body = '{"name": "landing_view", "role": "admin", "page": "+8801700000000", "locale": "fr"}'
    headers = {
        "content-type": "text/plain",
        "x-forwarded-for": f"198.51.100.{uuid.uuid4().int % 250}",
    }
    assert (
        await client.post("/v1/public/site-events", content=body, headers=headers)
    ).status_code == 204
    rows = await _site_rows("landing_view")
    assert rows and max(rows, key=lambda row: row.occurred_at).props == {}


# ------------------------------------------------------ creator directory ---


async def test_the_directory_is_closed_while_the_network_is_off(client: AsyncClient) -> None:
    await set_flags([str(FlagKey.MARKET_PUBLIC_ENABLED)], enabled=False)
    try:
        response = await client.get("/v1/public/market/creators")
        assert response.status_code == 404
    finally:
        async with system_session("test cleanup") as db:
            await db.execute(
                sa.delete(FeatureFlag).where(FeatureFlag.key == str(FlagKey.MARKET_PUBLIC_ENABLED))
            )
