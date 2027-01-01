"""Contracts between a seller's listing and a creator (WP-M2.1, spec §3.2, §3.3).

How a contract starts:

* ``OPEN`` listing: the creator **takes** it.
* ``APPROVAL`` listing: the creator **applies**; the seller approves or
  declines, or the listing's auto-approve rule approves at once (creators of
  level 2 and up, §3.12).
* ``INVITE``: the seller invites a creator (optionally with private terms);
  the creator accepts.
* ``CUSTOM_OFFER``: an offer in the deal chat is accepted (``app.market.threads``).

Every start runs the same checks, under a row lock on the listing so two takes
cannot both pass the capacity check: the listing is ACTIVE and its seller is not
overdue (``MARKET_LISTING_NOT_ACTIVE``), the two workspaces do not share an
owner (``MARKET_SELF_DEAL``, decision M16), the creator is eligible
(``MARKET_NOT_ELIGIBLE``), no ACTIVE/PAUSED contract exists for the pair
(``MARKET_CONTRACT_EXISTS``), ``max_creators`` has room (``MARKET_DEAL_FULL``)
and the seller's plan allows another contract (``market_active_contracts``).
The contract freezes the terms it started under; a new listing version reaches
it at once when it is no worse for the creator, otherwise after the creator
accepts or ``MARKET_TERMS_NOTICE_DAYS`` pass (§3.3).

Each change enqueues ``market.contract.changed`` (notifications for the other
party, projections, public webhooks for the seller).
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import ensure_utc, utc_now
from app.core.config import Settings
from app.core.errors import (
    AppError,
    ConflictError,
    EntitlementRequiredError,
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.creators.models import CreatorChannel, CreatorProfile
from app.creators.service import CREATOR_TERMS_VERSION
from app.db.tenancy import allow_cross_tenant
from app.entitlements.catalog import Entitlement
from app.entitlements.service import EntitlementService
from app.fees import rates as fee_rates
from app.fees.quote import DealType
from app.market.deal_models import (
    ApplicationState,
    ContractSource,
    ContractStatus,
    InviteState,
    MarketApplication,
    MarketContract,
    MarketContractPost,
    MarketInvite,
    MarketMessage,
    MarketPromoCode,
    MarketThread,
    MarketTrackingLink,
    MessageKind,
    Party,
    TermsOrigin,
)
from app.market.links import (
    MAX_LINKS_PER_CONTRACT,
    issue_link,
    issue_promo,
    normalize_promo_code,
    promo_code_problem,
    promo_taken,
)
from app.market.listing_extras import is_requirement_rule, requirement_checks, unmet
from app.market.masking import masked_note
from app.market.models import ListingStatus, MarketListing, MarketListingTerms
from app.market.terms import (
    TermsAssessment,
    TermsChange,
    TermsV1,
    assess,
    check_bounds,
    with_commission_of,
)
from app.promotions.engine import Deal, Promotions

__all__ = [
    "AUTO_APPROVE_MIN_LEVEL",
    "INVITE_DAYS",
    "MAX_POSTS_PER_CONTRACT",
    "ContractService",
    "SellerOverdueCheck",
    "contract_event",
    "eligibility_problem",
    "seller_overdue",
    "set_overdue_check",
    "terms_at",
]

#: §3.12: auto-approve is a level-2 ("Rising") privilege.
AUTO_APPROVE_MIN_LEVEL = 2
INVITE_DAYS = 14
MAX_POSTS_PER_CONTRACT = 50
_OPEN_STATES = (ContractStatus.ACTIVE, ContractStatus.PAUSED)

#: ``(session, seller tenant id) -> the seller has an overdue DIRECT statement``.
#: Statements arrive in WP-M4.2, which installs the real check.
SellerOverdueCheck = Callable[[AsyncSession, uuid.UUID], Awaitable[bool]]
_overdue_check: SellerOverdueCheck | None = None


def set_overdue_check(check: SellerOverdueCheck | None) -> SellerOverdueCheck | None:
    global _overdue_check
    previous = _overdue_check
    _overdue_check = check
    return previous


async def seller_overdue(db: AsyncSession, seller_tenant_id: uuid.UUID) -> bool:
    """Whether the seller has an overdue DIRECT statement (discovery demotes its deals)."""
    check = _overdue_check
    return bool(check is not None and await check(db, seller_tenant_id))


def _conflict(code: ErrorCode, reason: str, **details: Any) -> AppError:
    return AppError(code=code, details={"reason": reason, **details})


def _reason(raw: str | None, *, required: bool) -> str | None:
    text = " ".join((raw or "").split())[:200] or None
    if required and text is None:
        raise ValidationError(
            "Give a reason",
            details={"field": "reason", "reason": "required"},
            message_bn="একটি কারণ লিখুন",
        )
    return text


def eligibility_problem(terms: TermsV1, profile: CreatorProfile) -> str | None:
    if profile.level < terms.eligibility.min_level:
        return "min_level"
    districts = terms.eligibility.districts
    if districts and not set(districts) & set(profile.audience_districts or []):
        return "districts"
    return None


@dataclass(frozen=True, slots=True)
class ContractTermsPlan:
    """What new listing terms do to one contract (QA-04)."""

    contract: MarketContract
    assessment: TermsAssessment
    #: When the new terms count; ``None`` = at once.
    effective_at: datetime | None
    #: The creator is told: terms that differ from what they last heard.
    news: bool


@dataclass(frozen=True, slots=True)
class TermsPlan:
    """What new listing terms do to everybody (QA-04).

    :meth:`ContractService.plan_terms` makes it. The seller's preview shows it
    and :meth:`ContractService.propagate_terms` applies it, so the two cannot
    disagree.
    """

    #: Against the terms creators have now; against the listing's own when
    #: nobody promotes the deal yet.
    assessment: TermsAssessment
    notice_days: int
    contracts: tuple[ContractTermsPlan, ...]
    #: Contracts with their own negotiated terms, which a listing edit never touches.
    private: int
    same: bool = False

    @property
    def effective_at(self) -> datetime | None:
        """The latest moment a waiting contract changes; ``None`` = all at once."""
        return max((p.effective_at for p in self.contracts if p.effective_at), default=None)

    def as_dict(self) -> dict[str, Any]:
        waiting = [p for p in self.contracts if p.effective_at is not None]
        return {
            "change": str(self.assessment.change),
            "worse": list(self.assessment.worse),
            "better": list(self.assessment.better),
            "same": self.same,
            "notice_days": self.notice_days,
            "effective_at": self.effective_at,
            "creators_now": len(self.contracts) - len(waiting),
            "creators_waiting": len(waiting),
            "creators_private": self.private,
        }


def _worst(assessments: Sequence[TermsAssessment]) -> TermsAssessment:
    """One answer for several creators: a reduction for anybody is a reduction."""
    worse = tuple(dict.fromkeys(part for a in assessments for part in a.worse))
    better = tuple(dict.fromkeys(part for a in assessments for part in a.better))
    if worse:
        return TermsAssessment(TermsChange.REDUCTION, worse, better)
    return TermsAssessment(
        TermsChange.IMPROVEMENT if better else TermsChange.NEUTRAL, worse, better
    )


def terms_at(contract: MarketContract, at: datetime) -> tuple[int, dict[str, Any]]:
    """The terms version and snapshot a contract carries at ``at`` (§3.3).

    A pending reduction counts from its effective moment; attribution (M3)
    calls this with the attribution time.
    """
    if (
        contract.pending_terms_snapshot is not None
        and contract.pending_effective_at is not None
        and at >= contract.pending_effective_at
    ):
        return contract.pending_terms_version or 0, contract.pending_terms_snapshot
    return contract.terms_version, contract.terms_snapshot


async def contract_event(
    db: AsyncSession,
    event: str,
    *,
    seller_tenant_id: uuid.UUID,
    actor: Party | str,
    listing_id: uuid.UUID,
    **ids: uuid.UUID | str | None,
) -> None:
    """``market.contract.changed`` for the seller's outbox (webhooks are the seller's)."""
    payload: dict[str, Any] = {
        "event": event,
        "actor": str(actor),
        "listing_id": str(listing_id),
    }
    payload.update({key: str(value) for key, value in ids.items() if value is not None})
    await enqueue(db, OutboxTopic.MARKET_CONTRACT_CHANGED, payload, tenant_id=seller_tenant_id)


class ContractService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    # ---------------------------------------------------------------- reads ---

    async def listing(self, listing_id: uuid.UUID, *, lock: bool = False) -> MarketListing:
        """Any seller's listing (a creator acts on deals of other workspaces)."""
        stmt = sa.select(MarketListing).where(MarketListing.id == listing_id)
        if lock:
            stmt = stmt.with_for_update()
        with allow_cross_tenant("market deal: the listing a contract is about"):
            listing = await self._db.scalar(stmt)
        if listing is None:
            raise NotFoundError("Deal not found")
        return listing

    async def listing_terms(self, listing: MarketListing) -> TermsV1 | None:
        if listing.current_terms_version <= 0:
            return None
        with allow_cross_tenant("market deal: the listing's current terms"):
            row = await self._db.scalar(
                sa.select(MarketListingTerms).where(
                    MarketListingTerms.listing_id == listing.id,
                    MarketListingTerms.version == listing.current_terms_version,
                )
            )
        return TermsV1.model_validate(row.terms) if row is not None else None

    async def profile(self, creator_tenant_id: uuid.UUID) -> CreatorProfile | None:
        with allow_cross_tenant("market deal: the creator's public profile"):
            return await self._db.scalar(
                sa.select(CreatorProfile).where(CreatorProfile.tenant_id == creator_tenant_id)
            )

    async def creator_by_handle(self, handle: str) -> CreatorProfile:
        from app.creators.handles import normalize_handle

        with allow_cross_tenant("market invite: find a creator by handle"):
            profile = await self._db.scalar(
                sa.select(CreatorProfile).where(CreatorProfile.handle == normalize_handle(handle))
            )
        if profile is None or profile.onboarding_completed_at is None:
            raise NotFoundError("Creator not found")
        return profile

    async def get(self, contract_id: uuid.UUID) -> MarketContract:
        contract = await self._db.get(MarketContract, contract_id)
        if contract is None:
            raise NotFoundError("Contract not found")
        await self.promote_due(contract)
        return contract

    async def contracts(
        self,
        *,
        status: str | None = None,
        listing_id: uuid.UUID | None = None,
        creator_tenant_id: uuid.UUID | None = None,
    ) -> list[MarketContract]:
        """The active workspace's contracts (the party guard filters to its side)."""
        stmt = sa.select(MarketContract)
        if status:
            stmt = stmt.where(MarketContract.status == status)
        if listing_id is not None:
            stmt = stmt.where(MarketContract.listing_id == listing_id)
        if creator_tenant_id is not None:
            stmt = stmt.where(MarketContract.creator_tenant_id == creator_tenant_id)
        rows = list(
            (
                await self._db.scalars(stmt.order_by(MarketContract.started_at.desc()).limit(200))
            ).all()
        )
        for row in rows:
            await self.promote_due(row)
        return rows

    async def promote_due(self, contract: MarketContract) -> None:
        """Move a pending reduction into place once its notice period passed."""
        if (
            contract.pending_terms_snapshot is None
            or contract.pending_effective_at is None
            or utc_now() < contract.pending_effective_at
        ):
            return
        contract.terms_version = contract.pending_terms_version or 0
        contract.terms_snapshot = contract.pending_terms_snapshot
        contract.pending_terms_version = None
        contract.pending_terms_snapshot = None
        contract.pending_effective_at = None
        contract.version += 1
        await self._db.flush()

    async def links(self, contract_id: uuid.UUID) -> list[MarketTrackingLink]:
        return (await self.links_of([contract_id])).get(contract_id, [])

    async def links_of(
        self, contract_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, list[MarketTrackingLink]]:
        """Tracking links per contract, oldest first, in one round trip."""
        out: dict[uuid.UUID, list[MarketTrackingLink]] = {}
        if not contract_ids:
            return out
        rows = await self._db.scalars(
            sa.select(MarketTrackingLink)
            .where(MarketTrackingLink.contract_id.in_(contract_ids))
            .order_by(MarketTrackingLink.created_at)
        )
        for link in rows.all():
            if link.contract_id is not None:
                out.setdefault(link.contract_id, []).append(link)
        return out

    async def promo_code(self, contract_id: uuid.UUID) -> MarketPromoCode | None:
        return (await self.promo_codes_of([contract_id])).get(contract_id)

    async def promo_codes_of(
        self, contract_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, MarketPromoCode]:
        """The promo code of each contract, in one round trip."""
        if not contract_ids:
            return {}
        rows = await self._db.scalars(
            sa.select(MarketPromoCode).where(MarketPromoCode.contract_id.in_(contract_ids))
        )
        return {code.contract_id: code for code in rows.all() if code.contract_id is not None}

    async def posts(self, contract_id: uuid.UUID) -> list[MarketContractPost]:
        return list(
            (
                await self._db.scalars(
                    sa.select(MarketContractPost)
                    .where(MarketContractPost.contract_id == contract_id)
                    .order_by(MarketContractPost.posted_at.desc())
                )
            ).all()
        )

    # --------------------------------------------------------------- checks ---

    async def require_open(self, listing: MarketListing) -> None:
        if listing.status != ListingStatus.ACTIVE:
            raise _conflict(
                ErrorCode.MARKET_LISTING_NOT_ACTIVE, "listing_" + listing.status.lower()
            )
        check = _overdue_check
        if check is not None and await check(self._db, listing.tenant_id):
            raise _conflict(ErrorCode.MARKET_LISTING_NOT_ACTIVE, "seller_overdue")

    async def require_not_self(
        self, seller_tenant_id: uuid.UUID, creator_tenant_id: uuid.UUID
    ) -> None:
        from app.referrals.service import ReferralService

        with allow_cross_tenant("market self-deal check: do two workspaces share an owner"):
            shared = await ReferralService._share_an_owner(
                self._db, seller_tenant_id, creator_tenant_id
            )
        if shared:
            raise AppError(code=ErrorCode.MARKET_SELF_DEAL, details={"reason": "SELF_DEAL"})

    async def requirement_checks(
        self, listing: MarketListing, profile: CreatorProfile | None
    ) -> list[dict[str, Any]]:
        """Listings B3: the listing's creator requirements against this creator."""
        if profile is None or not is_requirement_rule(listing.auto_approve):
            return []
        with allow_cross_tenant("market deals: a creator's channels against a deal's needs"):
            rows = (
                await self._db.execute(
                    sa.select(
                        CreatorChannel.platform,
                        CreatorChannel.followers_declared,
                        CreatorChannel.followers_verified,
                    ).where(CreatorChannel.tenant_id == profile.tenant_id)
                )
            ).all()
        channels = [(str(p), int(v if v is not None else d or 0)) for p, d, v in rows]
        return requirement_checks(
            listing.auto_approve,
            niches=list(profile.niches or []),
            level=profile.level,
            channels=channels,
        )

    async def require_ready(self, creator_tenant_id: uuid.UUID) -> CreatorProfile:
        profile = await self.profile(creator_tenant_id)
        if (
            profile is None
            or profile.onboarding_completed_at is None
            or profile.terms_accepted_version != CREATOR_TERMS_VERSION
        ):
            raise ConflictError(
                "Finish your creator profile first",
                details={"reason": "onboarding"},
                message_bn="আগে আপনার ক্রিয়েটর প্রোফাইল শেষ করুন",
            )
        return profile

    async def _live_terms(self, listing: MarketListing) -> TermsV1:
        terms = await self.listing_terms(listing)
        if terms is None:
            raise _conflict(ErrorCode.MARKET_LISTING_NOT_ACTIVE, "no_terms")
        now = utc_now()
        if (terms.valid_from and now < terms.valid_from) or (
            terms.valid_until and now >= terms.valid_until
        ):
            raise _conflict(ErrorCode.MARKET_LISTING_NOT_ACTIVE, "terms_window")
        return terms

    async def _require_no_contract(
        self, listing_id: uuid.UUID, creator_tenant_id: uuid.UUID
    ) -> None:
        existing = await self._db.scalar(
            sa.select(MarketContract.id).where(
                MarketContract.listing_id == listing_id,
                MarketContract.creator_tenant_id == creator_tenant_id,
                MarketContract.status.in_(_OPEN_STATES),
            )
        )
        if existing is not None:
            raise _conflict(
                ErrorCode.MARKET_CONTRACT_EXISTS, "contract_exists", contract_id=str(existing)
            )

    async def _require_capacity(self, listing: MarketListing) -> None:
        if listing.max_creators is None:
            return
        with allow_cross_tenant("market capacity: every creator's contract on one listing"):
            active = int(
                await self._db.scalar(
                    sa.select(sa.func.count())
                    .select_from(MarketContract)
                    .where(
                        MarketContract.listing_id == listing.id,
                        MarketContract.status == ContractStatus.ACTIVE,
                    )
                )
                or 0
            )
        if active >= listing.max_creators:
            raise _conflict(ErrorCode.MARKET_DEAL_FULL, "capacity", limit=listing.max_creators)

    async def full_listings(self, listings: Sequence[MarketListing]) -> set[uuid.UUID]:
        """The deals at ``max_creators`` now, in one read (:meth:`_require_capacity`)."""
        limits = {row.id: row.max_creators for row in listings if row.max_creators is not None}
        if not limits:
            return set()
        with allow_cross_tenant("market invites: which deals are full"):
            rows = await self._db.execute(
                sa.select(MarketContract.listing_id, sa.func.count())
                .where(
                    MarketContract.listing_id.in_(limits),
                    MarketContract.status == ContractStatus.ACTIVE,
                )
                .group_by(MarketContract.listing_id)
            )
            return {deal for deal, active in rows.tuples().all() if active >= limits[deal]}

    async def _require_plan_room(self, seller_tenant_id: uuid.UUID, actor: Party) -> None:
        with allow_cross_tenant("market contracts: the seller's plan allowance"):
            count = int(
                await self._db.scalar(
                    sa.select(sa.func.count())
                    .select_from(MarketContract)
                    .where(
                        MarketContract.seller_tenant_id == seller_tenant_id,
                        MarketContract.status.in_(_OPEN_STATES),
                    )
                )
                or 0
            )
            try:
                await EntitlementService(self._db, settings=self._settings).require_within_limit(
                    seller_tenant_id, Entitlement.MARKET_ACTIVE_CONTRACTS, current_count=count
                )
            except EntitlementRequiredError:
                if actor is Party.SELLER:
                    raise
                # The seller's plan is the seller's business: the creator sees a full deal.
                raise _conflict(ErrorCode.MARKET_DEAL_FULL, "seller_plan") from None

    # ---------------------------------------------------------------- start ---

    async def start(
        self,
        listing: MarketListing,
        creator_tenant_id: uuid.UUID,
        *,
        source: ContractSource,
        terms: TermsV1,
        terms_version: int,
        origin: TermsOrigin,
        actor: Party,
    ) -> MarketContract:
        """Open a contract. The caller holds the listing lock (``listing(lock=True)``)."""
        await self.require_open(listing)
        await self.require_not_self(listing.tenant_id, creator_tenant_id)
        await self._require_no_contract(listing.id, creator_tenant_id)
        await self._require_capacity(listing)
        await self._require_plan_room(listing.tenant_id, actor)
        rates = await fee_rates.current(self._db, listing.tenant_id)
        contract = MarketContract(
            pricing_version_id=rates.version_id,
            seller_fee_bps=rates.seller_fee_bps,
            seller_plan_code=rates.plan_code,
            creator_fee_bps=rates.creator_fee_bps,
            seller_tenant_id=listing.tenant_id,
            creator_tenant_id=creator_tenant_id,
            listing_id=listing.id,
            terms_version=terms_version,
            terms_snapshot=terms.dump(),
            terms_origin=str(origin),
            source=str(source),
            status=ContractStatus.ACTIVE,
            started_at=utc_now(),
            version=1,
        )
        self._db.add(contract)
        await self._db.flush()
        # A sponsored post or a hire already had its one offer, on its own price.
        if source not in (ContractSource.SPONSORED, ContractSource.HIRE):
            await self.reserve_promotion(contract)
        profile = await self.profile(creator_tenant_id)
        await self._issue_link(contract)
        await self._issue_promo(contract, profile.handle if profile else None)
        thread = await self._db.scalar(
            sa.select(MarketThread).where(
                MarketThread.listing_id == listing.id,
                MarketThread.creator_tenant_id == creator_tenant_id,
            )
        )
        if thread is not None:
            thread.contract_id = contract.id
            await self.system_message(thread, "CONTRACT_STARTED")
        await contract_event(
            self._db,
            "STARTED",
            seller_tenant_id=listing.tenant_id,
            actor=actor,
            listing_id=listing.id,
            contract_id=contract.id,
            creator_tenant_id=creator_tenant_id,
        )
        return contract

    async def reserve_promotion(
        self, contract: MarketContract, *, besides: uuid.UUID | None = None
    ) -> None:
        """The seller's best offer, set aside up to its cap: each delivered order uses a
        part of it (``CommissionService._earn``) until it is gone or the offer ends."""
        await Promotions(self._db, self._settings).reserve(
            contract.seller_tenant_id,
            Deal(
                DealType.COMMISSION,
                None,
                creator_tenant_id=contract.creator_tenant_id,
                id=contract.id,
                besides=besides,
            ),
            bps=contract.seller_fee_bps or 0,
        )

    async def system_message(self, thread: MarketThread, code: str) -> MarketMessage:
        message = MarketMessage(
            seller_tenant_id=thread.seller_tenant_id,
            creator_tenant_id=thread.creator_tenant_id,
            thread_id=thread.id,
            kind=MessageKind.SYSTEM,
            body=code,
            body_masked=False,
            attachments=[],
        )
        self._db.add(message)
        thread.last_message_at = utc_now()
        await self._db.flush()
        return message

    async def _issue_link(
        self, contract: MarketContract, *, channel_tag: str | None = None
    ) -> MarketTrackingLink:
        return await issue_link(
            self._db,
            seller_tenant_id=contract.seller_tenant_id,
            creator_tenant_id=contract.creator_tenant_id,
            contract_id=contract.id,
            channel_tag=channel_tag,
        )

    async def _issue_promo(self, contract: MarketContract, handle: str | None) -> MarketPromoCode:
        return await issue_promo(
            self._db,
            seller_tenant_id=contract.seller_tenant_id,
            creator_tenant_id=contract.creator_tenant_id,
            handle=handle,
            contract_id=contract.id,
        )

    # -------------------------------------------------------- creator: take ---

    async def take(self, creator_tenant_id: uuid.UUID, listing_id: uuid.UUID) -> MarketContract:
        listing = await self.listing(listing_id, lock=True)
        await self.require_open(listing)
        if listing.deal_mode != "OPEN":
            raise ConflictError(
                "This deal needs an application",
                details={"reason": "approval_required"},
                message_bn="এই ডিলে আবেদন করতে হয়",
            )
        profile = await self.require_ready(creator_tenant_id)
        terms = await self._live_terms(listing)
        problem = eligibility_problem(terms, profile)
        if problem:
            raise _conflict(ErrorCode.MARKET_NOT_ELIGIBLE, problem)
        missing = unmet(await self.requirement_checks(listing, profile))
        if missing:
            # B3: an OPEN deal is taken only by a creator who matches.
            raise _conflict(ErrorCode.MARKET_NOT_ELIGIBLE, "requirements", unmet=missing)
        return await self.start(
            listing,
            creator_tenant_id,
            source=ContractSource.OPEN_TAKE,
            terms=terms,
            terms_version=listing.current_terms_version,
            origin=TermsOrigin.LISTING,
            actor=Party.CREATOR,
        )

    # ------------------------------------------------------ applications ---

    async def apply(
        self, creator_tenant_id: uuid.UUID, listing_id: uuid.UUID, *, note: str | None
    ) -> tuple[MarketApplication, MarketContract | None]:
        listing = await self.listing(listing_id, lock=True)
        await self.require_open(listing)
        if listing.deal_mode != "APPROVAL":
            raise ConflictError(
                "This deal is open: take it directly",
                details={"reason": "take_instead"},
                message_bn="এই ডিলটি খোলা: সরাসরি নিন",
            )
        await self.require_not_self(listing.tenant_id, creator_tenant_id)
        profile = await self.require_ready(creator_tenant_id)
        terms = await self._live_terms(listing)
        problem = eligibility_problem(terms, profile)
        if problem:
            raise _conflict(ErrorCode.MARKET_NOT_ELIGIBLE, problem)
        await self._require_no_contract(listing.id, creator_tenant_id)
        pending = await self._db.scalar(
            sa.select(MarketApplication.id).where(
                MarketApplication.listing_id == listing.id,
                MarketApplication.creator_tenant_id == creator_tenant_id,
                MarketApplication.state == ApplicationState.PENDING,
            )
        )
        if pending is not None:
            raise ConflictError(
                "You already applied",
                details={"reason": "already_applied"},
                message_bn="আপনি আগেই আবেদন করেছেন",
            )
        application = MarketApplication(
            seller_tenant_id=listing.tenant_id,
            creator_tenant_id=creator_tenant_id,
            listing_id=listing.id,
            note=masked_note(note, 500),
            state=ApplicationState.PENDING,
        )
        self._db.add(application)
        await self._db.flush()
        if self._auto_approves(listing, profile):
            application.state = ApplicationState.APPROVED
            application.rule = "AUTO"
            application.decided_at = utc_now()
            contract = await self.start(
                listing,
                creator_tenant_id,
                source=ContractSource.APPLICATION,
                terms=terms,
                terms_version=listing.current_terms_version,
                origin=TermsOrigin.LISTING,
                actor=Party.SYSTEM,
            )
            application.contract_id = contract.id
            await self._db.flush()
            return application, contract
        await contract_event(
            self._db,
            "APPLICATION_RECEIVED",
            seller_tenant_id=listing.tenant_id,
            actor=Party.CREATOR,
            listing_id=listing.id,
            application_id=application.id,
            creator_tenant_id=creator_tenant_id,
        )
        return application, None

    @staticmethod
    def _auto_approves(listing: MarketListing, profile: CreatorProfile) -> bool:
        rule = listing.auto_approve or {}
        if not rule or is_requirement_rule(rule):
            # Listings B3: requirements never approve by themselves; the seller does.
            return False
        min_level = max(AUTO_APPROVE_MIN_LEVEL, int(rule.get("min_level") or 1))
        if profile.level < min_level:
            return False
        districts = rule.get("districts")
        return not districts or bool(set(districts) & set(profile.audience_districts or []))

    async def applications(self, *, state: str | None = None) -> list[MarketApplication]:
        stmt = sa.select(MarketApplication)
        if state:
            stmt = stmt.where(MarketApplication.state == state)
        return list(
            (
                await self._db.scalars(
                    stmt.order_by(MarketApplication.created_at.desc()).limit(200)
                )
            ).all()
        )

    async def _application(self, application_id: uuid.UUID) -> MarketApplication:
        row = await self._db.get(MarketApplication, application_id)
        if row is None:
            raise NotFoundError("Application not found")
        return row

    async def approve(
        self, seller_tenant_id: uuid.UUID, application_id: uuid.UUID, *, user_id: uuid.UUID
    ) -> tuple[MarketApplication, MarketContract]:
        application = await self._application(application_id)
        if application.seller_tenant_id != seller_tenant_id:
            raise NotFoundError("Application not found")
        if application.state != ApplicationState.PENDING:
            raise ConflictError(
                "This application was already decided", details={"reason": "decided"}
            )
        listing = await self.listing(application.listing_id, lock=True)
        terms = await self._live_terms(listing)
        contract = await self.start(
            listing,
            application.creator_tenant_id,
            source=ContractSource.APPLICATION,
            terms=terms,
            terms_version=listing.current_terms_version,
            origin=TermsOrigin.LISTING,
            actor=Party.SELLER,
        )
        application.state = ApplicationState.APPROVED
        application.rule = "MANUAL"
        application.decided_by_user_id = user_id
        application.decided_at = utc_now()
        application.contract_id = contract.id
        await self._db.flush()
        return application, contract

    async def decline(
        self,
        seller_tenant_id: uuid.UUID,
        application_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        reason: str | None,
    ) -> MarketApplication:
        application = await self._application(application_id)
        if application.seller_tenant_id != seller_tenant_id:
            raise NotFoundError("Application not found")
        if application.state != ApplicationState.PENDING:
            raise ConflictError(
                "This application was already decided", details={"reason": "decided"}
            )
        application.state = ApplicationState.DECLINED
        application.rule = "MANUAL"
        application.decided_by_user_id = user_id
        application.decided_at = utc_now()
        application.decline_reason = masked_note(reason, 200)
        await self._db.flush()
        await contract_event(
            self._db,
            "APPLICATION_DECLINED",
            seller_tenant_id=application.seller_tenant_id,
            actor=Party.SELLER,
            listing_id=application.listing_id,
            application_id=application.id,
            creator_tenant_id=application.creator_tenant_id,
        )
        return application

    async def withdraw_application(
        self, creator_tenant_id: uuid.UUID, application_id: uuid.UUID
    ) -> MarketApplication:
        application = await self._application(application_id)
        if application.creator_tenant_id != creator_tenant_id:
            raise NotFoundError("Application not found")
        if application.state != ApplicationState.PENDING:
            raise ConflictError(
                "This application was already decided", details={"reason": "decided"}
            )
        application.state = ApplicationState.WITHDRAWN
        application.decided_at = utc_now()
        await self._db.flush()
        return application

    # ------------------------------------------------------------- invites ---

    async def invite(
        self,
        seller_tenant_id: uuid.UUID,
        listing_id: uuid.UUID,
        *,
        handle: str,
        terms_raw: dict[str, Any] | None,
        note: str | None,
        user_id: uuid.UUID,
    ) -> MarketInvite:
        listing = await self.listing(listing_id)
        if listing.tenant_id != seller_tenant_id:
            raise NotFoundError("Deal not found")
        await self.require_open(listing)
        profile = await self.creator_by_handle(handle)
        creator_tenant_id = profile.tenant_id
        await self.require_not_self(seller_tenant_id, creator_tenant_id)
        await self._require_no_contract(listing.id, creator_tenant_id)
        terms: TermsV1 | None = None
        own = await self.listing_terms(listing)
        if terms_raw:
            try:
                terms = TermsV1.model_validate(terms_raw)
            except Exception as exc:  # pydantic.ValidationError
                raise ValidationError(
                    "The deal terms are not valid",
                    details={"field": "terms", "reason": "shape"},
                    message_bn="ডিলের শর্ত সঠিক নয়",
                ) from exc
            # As an offer in chat: the shop's private commission on the deal's other terms.
            if own is not None:
                terms = with_commission_of(own, terms)
            problems = check_bounds(
                terms, price_paisa=listing.display_price_paisa, settings=self._settings
            )
            if problems:
                raise ValidationError(
                    "The deal terms are outside the marketplace limits",
                    details={"field": "terms", "reason": problems[0], "problems": problems},
                    message_bn="ডিলের শর্ত মার্কেটপ্লেসের সীমার বাইরে",
                )
        elif own is None:
            raise _conflict(ErrorCode.MARKET_LISTING_NOT_ACTIVE, "no_terms")
        pending = await self._db.scalar(
            sa.select(MarketInvite.id).where(
                MarketInvite.listing_id == listing.id,
                MarketInvite.creator_tenant_id == creator_tenant_id,
                MarketInvite.state == InviteState.PENDING,
                MarketInvite.expires_at > utc_now(),
            )
        )
        if pending is not None:
            raise ConflictError(
                "This creator already has your invite",
                details={"reason": "already_invited"},
                message_bn="এই ক্রিয়েটরকে আগেই আমন্ত্রণ পাঠানো হয়েছে",
            )
        await self._require_invite_room(creator_tenant_id)
        invite = MarketInvite(
            seller_tenant_id=seller_tenant_id,
            creator_tenant_id=creator_tenant_id,
            listing_id=listing.id,
            terms=terms.dump() if terms else None,
            note=masked_note(note, 500),
            state=InviteState.PENDING,
            expires_at=utc_now() + timedelta(days=INVITE_DAYS),
            invited_by_user_id=user_id,
        )
        self._db.add(invite)
        await self._db.flush()
        await contract_event(
            self._db,
            "INVITE_RECEIVED",
            seller_tenant_id=seller_tenant_id,
            actor=Party.SELLER,
            listing_id=listing.id,
            invite_id=invite.id,
            creator_tenant_id=creator_tenant_id,
        )
        return invite

    async def _require_invite_room(self, creator_tenant_id: uuid.UUID) -> None:
        """At most ``MARKET_INVITES_PER_CREATOR_DAILY`` invites reach a creator in 24 hours."""
        start = utc_now() - timedelta(days=1)
        with allow_cross_tenant("market invites: how many a creator received today"):
            count = int(
                await self._db.scalar(
                    sa.select(sa.func.count())
                    .select_from(MarketInvite)
                    .where(
                        MarketInvite.creator_tenant_id == creator_tenant_id,
                        MarketInvite.created_at >= start,
                    )
                )
                or 0
            )
        if count >= self._settings.market_invites_per_creator_daily:
            raise ConflictError(
                "This creator has had enough invites today; try tomorrow",
                details={"reason": "creator_invite_cap"},
                message_bn="এই ক্রিয়েটর আজ যথেষ্ট আমন্ত্রণ পেয়েছেন; কাল চেষ্টা করুন",
            )

    async def invites(self, *, state: str | None = None) -> list[MarketInvite]:
        stmt = sa.select(MarketInvite)
        if state:
            stmt = stmt.where(MarketInvite.state == state)
        rows = list(
            (await self._db.scalars(stmt.order_by(MarketInvite.created_at.desc()).limit(200))).all()
        )
        now = utc_now()
        for row in rows:
            if row.state == InviteState.PENDING and row.expires_at <= now:
                row.state = InviteState.EXPIRED
        await self._db.flush()
        return rows

    async def _invite(self, invite_id: uuid.UUID) -> MarketInvite:
        row = await self._db.get(MarketInvite, invite_id)
        if row is None:
            raise NotFoundError("Invite not found")
        if row.state == InviteState.PENDING and row.expires_at <= utc_now():
            row.state = InviteState.EXPIRED
            await self._db.flush()
        if row.state != InviteState.PENDING:
            raise ConflictError(
                "This invite is no longer open", details={"reason": row.state.lower()}
            )
        return row

    async def accept_invite(
        self, creator_tenant_id: uuid.UUID, invite_id: uuid.UUID
    ) -> MarketContract:
        invite = await self._invite(invite_id)
        if invite.creator_tenant_id != creator_tenant_id:
            raise NotFoundError("Invite not found")
        await self.require_ready(creator_tenant_id)
        listing = await self.listing(invite.listing_id, lock=True)
        if invite.terms:
            terms, version, origin = TermsV1.model_validate(invite.terms), 0, TermsOrigin.PRIVATE
        else:
            terms = await self._live_terms(listing)
            version, origin = listing.current_terms_version, TermsOrigin.LISTING
        contract = await self.start(
            listing,
            creator_tenant_id,
            source=ContractSource.INVITE,
            terms=terms,
            terms_version=version,
            origin=origin,
            actor=Party.CREATOR,
        )
        invite.state = InviteState.ACCEPTED
        invite.decided_at = utc_now()
        invite.contract_id = contract.id
        await self._db.flush()
        return contract

    async def decline_invite(
        self, creator_tenant_id: uuid.UUID, invite_id: uuid.UUID
    ) -> MarketInvite:
        invite = await self._invite(invite_id)
        if invite.creator_tenant_id != creator_tenant_id:
            raise NotFoundError("Invite not found")
        invite.state = InviteState.DECLINED
        invite.decided_at = utc_now()
        await self._db.flush()
        await contract_event(
            self._db,
            "INVITE_DECLINED",
            seller_tenant_id=invite.seller_tenant_id,
            actor=Party.CREATOR,
            listing_id=invite.listing_id,
            invite_id=invite.id,
            creator_tenant_id=creator_tenant_id,
        )
        return invite

    async def withdraw_invite(
        self, seller_tenant_id: uuid.UUID, invite_id: uuid.UUID
    ) -> MarketInvite:
        invite = await self._invite(invite_id)
        if invite.seller_tenant_id != seller_tenant_id:
            raise NotFoundError("Invite not found")
        invite.state = InviteState.WITHDRAWN
        invite.decided_at = utc_now()
        await self._db.flush()
        return invite

    # ------------------------------------------------------------ lifecycle ---

    async def pause(
        self, contract_id: uuid.UUID, *, side: Party, reason: str | None
    ) -> MarketContract:
        contract = await self.get(contract_id)
        if contract.status != ContractStatus.ACTIVE:
            raise ConflictError(
                "Only an active contract can be paused", details={"reason": "not_active"}
            )
        contract.status = ContractStatus.PAUSED
        contract.paused_at = utc_now()
        contract.paused_by = str(side)
        contract.pause_reason = _reason(reason, required=True)
        await self._db.flush()
        await self._changed(contract, "PAUSED", side)
        return contract

    async def resume(self, contract_id: uuid.UUID, *, side: Party) -> MarketContract:
        contract = await self.get(contract_id)
        if contract.status != ContractStatus.PAUSED:
            raise ConflictError(
                "Only a paused contract can resume", details={"reason": "not_paused"}
            )
        if contract.paused_by and contract.paused_by != str(side):
            raise ForbiddenError(
                "Only the side that paused this contract can resume it",
                details={"reason": "paused_by_other"},
            )
        listing = await self.listing(contract.listing_id, lock=True)
        await self.require_open(listing)
        await self._require_capacity(listing)
        contract.status = ContractStatus.ACTIVE
        contract.paused_at = None
        contract.paused_by = None
        contract.pause_reason = None
        await self._db.flush()
        await self._changed(contract, "RESUMED", side)
        return contract

    async def end(
        self, contract_id: uuid.UUID, *, side: Party, reason: str | None
    ) -> MarketContract:
        contract = await self.get(contract_id)
        if contract.status == ContractStatus.ENDED:
            return contract
        await self._close(
            contract, side=side, reason=_reason(reason, required=side is not Party.SYSTEM)
        )
        await self._changed(contract, "ENDED", side)
        return contract

    async def _close(self, contract: MarketContract, *, side: Party, reason: str | None) -> None:
        now = utc_now()
        contract.status = ContractStatus.ENDED
        contract.ended_at = now
        contract.ended_by = str(side)
        contract.end_reason = reason
        contract.pending_terms_version = None
        contract.pending_terms_snapshot = None
        contract.pending_effective_at = None
        # Clicks made while ACTIVE keep their attribution window (§3.4); new
        # clicks and the code stop counting.
        for link in await self.links(contract.id):
            link.disabled_at = link.disabled_at or now
        promo = await self.promo_code(contract.id)
        if promo is not None:
            promo.disabled_at = promo.disabled_at or now
        await self._db.flush()

    async def end_for_listing(self, listing: MarketListing) -> int:
        """The seller ended the listing: its contracts end with it."""
        rows = (
            await self._db.scalars(
                sa.select(MarketContract).where(
                    MarketContract.listing_id == listing.id,
                    MarketContract.status.in_(_OPEN_STATES),
                )
            )
        ).all()
        for contract in rows:
            await self._close(contract, side=Party.SELLER, reason="LISTING_ENDED")
            await self._changed(contract, "ENDED", Party.SELLER)
        return len(rows)

    async def listing_moved(self, listing: MarketListing, was: str) -> int:
        """The listing left ``ACTIVE``, or came back to it.

        A link counts clicks only while its listing is live (:mod:`app.market.links`),
        though the contract itself stays ``ACTIVE``: so its creators are told both times.
        """
        live = listing.status == ListingStatus.ACTIVE
        if live == (was == ListingStatus.ACTIVE):
            return 0
        rows = (
            await self._db.scalars(
                sa.select(MarketContract).where(
                    MarketContract.listing_id == listing.id,
                    MarketContract.status == ContractStatus.ACTIVE,
                )
            )
        ).all()
        for contract in rows:
            await self._changed(
                contract, "LISTING_LIVE" if live else "LISTING_PAUSED", Party.SELLER
            )
        return len(rows)

    async def _changed(self, contract: MarketContract, event: str, actor: Party) -> None:
        await contract_event(
            self._db,
            event,
            seller_tenant_id=contract.seller_tenant_id,
            actor=actor,
            listing_id=contract.listing_id,
            contract_id=contract.id,
            creator_tenant_id=contract.creator_tenant_id,
        )

    # ---------------------------------------------------------------- terms ---

    async def plan_terms(
        self, listing: MarketListing, terms: TermsV1, *, current: TermsV1 | None
    ) -> TermsPlan:
        """What ``terms`` would do to every open contract of ``listing`` now.

        Compared with what each creator has today: a reduction whose notice is
        over counts as theirs even when nothing has promoted the row yet
        (:func:`terms_at`). A change that is no worse than the reduction a
        creator was already told about keeps that date; it does not start the
        notice again. Reads only.
        """
        rows = (
            await self._db.scalars(
                sa.select(MarketContract).where(
                    MarketContract.listing_id == listing.id,
                    MarketContract.status.in_(_OPEN_STATES),
                )
            )
        ).all()
        now = utc_now()
        days = self._settings.market_terms_notice_days
        price = listing.display_price_paisa
        plans: list[ContractTermsPlan] = []
        for contract in rows:
            if contract.terms_origin != TermsOrigin.LISTING:
                continue
            has = TermsV1.model_validate(terms_at(contract, now)[1])
            assessment = assess(has, terms, price_paisa=price)
            told: TermsV1 | None = None
            due = contract.pending_effective_at
            if contract.pending_terms_snapshot is not None and due and now < ensure_utc(due):
                told = TermsV1.model_validate(contract.pending_terms_snapshot)
            effective: datetime | None = None
            if assessment.change is TermsChange.REDUCTION and days > 0:
                effective = now + timedelta(days=days)
                if told is not None and due is not None:
                    since = assess(told, terms, price_paisa=price)
                    if since.change is not TermsChange.REDUCTION:
                        effective = ensure_utc(due)
            plans.append(
                ContractTermsPlan(
                    contract,
                    assessment,
                    effective,
                    # A waiting reduction that goes away is news too.
                    news=assess(told or has, terms, price_paisa=price).change
                    is not TermsChange.NEUTRAL,
                )
            )
        return TermsPlan(
            assessment=_worst([p.assessment for p in plans])
            if plans
            else assess(current, terms, price_paisa=price),
            notice_days=days,
            contracts=tuple(plans),
            private=len(rows) - len(plans),
            same=current is not None and current.dump() == terms.dump(),
        )

    async def propagate_terms(self, plan: TermsPlan, version: int, terms: TermsV1) -> None:
        """Apply ``plan`` once the listing has ``terms`` as ``version`` (seller session)."""
        for step in plan.contracts:
            contract = step.contract
            await self.promote_due(contract)
            if step.effective_at is not None:
                contract.pending_terms_version = version
                contract.pending_terms_snapshot = terms.dump()
                contract.pending_effective_at = step.effective_at
                event = "TERMS_PENDING"
            else:
                contract.terms_version = version
                contract.terms_snapshot = terms.dump()
                contract.pending_terms_version = None
                contract.pending_terms_snapshot = None
                contract.pending_effective_at = None
                contract.version += 1
                # With no notice period a reduction applies at once; it is still said.
                event = (
                    "TERMS_REDUCED"
                    if step.assessment.change is TermsChange.REDUCTION
                    else "TERMS_UPDATED"
                )
            await self._db.flush()
            if step.news:
                await self._changed(contract, event, Party.SELLER)

    async def accept_pending_terms(self, contract_id: uuid.UUID) -> MarketContract:
        contract = await self.get(contract_id)
        if contract.pending_terms_snapshot is None:
            raise ConflictError("No terms change is waiting", details={"reason": "nothing_pending"})
        contract.pending_effective_at = utc_now()
        await self.promote_due(contract)
        await self._changed(contract, "TERMS_ACCEPTED", Party.CREATOR)
        return contract

    async def apply_offer(
        self, contract: MarketContract, terms: TermsV1, *, actor: Party
    ) -> MarketContract:
        """An accepted offer on an existing contract: a new contract version."""
        contract.terms_version = 0
        contract.terms_snapshot = terms.dump()
        contract.terms_origin = TermsOrigin.PRIVATE
        contract.pending_terms_version = None
        contract.pending_terms_snapshot = None
        contract.pending_effective_at = None
        contract.version += 1
        await self._db.flush()
        await self._changed(contract, "TERMS_UPDATED", actor)
        return contract

    # ----------------------------------------------------- links and codes ---

    async def add_link(
        self, contract_id: uuid.UUID, *, channel_tag: str | None
    ) -> MarketTrackingLink:
        contract = await self.get(contract_id)
        if contract.status != ContractStatus.ACTIVE:
            raise ConflictError("The contract is not active", details={"reason": "not_active"})
        if len(await self.links(contract.id)) >= MAX_LINKS_PER_CONTRACT:
            raise ConflictError(
                "A contract has up to 10 links",
                details={"reason": "link_cap"},
                message_bn="একটি চুক্তিতে সর্বোচ্চ ১০টি লিংক",
            )
        tag = " ".join((channel_tag or "").split())[:24] or None
        return await self._issue_link(contract, channel_tag=tag)

    async def edit_promo_code(self, contract_id: uuid.UUID, raw: str) -> MarketPromoCode:
        contract = await self.get(contract_id)
        promo = await self.promo_code(contract.id)
        if promo is None or promo.disabled_at is not None:
            raise ConflictError("The code is not active", details={"reason": "not_active"})
        if promo.edited_at is not None:
            raise ConflictError(
                "The code can be changed only once",
                details={"reason": "edited_once"},
                message_bn="কোডটি শুধু একবার বদলানো যায়",
            )
        code = normalize_promo_code(raw)
        problem = promo_code_problem(code)
        if problem:
            raise ValidationError(
                "Use 4 to 12 letters and numbers",
                details={"field": "code", "reason": problem},
                message_bn="৪ থেকে ১২টি অক্ষর ও সংখ্যা ব্যবহার করুন",
            )
        if code != promo.code and await promo_taken(
            self._db, contract.seller_tenant_id, code, exclude=promo.id
        ):
            raise ConflictError(
                "That code is taken for this seller",
                details={"field": "code", "reason": "taken"},
                message_bn="এই বিক্রেতার কাছে কোডটি আগেই নেওয়া হয়েছে",
            )
        promo.code = code
        promo.edited_at = utc_now()
        await self._db.flush()
        return promo

    # ---------------------------------------------------------------- posts ---

    async def add_post(
        self, contract_id: uuid.UUID, *, platform: str, url: str
    ) -> MarketContractPost:
        from app.creators.service import _channel_url

        contract = await self.get(contract_id)
        if contract.status == ContractStatus.ENDED:
            raise ConflictError("The contract has ended", details={"reason": "ended"})
        if len(await self.posts(contract.id)) >= MAX_POSTS_PER_CONTRACT:
            raise ConflictError("Too many posts on one contract", details={"reason": "post_cap"})
        post = MarketContractPost(
            seller_tenant_id=contract.seller_tenant_id,
            creator_tenant_id=contract.creator_tenant_id,
            contract_id=contract.id,
            platform=platform,
            url=_channel_url(platform, url),
            posted_at=utc_now(),
        )
        self._db.add(post)
        await self._db.flush()
        return post

    async def remove_post(self, post_id: uuid.UUID) -> None:
        from app.market.sponsorships import SponsorshipService

        post = await self._db.get(MarketContractPost, post_id)
        if post is None:
            raise NotFoundError("Post not found")
        await SponsorshipService(self._db, self._settings).require_post_free(post.id)
        await self._db.delete(post)
        await self._db.flush()
