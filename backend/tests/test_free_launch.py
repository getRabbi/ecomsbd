"""Everything is free: what stays closed is permission, provider setup and daily caps.

``FREE_LAUNCH_MODE`` itself is retired: either value gives the same answers.
"""

import uuid

import pytest
import sqlalchemy as sa

from app.core.config import Settings
from app.core.errors import RateLimitedError
from app.db.session import system_session
from app.entitlements.catalog import Entitlement
from app.entitlements.service import EntitlementService
from app.pricing.seed import V2_BODY
from app.tenants.models import TenantUser
from tests.conftest_commerce import create_order, signed_in_shop
from tests.test_auth_flow import auth_header
from tests.test_entitlements import _tenant


@pytest.mark.parametrize("value", [True, False])
async def test_the_setting_changes_nothing(system_db, settings: Settings, value):
    tenant = await _tenant(system_db)
    ignored = settings.model_copy(update={"free_launch_mode": value})
    snapshot = await EntitlementService(system_db, settings=ignored).snapshot(tenant)
    # The three fields installed apps read: everything open, nothing to sell.
    assert snapshot.free_launch_mode and snapshot.effective_access == "full_access"
    assert all(v is True or v for v in snapshot.entitlements.values())


async def test_boot_says_once_that_the_setting_is_ignored(settings, monkeypatch):
    import app.main as main

    said: list[str] = []
    monkeypatch.setattr(main.log, "info", lambda text, *a, **k: said.append(text))
    monkeypatch.setattr(settings, "free_launch_mode", True)
    app = main.create_app(settings)
    async with app.router.lifespan_context(app):
        pass
    assert len([text for text in said if "FREE_LAUNCH_MODE is ignored" in text]) == 1


async def test_risk_checks_stop_at_the_days_fair_use(system_db, settings):
    tenant = await _tenant(system_db)
    service = EntitlementService(system_db, settings=settings)
    cap = V2_BODY["fair_use"]["risk_checks_daily"]
    await service.consume(tenant, Entitlement.RISK_CHECKS_DAILY, amount=cap)
    with pytest.raises(RateLimitedError):
        await service.consume(tenant, Entitlement.RISK_CHECKS_DAILY)


async def test_auth_rbac_and_tenant_isolation_remain(client, unique_phone):
    assert (await client.get("/v1/billing/entitlements")).status_code == 401
    assert (await client.get("/v1/analytics/products")).status_code == 401
    owner = await signed_in_shop(client, unique_phone)
    order = (await create_order(client, owner))["order"]
    other = await signed_in_shop(client, "018" + unique_phone[3:])
    assert (
        await client.get(f"/v1/orders/{order['id']}", headers=auth_header(other))
    ).status_code == 404
    async with system_session("test free-launch RBAC") as db:
        member = await db.scalar(
            sa.select(TenantUser).where(TenantUser.tenant_id == uuid.UUID(owner["tenant_id"]))
        )
        member.role = "VIEWER"
    assert (
        await client.post("/v1/reconciliation/scan", headers=auth_header(owner))
    ).status_code == 403
    assert (
        await client.get("/v1/analytics/products", headers=auth_header(owner))
    ).status_code == 403


async def test_external_setup_remains_and_no_plan_is_sold(client, unique_phone):
    shop = await signed_in_shop(client, unique_phone)
    headers = auth_header(shop)
    order = (await create_order(client, shop))["order"]
    external = await client.get(
        f"/v1/external-risk/customers/{order['customer_id']}", headers=headers
    )
    assert external.status_code == 200 and external.json()["facts"] == []
    assert external.json()["blocker"]
    hub = (await client.get("/v1/integrations", headers=headers)).json()
    providers = {row["provider"]: row for row in hub["providers"]}
    assert providers["MESSENGER"]["blocker"] == "META_APP_SETUP_REQUIRED"
    assert providers["SHOPIFY"]["available"] is False
    channel = (await client.get("/v1/billing/channel", headers=headers)).json()
    assert not channel["can_purchase"] and not channel["allows_external_payment_link"]
    assert channel["providers"] == []
    checkout = await client.post("/v1/billing/web/checkout", headers=headers, json={"plan": "pro"})
    assert checkout.status_code == 422


async def test_released_modules_remain_accessible_to_free_owner(client, unique_phone):
    shop = await signed_in_shop(client, unique_phone)
    for path in (
        "/v1/integrations",
        "/v1/automation/workflows",
        "/v1/campaigns",
        "/v1/forecasting/demand",
        "/v1/procurement/suppliers",
        "/v1/developers/keys",
        "/v1/network-intelligence",
        "/v1/team",
        "/v1/customers/risk-check?phone=01700000000",
    ):
        response = await client.get(path, headers=auth_header(shop))
        assert response.status_code == 200, (path, response.text)
