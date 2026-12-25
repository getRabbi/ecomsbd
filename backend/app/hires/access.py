"""Who may hire whom, and how the money is held (V6 spec §2.7, §2.10.3-4, 7-8).

Two questions, each answered with one reason code and words for both languages:
can this creator take (another) paid hire, and which protection applies. Nothing
here changes a row.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import business_date, utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, ErrorCode, NotFoundError
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.hires.models import WORKING, Hire, Protection
from app.market.contracts import seller_overdue
from app.market_ledger.models import SettlementMode
from app.market_ledger.modes import settlement_mode_for
from app.tenants.models import Tenant

__all__ = [
    "DIRECT_MIN_CREATOR_LEVEL",
    "DIRECT_MIN_SELLER_DAYS",
    "active_hires",
    "creator_problem",
    "has_hires",
    "hiring_problem",
    "protection_for",
    "require_creator",
    "require_hiring",
]

DIRECT_MIN_SELLER_DAYS = 30
DIRECT_MIN_CREATOR_LEVEL = 2

#: reason → (what a seller reads, in Bangla), (what the creator reads, in Bangla).
_CREATOR = {
    "onboarding": (
        ("This creator has not finished their profile", "ক্রিয়েটর এখনো প্রোফাইল শেষ করেননি"),
        ("Finish your creator profile first", "আগে আপনার ক্রিয়েটর প্রোফাইল শেষ করুন"),
    ),
    "adult_attestation": (
        ("This creator takes commission deals only", "এই ক্রিয়েটর শুধু কমিশন ডিল নেন"),
        (
            "Confirm in your hire settings that you are 18 or older",
            "হায়ার সেটিংসে জানান যে আপনার বয়স ১৮ বা তার বেশি",
        ),
    ),
    "not_available": (
        ("This creator is not taking work right now", "ক্রিয়েটর এখন কাজ নিচ্ছেন না"),
        ("You are marked as not available", "আপনি এখন কাজ নিচ্ছেন না বলে দেওয়া আছে"),
    ),
    "capacity": (
        (
            "This creator already has as many hires as they take at once",
            "ক্রিয়েটর একসাথে যত কাজ নেন, তত কাজ এখন হাতে আছে",
        ),
        (
            "You have reached your limit of active hires; finish one or raise the limit",
            "আপনার চলমান কাজের সীমা পূর্ণ; একটি শেষ করুন বা সীমা বাড়ান",
        ),
    ),
}
_DIRECT = {
    "direct_off": (
        "Protected payment is not available yet",
        "সুরক্ষিত পেমেন্ট এখনো চালু হয়নি",
    ),
    "above_direct_max": (
        "Too large for a hire without protected payment",
        "সুরক্ষিত পেমেন্ট ছাড়া এত বড় অঙ্কের হায়ার করা যায় না",
    ),
    "seller_new": (
        "Shops can hire without protected payment after 30 days on ecomsbd",
        "ecomsbd-এ ৩০ দিন হলে সুরক্ষিত পেমেন্ট ছাড়া হায়ার করা যায়",
    ),
    "seller_overdue": (
        "Pay your overdue creator statements first",
        "আগে ক্রিয়েটরের বকেয়া স্টেটমেন্ট পরিশোধ করুন",
    ),
    "creator_level": (
        "This creator can be hired with protected payment only",
        "এই ক্রিয়েটরকে শুধু সুরক্ষিত পেমেন্টে হায়ার করা যায়",
    ),
}


async def active_hires(db: AsyncSession, creator_tenant_id: uuid.UUID) -> int:
    with allow_cross_tenant("hire capacity: the creator's active hires"):
        count = await db.scalar(
            sa.select(sa.func.count())
            .select_from(Hire)
            .where(Hire.creator_tenant_id == creator_tenant_id, Hire.state.in_(WORKING))
        )
    return int(count or 0)


async def has_hires(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    """The workspace is a side of at least one hire, in any state."""
    found = await db.scalar(
        sa.select(Hire.id)
        .where(sa.or_(Hire.seller_tenant_id == tenant_id, Hire.creator_tenant_id == tenant_id))
        .limit(1)
    )
    return found is not None


async def _profile(db: AsyncSession, creator_tenant_id: uuid.UUID, *, lock: bool) -> CreatorProfile:
    stmt = sa.select(CreatorProfile).where(CreatorProfile.tenant_id == creator_tenant_id)
    with allow_cross_tenant("hire: the creator's level, availability and capacity"):
        row = await db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFoundError("Creator not found")
    return row


async def creator_problem(
    db: AsyncSession, creator_tenant_id: uuid.UUID, *, own: bool = False, lock: bool = False
) -> str | None:
    """Why this creator cannot take a paid hire now, or ``None``. ``own``: the creator
    is the one saying yes, so their availability setting does not stop them."""
    profile = await _profile(db, creator_tenant_id, lock=lock)
    if profile.onboarding_completed_at is None:
        return "onboarding"
    if profile.adult_attested_at is None:
        return "adult_attestation"
    if not own and not _open(profile):
        return "not_available"
    if await active_hires(db, creator_tenant_id) >= profile.max_active_hires:
        return "capacity"
    return None


def _open(profile: CreatorProfile) -> bool:
    if profile.availability_status == "BUSY":
        return profile.available_from is not None and profile.available_from <= utc_now()
    return profile.availability_status == "OPEN"


async def require_creator(
    db: AsyncSession, creator_tenant_id: uuid.UUID, *, own: bool = False
) -> None:
    """Locks the creator's profile, so two hires cannot take the last free place."""
    reason = await creator_problem(db, creator_tenant_id, own=own, lock=True)
    if reason is not None:
        text, text_bn = _CREATOR[reason][1 if own else 0]
        raise ConflictError(text, details={"reason": reason}, message_bn=text_bn)


async def _shop_problem(
    db: AsyncSession, seller_tenant_id: uuid.UUID
) -> tuple[str, datetime | None] | None:
    """Why this shop may not pay any hire itself (§2.10.8), whoever the creator is, with
    the time that ends by itself; ``None`` when it may."""
    if not await FeatureFlagService(db).is_enabled(FlagKey.HIRE_DIRECT_UNPROTECTED_ENABLED):
        return "direct_off", None
    with allow_cross_tenant("hire: how long the seller has been on ecomsbd"):
        since = await db.scalar(sa.select(Tenant.created_at).where(Tenant.id == seller_tenant_id))
    if since is None:
        return "seller_new", None
    opens = since + timedelta(days=DIRECT_MIN_SELLER_DAYS)
    if opens > utc_now():
        return "seller_new", opens
    if await seller_overdue(db, seller_tenant_id):
        return "seller_overdue", None
    return None


async def hiring_problem(
    db: AsyncSession, settings: Settings, seller_tenant_id: uuid.UUID
) -> tuple[str, datetime | None] | None:
    """What a shop should know before it asks for bids: why it cannot hire for paid work
    now, and from when it can. Protected payment has no such limit."""
    if await settlement_mode_for(db, settings, seller_tenant_id) is SettlementMode.ESCROW:
        return None
    return await _shop_problem(db, seller_tenant_id)


async def require_hiring(db: AsyncSession, settings: Settings, seller_tenant_id: uuid.UUID) -> None:
    """A paid job may go out only when this shop can hire for it: otherwise nobody can take
    it (the brief stays a draft)."""
    from app.notifications.templates import day_text

    found = await hiring_problem(db, settings, seller_tenant_id)
    if found is None:
        return
    reason, hire_from = found
    text, text_bn = _DIRECT[reason]
    details: dict[str, object] = {"reason": reason, "hire_from": None}
    if hire_from is not None:
        day = business_date(at=hire_from).isoformat()
        details["hire_from"] = hire_from.isoformat()
        text += f". You can publish this job after {day_text(day, 'en')}"
        text_bn += f"। {day_text(day, 'bn')}-এর পরে এই কাজটি প্রকাশ করতে পারবেন"
    raise ConflictError(
        f"{text}. It stays a draft; commission-only work can go out now.",
        code=ErrorCode.HIRE_INVALID_STATE,
        details=details,
        message_bn=f"{text_bn}। এটি ড্রাফট থাকবে; শুধু কমিশনের কাজ এখনই দেওয়া যায়।",
    )


async def direct_problem(
    db: AsyncSession,
    settings: Settings,
    seller_tenant_id: uuid.UUID,
    creator_tenant_id: uuid.UUID,
    funding_paisa: int,
) -> str | None:
    """Why a hire may not run as DIRECT-Unprotected (§2.10.8), or ``None``."""
    shop = await _shop_problem(db, seller_tenant_id)
    if shop is not None:
        return shop[0]
    if funding_paisa > settings.hire_direct_max_paisa:
        return "above_direct_max"
    profile = await _profile(db, creator_tenant_id, lock=False)
    if profile.level < DIRECT_MIN_CREATOR_LEVEL:
        return "creator_level"
    return None


async def protection_for(
    db: AsyncSession,
    settings: Settings,
    seller_tenant_id: uuid.UUID,
    creator_tenant_id: uuid.UUID,
    funding_paisa: int,
) -> Protection:
    """ESCROW where the seller has it, else DIRECT-Unprotected when both qualify;
    refused with the reason otherwise. Nothing to fund (CPA) needs neither."""
    if funding_paisa == 0:
        return Protection.COMMISSION_ONLY
    mode = await settlement_mode_for(db, settings, seller_tenant_id)
    if mode is SettlementMode.ESCROW:
        return Protection.ESCROW
    reason = await direct_problem(db, settings, seller_tenant_id, creator_tenant_id, funding_paisa)
    if reason is not None:
        text, text_bn = _DIRECT[reason]
        details = {"reason": reason, "max_paisa": settings.hire_direct_max_paisa}
        raise ConflictError(text, details=details, message_bn=text_bn)
    return Protection.DIRECT_UNPROTECTED
