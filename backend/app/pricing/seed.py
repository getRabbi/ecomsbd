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

__all__ = ["V1_BODY", "V1_EFFECTIVE_FROM", "V1_ID", "V2_BODY", "V2_ID"]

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
