"""WP-S4/S5: the role picked at sign-up, the workspace a session opens, early
access and the creator waitlist, and the workspace mode.

* ``PUT /v1/me/signup-intent`` stores the role on the user (it survives the
  email/OTP round trip) and counts ``signup_completed`` once.
* A seller who signed up from the site gets a NETWORK_SIMPLE shop; every other
  shop is FULL. The mode is navigation only.
* A user with a shop and a Studio opens the one chosen last; two shops still
  require a choice.
* ``POST /v1/early-access`` keeps one row per user and feature, rejects unknown
  features, and the creator waitlist works with no workspace at all.
"""

from __future__ import annotations

import uuid

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.auth.service import TenantSummary, auto_tenant
from app.common.feature_flags import FlagKey
from app.db.session import system_session
from app.product_events.models import ProductEvent
from app.site.models import EarlyAccessRequest
from app.tenants.models import PLATFORM_TENANT_ID
from tests.conftest_commerce import signed_in_shop
from tests.hire_support import set_flags
from tests.test_auth_flow import auth_header, sign_in
from tests.test_market_supply import _phone, market_flags  # noqa: F401


@pytest.fixture(autouse=True)
async def _events_on() -> None:
    await set_flags([str(FlagKey.PRODUCT_EVENTS_ENABLED)])


async def _events(name: str, *, tenant_id: uuid.UUID | str, user_id: str | None = None) -> list:
    async with system_session("test: read events") as db:
        statement = sa.select(ProductEvent).where(
            ProductEvent.name == name, ProductEvent.tenant_id == uuid.UUID(str(tenant_id))
        )
        if user_id is not None:
            statement = statement.where(ProductEvent.user_id == uuid.UUID(str(user_id)))
        return list((await db.scalars(statement)).all())


async def _me(client: AsyncClient, session: dict) -> dict:
    response = await client.get("/v1/me", headers=auth_header(session))
    assert response.status_code == 200, response.text
    return response.json()


def _summary(kind: str) -> TenantSummary:
    return TenantSummary(
        id=uuid.uuid4(), name="x", role="OWNER", onboarding_complete=True, kind=kind
    )


def test_a_session_opens_the_last_workspace_only_when_the_choice_is_clear() -> None:
    shop, studio, other = _summary("SELLER"), _summary("CREATOR"), _summary("SELLER")
    assert auto_tenant([shop], None) is shop
    assert auto_tenant([shop, studio], studio.id) is studio
    assert auto_tenant([shop, studio], None) is None
    assert auto_tenant([shop, studio], uuid.uuid4()) is None
    # Two shops: the seller always chooses, whatever was used last.
    assert auto_tenant([shop, other, studio], shop.id) is None


async def test_the_signup_role_is_kept_and_counted_once(client: AsyncClient) -> None:
    session = await sign_in(client, _phone())
    headers = auth_header(session)
    assert (await _me(client, session))["signup_intent"] is None
    for role in ("creator", "seller"):
        response = await client.put("/v1/me/signup-intent", json={"role": role}, headers=headers)
        assert response.status_code == 200, response.text
    me = await _me(client, session)
    assert me["signup_intent"] == "SELLER"
    events = await _events(
        "signup_completed", tenant_id=PLATFORM_TENANT_ID, user_id=session["user_id"]
    )
    assert len(events) == 1 and events[0].props == {"role": "creator"}
    bad = await client.put("/v1/me/signup-intent", json={"role": "admin"}, headers=headers)
    assert bad.status_code == 422


async def test_site_events_are_counted_with_a_shop_open(client: AsyncClient) -> None:
    """They sit in the platform's workspace, whichever shop the session has open."""
    session = await signed_in_shop(client, _phone())
    headers = auth_header(session)
    me = await _me(client, session)
    assert me["tenant_id"] is not None and me["signup_intent"] is None
    response = await client.put("/v1/me/signup-intent", json={"role": "seller"}, headers=headers)
    assert response.status_code == 200, response.text
    response = await client.post("/v1/early-access", json={"feature": "creator"}, headers=headers)
    assert response.status_code == 200, response.text
    for name in ("signup_completed", "creator_waitlist_joined"):
        events = await _events(name, tenant_id=PLATFORM_TENANT_ID, user_id=me["user_id"])
        assert len(events) == 1, name
        assert not await _events(name, tenant_id=me["tenant_id"])


async def test_a_seller_from_the_site_starts_on_the_network(client: AsyncClient) -> None:
    session = await sign_in(client, _phone())
    headers = auth_header(session)
    await client.put("/v1/me/signup-intent", json={"role": "seller"}, headers=headers)
    created = await client.post(
        "/v1/tenants", json={"name": "Taant Ghor", "business_category": "CLOTHING"}, headers=headers
    )
    assert created.status_code == 201, created.text
    me = await _me(client, session)
    assert [t["workspace_mode"] for t in me["tenants"]] == ["NETWORK_SIMPLE"]

    # Any other shop (the app's own sign-up, no role picked) keeps the whole dashboard.
    plain = await signed_in_shop(client, _phone())
    assert [t["workspace_mode"] for t in (await _me(client, plain))["tenants"]] == ["FULL"]


async def test_turning_the_business_dashboard_on_is_navigation_only(client: AsyncClient) -> None:
    session = await sign_in(client, _phone())
    headers = auth_header(session)
    await client.put("/v1/me/signup-intent", json={"role": "seller"}, headers=headers)
    shop = (
        await client.post(
            "/v1/tenants", json={"name": "Shop", "business_category": "CLOTHING"}, headers=headers
        )
    ).json()
    before = (await _me(client, session))["permissions"]
    for mode in ("FULL", "NETWORK_SIMPLE", "FULL"):
        response = await client.patch("/v1/workspace/mode", json={"mode": mode}, headers=headers)
        assert response.status_code == 200, response.text
        assert response.json() == {"workspace_mode": mode}
    me = await _me(client, session)
    assert me["tenants"][0]["workspace_mode"] == "FULL"
    assert me["permissions"] == before
    # Counted once per shop, however often it is switched.
    assert len(await _events("business_dashboard_enabled", tenant_id=shop["tenant_id"])) == 1
    bad = await client.patch("/v1/workspace/mode", json={"mode": "MAX"}, headers=headers)
    assert bad.status_code == 422


async def test_without_a_shop_the_mode_cannot_change(client: AsyncClient) -> None:
    session = await sign_in(client, _phone())
    response = await client.patch(
        "/v1/workspace/mode", json={"mode": "FULL"}, headers=auth_header(session)
    )
    assert response.status_code in (401, 403), response.text


async def test_early_access_is_one_row_per_feature(client: AsyncClient) -> None:
    shop = await signed_in_shop(client, _phone())
    headers = auth_header(shop)
    unknown = await client.post("/v1/early-access", json={"feature": "escrow"}, headers=headers)
    assert unknown.status_code == 422
    for _ in range(2):
        response = await client.post(
            "/v1/early-access", json={"feature": "Campaign"}, headers=headers
        )
        assert response.status_code == 200, response.text
    listed = (await client.get("/v1/early-access", headers=headers)).json()["items"]
    assert [item["feature"] for item in listed] == ["campaign"]
    async with system_session("test: read requests") as db:
        rows = (
            await db.scalars(
                sa.select(EarlyAccessRequest).where(
                    EarlyAccessRequest.user_id == uuid.UUID(shop["user_id"])
                )
            )
        ).all()
    assert len(rows) == 1 and str(rows[0].tenant_id) == str(shop["tenant_id"])
    events = await _events("early_access_requested", tenant_id=shop["tenant_id"])
    assert len(events) == 1 and events[0].props == {"feature": "campaign"}


async def test_the_creator_waitlist_needs_no_workspace(client: AsyncClient) -> None:
    session = await sign_in(client, _phone())
    headers = auth_header(session)
    response = await client.post("/v1/early-access", json={"feature": "creator"}, headers=headers)
    assert response.status_code == 200, response.text
    assert [item["feature"] for item in response.json()["items"]] == ["creator"]
    joined = await _events(
        "creator_waitlist_joined", tenant_id=PLATFORM_TENANT_ID, user_id=session["user_id"]
    )
    assert len(joined) == 1


@pytest.mark.usefixtures("market_flags")
async def test_a_shop_and_a_studio_open_the_one_used_last(client: AsyncClient) -> None:
    phone = _phone()
    shop = await signed_in_shop(client, phone)
    created = await client.post(
        "/v1/creators", json={"display_name": "Rima"}, headers=auth_header(shop)
    )
    assert created.status_code == 201, created.text
    studio_id = created.json()["tenant_id"]
    chosen = await client.post(
        "/v1/auth/select-tenant", json={"tenant_id": studio_id}, headers=auth_header(shop)
    )
    assert chosen.status_code == 200, chosen.text
    me = await _me(client, {**shop, **chosen.json()})
    assert str(me["last_tenant_id"]) == str(studio_id)

    again = await sign_in(client, phone)
    assert str((await _me(client, again))["tenant_id"]) == str(studio_id)
