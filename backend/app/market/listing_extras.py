"""Listings (L-1): creator requirements (B3), the brief and the WEBSITE destination (B2).

Requirements live in ``market_listings.auto_approve`` as
``{niches[], platforms[], min_followers, min_level}``; ``{}`` means no
requirement. A rule with only the older keys (``min_level``, ``districts``)
keeps its old meaning: matching applicants of an APPROVAL deal are approved
automatically. A rule that carries any of the new keys never auto-approves:
the seller approves each creator and sees "matches" or "does not match".
"""

from __future__ import annotations

import re
from typing import Any

from app.core.errors import ValidationError
from app.market.taxonomy import get_taxonomy

__all__ = [
    "PLATFORMS",
    "REQUIREMENT_KEYS",
    "clean_brief",
    "clean_destination_url",
    "clean_requirements",
    "is_requirement_rule",
    "requirement_checks",
    "unmet",
]

#: Platforms a seller can ask for; a creator channel matches by prefix
#: (FACEBOOK_PAGE and FACEBOOK_PROFILE are both FACEBOOK).
PLATFORMS = ("FACEBOOK", "INSTAGRAM", "TIKTOK", "YOUTUBE", "WHATSAPP")
#: The keys only the Listings requirements use.
REQUIREMENT_KEYS = frozenset({"niches", "platforms", "min_followers"})
_LEGACY_KEYS = frozenset({"min_level", "districts"})
_HTTPS_URL = re.compile(r"^https://[a-z0-9.-]+\.[a-z]{2,}(?::\d{2,5})?(?:[/?#][^\s]*)?$", re.I)
_MAX_POINT = 200
_MAX_TEXT = 500


def _invalid(field: str, reason: str, message: str, message_bn: str) -> ValidationError:
    return ValidationError(
        message, details={"field": field, "reason": reason}, message_bn=message_bn
    )


def is_requirement_rule(rule: dict[str, Any] | None) -> bool:
    return bool(set(rule or {}) & REQUIREMENT_KEYS)


def clean_requirements(raw: Any) -> dict[str, Any]:
    """Validate a requirements rule; ``{}`` (or all-empty values) is no requirement."""
    if not isinstance(raw, dict) or set(raw) - (REQUIREMENT_KEYS | _LEGACY_KEYS):
        raise _invalid("auto_approve", "shape", "Unknown rule", "অজানা নিয়ম")
    rule: dict[str, Any] = {}
    if "niches" in raw:
        values = raw["niches"] or []
        if not isinstance(values, list) or len(values) > 10:
            raise _invalid("niches", "count", "Pick up to 10 niches", "সর্বোচ্চ ১০টি বিষয় বেছে নিন")
        slugs = list(dict.fromkeys(str(v) for v in values))
        taxonomy = get_taxonomy()
        if any(not taxonomy.is_listable(s) for s in slugs):
            raise _invalid(
                "niches", "unknown", "Pick niches from the list", "তালিকা থেকে বিষয় বেছে নিন"
            )
        rule["niches"] = slugs
    if "platforms" in raw:
        values = raw["platforms"] or []
        if not isinstance(values, list) or any(str(v) not in PLATFORMS for v in values):
            raise _invalid(
                "platforms", "unknown", "Pick platforms from the list", "তালিকা থেকে প্ল্যাটফর্ম বেছে নিন"
            )
        rule["platforms"] = list(dict.fromkeys(str(v) for v in values))
    if "min_followers" in raw:
        try:
            followers = int(raw["min_followers"] or 0)
        except (TypeError, ValueError):
            followers = -1
        if not 0 <= followers <= 10_000_000:
            raise _invalid("min_followers", "range", "Use 0 to 10,000,000", "০ থেকে ১,০০,০০,০০০")
        rule["min_followers"] = followers
    if "min_level" in raw:
        try:
            level = int(raw["min_level"] or 1)
        except (TypeError, ValueError):
            level = 0
        if not 1 <= level <= 4:
            raise _invalid("min_level", "range", "Use level 1 to 4", "লেভেল ১ থেকে ৪")
        rule["min_level"] = level
    if "districts" in raw:
        values = raw["districts"] or []
        if not isinstance(values, list) or len(values) > 64:
            raise _invalid("districts", "count", "Too many districts", "অনেক বেশি জেলা")
        rule["districts"] = [str(v)[:40] for v in values]
    if is_requirement_rule(rule) and not (
        rule.get("niches")
        or rule.get("platforms")
        or rule.get("min_followers")
        or rule.get("min_level", 1) > 1
    ):
        # Every requirement empty: the same as none.
        return {}
    return rule


def requirement_checks(
    rule: dict[str, Any] | None, *, niches: list[str], level: int, channels: list[tuple[str, int]]
) -> list[dict[str, Any]]:
    """One row per requirement: ``{key, ok, need, have}``. ``channels`` = (platform, followers)."""
    rule = rule or {}
    if not is_requirement_rule(rule):
        return []
    checks: list[dict[str, Any]] = []
    if rule.get("niches"):
        have = sorted(set(niches) & set(rule["niches"]))
        checks.append({"key": "niches", "ok": bool(have), "need": rule["niches"], "have": have})
    if rule.get("platforms"):
        have = sorted(
            {p for p in rule["platforms"] for platform, _ in channels if platform.startswith(p)}
        )
        checks.append(
            {"key": "platforms", "ok": bool(have), "need": rule["platforms"], "have": have}
        )
    if rule.get("min_followers"):
        best = max((count for _, count in channels), default=0)
        checks.append(
            {
                "key": "min_followers",
                "ok": best >= rule["min_followers"],
                "need": rule["min_followers"],
                "have": best,
            }
        )
    if rule.get("min_level", 1) > 1:
        checks.append(
            {
                "key": "min_level",
                "ok": level >= rule["min_level"],
                "need": rule["min_level"],
                "have": level,
            }
        )
    return checks


def unmet(checks: list[dict[str, Any]]) -> list[str]:
    return [c["key"] for c in checks if not c["ok"]]


def clean_brief(raw: Any) -> dict[str, Any] | None:
    """``{points[≤3], do, dont, hashtags[≤10]}``, trimmed; all empty → ``None``."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {"points", "do", "dont", "hashtags"}:
        raise _invalid("brief", "shape", "The brief is not valid", "ব্রিফ সঠিক নয়")
    points = raw.get("points") or []
    if not isinstance(points, list) or len(points) > 3:
        raise _invalid("brief", "points", "Write up to three key points", "সর্বোচ্চ তিনটি মূল কথা লিখুন")
    clean_points = [" ".join(str(p).split()) for p in points if str(p).strip()]
    if any(len(p) > _MAX_POINT for p in clean_points):
        raise _invalid("brief", "length", "A key point is too long", "একটি মূল কথা অনেক লম্বা")
    texts: dict[str, str | None] = {}
    for field in ("do", "dont"):
        value = str(raw.get(field) or "").strip() or None
        if value is not None and len(value) > _MAX_TEXT:
            raise _invalid("brief", "length", "Too long", "অনেক লম্বা")
        texts[field] = value
    tags_raw = raw.get("hashtags") or []
    if isinstance(tags_raw, str):
        tags_raw = tags_raw.replace(",", " ").split()
    if not isinstance(tags_raw, list):
        raise _invalid("brief", "hashtags", "Hashtags are not valid", "হ্যাশট্যাগ সঠিক নয়")
    tags: list[str] = []
    for tag in tags_raw:
        word = "".join(str(tag).split()).lstrip("#")[:40]
        if word:
            tags.append(f"#{word}")
    tags = list(dict.fromkeys(tags))[:10]
    if not (clean_points or texts["do"] or texts["dont"] or tags):
        return None
    return {"points": clean_points, "do": texts["do"], "dont": texts["dont"], "hashtags": tags}


def clean_destination_url(raw: Any) -> str | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if len(text) > 300 or not _HTTPS_URL.match(text):
        raise _invalid(
            "destination_url",
            "format",
            "Use a full https:// link to your website or Facebook post",
            "আপনার ওয়েবসাইট বা ফেসবুক পোস্টের পুরো https:// লিংক দিন",
        )
    return text
