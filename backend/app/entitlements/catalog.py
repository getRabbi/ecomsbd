"""Entitlement keys, and the one set of values every workspace has.

Features ask for a named entitlement (master spec section 43), never for a plan. Every
seller gets the whole workstation free and unlimited on every plan. Since the plans program
(PLANS_PROMPT.md) a plan (``free``, ``starter`` shown as Growth, ``pro``) changes only the
monthly SMS and calls and the AI fair use, from the plan's terms in the active Pricing Book;
the ad fee it lowers lives in :mod:`app.fees.rates`. Section 51 still holds: a seller's own
history is never locked.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.pricing.schema import PriceBody

__all__ = [
    "CREATOR_ENTITLEMENTS",
    "UNLIMITED",
    "Entitlement",
    "PlanCode",
    "PlanDefinition",
    "plan_catalog",
    "plan_code",
    "workstation",
]

#: Sentinel for "no cap". Chosen over ``None`` so comparisons stay numeric.
UNLIMITED = -1


class PlanCode(StrEnum):
    FREE = "free"
    STARTER = "starter"
    PRO = "pro"


class Entitlement(StrEnum):
    """Entitlement keys (master spec section 43)."""

    ORDERS_MONTHLY_LIMIT = "orders_monthly_limit"
    RISK_CHECKS_DAILY = "risk_checks_daily"
    AUTO_RISK = "auto_risk"
    COURIER_ACCOUNT_LIMIT = "courier_account_limit"
    BULK_BOOKING = "bulk_booking"
    RECONCILIATION = "reconciliation"
    PROFIT_HISTORY_DAYS = "profit_history_days"
    ADVANCED_PROFIT = "advanced_profit"
    SMS_SEGMENTS_MONTHLY = "sms_segments_monthly"
    AI_PARSE_MONTHLY = "ai_parse_monthly"
    #: V4 WP3.4: IVR confirmation calls that reached the voice provider.
    VOICE_CALLS_MONTHLY = "voice_calls_monthly"
    #: V4 Phase 4: Autopilot may turn ready chat drafts into orders.
    AUTOPILOT = "autopilot"
    TEAM_MEMBER_LIMIT = "team_member_limit"
    WEB_DASHBOARD = "web_dashboard"
    CSV_EXPORT = "csv_export"
    # V5 Creator Marketplace (spec §9). The marketplace fee is a price, not a
    # limit: it comes from the Pricing Book (app.pricing), not from a plan.
    #: Listings a shop may have ACTIVE at once.
    MARKET_ACTIVE_LISTINGS = "market_active_listings"
    #: Contracts with creators a shop may have ACTIVE at once.
    MARKET_ACTIVE_CONTRACTS = "market_active_contracts"
    #: The engine may invite recommended creators on the shop's behalf.
    MARKET_AUTO_INVITE = "market_auto_invite"
    #: Creator analytics beyond the overview (cohorts, lookalikes).
    MARKET_CREATOR_ANALYTICS_ADVANCED = "market_creator_analytics_advanced"
    #: Copilot, content kit and smart-reply calls a month.
    MARKET_AI_MONTHLY = "market_ai_monthly"
    # V6 Creator Hire (spec §6.6).
    #: Campaigns a shop may have open or running at once.
    HIRE_ACTIVE_CAMPAIGNS = "hire_active_campaigns"
    #: Brief, script, pitch and review-note helper calls a month.
    HIRE_AI_MONTHLY = "hire_ai_monthly"
    #: Explore filters beyond niche, platform and district.
    CREATOR_EXPLORE_ADVANCED_FILTERS = "creator_explore_advanced_filters"
    #: Swarm campaigns (many micro-creators, fixed price per slot).
    HIRE_SWARM = "hire_swarm"


#: What a Creator Studio spends (``GET /billing/entitlements`` for a creator
#: workspace): its team seats and the AI helpers it calls (pitches and scripts,
#: smart replies in deal chats). Every other key is a shop's.
CREATOR_ENTITLEMENTS: frozenset[Entitlement] = frozenset(
    {Entitlement.TEAM_MEMBER_LIMIT, Entitlement.MARKET_AI_MONTHLY, Entitlement.HIRE_AI_MONTHLY}
)


@dataclass(frozen=True, slots=True)
class PlanDefinition:
    """One plan: a display name, a price, and its entitlement values."""

    code: PlanCode
    name: str
    price_paisa: int
    entitlements: dict[Entitlement, int | bool]

    def value(self, key: Entitlement) -> int | bool:
        return self.entitlements[key]

    def is_allowed(self, key: Entitlement) -> bool:
        """Whether a boolean entitlement is granted, or a numeric cap is non-zero."""
        value = self.entitlements[key]
        if isinstance(value, bool):
            return value
        return value != 0

    def limit(self, key: Entitlement) -> int:
        value = self.entitlements[key]
        if isinstance(value, bool):
            raise TypeError(f"{key} is a boolean entitlement, not a limit")
        return value


#: The on/off entitlements; every other key is a number.
_SWITCHES: frozenset[Entitlement] = frozenset(
    {
        Entitlement.AUTO_RISK,
        Entitlement.BULK_BOOKING,
        Entitlement.RECONCILIATION,
        Entitlement.ADVANCED_PROFIT,
        Entitlement.AUTOPILOT,
        Entitlement.WEB_DASHBOARD,
        Entitlement.CSV_EXPORT,
        Entitlement.MARKET_AUTO_INVITE,
        Entitlement.MARKET_CREATOR_ANALYTICS_ADVANCED,
        Entitlement.CREATOR_EXPLORE_ADVANCED_FILTERS,
        Entitlement.HIRE_SWARM,
    }
)


def workstation(body: PriceBody, plan: PlanCode | str = "free") -> dict[Entitlement, int | bool]:
    """What a workspace on ``plan`` may use under this Pricing Book version.

    SMS and calls are unlimited until the book meters them (decision D1); the voice daily
    caps are outside this set and always apply.
    """
    values: dict[Entitlement, int | bool] = {
        key: True if key in _SWITCHES else UNLIMITED for key in Entitlement
    }
    terms = body.plan_terms(str(plan))
    values[Entitlement.RISK_CHECKS_DAILY] = body.fair_use.risk_checks_daily
    values[Entitlement.AI_PARSE_MONTHLY] = terms.ai_parse_monthly
    values[Entitlement.MARKET_AI_MONTHLY] = terms.ai_helpers_monthly
    values[Entitlement.HIRE_AI_MONTHLY] = terms.ai_helpers_monthly
    if body.benefits.metered:
        values[Entitlement.SMS_SEGMENTS_MONTHLY] = terms.sms_segments
        values[Entitlement.VOICE_CALLS_MONTHLY] = terms.auto_calls
    return values


def plan_catalog(body: PriceBody) -> dict[PlanCode, PlanDefinition]:
    """The three codes with their monthly price and their own SMS, calls and AI use."""
    out = {}
    for code in PlanCode:
        terms = body.plan_terms(str(code))
        out[code] = PlanDefinition(
            code=code,
            name=terms.name_en if terms.code == str(code) else str(code).title(),
            price_paisa=terms.price_monthly_paisa if terms.code == str(code) else 0,
            entitlements=workstation(body, code),
        )
    return out


def plan_code(raw: str) -> PlanCode:
    """A stored plan code; one this build does not know reads as Free, never as an error."""
    try:
        return PlanCode(raw)
    except ValueError:
        return PlanCode.FREE
