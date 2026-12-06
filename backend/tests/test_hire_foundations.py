"""V6 WP-H0.3: flags, permissions, entitlements, settings, error codes, realtime topic.

* every §6.6 flag exists and defaults off;
* ``hire.manage`` / ``hire.money`` on seller roles, never in a creator workspace,
  hidden from a shop's lists while its market is off;
* §6.6 entitlements on every plan; settings defaults and their "go together" rules;
* ``HIRE_*`` / ``SOCIAL_*`` codes carry Bangla copy; ``RealtimeTopic.HIRE``.
"""

from __future__ import annotations

import pytest
from pydantic import SecretStr

from app.common.feature_flags import _DEFAULTS, HIRE_FLAGS
from app.core.config import AppEnv, Settings
from app.core.errors import _CATALOG, ErrorCode
from app.entitlements.catalog import PLANS, UNLIMITED, Entitlement, PlanCode
from app.hires.fees import creator_fee_bps, seller_fee_bps_for_plan
from app.realtime.topics import RealtimeTopic
from app.tenants.roles import (
    MARKET_PERMISSIONS,
    Permission,
    TenantRole,
    listed_permissions,
    permissions_for,
)

SPEC_FLAGS = {
    "hire_enabled",
    "hire_campaigns_enabled",
    "hire_direct_enabled",
    "hire_swarm_enabled",
    "hire_cpm_enabled",
    "social_youtube_enabled",
    "social_meta_enabled",
    "social_tiktok_enabled",
    "hire_direct_unprotected_enabled",
    "overlay_studio_enabled",
    "creator_explore_enabled",
    "hire_ai_helpers_enabled",
}
HIRE = {Permission.HIRE_MANAGE, Permission.HIRE_MONEY}


def test_every_spec_flag_exists_and_defaults_off() -> None:
    assert {str(key) for key in HIRE_FLAGS} == SPEC_FLAGS
    for key in HIRE_FLAGS:
        assert _DEFAULTS[key] is False, key


def test_seller_roles_get_hire_permissions() -> None:
    held = {role: permissions_for(role) & HIRE for role in TenantRole}
    assert held[TenantRole.OWNER] == HIRE
    assert held[TenantRole.MANAGER] == HIRE
    assert held[TenantRole.FINANCE] == {Permission.HIRE_MONEY}
    assert held[TenantRole.ORDER_OPERATOR] == set()
    assert held[TenantRole.VIEWER] == set()
    assert HIRE <= MARKET_PERMISSIONS


def test_creator_workspaces_act_on_hires_with_market_permissions_only() -> None:
    for role in TenantRole:
        assert not permissions_for(role, "CREATOR") & HIRE, role
    assert "hire.manage" not in listed_permissions(TenantRole.OWNER, kind="CREATOR")


def test_hire_permissions_follow_the_market_listing_rule() -> None:
    off = listed_permissions(TenantRole.OWNER, kind="SELLER", market_enabled=False)
    assert not [p for p in off if p.startswith("hire.")]
    on = listed_permissions(TenantRole.FINANCE, kind="SELLER", market_enabled=True)
    assert "hire.money" in on and "hire.manage" not in on


def test_every_plan_has_the_hire_entitlements() -> None:
    expected = {
        PlanCode.FREE: (1, 20, False, False),
        PlanCode.STARTER: (5, 200, True, False),
        PlanCode.PRO: (UNLIMITED, 1000, True, True),
    }
    for code, values in expected.items():
        limits = PLANS[code].entitlements
        assert (
            limits[Entitlement.HIRE_ACTIVE_CAMPAIGNS],
            limits[Entitlement.HIRE_AI_MONTHLY],
            limits[Entitlement.CREATOR_EXPLORE_ADVANCED_FILTERS],
            limits[Entitlement.HIRE_SWARM],
        ) == values, code


def test_settings_defaults_match_the_spec() -> None:
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert (
        s.hire_fee_seller_bps_free,
        s.hire_fee_seller_bps_starter,
        s.hire_fee_seller_bps_pro,
    ) == (
        1000,
        800,
        500,
    )
    assert s.hire_fee_creator_bps == 500
    assert s.hire_direct_max_paisa == 1_000_000
    assert (s.hire_cpm_holdback_bps, s.hire_recheck_days, s.hire_recheck_drop_bps) == (
        2000,
        30,
        1000,
    )
    assert (s.hire_review_hours, s.hire_accept_hours) == (72, 48)
    assert (s.hire_kill_fee_bps, s.hire_max_revisions) == (3000, 2)
    assert s.youtube_api_key is None and s.youtube_daily_unit_budget == 5000
    assert s.social_token_enc_key is None


@pytest.mark.parametrize(
    ("plan", "bps"), [("free", 1000), ("starter", 800), ("pro", 500), ("STARTER", 800), ("x", 1000)]
)
def test_seller_fee_by_plan(plan: str, bps: int) -> None:
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert seller_fee_bps_for_plan(plan, s) == bps
    assert creator_fee_bps(s) == 500


def test_social_credentials_go_together_and_the_token_key_is_long() -> None:
    ok = Settings(_env_file=None)  # type: ignore[call-arg]
    half = ok.model_copy(update={"tiktok_client_secret": "x"})
    assert "TIKTOK_CLIENT_KEY and TIKTOK_CLIENT_SECRET go together" in half._market_problems()
    assert "TIKTOK_CLIENT_KEY and TIKTOK_CLIENT_SECRET go together" not in ok._market_problems()
    deployed = ok.model_copy(
        update={"app_env": AppEnv.PRODUCTION, "social_token_enc_key": SecretStr("short")}
    )
    assert "SOCIAL_TOKEN_ENC_KEY must be at least 32 characters" in deployed._market_problems()
    blank = Settings(_env_file=None, youtube_api_key="", tiktok_client_key="")  # type: ignore[call-arg]
    assert blank.youtube_api_key is None and blank.tiktok_client_key is None


@pytest.mark.parametrize(
    ("code", "status", "retryable"),
    [
        (ErrorCode.HIRE_DISABLED, 403, False),
        (ErrorCode.HIRE_INVALID_STATE, 409, False),
        (ErrorCode.HIRE_CPM_NOT_ALLOWED, 422, False),
        (ErrorCode.SOCIAL_PLATFORM_UNAVAILABLE, 503, True),
        (ErrorCode.SOCIAL_QUOTA_EXHAUSTED, 503, True),
    ],
)
def test_error_codes_have_bangla_copy(code: ErrorCode, status: int, retryable: bool) -> None:
    got_status, bn, en, got_retry = _CATALOG[code]
    assert (got_status, got_retry) == (status, retryable)
    assert any("\u0980" <= ch <= "\u09ff" for ch in bn)
    assert en


def test_realtime_topic() -> None:
    assert RealtimeTopic.HIRE == "hire"
