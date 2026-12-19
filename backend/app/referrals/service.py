"""Shop referrals (V4 WP7.4; the reward since the fees program P4).

A shop shares its code; another shop enters it before its first settled creator deal.
When that shop settles a deal of the REFERRAL promotion's minimum, both shops get one deal
at the promotion's lower fee (:mod:`app.referrals.rewards`). A shop may also enter a
creator's ``@handle``: then the shop gets the deal and the creator a visibility boost.

Rules:

*   Off unless ``referrals_enabled`` is on and a REFERRAL promotion is running.
*   A shop is referred once, by an active shop that is not itself, does not share an owner
    with it and was not referred by it.

Ids, codes and states only: no shop name, phone or message is stored or logged.
"""

from __future__ import annotations

import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.audit import AuditAction, record_audit
from app.common.cache import RateLimiter
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.common.phone import normalize_digits
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import AppError, ConflictError, ErrorCode, RateLimitedError, ValidationError
from app.core.logging import get_logger
from app.creators.models import CreatorProfile, MarketReferral
from app.creators.models import ReferralState as CreatorReferralState
from app.db.session import system_session
from app.fees.settled import settled_events
from app.promotions.models import Promotion
from app.referrals.models import Referral, ReferralCode, ReferralCreditState, ReferralState
from app.referrals.rewards import referral_offer
from app.tenants.models import Tenant, TenantStatus, TenantUser
from app.tenants.roles import TenantRole

__all__ = [
    "APPLIES_PER_WINDOW",
    "CODE_LENGTH",
    "Availability",
    "ReferralOverview",
    "ReferralService",
    "ReferredBy",
    "list_referrals",
    "new_code",
    "normalise_code",
]

log = get_logger("app.referrals")

CODE_LENGTH = 8
#: No 0/O, 1/I/L: read aloud or typed from a screenshot without mistakes.
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_RE = re.compile(rf"^[{_ALPHABET}]{{{CODE_LENGTH}}}$")
_SEPARATORS = re.compile(r"[\s\-]+")

#: Per shop. Enough for typos; too few to walk the code space.
APPLIES_PER_WINDOW = 10
APPLY_WINDOW_SECONDS = 3600


def new_code() -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(CODE_LENGTH))


def normalise_code(raw: str | None) -> str:
    """Upper case, Bangla digits to ASCII, spaces and dashes dropped."""
    text = _SEPARATORS.sub("", normalize_digits(raw or "")).upper()
    if not _CODE_RE.match(text):
        raise ValidationError(
            "That is not a referral code",
            message_bn="এটি সঠিক রেফারেল কোড নয়",
            details={"code": "REFERRAL_CODE_INVALID"},
        )
    return text


@dataclass(frozen=True, slots=True)
class Availability:
    available: bool
    #: ``FEATURE_OFF`` or ``NO_OFFER`` (no referral promotion is running).
    reason: str | None = None
    offer: Promotion | None = None


@dataclass(frozen=True, slots=True)
class ReferredBy:
    """The referral that names this shop, as this shop may see it."""

    referral_id: uuid.UUID
    code: str
    state: str
    credit_state: str
    applied_at: datetime
    rewarded_at: datetime | None


@dataclass(frozen=True, slots=True)
class ReferralOverview:
    code: str | None
    referred_by: ReferredBy | None
    referrals: list[Referral]


def _referred_by(row: Referral, code: str) -> ReferredBy:
    return ReferredBy(
        referral_id=row.id,
        code=code,
        state=row.state,
        credit_state=row.referred_credit_state,
        applied_at=row.created_at,
        rewarded_at=row.rewarded_at,
    )


def _by_creator_view(row: MarketReferral, code: str) -> ReferredBy:
    given = row.state == CreatorReferralState.REWARDED
    return ReferredBy(
        referral_id=row.id,
        code=code,
        state=row.state,
        credit_state=str(ReferralCreditState.GRANTED if given else ReferralCreditState.PENDING),
        applied_at=row.created_at,
        rewarded_at=row.rewarded_at,
    )


def _refused(message: str, message_bn: str, code: str, *, conflict: bool = False) -> AppError:
    error = ConflictError if conflict else ValidationError
    return error(message, message_bn=message_bn, details={"code": code})


def _already_applied() -> AppError:
    return _refused(
        "This shop already joined with a referral code",
        "এই দোকান আগেই একটি রেফারেল কোড ব্যবহার করেছে",
        "REFERRAL_ALREADY_APPLIED",
        conflict=True,
    )


def _too_late() -> AppError:
    return _refused(
        "A code can only be used before the first completed creator deal",
        "প্রথম ক্রিয়েটর ডিল শেষ হওয়ার আগেই শুধু কোড ব্যবহার করা যায়",
        "REFERRAL_AFTER_FIRST_DEAL",
        conflict=True,
    )


async def _has_settled(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    start = datetime(2000, 1, 1, tzinfo=UTC)
    return bool(await settled_events(db, start, utc_now(), shops=[tenant_id]))


async def _shop_active(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    tenant = await db.get(Tenant, tenant_id)
    return tenant is not None and tenant.status == str(TenantStatus.ACTIVE)


class ReferralService:
    """The shop's side, in the request's tenant-scoped session.

    The shop's own code and its own referrals are ordinary tenant reads.
    Applying a code and reading who referred this shop cross shops, so those
    run in a system session in which every query names its tenant.
    """

    def __init__(
        self,
        db: AsyncSession,
        *,
        settings: Settings,
        flags: FeatureFlagService | None = None,
        limiter: RateLimiter | None = None,
    ) -> None:
        self._db = db
        self._settings = settings
        self._flags = flags or FeatureFlagService(db)
        self._limiter = limiter

    async def availability(self, tenant_id: uuid.UUID) -> Availability:
        if not await self._flags.is_enabled(FlagKey.REFERRALS_ENABLED, tenant_id=tenant_id):
            return Availability(False, "FEATURE_OFF")
        offer = await referral_offer(self._db, utc_now())
        return Availability(True, offer=offer) if offer else Availability(False, "NO_OFFER")

    async def _require_available(self, tenant_id: uuid.UUID) -> None:
        availability = await self.availability(tenant_id)
        if not availability.available:
            raise AppError(
                "Referrals are not available",
                code=ErrorCode.FEATURE_DISABLED,
                message_bn="এখন রেফারেল চালু নেই",
                details={"code": "REFERRALS_UNAVAILABLE", "reason": availability.reason},
            )

    async def _own_code(self, tenant_id: uuid.UUID) -> ReferralCode | None:
        return await self._db.scalar(
            sa.select(ReferralCode).where(ReferralCode.tenant_id == tenant_id)
        )

    async def ensure_code(
        self,
        *,
        tenant_id: uuid.UUID,
        actor_id: uuid.UUID | None,
    ) -> tuple[ReferralCode, bool]:
        """The shop's code, made on first use. Returns ``(row, created)``."""
        await self._require_available(tenant_id)
        existing = await self._own_code(tenant_id)
        if existing is not None:
            return existing, False
        for _ in range(5):
            row = ReferralCode(tenant_id=tenant_id, code=new_code(), created_by_user_id=actor_id)
            try:
                async with self._db.begin_nested():
                    self._db.add(row)
                    await self._db.flush()
            except IntegrityError:
                # This shop's other request won, or (rarely) the code is taken.
                existing = await self._own_code(tenant_id)
                if existing is not None:
                    return existing, False
                continue
            return row, True
        raise ConflictError(
            "Could not make a referral code",
            message_bn="রেফারেল কোড তৈরি করা যায়নি, আবার চেষ্টা করুন",
            retryable=True,
            details={"code": "REFERRAL_CODE_RETRY"},
        )

    async def overview(self, tenant_id: uuid.UUID) -> ReferralOverview:
        code = await self._own_code(tenant_id)
        referrals = list(
            (
                await self._db.scalars(
                    sa.select(Referral)
                    .where(Referral.tenant_id == tenant_id)
                    .order_by(Referral.created_at.desc())
                    .limit(100)
                )
            ).all()
        )
        return ReferralOverview(
            code=code.code if code is not None else None,
            referred_by=await self._referred_by(tenant_id),
            referrals=referrals,
        )

    async def _referred_by(self, tenant_id: uuid.UUID) -> ReferredBy | None:
        async with system_session("referrals: the referral naming this shop") as db:
            row = await db.scalar(
                sa.select(Referral).where(Referral.referred_tenant_id == tenant_id)
            )
            if row is None:
                by_creator = await db.scalar(
                    sa.select(MarketReferral).where(MarketReferral.referred_tenant_id == tenant_id)
                )
                if by_creator is None:
                    return None
                handle = await db.scalar(
                    sa.select(CreatorProfile.handle).where(
                        CreatorProfile.tenant_id == by_creator.tenant_id
                    )
                )
                return _by_creator_view(by_creator, f"@{handle or ''}")
            code = await db.scalar(
                sa.select(ReferralCode.code).where(
                    ReferralCode.id == row.referral_code_id,
                    ReferralCode.tenant_id == row.tenant_id,
                )
            )
            return _referred_by(row, code or "")

    async def apply(
        self,
        *,
        tenant_id: uuid.UUID,
        actor_id: uuid.UUID | None,
        raw_code: str,
    ) -> tuple[ReferredBy, bool]:
        """Join with another shop's code. Returns ``(referral, created)``.

        The same code sent again returns the first answer (200); every refusal
        is a stable code in ``details.code``.
        """
        await self._require_available(tenant_id)
        handle = raw_code.strip()
        code = "" if handle.startswith("@") else normalise_code(raw_code)
        limited = await (self._limiter or RateLimiter()).hit(
            "referral-apply",
            str(tenant_id),
            limit=APPLIES_PER_WINDOW,
            window_seconds=APPLY_WINDOW_SECONDS,
        )
        if not limited.allowed:
            raise RateLimitedError(retry_after_seconds=limited.retry_after_seconds)

        async with system_session("referrals: apply a code across two shops") as db:
            if not code:
                return await self._by_creator(db, tenant_id, actor_id, handle)
            if await db.scalar(
                sa.select(MarketReferral.id).where(MarketReferral.referred_tenant_id == tenant_id)
            ):
                raise _already_applied()
            owner = await db.scalar(sa.select(ReferralCode).where(ReferralCode.code == code))
            existing = await db.scalar(
                sa.select(Referral).where(Referral.referred_tenant_id == tenant_id)
            )
            if existing is not None:
                if owner is not None and existing.referral_code_id == owner.id:
                    return _referred_by(existing, code), False
                raise _already_applied()
            if owner is None or not await _shop_active(db, owner.tenant_id):
                raise _refused(
                    "No shop has this referral code",
                    "এই রেফারেল কোড কোনো দোকানের নয়",
                    "REFERRAL_CODE_UNKNOWN",
                )
            if owner.tenant_id == tenant_id:
                raise _refused(
                    "This is your own shop's code",
                    "এটি আপনার নিজের দোকানের কোড",
                    "REFERRAL_OWN_SHOP",
                )
            if await self._share_an_owner(db, owner.tenant_id, tenant_id):
                raise _refused(
                    "Both shops have the same owner",
                    "দুই দোকানের মালিক একই",
                    "REFERRAL_SAME_OWNER",
                )
            cycle = await db.scalar(
                sa.select(Referral.id).where(
                    Referral.tenant_id == tenant_id,
                    Referral.referred_tenant_id == owner.tenant_id,
                )
            )
            if cycle is not None:
                raise _refused(
                    "That shop joined with your code",
                    "ওই দোকান আপনার কোড দিয়ে যোগ দিয়েছে",
                    "REFERRAL_CYCLE",
                )
            if await _has_settled(db, tenant_id):
                raise _too_late()

            row = Referral(
                tenant_id=owner.tenant_id,
                referral_code_id=owner.id,
                referred_tenant_id=tenant_id,
                applied_by_user_id=actor_id,
                state=str(ReferralState.PENDING),
                referred_credit_state=str(ReferralCreditState.PENDING),
                referrer_credit_state=str(ReferralCreditState.PENDING),
            )
            try:
                async with db.begin_nested():
                    db.add(row)
                    await db.flush()
            except IntegrityError:
                # The same shop's other request got there first.
                raced = await db.scalar(
                    sa.select(Referral).where(Referral.referred_tenant_id == tenant_id)
                )
                if raced is not None and raced.referral_code_id == owner.id:
                    return _referred_by(raced, code), False
                raise _already_applied() from None
            await record_audit(
                db,
                AuditAction.REFERRAL_APPLIED,
                entity_type="referral",
                entity_id=row.id,
                context={
                    "referral_code_id": str(owner.id),
                    "referrer_tenant_id": str(owner.tenant_id),
                },
                tenant_id=tenant_id,
                actor_id=actor_id,
            )
            log.info(
                "referral applied",
                extra={"referral_id": str(row.id), "tenant_id": str(tenant_id)},
            )
            return _referred_by(row, code), True

    async def _by_creator(
        self, db: AsyncSession, tenant_id: uuid.UUID, actor_id: uuid.UUID | None, handle: str
    ) -> tuple[ReferredBy, bool]:
        """The shop was invited by a creator: the same row a creator's own link makes."""
        from app.creators.referrals import record_referral

        known = await db.scalar(
            sa.select(MarketReferral).where(MarketReferral.referred_tenant_id == tenant_id)
        )
        if known is None:
            if await db.scalar(
                sa.select(Referral.id).where(Referral.referred_tenant_id == tenant_id)
            ):
                raise _already_applied()
            if await _has_settled(db, tenant_id):
                raise _too_late()
        row = known or await record_referral(
            db, referrer_handle=handle, referred_tenant_id=tenant_id
        )
        if row is None:
            raise _refused(
                "No creator has this name", "এই নামে কোনো ক্রিয়েটর নেই", "REFERRAL_CODE_UNKNOWN"
            )
        if known is None:
            await record_audit(
                db,
                AuditAction.REFERRAL_APPLIED,
                entity_type="market_referral",
                entity_id=row.id,
                context={"referrer_tenant_id": str(row.tenant_id)},
                tenant_id=tenant_id,
                actor_id=actor_id,
            )
        return _by_creator_view(row, handle), known is None

    @staticmethod
    async def _share_an_owner(db: AsyncSession, first: uuid.UUID, second: uuid.UUID) -> bool:
        owners = sa.select(TenantUser.user_id).where(
            TenantUser.tenant_id == first, TenantUser.role == str(TenantRole.OWNER)
        )
        shared = await db.scalar(
            sa.select(TenantUser.id)
            .where(
                TenantUser.tenant_id == second,
                TenantUser.role == str(TenantRole.OWNER),
                TenantUser.user_id.in_(owners),
            )
            .limit(1)
        )
        return shared is not None


async def list_referrals(
    db: AsyncSession,
    *,
    state: ReferralState | None = None,
    referrer_credit_state: ReferralCreditState | None = None,
    tenant_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[Referral]:
    """The admin console's view (an unscoped session): newest first."""
    stmt = sa.select(Referral)
    if state is not None:
        stmt = stmt.where(Referral.state == str(state))
    if referrer_credit_state is not None:
        stmt = stmt.where(Referral.referrer_credit_state == str(referrer_credit_state))
    if tenant_id is not None:
        stmt = stmt.where(
            sa.or_(Referral.tenant_id == tenant_id, Referral.referred_tenant_id == tenant_id)
        )
    return list((await db.scalars(stmt.order_by(Referral.created_at.desc()).limit(limit))).all())
