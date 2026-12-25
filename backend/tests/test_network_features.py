"""Network-first D7: one honest state per network feature on ``GET /v1/me``.

The resolver is pure, so every state is pinned here; the API test checks that
``/me`` keeps every field old app builds read, and reproduces the "Campaigns:
HIRE_DISABLED" bug: an approved shop whose own ``hire_enabled`` row is on while the
global ``hire_campaigns_enabled`` is off must see EARLY_ACCESS, not OPEN.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.feature_flags import FeatureFlag, FlagKey
from app.db.session import system_session
from app.network.features import (
    COMING_SOON,
    DECLINED,
    EARLY_ACCESS,
    FEATURES,
    NEEDS_APPROVAL,
    OPEN,
    PENDING,
    resolve,
)
from tests.conftest_commerce import signed_in_shop
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_hires import _offer_body, ready_creator
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_supply import _phone, _seller, market_flags  # noqa: F401

STATES = {OPEN, EARLY_ACCESS, NEEDS_APPROVAL, PENDING, DECLINED, COMING_SOON}


def _state(feature: str = "campaigns", **kw: Any) -> str:
    args: dict[str, Any] = {"global_on": True, "workspace_on": True, "network_status": "APPROVED"}
    args.update(kw)
    return resolve(feature, **args)


def test_open_needs_global_workspace_and_approval() -> None:
    assert _state() == OPEN
    # A shop from before the review (NONE) that already had its switch stays open.
    assert _state(network_status="NONE") == OPEN


def test_a_switched_off_feature_is_early_access_whatever_the_workspace() -> None:
    for status in ("NONE", "REQUESTED", "APPROVED", "DECLINED"):
        assert _state(global_on=False, network_status=status) == EARLY_ACCESS


def test_review_states() -> None:
    assert _state(network_status="REQUESTED") == PENDING
    assert _state(network_status="DECLINED") == DECLINED
    assert _state(workspace_on=False, network_status="NONE") == NEEDS_APPROVAL
    # Approved, but this workspace's own switch is off: opening in stages.
    assert _state(workspace_on=False, network_status="APPROVED") == EARLY_ACCESS


def test_not_built_is_coming_soon_before_anything_else(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.network.features as features

    monkeypatch.setattr(features, "NOT_BUILT", frozenset({"campaign"}))
    assert (
        features.resolve("campaigns", global_on=True, workspace_on=True, network_status="APPROVED")
        == COMING_SOON
    )


def test_browsing_needs_no_approval() -> None:
    for status in ("NONE", "REQUESTED", "DECLINED"):
        assert _state("explore", workspace_on=False, network_status=status) == OPEN
    assert _state("explore", global_on=False) == EARLY_ACCESS


@pytest_asyncio.fixture(name="campaigns_off")
async def campaigns_off_fixture() -> AsyncIterator[None]:
    """Hire on globally, campaigns off: the production state behind the 403."""
    keys = [
        str(FlagKey.HIRE_ENABLED),
        str(FlagKey.HIRE_DIRECT_ENABLED),
        str(FlagKey.MARKET_ENABLED),
    ]
    await set_flags(keys)
    await set_flags([str(FlagKey.HIRE_CAMPAIGNS_ENABLED)], enabled=False)
    try:
        yield
    finally:
        async with system_session("test cleanup: network features") as db:
            await db.execute(
                sa.delete(FeatureFlag).where(
                    FeatureFlag.key.in_([*keys, str(FlagKey.HIRE_CAMPAIGNS_ENABLED)])
                )
            )


@pytest.mark.usefixtures("campaigns_off")
async def test_me_keeps_old_fields_and_says_campaigns_are_early_access(client: AsyncClient) -> None:
    shop = await signed_in_shop(client, _phone(), shop_name="Features Test Shop")
    me = (await client.get("/v1/me", headers=auth_header(shop))).json()
    for old in (
        "user_id",
        "tenant_id",
        "permissions",
        "tenants",
        "needs_onboarding",
        "autopilot_available",
        "market_available",
        "market_seller_tab",
        "market_creator_signup",
        "network_status",
        "network_browse",
        "hire_available",
        "signup_intent",
        "last_tenant_id",
    ):
        assert old in me, old
    assert "workspace_mode" in me["tenants"][0]
    features = me["network_features"]
    assert set(features) == set(FEATURES)
    assert set(features.values()) <= STATES
    # The bug: hire is on for the shop, so the old field says yes ...
    assert me["hire_available"] is True
    # ... but campaigns are off globally, so the screen must not call the API.
    assert features["campaigns"] == EARLY_ACCESS
    assert features["direct_hire"] == OPEN
    # A new shop has no orders, couriers or products.
    assert me["workstation_used"] is False


@pytest.mark.usefixtures("market_flags", "hire_fakes", "escrow_on")
async def test_hires_follow_the_rule_of_the_hire_routes(client: AsyncClient) -> None:
    """The routes accept the workspace's own ``hire_enabled`` row; the features also asked
    for the global one, so a creator with real hires read "opening in stages"."""
    shop, creator, other = (
        await _seller(client),
        await ready_creator(client),
        await ready_creator(client),
    )
    offered = await client.post(
        "/v1/hires", json=await _offer_body(creator), headers=auth_header(shop)
    )
    assert offered.status_code == 201, offered.text

    async def me(who: dict[str, Any]) -> dict[str, Any]:
        answer: dict[str, Any] = (await client.get("/v1/me", headers=auth_header(who))).json()
        return answer

    async def hires(who: dict[str, Any]) -> Any:
        return await client.get("/v1/hires", headers=auth_header(who))

    key = str(FlagKey.HIRE_ENABLED)
    await set_flags([key], enabled=False)
    async with system_session("test: a pilot shop") as db:
        db.add(FeatureFlag(key=key, tenant_id=uuid.UUID(shop["tenant_id"]), enabled=True))
    pilot = await me(shop)
    assert pilot["hire_available"] is True
    assert pilot["network_features"]["direct_hire"] == OPEN
    assert pilot["network_features"]["campaigns"] == OPEN
    assert (await hires(shop)).status_code == 200

    # Switched off for this creator, but the work is under way: the list still answers.
    mine = await me(creator)
    assert mine["network_features"]["direct_hire"] == EARLY_ACCESS
    assert mine["hires_open"] is True
    assert len((await hires(creator)).json()["items"]) == 1
    offer = f"/v1/hires/{offered.json()['id']}"
    assert (await client.get(offer, headers=auth_header(creator))).status_code == 200
    refused = await client.post(f"{offer}/accept", json={}, headers=auth_header(creator))
    assert refused.status_code == 403, "reading stays, acting follows the switch"

    assert (await me(other))["hires_open"] is False
    assert (await hires(other)).json()["code"] == "HIRE_DISABLED"
