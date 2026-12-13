"""Network-first D7: one honest state per network feature on ``GET /v1/me``.

The resolver is pure, so every state is pinned here; the API test checks that
``/me`` keeps every field old app builds read, and reproduces the "Campaigns:
HIRE_DISABLED" bug: an approved shop whose own ``hire_enabled`` row is on while the
global ``hire_campaigns_enabled`` is off must see EARLY_ACCESS, not OPEN.
"""

from __future__ import annotations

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
from tests.hire_support import set_flags
from tests.test_auth_flow import auth_header
from tests.test_market_supply import _phone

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
