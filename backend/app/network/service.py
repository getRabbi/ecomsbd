"""Network access per workspace (operator brief "Two personas, one key", B2).

* Everyone signed in may *browse*: a shop sees Explore creators, full profiles,
  rate cards and portfolios and saves shortlists; a creator builds a profile,
  rate card and media kit, connects YouTube and browses Brands and
  Opportunities. The global ``creator_explore_enabled`` row, when it exists and
  is off, is the kill switch for browsing (:func:`browse_open`).
* Only an APPROVED workspace *acts*: invites, hires, messages, publishes deals,
  applies, bids, takes deals and appears publicly. Approval writes the
  workspace's own flag rows (:data:`APPROVAL_FLAGS`), so every V5/V6 route
  keeps its existing check; the global switches those routes read
  (``hire_direct_enabled``, ``hire_campaigns_enabled``, ``market_public_enabled``
  ...) stay platform-wide kill switches.
* Support decides in one admin queue (``/v1/admin/access-requests``); the
  decision is read on every request, so nothing restarts.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from dataclasses import dataclass
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlag, FlagKey, FlagScope, flag_rows
from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ValidationError
from app.db.tenancy import allow_cross_tenant
from app.product_events.models import ProductEventName
from app.product_events.service import ProductEventService
from app.tenants.models import NetworkStatus, Tenant, TenantKind, TenantUser
from app.tenants.roles import TenantRole

__all__ = [
    "APPROVAL_FLAGS",
    "FOUNDING_RAIL_MIN",
    "INVITE_PANEL_BELOW",
    "approved",
    "browse_open",
    "creator_checklist",
    "decide",
    "invite_shop",
    "invite_token",
    "network_view",
    "profile_strength",
    "request_access",
    "strength_bucket",
    "submit_verification",
    "verification_missing",
    "verification_view",
]

#: The workspace's own flag rows an approval turns on (and a reversal off).
APPROVAL_FLAGS: dict[str, tuple[FlagKey, ...]] = {
    TenantKind.SELLER: (
        FlagKey.MARKET_ENABLED,
        FlagKey.HIRE_ENABLED,
        FlagKey.CREATOR_EXPLORE_ENABLED,
    ),
    TenantKind.CREATOR: (FlagKey.HIRE_ENABLED, FlagKey.CREATOR_EXPLORE_ENABLED),
}

#: Below this many approved creators, Explore shows "Invite creators you work with".
INVITE_PANEL_BELOW = 6
#: The "Founding creators" rail shows the first approved creators (oldest first).
FOUNDING_RAIL_MIN = 1

_INVITE_PREFIX = "network-invite:"


async def browse_open(db: AsyncSession) -> bool:
    """Browsing is open unless support turned the global ``creator_explore_enabled``
    row off (the kill switch). No row means open: browsing needs no approval."""
    rows = await flag_rows(db, str(FlagKey.CREATOR_EXPLORE_ENABLED))
    row = next((r for r in rows if r[0] is None), None)
    return row is None or row[1] or row[2] > 0


async def approved(db: AsyncSession, tenant_id: uuid.UUID | None) -> bool:
    if tenant_id is None:
        return False
    status = await db.scalar(sa.select(Tenant.network_status).where(Tenant.id == tenant_id))
    return status == NetworkStatus.APPROVED


async def creator_waiting(db: AsyncSession, principal_kind: str | None, tenant_id: Any) -> bool:
    """A Studio staff have not verified (R2 R3: not submitted, in review or needs
    changes): it builds its profile but may not apply, bid, take deals or message."""
    if principal_kind != str(TenantKind.CREATOR) or tenant_id is None:
        return False
    status = await db.scalar(sa.select(Tenant.network_status).where(Tenant.id == tenant_id))
    return status != NetworkStatus.APPROVED


async def _set_flags(db: AsyncSession, tenant: Tenant, on: bool, label: str) -> None:
    for key in APPROVAL_FLAGS.get(tenant.kind, ()):
        row = await db.scalar(
            sa.select(FeatureFlag).where(
                FeatureFlag.key == str(key), FeatureFlag.tenant_id == tenant.id
            )
        )
        note = f"Network access {'approved' if on else 'withdrawn'} by {label}"[:400]
        if row is None:
            db.add(
                FeatureFlag(
                    key=str(key),
                    scope=str(FlagScope.TENANT),
                    tenant_id=tenant.id,
                    enabled=on,
                    rollout_percentage=100 if on else 0,
                    description=note,
                )
            )
        else:
            row.enabled = on
            row.rollout_percentage = 100 if on else 0
            row.description = note
    await db.flush()


async def request_access(
    db: AsyncSession,
    tenant: Tenant,
    *,
    user_id: uuid.UUID,
    note: str | None,
    platform_tenant_id: uuid.UUID,
) -> bool:
    """NONE or DECLINED -> REQUESTED (a new note replaces the old one while it waits).

    Returns whether the status changed. APPROVED stays APPROVED."""
    if tenant.network_status == NetworkStatus.APPROVED:
        return False
    cleaned = " ".join((note or "").split())[:300] or None
    changed = tenant.network_status != NetworkStatus.REQUESTED
    if changed:
        tenant.network_status = str(NetworkStatus.REQUESTED)
        tenant.network_requested_at = utc_now()
        tenant.network_reason = None
    if cleaned is not None or changed:
        tenant.network_note = cleaned
    await db.flush()
    if changed:
        if not tenant.is_test:
            await enqueue(
                db,
                OutboxTopic.STAFF_ALERT,
                {"kind": "VERIFICATION", "id": str(tenant.id)},
                tenant_id=tenant.id,
                dedupe_key=f"staff.alert:verify:{tenant.id}:{tenant.network_requested_at}",
            )
        await ProductEventService(db).record(
            ProductEventName.NETWORK_ACCESS_REQUESTED,
            tenant_id=tenant.id or platform_tenant_id,
            user_id=user_id,
            props={"kind": str(tenant.kind).lower()},
            dedupe_key=f"req:{tenant.network_requested_at.isoformat() if tenant.network_requested_at else ''}"[
                :64
            ],
        )
    return changed


async def decide(
    db: AsyncSession,
    tenant: Tenant,
    *,
    approve: bool,
    reason: str | None,
    label: str,
) -> bool:
    """Support's decision. Approving writes the workspace's flag rows on; declining
    an approved workspace turns them off again. Returns whether anything changed.
    The caller audits and commits."""
    target = NetworkStatus.APPROVED if approve else NetworkStatus.DECLINED
    cleaned = " ".join((reason or "").split())[:300] or None
    if not approve and cleaned is None:
        raise ValidationError(
            "Say what needs to change",
            details={"field": "reason", "reason": "required"},
            message_bn="কী বদলাতে হবে লিখুন",
        )
    if tenant.network_status == target:
        return False
    was_approved = tenant.network_status == NetworkStatus.APPROVED
    tenant.network_status = str(target)
    tenant.network_decided_at = utc_now()
    tenant.network_decided_by = label[:120]
    tenant.network_reason = cleaned
    if tenant.network_requested_at is None:
        tenant.network_requested_at = tenant.network_decided_at
    await db.flush()
    if approve or was_approved:
        await _set_flags(db, tenant, approve, label)
    if tenant.kind == TenantKind.CREATOR:
        # Public (Explore, /@handle) only while approved.
        from app.market.projections import sync_creator

        with allow_cross_tenant("network decision: re-project the creator"):
            await sync_creator(db, tenant.id)
    if approve:
        await ProductEventService(db).record(
            ProductEventName.NETWORK_ACCESS_APPROVED,
            tenant_id=tenant.id,
            props={"kind": str(tenant.kind).lower()},
            dedupe_key="once",
        )
    return True


# ------------------------------------------------------------ checklist ---


@dataclass(slots=True)
class CreatorFacts:
    """What the checklist, the verification list and the strength meter read about a
    creator, in two statements (speed run 2: ``GET /network/access`` ran 18)."""

    profile: Any
    links: int
    connected: int
    packages: int
    videos: int
    kit: bool
    #: An intro video that staff did not take off.
    intro: bool = False
    #: Channels connected by signing in, and posts added to deals (``matching``).
    signed_in: int = 0
    posts: int = 0


async def creator_facts(db: AsyncSession, tenant_id: uuid.UUID) -> CreatorFacts:
    from app.creator_profiles.models import (
        CreatorIntroVideo,
        IntroState,
        MediaKit,
        PortfolioItem,
        RateCard,
        RateCardPackage,
    )
    from app.creators.models import CreatorChannel, CreatorProfile
    from app.market.deal_models import MarketContractPost
    from app.social.models import ChannelStatus, SocialChannel

    def count(model: Any, *where: Any) -> Any:
        return sa.select(sa.func.count()).select_from(model).where(*where).scalar_subquery()

    with allow_cross_tenant("network creator facts"):
        profile = await db.scalar(
            sa.select(CreatorProfile).where(CreatorProfile.tenant_id == tenant_id)
        )
        row = (
            await db.execute(
                sa.select(
                    count(CreatorChannel, CreatorChannel.tenant_id == tenant_id),
                    count(SocialChannel, SocialChannel.tenant_id == tenant_id),
                    sa.select(sa.func.count())
                    .select_from(RateCardPackage)
                    .join(RateCard, RateCard.id == RateCardPackage.rate_card_id)
                    .where(
                        RateCard.tenant_id == tenant_id,
                        RateCard.published.is_(True),
                        RateCardPackage.active.is_(True),
                    )
                    .scalar_subquery(),
                    count(
                        PortfolioItem,
                        PortfolioItem.tenant_id == tenant_id,
                        PortfolioItem.hidden.is_(False),
                    ),
                    count(MediaKit, MediaKit.tenant_id == tenant_id, MediaKit.published),
                    count(
                        CreatorIntroVideo,
                        CreatorIntroVideo.tenant_id == tenant_id,
                        CreatorIntroVideo.youtube_id.is_not(None),
                        CreatorIntroVideo.state != IntroState.REMOVED.value,
                    ),
                    count(
                        SocialChannel,
                        SocialChannel.tenant_id == tenant_id,
                        SocialChannel.status == ChannelStatus.VERIFIED,
                    ),
                    count(MarketContractPost, MarketContractPost.creator_tenant_id == tenant_id),
                )
            )
        ).one()
    links, connected, packages, videos, kits, intros, signed_in, posts = (int(v or 0) for v in row)
    return CreatorFacts(
        profile, links, connected, packages, videos, kits > 0, intros > 0, signed_in, posts
    )


async def creator_checklist(
    db: AsyncSession, tenant_id: uuid.UUID, facts: CreatorFacts | None = None
) -> dict[str, bool]:
    """The "Approval pending" banner: profile complete, channel connected, rate card."""
    facts = facts or await creator_facts(db, tenant_id)
    profile = facts.profile
    return {
        "profile_complete": profile is not None and profile.onboarding_completed_at is not None,
        "channel_connected": facts.connected > 0,
        "rate_card": facts.packages > 0,
    }


#: R2 R3: the account's verification state, from ``network_status`` (same column).
VERIFICATION_STATE: dict[str, str] = {
    NetworkStatus.NONE: "NOT_SUBMITTED",
    NetworkStatus.REQUESTED: "IN_REVIEW",
    NetworkStatus.APPROVED: "VERIFIED",
    NetworkStatus.DECLINED: "NEEDS_CHANGES",
}

#: R2 R3: what "Submit for verification" needs, per kind, in the order shown.
SELLER_ITEMS: tuple[str, ...] = ("shop_name", "category", "phone", "page_or_website", "logo")
#: Marketplace V2, D11: a creator submits with a photo; the approved keep their status.
CREATOR_ITEMS: tuple[str, ...] = (
    "photo",
    "name",
    "handle",
    "niche",
    "city",
    "channel",
    "receive_method",
)


async def verification_missing(
    db: AsyncSession, tenant: Tenant, facts: CreatorFacts | None = None
) -> list[str]:
    """The checklist items this account has not done yet (empty = may submit).

    Seller: shop name, category, phone (pickup or WhatsApp), Facebook page or
    website, logo. Creator: photo, name, handle, niche, city (the profile's districts),
    a channel link or a connected channel, a receive method."""
    done: dict[str, bool]
    if tenant.kind == TenantKind.CREATOR:
        facts = facts or await creator_facts(db, tenant.id)
        profile = facts.profile
        links, connected = facts.links, facts.connected
        done = {
            "photo": bool(profile and profile.avatar_key),
            "name": bool(profile and (profile.display_name or "").strip()),
            "handle": bool(profile and profile.handle),
            "niche": bool(profile and profile.niches),
            "city": bool(profile and profile.audience_districts),
            "channel": int(links or 0) + int(connected or 0) > 0,
            "receive_method": bool(profile and profile.receive_method_kind),
        }
        order = CREATOR_ITEMS
    else:
        from app.market.models import SellerMarketSettings

        with allow_cross_tenant("verification checklist"):
            profile = await db.scalar(
                sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id == tenant.id)
            )
        done = {
            "shop_name": bool(
                ((profile.public_name if profile else None) or tenant.name or "").strip()
            ),
            "category": bool(tenant.business_category or (profile and profile.shop_category)),
            "phone": bool(tenant.pickup_phone_last4 or (profile and profile.whatsapp_number_enc)),
            "page_or_website": bool(profile and (profile.facebook_page or profile.website)),
            "logo": bool(profile and profile.logo_key),
        }
        order = SELLER_ITEMS
    return [item for item in order if not done[item]]


async def verification_view(
    db: AsyncSession, tenant: Tenant, facts: CreatorFacts | None = None
) -> dict[str, Any]:
    status = str(tenant.network_status or NetworkStatus.NONE)
    return {
        "state": VERIFICATION_STATE.get(status, "NOT_SUBMITTED"),
        "missing": await verification_missing(db, tenant, facts),
        # Staff's reason is shown only while the account needs changes.
        "reason": tenant.network_reason if status == NetworkStatus.DECLINED else None,
    }


async def submit_verification(
    db: AsyncSession, tenant: Tenant, *, user_id: uuid.UUID, platform_tenant_id: uuid.UUID
) -> bool:
    """ "Submit for verification": the checklist must be done; then NOT_SUBMITTED or
    NEEDS_CHANGES -> IN_REVIEW (``request_access``). Returns whether it changed."""
    missing = await verification_missing(db, tenant)
    if missing:
        raise ValidationError(
            "Finish the checklist before you submit",
            details={"field": "verification", "reason": "incomplete", "missing": missing},
            message_bn="জমা দেওয়ার আগে চেকলিস্টটি শেষ করুন",
        )
    return await request_access(
        db, tenant, user_id=user_id, note=None, platform_tenant_id=platform_tenant_id
    )


def strength_bucket(score: int) -> str:
    if score >= 75:
        return "75-100"
    if score >= 50:
        return "50-74"
    if score >= 25:
        return "25-49"
    return "0-24"


async def profile_strength(
    db: AsyncSession, tenant_id: uuid.UUID, facts: CreatorFacts | None = None
) -> dict[str, Any]:
    """A 0-100 meter from what a shop looks at first, with the missing parts named."""
    facts = facts or await creator_facts(db, tenant_id)
    checks = await creator_checklist(db, tenant_id, facts)
    profile, links, videos = facts.profile, facts.links, facts.videos
    kit = True if facts.kit else None
    parts: list[tuple[str, int, bool]] = [
        ("profile", 20, checks["profile_complete"]),
        ("photo", 10, bool(profile and profile.avatar_key)),
        ("bio", 10, bool(profile and (profile.bio_en or profile.bio_bn))),
        ("links", 10, int(links or 0) > 0),
        ("channel", 20, checks["channel_connected"]),
        ("rate_card", 15, checks["rate_card"]),
        ("media_kit", 5, kit is not None),
        ("videos", 10, int(videos or 0) >= 3),
    ]
    score = sum(weight for _name, weight, done in parts if done)
    return {
        "score": score,
        "bucket": strength_bucket(score),
        "missing": [name for name, _weight, done in parts if not done],
    }


#: The setup line on Home, in the order it asks: what it adds to the 100, and where it is done.
SETUP_STEPS: tuple[tuple[str, int, str], ...] = (
    ("channel", 20, "/studio/channels"),
    ("payout_method", 10, "/studio/settings?s=receive"),
    ("blue_tick", 15, "/studio/settings?s=verification"),
    ("photo", 10, "/studio/profile?edit=1"),
    ("name", 10, "/studio/profile?edit=1"),
    ("bio", 10, "/studio/profile?edit=1"),
    ("rate_card", 10, "/studio/rate-card"),
    ("intro_video", 5, "/studio/profile#intro"),
    ("videos", 5, "/studio/channels"),
    ("media_kit", 5, "/studio/rate-card"),
)


async def setup_view(
    db: AsyncSession, tenant: Tenant, facts: CreatorFacts, missing: list[str]
) -> dict[str, Any]:
    """How ready the creator's own account is, 0-100, with every step.

    Next to ``strength``, which is what a shop looks at and keeps its meaning. A channel
    counts as in the verification list (linked or connected). The blue tick cannot be asked
    for before that list (``missing``) is empty, nor while staff look at it: ``locked``, and
    ``waiting`` in the second case. With the intro switch off that step counts as done.
    """
    from app.creator_profiles import intro

    profile = facts.profile
    status = tenant.network_status
    done = {
        "channel": facts.links + facts.connected > 0,
        "payout_method": bool(profile and profile.receive_method_kind),
        "blue_tick": status == NetworkStatus.APPROVED,
        "photo": bool(profile and profile.avatar_key),
        "name": bool(profile and (profile.display_name or "").strip()),
        "bio": bool(profile and (profile.bio_en or profile.bio_bn)),
        "rate_card": facts.packages > 0,
        "intro_video": facts.intro or not await intro.enabled(db, tenant.id),
        "videos": facts.videos >= 3,
        "media_kit": facts.kit,
    }
    waiting = status == NetworkStatus.REQUESTED
    steps = []
    for key, gain, href in SETUP_STEPS:
        step: dict[str, Any] = {"key": key, "gain": gain, "done": done[key], "href": href}
        tick = key == "blue_tick" and not done[key]
        step["locked"] = tick and (waiting or bool(missing))
        step["waiting"] = tick and waiting
        steps.append(step)
    return {"score": sum(s["gain"] for s in steps if s["done"]), "steps": steps}


def visibility_view(tenant: Tenant, facts: CreatorFacts) -> dict[str, Any]:
    """Whether shops meet this creator in a list or a search, and what is missing for it, in
    the order to do it: the rule of ``projections.sync_creator`` and
    ``market.visibility.shown_to_shops``, said to the creator. The blue tick alone is not
    enough: it may be older than the photo it asks for now, or the channel was taken off."""
    profile = facts.profile
    done = {
        "setup": bool(profile and profile.handle and profile.onboarding_completed_at),
        "photo": bool(profile and profile.avatar_key),
        "channel": facts.links + facts.connected > 0,
        "blue_tick": tenant.network_status == NetworkStatus.APPROVED,
        "public_page": profile is None or bool(profile.storefront_enabled),
    }
    missing = [key for key, ok in done.items() if not ok]
    return {"shown": not missing, "missing": missing}


# -------------------------------------------------------------- invites ---


def _invite_key(settings: Settings) -> bytes:
    key = settings.market_link_hmac_key or settings.jwt_signing_key
    return key.get_secret_value().encode()


def invite_token(settings: Settings, shop_id: uuid.UUID) -> str:
    """``<shop id hex>.<16 hex>``: says which shop invited, and cannot be forged."""
    digest = hmac.new(
        _invite_key(settings), f"{_INVITE_PREFIX}{shop_id}".encode(), hashlib.sha256
    ).hexdigest()
    return f"{shop_id.hex}.{digest[:16]}"


def invite_shop(settings: Settings, token: str | None) -> uuid.UUID | None:
    """The inviting shop's id, or None for a missing or altered token."""
    if not token or "." not in token or len(token) > 64:
        return None
    raw, sig = token.strip().split(".", 1)
    try:
        shop_id = uuid.UUID(hex=raw)
    except ValueError:
        return None
    return shop_id if hmac.compare_digest(invite_token(settings, shop_id), f"{raw}.{sig}") else None


# ----------------------------------------------------------------- view ---


async def owner_user(db: AsyncSession, tenant_id: uuid.UUID) -> uuid.UUID | None:
    return await db.scalar(
        sa.select(TenantUser.user_id).where(
            TenantUser.tenant_id == tenant_id,
            TenantUser.role == str(TenantRole.OWNER),
            TenantUser.is_active.is_(True),
        )
    )


async def network_view(db: AsyncSession, tenant: Tenant) -> dict[str, Any]:
    """``GET /v1/network/access``: the workspace's status and what it may do."""
    status = str(tenant.network_status or NetworkStatus.NONE)
    # One read of the creator's profile and counts for all three views below.
    facts = await creator_facts(db, tenant.id) if tenant.kind == TenantKind.CREATOR else None
    view: dict[str, Any] = {
        "kind": tenant.kind,
        "status": status,
        "approved": status == NetworkStatus.APPROVED,
        "requested_at": tenant.network_requested_at,
        "note": tenant.network_note,
        "decided_at": tenant.network_decided_at,
        # Support's reason is shown to the workspace only for a decline.
        "reason": tenant.network_reason if status == NetworkStatus.DECLINED else None,
        "browse_open": await browse_open(db),
        "invited": tenant.network_invited_by is not None,
        # R2 R3: verification replaces "request access" (same column).
        "verification": await verification_view(db, tenant, facts),
    }
    if facts is not None:
        view["checklist"] = await creator_checklist(db, tenant.id, facts)
        view["strength"] = await profile_strength(db, tenant.id, facts)
        view["setup"] = await setup_view(db, tenant, facts, view["verification"]["missing"])
        # Two more things a creator asks, each with its own answer: am I shown to shops, and
        # does the feed know enough to match me?
        from app.discovery.completeness import creator_meter

        view["visibility"] = visibility_view(tenant, facts)
        view["matching"] = creator_meter(facts.profile, facts.links + facts.signed_in, facts.posts)
        chosen = dict((tenant.settings or {}).get("public_stats") or {})
        view["public_stats"] = {
            "followers": chosen.get("followers") is not False,
            "median_views": chosen.get("median_views") is not False,
        }
    return view
