"""V5 WP-M0.5: flags, permissions, entitlements, settings, error codes.

* Every §9 flag exists and defaults off.
* §3.1 permissions: the seller role mapping, the creator matrix, and a shop
  whose ``market_enabled`` is off lists exactly what it listed before V5
  (``/v1/me``, the team matrix): gate G-M0, no visible change.
* §9 entitlements on every plan; Free Launch Mode lifts them like the rest.
* §9 settings: spec defaults, validation, blank values unset.
* ``MARKET_*`` / ``DISCOVERY_*`` codes carry Bangla copy; ``RealtimeTopic.MARKET``.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import date

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.feature_flags import _DEFAULTS, MARKET_FLAGS, FeatureFlag, FlagKey, FlagScope
from app.core.config import AppEnv, Settings
from app.core.errors import _CATALOG, ErrorCode
from app.db.session import system_session
from app.entitlements.catalog import PLANS, UNLIMITED, Entitlement, PlanCode
from app.realtime.topics import RealtimeTopic
from app.tenants.models import PLATFORM_TENANT_ID, Tenant, TenantKind
from app.tenants.roles import (
    MARKET_PERMISSIONS,
    Permission,
    TenantRole,
    has_permission,
    listed_permissions,
    permissions_for,
)
from tests.conftest_commerce import signed_in_shop
from tests.test_auth_flow import auth_header

M = Permission

# ------------------------------------------------------------------ flags ---

SPEC_FLAGS = {
    "market_enabled",
    "market_public_enabled",
    "market_creator_signup_enabled",
    "market_landing_orders_enabled",
    "market_ai_copilot_enabled",
    "market_embeddings_enabled",
    "market_learned_ranker_enabled",
    "market_escrow_enabled",
    "market_messenger_ref_enabled",
    "market_digest_enabled",
    "market_disputes_enabled",
    "market_reviews_enabled",
    "market_smart_replies_enabled",
    "market_customer_share_enabled",
}


def test_every_spec_flag_exists_and_defaults_off() -> None:
    assert {str(key) for key in MARKET_FLAGS} == SPEC_FLAGS
    for key in MARKET_FLAGS:
        assert _DEFAULTS[key] is False, key


# ------------------------------------------------------------ permissions ---


def test_seller_roles_map_to_market_permissions_as_the_spec_says() -> None:
    market = {
        role: permissions_for(role) & MARKET_PERMISSIONS
        for role in (
            TenantRole.OWNER,
            TenantRole.MANAGER,
            TenantRole.FINANCE,
            TenantRole.ORDER_OPERATOR,
            TenantRole.VIEWER,
        )
    }
    assert market[TenantRole.OWNER] == MARKET_PERMISSIONS
    assert market[TenantRole.MANAGER] == MARKET_PERMISSIONS
    # V6 §2.1 adds hire.money (fund, release, refund hires) to FINANCE's market set.
    assert market[TenantRole.FINANCE] == {M.MARKET_VIEW, M.MARKET_MONEY, M.HIRE_MONEY}
    assert market[TenantRole.ORDER_OPERATOR] == {M.MARKET_VIEW, M.MARKET_TAG}
    assert market[TenantRole.VIEWER] == {M.MARKET_VIEW}


def test_a_creator_workspace_has_market_permissions_and_no_shop_ones() -> None:
    creator = str(TenantKind.CREATOR)
    assert permissions_for(TenantRole.OWNER, creator) >= {
        M.MARKET_VIEW,
        M.MARKET_MANAGE,
        M.MARKET_MONEY,
        M.TEAM_MANAGE,
    }
    assert permissions_for(TenantRole.MANAGER, creator) == {M.MARKET_VIEW, M.MARKET_MANAGE}
    assert permissions_for(TenantRole.FINANCE, creator) == {M.MARKET_VIEW, M.MARKET_MONEY}
    assert permissions_for(TenantRole.VIEWER, creator) == {M.MARKET_VIEW}
    for role in TenantRole:
        held = permissions_for(role, creator)
        assert not held & {M.ORDER_VIEW, M.MONEY_VIEW, M.PRODUCT_VIEW, M.MARKET_TAG}, role
    assert not has_permission(TenantRole.OWNER, M.ORDER_VIEW, creator)
    assert has_permission(TenantRole.OWNER, M.ORDER_VIEW, str(TenantKind.SELLER))
    assert permissions_for("NOBODY", creator) == frozenset()


def test_a_shop_without_the_market_lists_what_it_listed_before() -> None:
    for role in TenantRole:
        listed = listed_permissions(role, kind="SELLER", market_enabled=False)
        assert not [p for p in listed if p.startswith("market.")], role
        assert set(listed) == {str(p) for p in permissions_for(role) - MARKET_PERMISSIONS}
    on = listed_permissions(TenantRole.FINANCE, kind="SELLER", market_enabled=True)
    assert {"market.view", "market.money"} <= set(on)
    assert listed_permissions(None) == []
    # A creator workspace lists its own matrix whatever the flag says.
    assert listed_permissions(TenantRole.VIEWER, kind="CREATOR") == ["market.view"]


async def _set_kind(tenant_id: str, kind: TenantKind) -> None:
    async with system_session("test fixture: workspace kind") as db:
        tenant = await db.get(Tenant, uuid.UUID(tenant_id))
        assert tenant is not None
        tenant.kind = str(kind)


async def _market_on(tenant_id: str) -> None:
    async with system_session("test fixture: market flag") as db:
        db.add(
            FeatureFlag(
                key=str(FlagKey.MARKET_ENABLED),
                scope=FlagScope.TENANT,
                tenant_id=uuid.UUID(tenant_id),
                enabled=True,
            )
        )


@pytest_asyncio.fixture
async def _cleanup_market_flags() -> AsyncIterator[None]:
    yield
    async with system_session("test cleanup: market flag") as db:
        await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == "market_enabled"))


async def test_me_and_team_unchanged_for_a_shop_with_the_market_off(
    client: AsyncClient, unique_phone: str
) -> None:
    shop = await signed_in_shop(client, unique_phone, plan="pro")
    me = (await client.get("/v1/me", headers=auth_header(shop))).json()
    assert me["market_available"] is False
    assert me["market_seller_tab"] == "TAB"
    assert not [p for p in me["permissions"] if p.startswith("market.")]
    assert set(me["permissions"]) == {str(p) for p in permissions_for(TenantRole.OWNER)} - {
        str(p) for p in MARKET_PERMISSIONS
    }

    matrix = (await client.get("/v1/team/roles", headers=auth_header(shop))).json()
    assert not [p for perms in matrix.values() for p in perms if p.startswith("market.")]
    members = (await client.get("/v1/team", headers=auth_header(shop))).json()
    assert not [p for row in members for p in row["permissions"] if p.startswith("market.")]


@pytest.mark.usefixtures("_cleanup_market_flags")
async def test_me_lists_the_market_once_the_shop_has_it(
    client: AsyncClient, unique_phone: str
) -> None:
    shop = await signed_in_shop(client, unique_phone, plan="pro")
    await _market_on(str(shop["tenant_id"]))
    me = (await client.get("/v1/me", headers=auth_header(shop))).json()
    assert me["market_available"] is True
    assert {"market.view", "market.manage", "market.money", "market.tag"} <= set(me["permissions"])
    matrix = (await client.get("/v1/team/roles", headers=auth_header(shop))).json()
    assert "market.money" in matrix["FINANCE"]
    assert "market.tag" in matrix["ORDER_OPERATOR"]


async def test_me_gives_a_creator_workspace_the_creator_matrix(
    client: AsyncClient, unique_phone: str
) -> None:
    shop = await signed_in_shop(client, unique_phone, shop_name="Creator Stand-in")
    await _set_kind(str(shop["tenant_id"]), TenantKind.CREATOR)
    me = (await client.get("/v1/me", headers=auth_header(shop))).json()
    assert set(me["permissions"]) == {
        str(p) for p in permissions_for(TenantRole.OWNER, str(TenantKind.CREATOR))
    }
    assert "order.view" not in me["permissions"]


# ----------------------------------------------------------- entitlements ---


def test_every_plan_has_the_market_entitlements_from_the_spec() -> None:
    expected = {
        PlanCode.FREE: (3, 30, False, False, 20),
        PlanCode.STARTER: (20, 300, True, False, 200),
        PlanCode.PRO: (UNLIMITED, UNLIMITED, True, True, 1000),
    }
    for code, values in expected.items():
        plan = PLANS[code]
        got = (
            plan.value(Entitlement.MARKET_ACTIVE_LISTINGS),
            plan.value(Entitlement.MARKET_ACTIVE_CONTRACTS),
            plan.value(Entitlement.MARKET_AUTO_INVITE),
            plan.value(Entitlement.MARKET_CREATOR_ANALYTICS_ADVANCED),
            plan.value(Entitlement.MARKET_AI_MONTHLY),
        )
        assert got == values, code
        assert set(plan.entitlements) == set(Entitlement), code


# --------------------------------------------------------------- settings ---


def test_settings_default_to_the_spec_values() -> None:
    settings = Settings(app_env=AppEnv.LOCAL)
    assert settings.market_platform_tenant_id == PLATFORM_TENANT_ID
    assert settings.market_settlement_mode == "DIRECT"
    assert (
        settings.market_fee_bps_free,
        settings.market_fee_bps_starter,
        settings.market_fee_bps_pro,
    ) == (2000, 1500, 1000)
    assert (settings.market_min_commission_bps, settings.market_max_commission_bps) == (500, 5000)
    assert (
        settings.market_hold_min_days,
        settings.market_hold_default_days,
        settings.market_hold_max_days,
    ) == (7, 10, 21)
    assert settings.market_seller_tab == "TAB"
    assert settings.market_embed_daily_neuron_budget == 8000
    assert (settings.discovery_db_soft_limit_mb, settings.discovery_db_hard_limit_mb) == (350, 450)
    assert settings.market_link_hmac_key is None
    assert settings.market_promo_fee_until is None


def test_blank_and_case_insensitive_values_are_read() -> None:
    settings = Settings(
        app_env=AppEnv.LOCAL,
        market_promo_fee_until="",
        market_link_hmac_key="",
        cloudflare_account_id="",
        cloudflare_ai_api_token="",
        ai_market_model="",
        market_settlement_mode="escrow",
        market_seller_tab="more",
    )
    assert settings.market_promo_fee_until is None
    assert settings.market_link_hmac_key is None
    assert settings.market_settlement_mode == "ESCROW"
    assert settings.market_seller_tab == "MORE"
    dated = Settings(app_env=AppEnv.LOCAL, market_promo_fee_until="2027-03-31")
    assert dated.market_promo_fee_until == date(2027, 3, 31)


def test_the_creator_signup_allowlist_reads_ids_from_the_environment(monkeypatch) -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    for raw, expected in (("", []), (f"{a}, {b}", [a, b]), (f'["{a}"]', [a])):
        monkeypatch.setenv("MARKET_CREATOR_SIGNUP_ALLOWLIST", raw)
        assert Settings(app_env=AppEnv.LOCAL).market_creator_signup_allowlist == expected
    # A phone number or a handle is refused at start, never silently ignored.
    monkeypatch.setenv("MARKET_CREATOR_SIGNUP_ALLOWLIST", "rima")
    with pytest.raises(ValueError, match=r"(?i)market_creator_signup_allowlist"):
        Settings(app_env=AppEnv.LOCAL)


def test_the_market_model_falls_back_to_the_parse_model() -> None:
    assert Settings(app_env=AppEnv.LOCAL, ai_parse_model="m1").market_ai_model == "m1"
    both = Settings(app_env=AppEnv.LOCAL, ai_parse_model="m1", ai_market_model="m2")
    assert both.market_ai_model == "m2"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"market_platform_tenant_id": str(uuid.uuid4())}, "MARKET_PLATFORM_TENANT_ID"),
        ({"market_min_commission_bps": 6000}, "MARKET_MIN_COMMISSION_BPS"),
        ({"market_hold_min_days": 12}, "MARKET_HOLD_MIN_DAYS"),
        ({"market_hold_default_days": 30}, "MARKET_HOLD_MIN_DAYS"),
        ({"discovery_db_soft_limit_mb": 450}, "DISCOVERY_DB_SOFT_LIMIT_MB"),
        ({"cloudflare_account_id": "acct"}, "CLOUDFLARE_ACCOUNT_ID"),
        ({"market_settlement_mode": "WALLET"}, "MARKET_SETTLEMENT_MODE"),
        ({"market_seller_tab": "SIDE"}, "MARKET_SELLER_TAB"),
        ({"embeddings_provider": "openai"}, "EMBEDDINGS_PROVIDER"),
        ({"market_fee_bps_free": 10_001}, "market_fee_bps_free"),
        ({"market_embed_daily_neuron_budget": 20_000}, "market_embed_daily_neuron_budget"),
    ],
)
def test_settings_that_cannot_work_are_refused(overrides: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Settings(app_env=AppEnv.LOCAL, **overrides)  # type: ignore[arg-type]


def test_deployed_environments_refuse_fake_embeddings_and_short_keys() -> None:
    from tests.test_config import production_settings

    with pytest.raises(ValueError, match="EMBEDDINGS_PROVIDER=fake"):
        production_settings(embeddings_provider="fake")
    with pytest.raises(ValueError, match="MARKET_LINK_HMAC_KEY must be at least 32"):
        production_settings(market_link_hmac_key="short")
    assert production_settings(market_ip_hash_key="k" * 32).market_ip_hash_key is not None
    # Local keeps working with the test double.
    assert Settings(app_env=AppEnv.LOCAL, embeddings_provider="fake").embeddings_provider == "fake"


# ------------------------------------------------------ errors + realtime ---


@pytest.mark.parametrize(
    ("code", "status", "retryable"),
    [
        (ErrorCode.MARKET_WRONG_WORKSPACE, 403, False),
        (ErrorCode.MARKET_DISABLED, 403, False),
        (ErrorCode.MARKET_LISTING_NOT_ACTIVE, 409, False),
        (ErrorCode.MARKET_SELF_DEAL, 409, False),
        (ErrorCode.MARKET_CREATOR_EXISTS, 409, False),
        (ErrorCode.DISCOVERY_UNAVAILABLE, 503, True),
    ],
)
def test_market_codes_carry_bangla_copy(code: ErrorCode, status: int, retryable: bool) -> None:
    http, message_bn, message_en, can_retry = _CATALOG[code]
    assert (http, can_retry) == (status, retryable)
    assert any("ঀ" <= ch <= "৿" for ch in message_bn), code
    assert message_en


def test_every_market_code_is_in_the_catalog() -> None:
    for code in ErrorCode:
        if str(code).startswith(("MARKET_", "DISCOVERY_")):
            assert code in _CATALOG, code


def test_the_market_realtime_topic() -> None:
    assert RealtimeTopic.MARKET == "market"
