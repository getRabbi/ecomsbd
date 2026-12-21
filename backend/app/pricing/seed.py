"""The first two versions of the Pricing Book: the only place where price numbers live.

Migration ``a74001`` writes both rows. Version 1 is what production charged before the
book (20 % on the free plan, the only plan in use); every older deal is tied to it.
Version 2 is the launch price: one 10 % fee, VAT included, creators pay nothing.

``benefits.metered`` is off in both: SMS and calls stay free under the daily caps until a
later version turns metering on, with notice (decision D1). Never edit these: publish a
new version from the admin.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

__all__ = [
    "PLANS",
    "V1_BODY",
    "V1_EFFECTIVE_FROM",
    "V1_ID",
    "V2_BODY",
    "V2_ID",
    "plans_later",
    "plans_now",
]

V1_ID = uuid.UUID("00000000-0000-0000-0000-0000000b0001")
V2_ID = uuid.UUID("00000000-0000-0000-0000-0000000b0002")
#: Before every deal.
V1_EFFECTIVE_FROM = datetime(2020, 1, 1, tzinfo=UTC)

V2_BODY: dict[str, Any] = {
    "seller_fee_bps": 1000,
    "creator_fee_bps": 0,
    "vat_bps": 1500,
    "benefits": {"metered": False, "sms_segments": 50, "auto_calls": 20},
    "ad_bonus": {"sms_per_1000": 50, "calls_per_1000": 10, "sms_cap": 1000, "calls_cap": 200},
    "packs": [
        {
            "code": "SMS_200",
            "kind": "SMS",
            "name_en": "200 SMS",
            "name_bn": "২০০ এসএমএস",
            "units": 200,
            "price_paisa": 10_000,
        },
        {
            "code": "SMS_1000",
            "kind": "SMS",
            "name_en": "1,000 SMS",
            "name_bn": "১,০০০ এসএমএস",
            "units": 1000,
            "price_paisa": 50_000,
        },
        {
            "code": "CALLS_100",
            "kind": "CALLS",
            "name_en": "100 calls",
            "name_bn": "১০০ কল",
            "units": 100,
            "price_paisa": 10_000,
        },
        {
            "code": "CALLS_500",
            "kind": "CALLS",
            "name_en": "500 calls",
            "name_bn": "৫০০ কল",
            "units": 500,
            "price_paisa": 50_000,
        },
    ],
    "fair_use": {
        "risk_checks_daily": 500,
        "ai_parse_monthly": 1000,
        "ai_helpers_monthly": 1000,
    },
    "cost_basis": {"sms_paisa": 35, "call_paisa": 55, "collection_bps": 150},
}

V1_BODY: dict[str, Any] = {**V2_BODY, "seller_fee_bps": 2000}


# ----------------------------------------------------------------- plans (2026-12-22) ---
#
# PLANS_PROMPT.md Part 1. Two versions are published from these through the service (never
# by a migration): ``plans_now`` at once (better for everyone: plans on sale, cheaper big
# packs, Free unchanged) and ``plans_later`` scheduled with notice (Free 15 % and the
# SMS/call limits of decision D1, on one date).

#: The paid plans as Part 1 sets them. The free plan's numbers come from the book.
PLANS: dict[str, dict[str, Any]] = {
    "starter": {
        "code": "starter",
        "name_en": "Growth",
        "name_bn": "গ্রোথ",
        "price_monthly_paisa": 49_900,
        "price_yearly_paisa": 499_000,
        "seller_fee_bps": 700,
        "sms_segments": 200,
        "auto_calls": 50,
        "ai_parse_monthly": 3000,
        "ai_helpers_monthly": 3000,
        "priority_support": True,
        "trial_days": 7,
        "on_sale": True,
    },
    "pro": {
        "code": "pro",
        "name_en": "Pro",
        "name_bn": "প্রো",
        "price_monthly_paisa": 149_900,
        "price_yearly_paisa": 1_499_000,
        "seller_fee_bps": 500,
        "sms_segments": 600,
        "auto_calls": 200,
        "ai_parse_monthly": 10_000,
        "ai_helpers_monthly": 10_000,
        "priority_support": True,
        "trial_days": 0,
        "on_sale": True,
    },
}
#: The bigger packs, 10 % cheaper per unit.
CHEAPER_PACKS: dict[str, int] = {"SMS_1000": 45_000, "CALLS_500": 45_000}
LATER_FREE_FEE_BPS = 1500


def _free(body: dict[str, Any]) -> dict[str, Any]:
    return {
        "code": "free",
        "name_en": "Free",
        "name_bn": "ফ্রি",
        "price_monthly_paisa": 0,
        "price_yearly_paisa": 0,
        "seller_fee_bps": body["seller_fee_bps"],
        "sms_segments": body["benefits"]["sms_segments"],
        "auto_calls": body["benefits"]["auto_calls"],
        "ai_parse_monthly": body["fair_use"]["ai_parse_monthly"],
        "ai_helpers_monthly": body["fair_use"]["ai_helpers_monthly"],
        "priority_support": False,
        "trial_days": 0,
        "on_sale": True,
    }


def plans_now(in_force: dict[str, Any]) -> dict[str, Any]:
    """The version in force with the plans on sale and the cheaper big packs."""
    body = dict(in_force.items())
    body["packs"] = [
        {
            **pack,
            "price_paisa": min(
                pack["price_paisa"], CHEAPER_PACKS.get(pack["code"], pack["price_paisa"])
            ),
        }
        for pack in in_force["packs"]
    ]
    body["plans"] = [_free(in_force), PLANS["starter"], PLANS["pro"]]
    return body


def plans_later(now: dict[str, Any]) -> dict[str, Any]:
    """``plans_now`` with the Free fee at 15 % and SMS/calls metered (D1)."""
    body = dict(now.items())
    body["seller_fee_bps"] = LATER_FREE_FEE_BPS
    body["benefits"] = {**now["benefits"], "metered": True}
    body["plans"] = [
        {**plan, "seller_fee_bps": LATER_FREE_FEE_BPS} if plan["code"] == "free" else plan
        for plan in now["plans"]
    ]
    return body
