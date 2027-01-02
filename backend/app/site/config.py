"""What ecomsbd.com may say is live: ``GET /v1/public/site-config`` (WP-S2).

The public site renders every section from this answer, so it is built only
from the switches the product itself obeys: global feature flags, settings and
the plan catalogue. A feature is reported in one of three states:

* ``LIVE``: built and switched on;
* ``EARLY_ACCESS``: built, opening in stages (its switch is off, or on only for
  some workspaces);
* ``COMING_SOON``: not built, or blocked outside ecomsbd. Today that is only
  payment protection (escrow) and verified views on Facebook, Instagram and
  TikTok.

The answer is the same for every visitor and holds no tenant data. It is cached
in process for 60 s; the HTTP response may be cached as long by the edge.
Counts are withheld below k = 5.
"""

from __future__ import annotations

import time
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import COURIER_PROVIDER_FLAGS, FeatureFlagService, FlagKey
from app.core.clock import utc_now
from app.core.config import Settings
from app.entitlements.catalog import Entitlement, PlanCode, plan_catalog
from app.market_ledger.statements import AUTO_CONFIRM_DAYS, STATEMENT_WEEKDAY
from app.pricing.service import Version, active, upcoming
from app.promotions.offers import site_offers
from app.social.port import get_manifest

__all__ = [
    "CACHE_SECONDS",
    "COMING_SOON",
    "EARLY_ACCESS",
    "K_ANON",
    "LIVE",
    "NOT_BUILT",
    "build_site_config",
    "cached_site_config",
    "reset_site_config_cache",
]

LIVE = "LIVE"
EARLY_ACCESS = "EARLY_ACCESS"
COMING_SOON = "COMING_SOON"

CACHE_SECONDS = 60
#: Counts below this are withheld (no "3 creators" that identifies people).
K_ANON = 5

#: Features whose code is not in the product yet or waits on a partner.
NOT_BUILT: frozenset[str] = frozenset(
    {"escrow", "views_facebook", "views_instagram", "views_tiktok"}
)

#: Courier order on the site: the long-standing three, then newer adapters.
COURIER_ORDER: tuple[str, ...] = ("steadfast", "pathao", "redx", "carrybee")

_cache: tuple[float, dict[str, Any]] | None = None


def reset_site_config_cache() -> None:
    global _cache
    _cache = None


def _state(on: bool, key: str) -> str:
    if on:
        return LIVE
    return COMING_SOON if key in NOT_BUILT else EARLY_ACCESS


def _creator_signup(open_flag: bool, settings: Settings) -> str:
    if open_flag:
        return "OPEN"
    # MARKET_CREATOR_SIGNUP_ALLOWLIST (PR #94): listed users only.
    return "ALLOWLIST" if settings.market_creator_signup_allowlist else "CLOSED"


def _limit(value: object) -> int | bool:
    return value if isinstance(value, bool | int) else 0


def _plans(version: Version) -> list[dict[str, Any]]:
    """The three codes; the old keys first (older clients), then each plan's own terms."""
    catalog = plan_catalog(version.body)
    out = []
    for code in (PlanCode.FREE, PlanCode.STARTER, PlanCode.PRO):
        plan = catalog[code]
        values = plan.entitlements
        terms = version.body.plan_terms(str(code))
        sold = terms.code == str(code)
        out.append(
            {
                "code": str(code),
                "name": plan.name,
                "monthly_price_paisa": plan.price_paisa,
                "name_bn": terms.name_bn if sold else plan.name,
                "yearly_price_paisa": terms.price_yearly_paisa if sold else 0,
                "seller_fee_bps": terms.seller_fee_bps,
                "sms_segments": terms.sms_segments,
                "auto_calls": terms.auto_calls,
                "ai_parse_monthly": terms.ai_parse_monthly,
                "ai_helpers_monthly": terms.ai_helpers_monthly,
                "priority_support": terms.priority_support,
                "trial_days": terms.trial_days if sold else 0,
                "on_sale": terms.on_sale and sold,
                "limits": {
                    "orders_monthly": _limit(values.get(Entitlement.ORDERS_MONTHLY_LIMIT)),
                    "courier_accounts": _limit(values.get(Entitlement.COURIER_ACCOUNT_LIMIT)),
                    "sms_segments_monthly": _limit(values.get(Entitlement.SMS_SEGMENTS_MONTHLY)),
                    "team_members": _limit(values.get(Entitlement.TEAM_MEMBER_LIMIT)),
                    "hire_active_campaigns": _limit(values.get(Entitlement.HIRE_ACTIVE_CAMPAIGNS)),
                    "hire_swarm": bool(values.get(Entitlement.HIRE_SWARM)),
                },
            }
        )
    return out


#: The plans older clients still look their fee up by.
_PLAN_KEYS = ("free", "starter", "pro")


def _fees(version: Version) -> dict[str, Any]:
    """The shape from before the Pricing Book, filled from the version in force."""
    seller = {key: version.body.plan_terms(key).seller_fee_bps for key in _PLAN_KEYS}
    return {
        "market_seller_bps": seller,
        "market_promo": None,
        "hire_seller_bps": seller,
        "hire_creator_bps": version.body.creator_fee_bps,
        # V5 §3.8: creators pay nothing on commission deals.
        "market_creator_bps": 0,
    }


def _pricing(version: Version, upcoming: Version | None = None) -> dict[str, Any]:
    body = version.body.dump()
    later = None
    if upcoming is not None:
        coming = upcoming.body.dump()
        later = {
            "version": upcoming.number,
            "effective_from": upcoming.effective_from.isoformat(),
            "seller_fee_bps": upcoming.body.seller_fee_bps,
            "payout_fee_bps": upcoming.body.payout_fee_bps,
            "metered": upcoming.body.benefits.metered,
            "plans": [plan.model_dump(mode="json") for plan in upcoming.body.all_plans()],
            # The static site shows this version by itself once its day has come, so the
            # answer holds every number of it the site prints.
            "creator_fee_bps": coming["creator_fee_bps"],
            "benefits": coming["benefits"],
            "ad_bonus": coming["ad_bonus"],
            "packs": coming["packs"],
        }
    return {
        "plans": [plan.model_dump(mode="json") for plan in version.body.all_plans()],
        "low_balance_pct": version.body.alerts.low_balance_pct,
        #: The next version, when one is scheduled: the "From {date}" banner.
        "next": later,
        "version": version.number,
        #: Since when these prices count; a deal made before keeps its own fee.
        "effective_from": version.effective_from.isoformat(),
        "seller_fee_bps": body["seller_fee_bps"],
        "creator_fee_bps": body["creator_fee_bps"],
        # Not from ``body``: a dump leaves it out while it is 0.
        "payout_fee_bps": version.body.payout_fee_bps,
        "vat_bps": body["vat_bps"],
        "vat_included": True,
        "benefits": body["benefits"],
        "ad_bonus": body["ad_bonus"],
        "packs": body["packs"],
    }


def _timeline(settings: Settings, disputes: bool) -> dict[str, Any]:
    """When the money of a delivered order moves, from the settings the ledger obeys."""
    return {
        #: The usual return time; a category or a deal may have a longer one, and each
        #: order shows its own day.
        "hold_days": settings.market_hold_default_days,
        #: Monday is 0: the day the weekly lists close.
        "statement_weekday": STATEMENT_WEEKDAY,
        "statement_due_days": settings.market_statement_due_days,
        #: After so many days without an answer a sent payment counts as received;
        #: ``None`` = it waits for the creator.
        "confirm_days": AUTO_CONFIRM_DAYS if disputes else None,
    }


async def _counts(db: AsyncSession, market_public: bool) -> tuple[dict[str, int | None], bool]:
    """Public counts, and whether any deal is open at all (each is on /deals anyway).

    Test workspaces' deals and creators (``tenants.is_test``) are left out, though
    their pages stay public."""
    if not market_public:
        return {"live_deals": None, "creators": None}, False
    from app.creators.models import CreatorProfile
    from app.db.tenancy import allow_cross_tenant
    from app.market.models import MarketListing, MarketPublicCreator, MarketPublicListing
    from app.tenants.models import test_tenant_ids

    # The subqueries read tenant-owned rows: without the exemption this tenant-less
    # session would see none of them and leave every test row in.
    with allow_cross_tenant("site counts: leave test workspaces out"):
        test_listings = sa.select(MarketListing.id).where(
            MarketListing.tenant_id.in_(test_tenant_ids())
        )
        test_profiles = sa.select(CreatorProfile.id).where(
            CreatorProfile.tenant_id.in_(test_tenant_ids())
        )
        deals = await db.scalar(
            sa.select(sa.func.count())
            .select_from(MarketPublicListing)
            .where(MarketPublicListing.id.not_in(test_listings))
        )
        creators = await db.scalar(
            sa.select(sa.func.count())
            .select_from(MarketPublicCreator)
            .where(MarketPublicCreator.id.not_in(test_profiles))
        )

    def k(value: int | None) -> int | None:
        return int(value) if value is not None and value >= K_ANON else None

    return {"live_deals": k(deals), "creators": k(creators)}, bool(deals)


async def build_site_config(db: AsyncSession, settings: Settings) -> dict[str, Any]:
    flags = FeatureFlagService(db)

    async def on(key: FlagKey) -> bool:
        # Global values only: a switch on for one pilot workspace is EARLY_ACCESS.
        return await flags.is_enabled(key)

    market_public = await on(FlagKey.MARKET_PUBLIC_ENABLED)
    hire = await on(FlagKey.HIRE_ENABLED)
    campaigns = hire and await on(FlagKey.HIRE_CAMPAIGNS_ENABLED)
    direct = hire and await on(FlagKey.HIRE_DIRECT_ENABLED)
    swarm = hire and await on(FlagKey.HIRE_SWARM_ENABLED)
    cpm = hire and await on(FlagKey.HIRE_CPM_ENABLED)
    escrow = settings.market_settlement_mode == "ESCROW" and await on(FlagKey.MARKET_ESCROW_ENABLED)
    disputes = await on(FlagKey.MARKET_DISPUTES_ENABLED)
    youtube = await on(FlagKey.SOCIAL_YOUTUBE_ENABLED)
    # Creators can connect Facebook, Instagram and TikTok before anything is paid by their
    # views: until the manifest says so, the site promises no verified views there.
    meta = get_manifest("facebook_page").verified_views and await on(FlagKey.SOCIAL_META_ENABLED)
    tiktok = get_manifest("tiktok").verified_views and await on(FlagKey.SOCIAL_TIKTOK_ENABLED)
    platforms = [
        name
        for name, enabled in (
            ("youtube", youtube),
            ("facebook", meta),
            ("instagram", meta),
            ("tiktok", tiktok),
        )
        if enabled
    ]
    couriers = [code for code in COURIER_ORDER if await on(FlagKey(COURIER_PROVIDER_FLAGS[code]))]
    verified = hire and bool(platforms)
    status = {
        "commission": _state(market_public, "commission"),
        "campaign": _state(campaigns, "campaign"),
        "direct": _state(direct, "direct"),
        "swarm": _state(swarm, "swarm"),
        "flat": _state(hire, "flat"),
        "cpm": _state(cpm and verified, "cpm"),
        "cpc": _state(hire, "cpc"),
        "delivered": _state(market_public, "delivered"),
        "escrow": _state(escrow, "escrow"),
        "views_youtube": _state(hire and youtube, "views_youtube"),
        "views_facebook": _state(hire and meta, "views_facebook"),
        "views_instagram": _state(hire and meta, "views_instagram"),
        "views_tiktok": _state(hire and tiktok, "views_tiktok"),
    }
    version = await active(db)
    counts, open_deals = await _counts(db, market_public)
    return {
        "market": {
            "public": market_public,
            #: The site links to the deals only then, never to an empty page.
            "open_deals": open_deals,
            "creator_signup": _creator_signup(
                await on(FlagKey.MARKET_CREATOR_SIGNUP_ENABLED), settings
            ),
        },
        "hire": {
            "enabled": hire,
            "campaigns": campaigns,
            "direct": direct,
            "swarm": swarm,
            "cpm": cpm,
            "explore": await on(FlagKey.CREATOR_EXPLORE_ENABLED),
        },
        "money": {
            "escrow_live": escrow,
            # Every shop on the web can pay online; one pilot shop does not count.
            "online_payments": settings.eps_configured and await on(FlagKey.EPS_PAYMENTS_ENABLED),
            "timeline": _timeline(settings, disputes),
        },
        # For older clients: everything is open and no plan is sold.
        "billing": {"free_launch": True, "purchases": False},
        "disputes": disputes,
        "verified_platforms": platforms,
        "couriers": couriers,
        "status": status,
        "fees": _fees(version),
        "pricing": _pricing(version, await upcoming(db)),
        #: Advertised promotions that run now (title, short rule, end), both languages.
        "offers": await site_offers(db, utc_now()),
        "plans": _plans(version),
        "counts": counts,
    }


async def cached_site_config(db: AsyncSession, settings: Settings) -> dict[str, Any]:
    """The answer, rebuilt at most once a minute per process."""
    global _cache, _rebuilding
    now = time.monotonic()
    if _cache is not None and now - _cache[0] < CACHE_SECONDS:
        return _cache[1]
    if _cache is not None and _rebuilding:
        # P1: one request rebuilds (a dozen round trips to a far database); the
        # others keep answering with the minute-old value instead of all
        # rebuilding at once.
        return _cache[1]
    _rebuilding = True
    try:
        value = await build_site_config(db, settings)
    finally:
        _rebuilding = False
    _cache = (now, value)
    return value


_rebuilding = False
