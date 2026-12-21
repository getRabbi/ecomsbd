"""The first promotions, written by migration ``a76001``. All start as drafts (decision D2):
an admin switches them on. After that the rows are the truth, never this file."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

__all__ = ["DAYS", "TRIAL_ID", "seed_rows", "trial_row"]

DAYS = 90
_ALL_DEALS = ["COMMISSION", "SPONSOR", "HIRE"]
_NO_CONDITIONS: dict[str, Any] = {
    "min_deal_paisa": 0,
    "first_deal_only": False,
    "deal_types": _ALL_DEALS,
    "days_after_signup": None,
    "shop_cap_paisa": None,
    "trigger_min_paisa": None,
}


def _audience(kind: str, signup_days: int | None = None) -> dict[str, Any]:
    return {
        "kind": kind,
        "signup_days": signup_days,
        "shops": [],
        "districts": [],
        "categories": [],
    }


def seed_rows(now: datetime) -> list[dict[str, Any]]:
    common = {
        "status": "DRAFT",
        "valid_from": now,
        "valid_to": now + timedelta(days=DAYS),
        "used_paisa": 0,
        "redemption_count": 0,
        "holdout_bps": 0,
        "channel": None,
        "created_by": "SYSTEM",
        "activated_at": None,
        "created_at": now,
        "updated_at": now,
    }
    return [
        {
            "id": uuid.UUID("00000000-0000-0000-0000-0000000c0001"),
            "type": "WELCOME_DEAL",
            "name_en": "Welcome offer",
            "name_bn": "স্বাগতম অফার",
            "rule_en": "Your first deal is free of the ecomsbd fee, up to ৳500.",
            "rule_bn": "আপনার প্রথম ডিলে ecomsbd ফি নেই, ৳৫০০ পর্যন্ত।",
            "audience": _audience("NEW_SHOPS", 30),
            "benefit": {"kind": "FEE_SET_BPS", "bps": 0, "cap_paisa": 50_000},
            "conditions": {**_NO_CONDITIONS, "min_deal_paisa": 30_000},
            "max_redemptions": 1000,
            "per_shop_limit": 1,
            "budget_paisa": 5_000_000,
            "advertised": True,
            **common,
        },
        {
            "id": uuid.UUID("00000000-0000-0000-0000-0000000c0002"),
            "type": "FEE_HOLIDAY",
            "name_en": "7 days free",
            "name_bn": "৭ দিন ফ্রি",
            "rule_en": "No ecomsbd fee on deals made in your first 7 days, up to ৳1,000.",
            "rule_bn": "প্রথম ৭ দিনের ডিলে ecomsbd ফি নেই, ৳১,০০০ পর্যন্ত।",
            "audience": _audience("NEW_SHOPS", 7),
            "benefit": {"kind": "FEE_SET_BPS", "bps": 0, "cap_paisa": 100_000},
            "conditions": {**_NO_CONDITIONS, "days_after_signup": 7, "shop_cap_paisa": 100_000},
            "max_redemptions": 1000,
            "per_shop_limit": 20,
            "budget_paisa": 3_000_000,
            "advertised": False,
            **common,
        },
        {
            "id": uuid.UUID("00000000-0000-0000-0000-0000000c0003"),
            "type": "REFERRAL",
            "name_en": "Invite a shop",
            "name_bn": "দোকান আমন্ত্রণ",
            "rule_en": "When a shop you invited completes a ৳1,000 deal, you both get one deal "
            "free of the fee, up to ৳300.",
            "rule_bn": "আপনার আমন্ত্রিত দোকান ৳১,০০০-এর ডিল শেষ করলে দুই দোকানই একটি ডিলে ফি ছাড় "
            "পাবে, ৳৩০০ পর্যন্ত।",
            "audience": _audience("ALL"),
            "benefit": {"kind": "FEE_SET_BPS", "bps": 0, "cap_paisa": 30_000},
            "conditions": {**_NO_CONDITIONS, "trigger_min_paisa": 100_000},
            "max_redemptions": 1000,
            "per_shop_limit": 20,
            "budget_paisa": 3_000_000,
            "advertised": True,
            **common,
        },
    ]


#: Plans (migration ``a77001``): the Growth trial, written ACTIVE (PLANS_PROMPT.md Q1 6).
TRIAL_ID = uuid.UUID("00000000-0000-0000-0000-0000000c0004")
TRIAL_DAYS_RUNNING = 180


def trial_row(now: datetime) -> dict[str, Any]:
    return {
        "id": TRIAL_ID,
        "type": "PLAN_TRIAL",
        "status": "ACTIVE",
        "name_en": "Try Growth free",
        "name_bn": "গ্রোথ ফ্রি চালিয়ে দেখুন",
        "rule_en": "Growth free for 7 days, once per person. Verify your phone to start.",
        "rule_bn": "৭ দিন গ্রোথ ফ্রি, একজন একবার। শুরু করতে ফোন যাচাই করুন।",
        "audience": _audience("ALL"),
        "benefit": {"kind": "PLAN_TRIAL", "plan": "starter"},
        "conditions": dict(_NO_CONDITIONS),
        "valid_from": now,
        "valid_to": now + timedelta(days=TRIAL_DAYS_RUNNING),
        "max_redemptions": 1000,
        "per_shop_limit": 1,
        "budget_paisa": 20_000_000,
        "used_paisa": 0,
        "redemption_count": 0,
        "advertised": False,
        "holdout_bps": 0,
        "channel": None,
        "created_by": "SYSTEM",
        "activated_at": now,
        "created_at": now,
        "updated_at": now,
    }
