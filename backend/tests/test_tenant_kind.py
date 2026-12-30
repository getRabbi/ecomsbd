"""V5 WP-M0.2: workspace kinds (ADR 0006).

* ``tenants.kind``: every shop is SELLER, migration ``a50001`` seeds one PLATFORM row.
* ``/v1/me`` and the sign-in response carry ``kind`` per membership.
* Seller routers refuse a creator workspace with 403 ``MARKET_WRONG_WORKSPACE``
  through one router dependency; shared routes keep working; routes without a
  session (provider webhooks) are untouched.
* "All shops" jobs and lists skip creator workspaces and the platform row.

Creator workspaces arrive in M1; here a shop's row is switched to CREATOR
through a system session to stand in for one.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from fastapi.dependencies.models import Dependant
from httpx import AsyncClient

from app.api.deps import REQUIRE_KIND_MARKER
from app.core.clock import utc_now
from app.db.session import system_session
from app.tenants.models import PLATFORM_TENANT_ID, Tenant, TenantKind, TenantUser
from tests.conftest_commerce import signed_in_shop
from tests.route_support import api_routes
from tests.test_auth_flow import auth_header


async def _set_kind(tenant_id: str, kind: TenantKind) -> None:
    async with system_session("test fixture: workspace kind") as db:
        tenant = await db.get(Tenant, uuid.UUID(tenant_id))
        assert tenant is not None
        tenant.kind = str(kind)


async def _creator(client: AsyncClient, phone: str) -> dict[str, Any]:
    shop = await signed_in_shop(client, phone, shop_name="Creator Stand-in")
    await _set_kind(str(shop["tenant_id"]), TenantKind.CREATOR)
    return shop


# ----------------------------------------------------------------- schema ---


async def test_the_migration_seeds_one_platform_row_with_no_members(system_db) -> None:
    platform = await system_db.get(Tenant, PLATFORM_TENANT_ID)
    assert platform is not None
    assert platform.kind == TenantKind.PLATFORM
    members = await system_db.scalar(
        sa.select(sa.func.count(TenantUser.id)).where(TenantUser.tenant_id == PLATFORM_TENANT_ID)
    )
    assert members == 0
    rows = await system_db.scalar(
        sa.select(sa.func.count(Tenant.id)).where(Tenant.kind == str(TenantKind.PLATFORM))
    )
    assert rows == 1


async def test_a_new_shop_is_a_seller_and_me_says_so(client: AsyncClient, unique_phone) -> None:
    shop = await signed_in_shop(client, unique_phone)
    me = (await client.get("/v1/me", headers=auth_header(shop))).json()
    assert [t["kind"] for t in me["tenants"]] == ["SELLER"]


async def test_me_reports_a_creator_workspace(client: AsyncClient, unique_phone) -> None:
    creator = await _creator(client, unique_phone)
    response = await client.get("/v1/me", headers=auth_header(creator))
    assert response.status_code == 200, response.text
    assert [t["kind"] for t in response.json()["tenants"]] == ["CREATOR"]


# ---------------------------------------------------------- require_kind ---


async def test_seller_routes_refuse_a_creator_workspace(client: AsyncClient, unique_phone) -> None:
    creator = await _creator(client, unique_phone)
    headers = auth_header(creator)
    # Endpoint-level permission dependency, router-level rule.
    orders = await client.get("/v1/orders", headers=headers)
    assert orders.status_code == 403, orders.text
    assert orders.json()["code"] == "MARKET_WRONG_WORKSPACE"
    # Decorator ``dependencies=[...]`` only (no principal parameter).
    link = await client.post(
        "/v1/devices/link",
        json={"install_id": "install-wp-m02", "platform": "android", "name": "Phone"},
        headers=headers,
    )
    assert link.status_code == 403, link.text
    assert link.json()["code"] == "MARKET_WRONG_WORKSPACE"
    plans = await client.get("/v1/billing/plans", headers=headers)
    assert plans.json()["code"] == "MARKET_WRONG_WORKSPACE"


async def test_shared_routes_still_serve_a_creator_workspace(
    client: AsyncClient, unique_phone
) -> None:
    creator = await _creator(client, unique_phone)
    headers = auth_header(creator)
    assert (await client.get("/v1/tenant", headers=headers)).status_code == 200
    assert (await client.get("/v1/team", headers=headers)).status_code == 200


async def test_a_seller_is_unaffected(client: AsyncClient, unique_phone) -> None:
    shop = await signed_in_shop(client, unique_phone)
    response = await client.get("/v1/orders", headers=auth_header(shop))
    assert response.status_code == 200, response.text


async def test_the_rule_never_authenticates_on_its_own(client: AsyncClient) -> None:
    # No session: the route's own authentication answers (401), not the rule.
    assert (await client.get("/v1/orders")).status_code == 401
    # A provider webhook on a seller router may carry its own Authorization
    # header; the rule must not try to read it as a session.
    hook = await client.post(
        "/v1/billing/webhooks/not-a-provider",
        content=b"{}",
        headers={"Authorization": "Bearer provider-signed-jwt"},
    )
    assert hook.status_code == 404
    assert hook.json() == {"accepted": False, "reason": "unknown_provider"}


def _has_rule(dependant: Dependant) -> bool:
    for dependency in dependant.dependencies:
        if dependency.call is not None and hasattr(dependency.call, REQUIRE_KIND_MARKER):
            return True
        if _has_rule(dependency):
            return True
    return False


#: Routers that serve every workspace kind or take no session at all.
_SHARED_MODULES = {
    "account",
    "admin",
    # Speed run 2: bootstrap/batch fan out to real routes, each with its own kind rule.
    "app_bootstrap",
    "auth",
    "confirmations_public",
    "courier_webhooks",
    "creators",
    "feedback",
    "integration_webhooks",
    "market_admin",
    "market_public",
    "messaging_public",
    "realtime",
    # WP-S4/S5: sign-up role and early access need no workspace; the mode
    # route checks for a seller workspace itself.
    "site_account",
    "team",
    "tenants",
    "voice_awaj",
    "voice_twilio",
    "voice_webhooks",
}


#: No workspace session at all: public reads, the operator's own token, signed
#: provider calls, the OAuth return, the way back from the payment page (it reads and changes
#: nothing, it only sends the browser on) and the fee quote (the site's calculator).
_SHARED_PATHS = (
    "/public/",
    "/admin/",
    "/webhooks/",
    "/social/oauth/",
    "/billing/online/return/",
    "/fees/quote",
)


def test_every_route_is_either_seller_only_or_listed_as_shared(settings) -> None:
    """A new router has to choose: mounted ``SELLER_ONLY`` or added above."""
    from app.main import create_app

    routes = [*api_routes(create_app(settings), settings.api_v1_prefix)]
    assert len(routes) > 400, "the route list is empty: this test would check nothing"
    unruled, misplaced = [], []
    for route in routes:
        module = route.endpoint.__module__.rsplit(".", 1)[-1]
        ruled = _has_rule(route.dependant)
        if module in _SHARED_MODULES and ruled:
            misplaced.append(route.path)
        if route.path.removeprefix(settings.api_v1_prefix).startswith(_SHARED_PATHS):
            continue
        if module not in _SHARED_MODULES and not ruled:
            unruled.append(f"{module}: {route.path}")
    assert not unruled, f"seller routes without SELLER_ONLY: {unruled}"
    assert not misplaced, f"shared routes behind SELLER_ONLY: {misplaced}"


# ------------------------------------------------------- "all shops" sites ---


async def test_shop_jobs_skip_creator_and_platform_workspaces(
    client: AsyncClient, unique_phone
) -> None:
    from app.notifications.jobs import _active_tenants

    seller = await signed_in_shop(client, unique_phone)
    creator = await _creator(client, f"017{uuid.uuid4().int % 100_000_000:08d}")
    ids = {tenant_id for tenant_id, _zone in await _active_tenants()}
    assert uuid.UUID(str(seller["tenant_id"])) in ids
    assert uuid.UUID(str(creator["tenant_id"])) not in ids
    assert PLATFORM_TENANT_ID not in ids


async def test_network_cohorts_skip_a_creator_workspace(client: AsyncClient, unique_phone) -> None:
    from app.analytics.network import _eligible
    from app.analytics.network_models import NetworkPreference

    seller = await signed_in_shop(client, unique_phone)
    creator = await _creator(client, f"017{uuid.uuid4().int % 100_000_000:08d}")
    long_ago = utc_now() - timedelta(days=90)
    async with system_session("test fixture: network opt-in") as db:
        for shop in (seller, creator):
            db.add(
                NetworkPreference(
                    tenant_id=uuid.UUID(str(shop["tenant_id"])), opted_in=True, opted_in_at=long_ago
                )
            )
    async with system_session("test: network cohorts") as db:
        eligible = await _eligible(db, utc_now())
    assert uuid.UUID(str(seller["tenant_id"])) in eligible
    assert uuid.UUID(str(creator["tenant_id"])) not in eligible


async def test_the_funnel_counts_shops_only(client: AsyncClient, unique_phone) -> None:
    from app.product_events.models import ProductEvent, ProductEventName
    from app.product_events.service import ProductEventService

    creator = await _creator(client, unique_phone)
    step = ProductEventName.SHOP_CREATED
    today = utc_now().date()

    async def shops_at_step() -> int:
        async with system_session("test: funnel") as db:
            steps = await ProductEventService(db).funnel(start=today, end=today)
        return next(s.shops for s in steps if s.name == str(step))

    before = await shops_at_step()
    async with system_session("test fixture: a creator's event") as db:
        db.add(
            ProductEvent(
                tenant_id=uuid.UUID(str(creator["tenant_id"])),
                name=str(step),
                dedupe_key=f"wp-m02-{uuid.uuid4().hex[:12]}",
            )
        )
    assert await shops_at_step() == before


async def test_admin_lists_shops_by_default_and_other_kinds_on_request(
    client: AsyncClient, unique_phone
) -> None:
    from app.admin.auth import AdminPrincipal
    from app.admin.models import PlatformAdminRole
    from app.admin.service import AdminService

    creator = await _creator(client, unique_phone)
    admin = AdminPrincipal(admin_id=None, label="test", role=PlatformAdminRole.SUPPORT)
    async with system_session("test: admin search") as db:
        service = AdminService(db, admin=admin)
        shops = await service.search_tenants(str(creator["tenant_id"]))
        creators = await service.search_tenants(str(creator["tenant_id"]), kind=TenantKind.CREATOR)
        platform = await service.search_tenants(str(PLATFORM_TENANT_ID), kind=TenantKind.PLATFORM)
    assert shops == []
    assert [(s.tenant_id, s.kind) for s in creators] == [
        (uuid.UUID(str(creator["tenant_id"])), "CREATOR")
    ]
    assert [s.kind for s in platform] == ["PLATFORM"]
