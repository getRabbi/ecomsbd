"""Creator workspaces (WP-M1.1).

* :meth:`CreatorService.create_workspace`: a ``kind=CREATOR`` tenant, its OWNER
  membership, a Free subscription (for the AI allowance) and an empty profile.
  One per user: agencies join other creators' workspaces as MANAGER.
* Handles: ``^[a-z0-9_.]{3,24}$``, case-insensitive unique, not reserved,
  changed at most once in 30 days; the old one redirects for 90 days.
* Onboarding: :meth:`next_step` names the first missing step, so the phone and
  the web resume in the same place (≤ 60 s path: handle → niches → channels →
  districts → terms).
* Channel follower counts are declared by the creator; only support sets the
  verified count (:meth:`verify_channel`). Nothing is scraped.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from enum import StrEnum
from typing import Any
from urllib.parse import urlsplit

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.audit import AuditAction, record_audit
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.context import use_context
from app.core.errors import AppError, ConflictError, ErrorCode, NotFoundError, ValidationError
from app.creators.handles import (
    HANDLE_CHANGE_DAYS,
    HANDLE_REDIRECT_DAYS,
    handle_problem,
    normalize_handle,
)
from app.creators.models import (
    ChannelPlatform,
    CreatorChannel,
    CreatorProfile,
    MarketHandleRedirect,
)
from app.db.tenancy import allow_cross_tenant
from app.entitlements.catalog import PlanCode
from app.entitlements.models import Subscription, SubscriptionSource, SubscriptionStatus
from app.market.taxonomy import get_taxonomy
from app.orders.parser.districts import DISTRICTS
from app.product_events.models import ProductEventName
from app.product_events.service import ProductEventService
from app.site.models import CREATOR_WAITLIST, EarlyAccessRequest, EarlyAccessStatus
from app.tenants.models import (
    BusinessCategory,
    NetworkStatus,
    OnboardingStep,
    Tenant,
    TenantKind,
    TenantUser,
)
from app.tenants.roles import TenantRole

__all__ = [
    "CREATOR_TERMS_VERSION",
    "MAX_CHANNELS",
    "MAX_NICHES",
    "MIN_NICHES",
    "CreatorService",
    "OnboardingStepName",
    "creator_signup_open",
    "owned_creator_workspace",
]

#: The creator terms the app shows; bump when the text changes.
CREATOR_TERMS_VERSION = "2026-12-creator-v1"
MIN_NICHES = 3
MAX_NICHES = 8
MAX_CHANNELS = 10
_LANGUAGES = frozenset({"bn", "en"})

#: Hosts a channel URL may point at, per platform.
_CHANNEL_HOSTS: dict[str, tuple[str, ...]] = {
    ChannelPlatform.FACEBOOK_PAGE: ("facebook.com", "fb.com", "fb.me"),
    ChannelPlatform.FACEBOOK_PROFILE: ("facebook.com", "fb.com", "fb.me"),
    ChannelPlatform.INSTAGRAM: ("instagram.com",),
    ChannelPlatform.TIKTOK: ("tiktok.com",),
    ChannelPlatform.YOUTUBE: ("youtube.com", "youtu.be"),
    ChannelPlatform.WHATSAPP_CHANNEL: ("whatsapp.com",),
}


class OnboardingStepName(StrEnum):
    HANDLE = "HANDLE"
    NICHES = "NICHES"
    CHANNELS = "CHANNELS"
    DISTRICTS = "DISTRICTS"
    TERMS = "TERMS"
    DONE = "DONE"


def _invalid(field: str, reason: str, message: str, message_bn: str) -> ValidationError:
    return ValidationError(
        message, details={"field": field, "reason": reason}, message_bn=message_bn
    )


async def creator_signup_open(db: AsyncSession, settings: Settings, user_id: uuid.UUID) -> bool:
    """Does this user's new creator workspace start APPROVED (WP "Two personas"):
    open sign-up (``market_creator_signup_enabled``) needs no review, the user is
    listed in ``MARKET_CREATOR_SIGNUP_ALLOWLIST`` (read once, at creation: the
    fallback for this release only), or support approved their waitlist request.
    Anyone else may still create a workspace; it starts REQUESTED."""
    if user_id in settings.market_creator_signup_allowlist:
        return True
    if await FeatureFlagService(db).is_enabled(FlagKey.MARKET_CREATOR_SIGNUP_ENABLED):
        return True
    approved = await db.scalar(
        sa.select(EarlyAccessRequest.id).where(
            EarlyAccessRequest.user_id == user_id,
            EarlyAccessRequest.feature == CREATOR_WAITLIST,
            EarlyAccessRequest.status == str(EarlyAccessStatus.APPROVED),
        )
    )
    return approved is not None


async def owned_creator_workspace(db: AsyncSession, user_id: uuid.UUID) -> uuid.UUID | None:
    """The creator workspace this user owns, if any."""
    with allow_cross_tenant("creator workspace: does this user own one"):
        return await db.scalar(
            sa.select(Tenant.id)
            .join(TenantUser, TenantUser.tenant_id == Tenant.id)
            .where(
                TenantUser.user_id == user_id,
                TenantUser.role == str(TenantRole.OWNER),
                TenantUser.is_active.is_(True),
                Tenant.kind == str(TenantKind.CREATOR),
                Tenant.deleted_at.is_(None),
            )
            .limit(1)
        )


def _channel_url(platform: str, url: str) -> str:
    cleaned = url.strip()
    if not cleaned.startswith(("http://", "https://")):
        cleaned = f"https://{cleaned}"
    parts = urlsplit(cleaned)
    host = (parts.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    allowed = _CHANNEL_HOSTS.get(platform, ())
    if not host or not any(host == h or host.endswith(f".{h}") for h in allowed):
        raise _invalid(
            "url",
            "host",
            "The link does not belong to this platform",
            "লিংকটি এই প্ল্যাটফর্মের নয়",
        )
    if len(cleaned) > 300:
        raise _invalid("url", "length", "The link is too long", "লিংকটি অনেক লম্বা")
    return cleaned


class CreatorService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    # ------------------------------------------------------------ workspace ---

    async def create_workspace(
        self,
        *,
        user_id: uuid.UUID,
        display_name: str,
        referrer_handle: str | None = None,
        invited_by: uuid.UUID | None = None,
    ) -> Tenant:
        name = " ".join(display_name.split())
        if not 2 <= len(name) <= 80:
            raise _invalid(
                "display_name", "length", "Use 2 to 80 characters", "২ থেকে ৮০ অক্ষর লিখুন"
            )
        existing = await owned_creator_workspace(self._db, user_id)
        if existing is not None:
            raise AppError(
                code=ErrorCode.MARKET_CREATOR_EXISTS, details={"tenant_id": str(existing)}
            )

        now = utc_now()
        from app.core.config import get_settings

        approved = await creator_signup_open(self._db, get_settings(), user_id)
        # A waitlist request support declined stays declined (the creator may ask again).
        declined = not approved and (
            await self._db.scalar(
                sa.select(EarlyAccessRequest.id).where(
                    EarlyAccessRequest.user_id == user_id,
                    EarlyAccessRequest.feature == CREATOR_WAITLIST,
                    EarlyAccessRequest.status == str(EarlyAccessStatus.DECLINED),
                )
            )
            is not None
        )
        status = (
            NetworkStatus.APPROVED
            if approved
            else NetworkStatus.DECLINED
            if declined
            # R2 R3: not submitted; the creator submits once the checklist is done.
            else NetworkStatus.NONE
        )
        tenant = Tenant(
            name=name,
            business_category=BusinessCategory.OTHER,
            kind=str(TenantKind.CREATOR),
            # WP "Two personas": every creator gets a workspace; support approves it.
            network_status=str(status),
            network_requested_at=now if approved or declined else None,
            network_decided_at=now if approved or declined else None,
            network_decided_by="system:signup" if approved or declined else None,
            network_invited_by=invited_by,
            # A creator workspace has no shop setup; its own onboarding lives
            # on the profile (``next_step``).
            onboarding_step=OnboardingStep.COMPLETE,
            onboarding_completed_at=now,
        )
        self._db.add(tenant)
        await self._db.flush()
        with use_context(tenant_id=tenant.id):
            self._db.add(TenantUser(tenant_id=tenant.id, user_id=user_id, role=TenantRole.OWNER))
            self._db.add(
                Subscription(
                    tenant_id=tenant.id,
                    plan_code=PlanCode.FREE,
                    status=SubscriptionStatus.ACTIVE,
                    source=SubscriptionSource.MANUAL_ADMIN,
                    grant_reason="Default free plan on creator workspace creation",
                )
            )
            self._db.add(
                CreatorProfile(
                    tenant_id=tenant.id,
                    display_name=name,
                    niches=[],
                    audience_districts=[],
                    languages=["bn"],
                )
            )
            await record_audit(
                self._db,
                AuditAction.TENANT_CREATED,
                entity_type="tenant",
                entity_id=tenant.id,
                context={"kind": str(TenantKind.CREATOR)},
                tenant_id=tenant.id,
                actor_id=user_id,
            )
            await self._db.flush()
            # WP-M6.2: the creator funnel's first step.
            await ProductEventService(self._db).record(
                ProductEventName.CREATOR_CREATED, tenant_id=tenant.id, user_id=user_id
            )
            if invited_by is not None:
                await ProductEventService(self._db).record(
                    ProductEventName.INVITED_CREATOR_SIGNED_UP,
                    tenant_id=tenant.id,
                    user_id=user_id,
                    props={"shop": str(invited_by)},
                    dedupe_key="once",
                )
            await ProductEventService(self._db).record(
                ProductEventName.NETWORK_ACCESS_REQUESTED,
                tenant_id=tenant.id,
                user_id=user_id,
                props={"kind": "creator"},
                dedupe_key="signup",
            )
        if referrer_handle:
            # WP-M6.3: a link that does not resolve records nothing; sign-up goes on.
            from app.creators.referrals import record_referral

            await record_referral(
                self._db, referrer_handle=referrer_handle, referred_tenant_id=tenant.id
            )
        return tenant

    # -------------------------------------------------------------- profile ---

    async def profile(self, tenant_id: uuid.UUID) -> CreatorProfile:
        row = await self._db.scalar(
            sa.select(CreatorProfile).where(CreatorProfile.tenant_id == tenant_id)
        )
        if row is None:
            raise NotFoundError("Creator profile not found")
        return row

    async def update_profile(self, tenant_id: uuid.UUID, changes: dict[str, Any]) -> CreatorProfile:
        row = await self.profile(tenant_id)
        if "handle" in changes and changes["handle"] is not None:
            await self._set_handle(row, str(changes["handle"]))
        if changes.get("display_name") is not None:
            name = " ".join(str(changes["display_name"]).split())
            if not 2 <= len(name) <= 80:
                raise _invalid(
                    "display_name", "length", "Use 2 to 80 characters", "২ থেকে ৮০ অক্ষর লিখুন"
                )
            row.display_name = name
        for field in ("bio_en", "bio_bn"):
            if field in changes:
                value = (changes[field] or "").strip() or None
                if value is not None and len(value) > 500:
                    raise _invalid(
                        field, "length", "Keep it under 500 characters", "৫০০ অক্ষরের মধ্যে লিখুন"
                    )
                setattr(row, field, value)
        if changes.get("niches") is not None:
            row.niches = self._niches(list(changes["niches"]))
        if changes.get("audience_districts") is not None:
            row.audience_districts = self._districts(list(changes["audience_districts"]))
        if changes.get("languages") is not None:
            languages = [str(x) for x in changes["languages"] if str(x) in _LANGUAGES]
            row.languages = sorted(set(languages)) or ["bn"]
        if changes.get("storefront_enabled") is not None:
            row.storefront_enabled = bool(changes["storefront_enabled"])
        if changes.get("leaderboard_opt_in") is not None:
            row.leaderboard_opt_in = bool(changes["leaderboard_opt_in"])
        await self._db.flush()
        await self._maybe_complete(row)
        return row

    async def accept_terms(self, tenant_id: uuid.UUID, version: str) -> CreatorProfile:
        if version != CREATOR_TERMS_VERSION:
            raise _invalid(
                "version",
                "outdated",
                "Those are not the current creator terms",
                "এগুলো ক্রিয়েটরের বর্তমান শর্ত নয়",
            )
        row = await self.profile(tenant_id)
        row.terms_accepted_version = version
        row.terms_accepted_at = utc_now()
        await self._db.flush()
        await self._maybe_complete(row)
        return row

    def _niches(self, values: list[Any]) -> list[str]:
        taxonomy = get_taxonomy()
        slugs = list(dict.fromkeys(str(v) for v in values))
        unknown = [s for s in slugs if not taxonomy.is_listable(s)]
        if unknown:
            raise _invalid(
                "niches", "unknown", "Pick niches from the list", "তালিকা থেকে বিষয় বেছে নিন"
            )
        if not MIN_NICHES <= len(slugs) <= MAX_NICHES:
            raise _invalid(
                "niches",
                "count",
                f"Pick {MIN_NICHES} to {MAX_NICHES} niches",
                f"{MIN_NICHES} থেকে {MAX_NICHES}টি বিষয় বেছে নিন",
            )
        return slugs

    @staticmethod
    def _districts(values: list[Any]) -> list[str]:
        by_lower = {name.lower(): name for name in DISTRICTS}
        picked: list[str] = []
        for value in values:
            name = by_lower.get(str(value).strip().lower())
            if name is None:
                raise _invalid(
                    "audience_districts",
                    "unknown",
                    "Pick districts from the list",
                    "তালিকা থেকে জেলা বেছে নিন",
                )
            if name not in picked:
                picked.append(name)
        if len(picked) > 64:
            raise _invalid("audience_districts", "count", "Too many districts", "অনেক বেশি জেলা")
        return picked

    async def _set_handle(self, row: CreatorProfile, raw: str) -> None:
        handle = normalize_handle(raw)
        if handle == row.handle:
            return
        problem = handle_problem(handle)
        if problem is not None:
            raise _invalid(
                "handle",
                problem,
                "Use 3 to 24 letters, numbers, _ or . (some names are reserved)",
                "৩ থেকে ২৪টি অক্ষর, সংখ্যা, _ বা . ব্যবহার করুন (কিছু নাম সংরক্ষিত)",
            )
        now = utc_now()
        if (
            row.handle is not None
            and row.handle_changed_at is not None
            and now - row.handle_changed_at < timedelta(days=HANDLE_CHANGE_DAYS)
        ):
            raise ConflictError(
                "A handle can change once in 30 days",
                details={"field": "handle", "reason": "too_soon"},
                message_bn="হ্যান্ডেল ৩০ দিনে একবার বদলানো যায়",
            )
        if await self._handle_taken(handle, row.tenant_id):
            raise ConflictError(
                "That handle is taken",
                details={"field": "handle", "reason": "taken"},
                message_bn="এই হ্যান্ডেলটি আগেই নেওয়া হয়েছে",
            )
        old = row.handle
        if old is not None:
            # A system table: the old handle keeps resolving to this creator.
            redirect = await self._db.scalar(
                sa.select(MarketHandleRedirect).where(MarketHandleRedirect.old_handle == old)
            )
            expires = now + timedelta(days=HANDLE_REDIRECT_DAYS)
            if redirect is None:
                self._db.add(
                    MarketHandleRedirect(
                        old_handle=old, tenant_id=row.tenant_id, expires_at=expires
                    )
                )
            else:
                redirect.tenant_id = row.tenant_id
                redirect.expires_at = expires
        # Taking back one's own old handle ends its redirect.
        await self._db.execute(
            sa.delete(MarketHandleRedirect).where(
                MarketHandleRedirect.old_handle == handle,
                MarketHandleRedirect.tenant_id == row.tenant_id,
            )
        )
        row.handle = handle
        # Choosing the first handle is not a change; the 30 days start at one.
        if old is not None:
            row.handle_changed_at = now

    async def handle_state(self, raw: str, tenant_id: uuid.UUID | None) -> str:
        """``free``, ``format``, ``reserved`` or ``taken``, asked while somebody types.
        Nothing is held for them: saving checks again."""
        handle = normalize_handle(raw)
        problem = handle_problem(handle)
        if problem is not None:
            return problem
        return "taken" if await self._handle_taken(handle, tenant_id) else "free"

    async def _handle_taken(self, handle: str, tenant_id: uuid.UUID | None) -> bool:
        with allow_cross_tenant("creator handle: unique across creators"):
            owner = await self._db.scalar(
                sa.select(CreatorProfile.tenant_id).where(CreatorProfile.handle == handle)
            )
        if owner is not None and owner != tenant_id:
            return True
        redirect = await self._db.scalar(
            sa.select(MarketHandleRedirect.tenant_id).where(
                MarketHandleRedirect.old_handle == handle,
                MarketHandleRedirect.expires_at > utc_now(),
            )
        )
        return redirect is not None and redirect != tenant_id

    # ------------------------------------------------------------- channels ---

    async def channels(self, tenant_id: uuid.UUID) -> list[CreatorChannel]:
        return list(
            (
                await self._db.scalars(
                    sa.select(CreatorChannel)
                    .where(CreatorChannel.tenant_id == tenant_id)
                    .order_by(CreatorChannel.created_at)
                )
            ).all()
        )

    async def add_channel(
        self, tenant_id: uuid.UUID, *, platform: str, url: str, followers_declared: int
    ) -> CreatorChannel:
        if platform not in set(ChannelPlatform):
            raise _invalid("platform", "unknown", "Unknown platform", "অজানা প্ল্যাটফর্ম")
        if not 0 <= followers_declared <= 100_000_000:
            raise _invalid(
                "followers_declared", "range", "Enter your follower count", "ফলোয়ার সংখ্যা লিখুন"
            )
        if len(await self.channels(tenant_id)) >= MAX_CHANNELS:
            raise ConflictError(
                "You can add up to 10 channels",
                details={"field": "platform", "reason": "count"},
                message_bn="সর্বোচ্চ ১০টি চ্যানেল যোগ করা যায়",
            )
        cleaned = _channel_url(platform, url)
        exists = await self._db.scalar(
            sa.select(CreatorChannel.id).where(
                CreatorChannel.tenant_id == tenant_id,
                CreatorChannel.platform == platform,
                CreatorChannel.url == cleaned,
            )
        )
        if exists is not None:
            raise ConflictError(
                "This channel is already added",
                details={"field": "url", "reason": "duplicate"},
                message_bn="এই চ্যানেলটি আগেই যোগ করা আছে",
            )
        row = CreatorChannel(
            tenant_id=tenant_id,
            platform=platform,
            url=cleaned,
            followers_declared=followers_declared,
        )
        self._db.add(row)
        await self._db.flush()
        await self._maybe_complete(await self.profile(tenant_id))
        return row

    async def update_channel(
        self, tenant_id: uuid.UUID, channel_id: uuid.UUID, *, followers_declared: int | None
    ) -> CreatorChannel:
        row = await self._channel(tenant_id, channel_id)
        if followers_declared is not None:
            if not 0 <= followers_declared <= 100_000_000:
                raise _invalid(
                    "followers_declared", "range", "Enter your follower count", "ফলোয়ার সংখ্যা লিখুন"
                )
            if followers_declared != row.followers_declared:
                row.followers_declared = followers_declared
                # A new claim is not what support verified.
                row.followers_verified = None
                row.verified_at = None
                row.verified_by = None
        await self._db.flush()
        return row

    async def remove_channel(self, tenant_id: uuid.UUID, channel_id: uuid.UUID) -> None:
        row = await self._channel(tenant_id, channel_id)
        await self._db.delete(row)
        await self._db.flush()

    async def _channel(self, tenant_id: uuid.UUID, channel_id: uuid.UUID) -> CreatorChannel:
        row = await self._db.scalar(
            sa.select(CreatorChannel).where(
                CreatorChannel.id == channel_id, CreatorChannel.tenant_id == tenant_id
            )
        )
        if row is None:
            raise NotFoundError("Channel not found")
        return row

    async def verify_channel(
        self, channel_id: uuid.UUID, *, followers_verified: int, verified_by: str
    ) -> CreatorChannel:
        """Support review (system session): the count they checked by hand."""
        row = await self._db.get(CreatorChannel, channel_id)
        if row is None:
            raise NotFoundError("Channel not found")
        row.followers_verified = max(0, followers_verified)
        row.verified_at = utc_now()
        row.verified_by = verified_by[:120]
        await self._db.flush()
        return row

    # ----------------------------------------------------------- onboarding ---

    async def next_step(self, tenant_id: uuid.UUID) -> OnboardingStepName:
        row = await self.profile(tenant_id)
        return await self._next_step(row)

    async def _next_step(self, row: CreatorProfile) -> OnboardingStepName:
        if not row.handle:
            return OnboardingStepName.HANDLE
        if len(row.niches or []) < MIN_NICHES:
            return OnboardingStepName.NICHES
        if not await self._has_channel(row.tenant_id):
            return OnboardingStepName.CHANNELS
        if not row.audience_districts:
            return OnboardingStepName.DISTRICTS
        if row.terms_accepted_version != CREATOR_TERMS_VERSION:
            return OnboardingStepName.TERMS
        return OnboardingStepName.DONE

    async def _has_channel(self, tenant_id: uuid.UUID) -> bool:
        """A channel typed in by hand, or an account connected by signing in."""
        if await self.channels(tenant_id):
            return True
        from app.social.models import ChannelStatus, SocialChannel

        found = await self._db.scalar(
            sa.select(SocialChannel.id)
            .where(
                SocialChannel.tenant_id == tenant_id,
                SocialChannel.status == ChannelStatus.VERIFIED,
            )
            .limit(1)
        )
        return found is not None

    async def channel_connected(self, tenant_id: uuid.UUID) -> None:
        """An account was connected: it may have been the last thing missing."""
        await self._maybe_complete(await self.profile(tenant_id))

    async def _maybe_complete(self, row: CreatorProfile) -> None:
        if row.onboarding_completed_at is None and (
            await self._next_step(row) is OnboardingStepName.DONE
        ):
            row.onboarding_completed_at = utc_now()
            await self._db.flush()
            await ProductEventService(self._db).record(
                ProductEventName.CREATOR_ONBOARDED, tenant_id=row.tenant_id
            )
