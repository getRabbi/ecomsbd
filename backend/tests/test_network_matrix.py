"""WP "Two personas" follow-up: the endpoint × kind × status matrix.

What a workspace's shell and a creator profile view call, for every workspace kind
and network status, answers without a 403:

* ``GET /billing/entitlements`` serves a Creator Studio too, with the creator's own
  entitlements only (team seats, AI helpers), so the Studio shell has no 403;
* ``POST /hire/events`` follows the lists it reports on (browsing needs no
  approval), so a shop waiting for support that opens a profile gets no 403.

Acting (inviting, hiring, bidding) still waits for approval: that side is
``test_network_access``.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.feature_flags import FlagKey
from app.db.session import system_session
from app.entitlements.catalog import CREATOR_ENTITLEMENTS, Entitlement
from app.tenants.models import NetworkStatus, Tenant
from tests.conftest_commerce import signed_in_shop
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_admin import _provision_admin, admin_client, admin_header  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import FLAT, _project, _ready
from tests.test_market_supply import _creator, _phone, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("admin_client", "market_flags", "hire_fakes")

#: Every workspace's shell reads these on load (web and app).
SHELL = (
    ("GET", "/v1/me"),
    ("GET", "/v1/billing/entitlements"),
    ("GET", "/v1/notifications/unread-count"),
    ("GET", "/v1/network/access"),
    ("GET", "/v1/market/categories"),
    ("POST", "/v1/hire/events"),
)
#: A shop opening a creator from Explore (the profile page and what it sends).
PROFILE_VIEW = (
    ("GET", "/v1/creators/explore"),
    ("GET", "/v1/network/founding"),
    ("GET", "/v1/network/creators/{handle}"),
    ("GET", "/v1/shortlists"),
    ("POST", "/v1/hire/events"),
)


async def _decide(client: AsyncClient, tenant_id: Any, verb: str) -> None:
    body = {"reason": "Not a fit yet"} if verb == "decline" else {}
    done = await client.post(
        f"/v1/admin/access-requests/{tenant_id}/{verb}", json=body, headers=admin_header()
    )
    assert done.status_code == 200, done.text


async def _set_status(tenant_id: Any, status: NetworkStatus) -> None:
    async with system_session("test fixture: network status") as db:
        tenant = await db.get(Tenant, uuid.UUID(str(tenant_id)))
        assert tenant is not None
        tenant.network_status = str(status)


async def _seller(client: AsyncClient, status: NetworkStatus) -> dict[str, Any]:
    shop = await signed_in_shop(client, _phone(), shop_name=f"Matrix Shop {status}")
    if status == NetworkStatus.REQUESTED:
        asked = await client.post("/v1/network/access/request", json={}, headers=auth_header(shop))
        assert asked.status_code == 200, asked.text
    elif status == NetworkStatus.APPROVED:
        await _decide(client, shop["tenant_id"], "approve")
    elif status == NetworkStatus.DECLINED:
        await _decide(client, shop["tenant_id"], "decline")
    return shop


async def _studio(client: AsyncClient, status: NetworkStatus) -> dict[str, Any]:
    if status == NetworkStatus.REQUESTED:
        # Sign-up closed: a new Studio is not submitted (R2 R3), then asks.
        await set_flags([str(FlagKey.MARKET_CREATOR_SIGNUP_ENABLED)], enabled=False)
        try:
            waiting = await _creator(client, "Matrix Waiting")
        finally:
            await set_flags([str(FlagKey.MARKET_CREATOR_SIGNUP_ENABLED)], enabled=True)
        asked = await client.post(
            "/v1/network/access/request", json={}, headers=auth_header(waiting)
        )
        assert asked.status_code == 200, asked.text
        return waiting
    creator = await _creator(client, f"Matrix {status}")  # sign-up open: APPROVED at once
    if status == NetworkStatus.DECLINED:
        await _decide(client, creator["tenant_id"], "decline")
    elif status == NetworkStatus.NONE:
        await _set_status(creator["tenant_id"], NetworkStatus.NONE)  # a Studio from before
    return creator


async def _call(client: AsyncClient, who: dict[str, Any], method: str, path: str) -> Any:
    if method == "POST":  # /hire/events: an open from Explore (a shop) or nothing (a Studio)
        return await client.post(path, json=who["events"], headers=auth_header(who))
    return await client.get(path, headers=auth_header(who))


async def test_no_shell_or_profile_view_call_is_refused_for_any_kind_or_status(
    client: AsyncClient, hire_fakes: Any
) -> None:
    creator, handle, _ = await _ready(client, hire_fakes)
    card = await client.put(
        "/v1/rate-card", json={"published": True, "packages": [FLAT]}, headers=auth_header(creator)
    )
    assert card.status_code == 200, card.text
    await _project(creator)
    opened = {
        "events": [{"type": "open", "surface": "explore", "creator_handle": handle, "id": "matrix"}]
    }

    cells: list[tuple[str, NetworkStatus, dict[str, Any], tuple[tuple[str, str], ...]]] = []
    for status in NetworkStatus:
        shop = {**await _seller(client, status), "events": opened}
        cells.append(("SELLER", status, shop, SHELL + PROFILE_VIEW))
        studio = {**await _studio(client, status), "events": {"events": []}}
        cells.append(("CREATOR", status, studio, SHELL))

    refused: list[str] = []
    for kind, status, who, endpoints in cells:
        async with system_session("test: matrix status") as db:
            stored = await db.scalar(
                sa.select(Tenant.network_status).where(
                    Tenant.id == uuid.UUID(str(who["tenant_id"]))
                )
            )
        assert stored == status, (kind, status, stored)
        for method, path in endpoints:
            answer = await _call(client, who, method, path.format(handle=handle))
            if answer.status_code != 200:
                code = answer.json().get("code")
                refused.append(f"{kind} {status}: {method} {path} -> {answer.status_code} {code}")
            elif path == "/v1/billing/entitlements":
                keys = set(answer.json()["entitlements"])
                if kind == "CREATOR":
                    assert keys == {str(e) for e in CREATOR_ENTITLEMENTS}, keys
                else:
                    assert str(Entitlement.ORDERS_MONTHLY_LIMIT) in keys
            elif path == "/v1/hire/events" and kind == "SELLER":
                assert answer.json()["accepted"] + answer.json()["duplicate"] == 1, answer.text
    assert not refused, "\n".join(refused)


async def test_events_follow_the_browsing_kill_switch(client: AsyncClient, hire_fakes: Any) -> None:
    """Hire access is not the gate any more; closing browsing closes the events too."""
    shop = await signed_in_shop(client, _phone(), shop_name="Matrix Closed Shop")
    await set_flags([str(FlagKey.CREATOR_EXPLORE_ENABLED)], enabled=False)
    try:
        closed = await client.post(
            "/v1/hire/events", json={"events": []}, headers=auth_header(shop)
        )
        assert closed.status_code == 403 and closed.json()["code"] == "HIRE_DISABLED"
    finally:
        await set_flags([str(FlagKey.CREATOR_EXPLORE_ENABLED)], enabled=True)
    creator = await _creator(client, "Matrix Wrong Role")
    plans = await client.get("/v1/billing/plans", headers=auth_header(creator))
    assert plans.json()["code"] == "MARKET_WRONG_WORKSPACE"  # the rest of billing is a shop's
