"""Sponsored deals (V5 spec §3.2 ``SPONSORED``, WP-M6.4): "offer with flat fee
(+ optional commission) · fee escrowed, released on post approval · ESCROW only".

The flow, every step a new state on :class:`MarketSponsorship` and, where money
moves, one balanced entry in the market ledger (ref ``market_sponsorship``):

* **offer** (the seller, ``market.money``): a chat message of kind
  ``SPONSORED`` with the fee, a brief (masked before a contract), the days the
  creator has to post and, optionally, private commission terms (inside the
  usual bounds; without them the contract runs on the listing's terms). The fee
  plus the platform fee (§3.8 rate) move from ``SELLER_WALLET`` to
  ``SELLER_RESERVE`` at once: the payer's own action locks the money, so a
  creator never accepts an unfunded offer. A short wallet refuses the offer
  (``MARKET_INSUFFICIENT_BALANCE``). A newer sponsored offer in the thread
  supersedes the open one and returns its money first.
* **accept** (the creator) starts the contract (source ``SPONSORED``) or, when
  one is open, keeps it (private terms then become a new contract version, like
  an accepted offer); the post is due in ``post_due_days``.
  **decline** (creator), **withdraw** (seller) and the 14-day expiry close the
  offer and return the reserve.
* **post** (the creator) submits one post of the contract for approval; the
  seller **approves** (the reserve is released: the creator's net to
  ``CREATOR_AVAILABLE``, TDS and the platform fee to the platform) or **asks
  for changes** (at most twice; the creator gets at least 3 more days). A post
  the seller does not answer in 3 days is approved automatically.
* No post by the due date, or the creator gives up → the reserve goes back to
  the seller's wallet (REFUNDED).
* A ``CONTENT_BREACH`` or ``FRAUD`` dispute on the contract holds the money
  (DISPUTED; no auto-approval, no lapse). Mediation decides: for the side that
  opened it (UPHELD), against it (REJECTED) or a creator's share of the fee
  (PARTIAL, ``CREDIT_CREATOR`` amount); a withdrawn dispute puts it back.

The money only exists in ESCROW (``market_escrow_enabled``, a rail, the
seller in ESCROW mode); the real rail partner is still
``BLOCKED: PAYMENT_PARTNER_CONTRACT_REQUIRED``, so live sponsorships wait for it.
Jobs and dispute outcomes settle sponsorships already funded even when the flag
is later switched off (the flag gates new offers, not accounting, like M0.4).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import (
    AppError,
    ConflictError,
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.ids import new_id
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.fees import rates as fee_rates
from app.fees.quote import DealType, fee_of
from app.market.contracts import ContractService, contract_event
from app.market.deal_models import (
    ContractSource,
    ContractStatus,
    MarketContract,
    MarketMessage,
    MarketThread,
    MessageKind,
    OfferState,
    Party,
    TermsOrigin,
)
from app.market.masking import mask_contacts
from app.market.sponsor_models import (
    MarketSponsorship,
    SponsorshipEnd,
    SponsorshipState,
)
from app.market.terms import TermsV1
from app.market_ledger.book import release_lines, reserve_lines, unreserve_lines
from app.market_ledger.models import AccountKind, EntryKind
from app.market_ledger.service import LedgerService
from app.payment_rails.port import PaymentRail
from app.promotions.engine import Deal, Promotions

__all__ = [
    "MAX_CHANGE_REQUESTS",
    "OFFER_EXPIRY_DAYS",
    "REVIEW_DAYS",
    "SponsorshipService",
    "market_sponsorships_due",
]

log = get_logger(__name__)

#: An unanswered offer closes (and its money returns) after this many days.
OFFER_EXPIRY_DAYS = 14
#: The seller answers a submitted post within this many days, else it is approved.
REVIEW_DAYS = 3
#: After a change request the creator has at least this many days left.
RESUBMIT_DAYS = 3
MAX_CHANGE_REQUESTS = 2
POST_DUE_MIN_DAYS = 1
POST_DUE_MAX_DAYS = 30
DEFAULT_POST_DUE_DAYS = 7
#: A typo guard (৳10 lakh), not a business limit.
MAX_FEE_PAISA = 100_000_000
MAX_BRIEF = 500
MAX_NOTE = 300
#: Dispute kinds about the deal itself (they name the contract, not an order).
DISPUTE_KINDS = ("CONTENT_BREACH", "FRAUD")
_DUE_BATCH = 500
_REF = "market_sponsorship"
_OPEN_CONTRACT = (ContractStatus.ACTIVE, ContractStatus.PAUSED)


def split(fee_paisa: int, fee_bps: int, tds_bps: int) -> tuple[int, int]:
    """``(platform fee, TDS)`` of a flat fee: the fee on top for the seller,
    TDS withheld from the creator's part."""
    return fee_of(fee_paisa, fee_bps), fee_paisa * tds_bps // 10_000


def share_parts(row: MarketSponsorship, share: int) -> tuple[int, int]:
    """``(TDS, platform fee)`` that go with a creator share of the fee."""
    if share >= row.fee_paisa:
        return row.tds_paisa, row.platform_fee_paisa
    return row.tds_paisa * share // row.fee_paisa, row.platform_fee_paisa * share // row.fee_paisa


def _text(raw: str | None, limit: int, *, field: str) -> str:
    text = (raw or "").strip()
    if not text:
        raise ValidationError("This is required", details={"field": field, "reason": "required"})
    if len(text) > limit:
        raise ValidationError(
            f"Keep it under {limit} characters", details={"field": field, "reason": "length"}
        )
    return text


def _closed(row: MarketSponsorship) -> AppError:
    return AppError(
        code=ErrorCode.MARKET_OFFER_CLOSED,
        details={"reason": str(row.end_reason or row.state)},
    )


def _state_conflict(row: MarketSponsorship, expected: str) -> ConflictError:
    return ConflictError(
        "The sponsored post is not at that step",
        details={"reason": "state", "state": row.state, "expected": expected},
        message_bn="স্পন্সরড পোস্টটি এখন এই ধাপে নেই",
    )


class SponsorshipService:
    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        *,
        actor: str = "SYSTEM",
        rail: PaymentRail | None = None,
    ) -> None:
        self._db = db
        self._settings = settings
        self._actor = actor
        self._rail = rail
        self._ledger = LedgerService(db)
        self._contracts = ContractService(db, settings)

    @property
    def platform(self) -> uuid.UUID:
        return self._settings.market_platform_tenant_id

    def _escrow(self) -> Any:
        from app.market_ledger.escrow import EscrowService

        return EscrowService(self._db, self._settings, actor=self._actor, rail=self._rail)

    async def available(self, seller_tenant_id: uuid.UUID) -> bool:
        """The flag, a rail and the seller in ESCROW mode (clients show the button)."""
        try:
            await self._escrow().require_enabled(seller_tenant_id)
        except AppError:
            return False
        return True

    # ---------------------------------------------------------------- reads ---

    async def get(self, sponsorship_id: uuid.UUID) -> MarketSponsorship:
        row = await self._db.get(MarketSponsorship, sponsorship_id)
        if row is None:
            raise NotFoundError("Sponsored post not found")
        return row

    async def _locked(self, sponsorship_id: uuid.UUID) -> MarketSponsorship:
        row = await self._db.scalar(
            sa.select(MarketSponsorship)
            .where(MarketSponsorship.id == sponsorship_id)
            .with_for_update()
        )
        if row is None:
            raise NotFoundError("Sponsored post not found")
        return row

    async def sponsorships(
        self, *, state: str | None = None, contract_id: uuid.UUID | None = None
    ) -> list[MarketSponsorship]:
        stmt = sa.select(MarketSponsorship).order_by(MarketSponsorship.created_at.desc())
        if state:
            stmt = stmt.where(MarketSponsorship.state == state.upper())
        if contract_id is not None:
            stmt = stmt.where(MarketSponsorship.contract_id == contract_id)
        return list((await self._db.scalars(stmt.limit(200))).all())

    async def for_messages(
        self, message_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, MarketSponsorship]:
        if not message_ids:
            return {}
        rows = (
            await self._db.scalars(
                sa.select(MarketSponsorship).where(MarketSponsorship.message_id.in_(message_ids))
            )
        ).all()
        return {row.message_id: row for row in rows}

    @staticmethod
    def side_of(row: MarketSponsorship | MarketThread, tenant_id: uuid.UUID) -> Party:
        if tenant_id == row.seller_tenant_id:
            return Party.SELLER
        if tenant_id == row.creator_tenant_id:
            return Party.CREATOR
        raise NotFoundError("Sponsored post not found")  # pragma: no cover - party guard first

    def _require_side(self, row: MarketSponsorship, tenant_id: uuid.UUID, side: Party) -> None:
        if self.side_of(row, tenant_id) is not side:
            raise ForbiddenError(
                "The other side does this",
                details={"reason": "seller_only" if side is Party.SELLER else "creator_only"},
                message_bn="এটি অন্য পক্ষ করবে",
            )

    # ---------------------------------------------------------------- offer ---

    @staticmethod
    def _fee(value: int, minimum: int) -> int:
        if not minimum <= int(value) <= MAX_FEE_PAISA:
            raise ValidationError(
                "The fee is outside the marketplace limits",
                details={"field": "fee_paisa", "reason": "out_of_bounds", "min_paisa": minimum},
                message_bn="ফি মার্কেটপ্লেসের সীমার বাইরে",
            )
        return int(value)

    @staticmethod
    def _due_days(value: int | None) -> int:
        days = DEFAULT_POST_DUE_DAYS if value is None else int(value)
        if not POST_DUE_MIN_DAYS <= days <= POST_DUE_MAX_DAYS:
            raise ValidationError(
                "Give 1 to 30 days to post",
                details={"field": "post_due_days", "reason": "out_of_bounds"},
                message_bn="পোস্টের জন্য ১ থেকে ৩০ দিন দিন",
            )
        return days

    async def _open_contract(self, thread: MarketThread) -> MarketContract | None:
        return await self._db.scalar(
            sa.select(MarketContract).where(
                MarketContract.listing_id == thread.listing_id,
                MarketContract.creator_tenant_id == thread.creator_tenant_id,
                MarketContract.status.in_(_OPEN_CONTRACT),
            )
        )

    async def offer(
        self,
        thread_id: uuid.UUID,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID | None,
        *,
        fee_paisa: int,
        brief: str,
        post_due_days: int | None = None,
        terms: Any = None,
    ) -> tuple[MarketMessage, MarketSponsorship]:
        from app.market.threads import ThreadService

        threads = ThreadService(self._db, self._settings)
        thread = await threads.get(thread_id)
        if self.side_of(thread, tenant_id) is not Party.SELLER:
            raise ForbiddenError(
                "The seller offers a sponsored post",
                details={"reason": "seller_only"},
                message_bn="স্পন্সরড পোস্টের অফার বিক্রেতা দেন",
            )
        seller = thread.seller_tenant_id
        await self._escrow().require_enabled(seller)
        listing = await self._contracts.listing(threads.deal_id(thread))
        if await self._open_contract(thread) is None:
            await self._contracts.require_open(listing)
        fee = self._fee(fee_paisa, self._settings.market_min_commission_paisa)
        days = self._due_days(post_due_days)
        private = await threads._offer_terms(thread, terms) if terms is not None else None
        text = _text(brief, MAX_BRIEF, field="brief")
        masked = False
        if not await threads.unmasked(thread):
            result = mask_contacts(text)
            text, masked = result.text, result.masked
        rates = await fee_rates.current(self._db, seller)
        platform_fee, tds = split(fee, rates.seller_fee_bps, self._settings.market_creator_tds_bps)
        await self._supersede(thread)
        row_id = new_id()
        from app.billing.plans import flag_trial_deal

        await flag_trial_deal(self._db, seller, "SPONSOR", row_id, fee)
        promo = await Promotions(self._db, self._settings).reserve(
            seller,
            Deal(DealType.SPONSOR, fee, creator_tenant_id=thread.creator_tenant_id, id=row_id),
            bps=rates.seller_fee_bps,
        )
        discount = promo.reserved_paisa if promo is not None and not promo.by_credit else 0
        platform_fee -= discount
        cost = fee + platform_fee
        await self._ledger.lock(seller, AccountKind.SELLER_WALLET)
        wallet = await self._ledger.balance(seller, AccountKind.SELLER_WALLET)
        if wallet < cost:
            raise AppError(
                code=ErrorCode.MARKET_INSUFFICIENT_BALANCE,
                details={"available_paisa": wallet, "needed_paisa": cost},
            )
        message = await threads._post(
            thread,
            Party.SELLER,
            tenant_id=seller,
            user_id=user_id,
            kind=MessageKind.SPONSORED,
            body=f"SPONSORED {fee}",
            offer_terms=private.dump() if private is not None else None,
        )
        message.offer_state = OfferState.OPEN
        row = MarketSponsorship(
            id=row_id,
            seller_tenant_id=seller,
            creator_tenant_id=thread.creator_tenant_id,
            listing_id=listing.id,
            thread_id=thread.id,
            message_id=message.id,
            state=SponsorshipState.OFFERED,
            fee_paisa=fee,
            platform_fee_paisa=platform_fee,
            fee_bps=rates.seller_fee_bps,
            fee_discount_paisa=discount,
            promotion_id=promo.promotion_id if promo is not None else None,
            pricing_version_id=rates.version_id,
            seller_plan_code=rates.plan_code,
            tds_paisa=tds,
            reserved_paisa=0,
            released_paisa=0,
            refunded_paisa=0,
            terms=private.dump() if private is not None else None,
            brief=text,
            brief_masked=masked,
            post_due_days=days,
            offered_by_user_id=user_id,
            offer_expires_at=utc_now() + timedelta(days=OFFER_EXPIRY_DAYS),
            change_requests=0,
            version=1,
        )
        self._db.add(row)
        await self._db.flush()
        await self._ledger.post(
            EntryKind.RESERVE,
            f"sponsor-reserve:{row.id}",
            reserve_lines(seller, cost),
            created_by=self._actor,
            ref_type=_REF,
            ref_id=row.id,
        )
        row.reserved_paisa = cost
        await self._db.flush()
        return message, row

    async def _supersede(self, thread: MarketThread) -> None:
        rows = (
            await self._db.scalars(
                sa.select(MarketSponsorship)
                .where(
                    MarketSponsorship.thread_id == thread.id,
                    MarketSponsorship.state == SponsorshipState.OFFERED,
                )
                .with_for_update()
            )
        ).all()
        for row in rows:
            await self._close(row, SponsorshipEnd.SUPERSEDED)

    # ------------------------------------------------------------- endings ---

    async def _message(self, row: MarketSponsorship) -> MarketMessage | None:
        return await self._db.get(MarketMessage, row.message_id)

    async def _end(self, row: MarketSponsorship, state: SponsorshipState, reason: str) -> None:
        row.state = state
        row.end_reason = reason
        row.ended_at = utc_now()
        row.review_due_at = None
        row.version += 1
        await self._db.flush()

    async def _refund(
        self,
        row: MarketSponsorship,
        reason: str,
        *,
        state: SponsorshipState = SponsorshipState.REFUNDED,
    ) -> None:
        """The whole reserve back to the seller's wallet."""
        amount = row.reserved_paisa
        if amount > 0:
            await self._ledger.post(
                EntryKind.UNRESERVE,
                f"sponsor-unreserve:{row.id}",
                unreserve_lines(row.seller_tenant_id, amount),
                created_by=self._actor,
                ref_type=_REF,
                ref_id=row.id,
            )
        row.refunded_paisa = amount
        row.reserved_paisa = 0
        if row.promotion_id is not None:
            await Promotions(self._db, self._settings).release(DealType.SPONSOR, row.id)
        await self._end(row, state, reason)

    async def _close(self, row: MarketSponsorship, reason: SponsorshipEnd) -> None:
        """An offer that ends before acceptance (the message shows the outcome)."""
        await self._refund(row, str(reason), state=SponsorshipState.CLOSED)
        message = await self._message(row)
        if message is not None:
            message.offer_state = {
                SponsorshipEnd.DECLINED: OfferState.DECLINED,
                SponsorshipEnd.SUPERSEDED: OfferState.SUPERSEDED,
                SponsorshipEnd.WITHDRAWN: OfferState.WITHDRAWN,
                SponsorshipEnd.EXPIRED: OfferState.EXPIRED,
            }.get(reason, OfferState.DECLINED)
            await self._db.flush()

    async def _release(self, row: MarketSponsorship, share: int, reason: str) -> None:
        """``share`` of the fee to the creator (net of TDS) with its platform fee;
        whatever the reserve holds beyond that goes back to the seller's wallet."""
        if share <= 0:
            await self._refund(row, reason)
            return
        share = min(share, row.fee_paisa)
        seller, creator = row.seller_tenant_id, row.creator_tenant_id
        tds, fee = share_parts(row, share)
        await self._ledger.lock(seller, AccountKind.SELLER_WALLET)
        await self._ledger.lock(creator, AccountKind.CREATOR_RECEIVABLE)
        receivable = await self._ledger.balance(creator, AccountKind.CREATOR_RECEIVABLE)
        await self._ledger.post(
            EntryKind.RELEASE,
            f"sponsor-release:{row.id}",
            release_lines(
                seller,
                creator,
                self.platform,
                reserved=row.reserved_paisa,
                net=share - tds,
                tds=tds,
                fee=fee,
                receivable=receivable,
            ),
            created_by=self._actor,
            ref_type=_REF,
            ref_id=row.id,
        )
        row.released_paisa = share
        row.refunded_paisa = row.reserved_paisa - share - fee
        row.reserved_paisa = 0
        if row.promotion_id is not None:
            gross = (row.platform_fee_paisa + row.fee_discount_paisa) * share // row.fee_paisa
            await Promotions(self._db, self._settings).settle(
                DealType.SPONSOR, row.id, share, bps=row.fee_bps, discount_paisa=gross - fee
            )
        await self._end(row, SponsorshipState.RELEASED, reason)

    async def _event(self, row: MarketSponsorship, name: str, actor: Party | str) -> None:
        await contract_event(
            self._db,
            name,
            seller_tenant_id=row.seller_tenant_id,
            actor=actor,
            listing_id=row.listing_id,
            contract_id=row.contract_id,
            creator_tenant_id=row.creator_tenant_id,
            sponsorship_id=row.id,
        )

    async def _system_message(self, row: MarketSponsorship, code: str) -> None:
        thread = await self._db.get(MarketThread, row.thread_id)
        if thread is not None:
            await self._contracts.system_message(thread, code)

    # ------------------------------------------------------------ creator ---

    async def accept(self, sponsorship_id: uuid.UUID, tenant_id: uuid.UUID) -> MarketSponsorship:
        row = await self._locked(sponsorship_id)
        self._require_side(row, tenant_id, Party.CREATOR)
        if row.state != SponsorshipState.OFFERED:
            raise _closed(row)
        now = utc_now()
        if row.offer_expires_at <= now:
            raise AppError(code=ErrorCode.MARKET_OFFER_CLOSED, details={"reason": "EXPIRED"})
        await self._contracts.require_ready(tenant_id)
        listing = await self._contracts.listing(row.listing_id, lock=True)
        thread = await self._db.get(MarketThread, row.thread_id)
        private = TermsV1.model_validate(row.terms) if row.terms else None
        existing = await self._db.scalar(
            sa.select(MarketContract).where(
                MarketContract.listing_id == listing.id,
                MarketContract.creator_tenant_id == row.creator_tenant_id,
                MarketContract.status.in_(_OPEN_CONTRACT),
            )
        )
        if existing is not None:
            contract = existing
            if private is not None:
                contract = await self._contracts.apply_offer(existing, private, actor=Party.CREATOR)
        elif private is not None:
            contract = await self._contracts.start(
                listing,
                row.creator_tenant_id,
                source=ContractSource.SPONSORED,
                terms=private,
                terms_version=0,
                origin=TermsOrigin.PRIVATE,
                actor=Party.CREATOR,
            )
        else:
            contract = await self._contracts.start(
                listing,
                row.creator_tenant_id,
                source=ContractSource.SPONSORED,
                terms=await self._contracts._live_terms(listing),
                terms_version=listing.current_terms_version,
                origin=TermsOrigin.LISTING,
                actor=Party.CREATOR,
            )
        row.contract_id = contract.id
        row.state = SponsorshipState.FUNDED
        row.accepted_at = now
        row.post_due_at = now + timedelta(days=row.post_due_days)
        row.version += 1
        message = await self._message(row)
        if message is not None:
            message.offer_state = OfferState.ACCEPTED
        if thread is not None:
            thread.contract_id = contract.id
        await self._db.flush()
        await self._system_message(row, "SPONSOR_ACCEPTED")
        await self._event(row, "SPONSOR_ACCEPTED", Party.CREATOR)
        return row

    async def decline(self, sponsorship_id: uuid.UUID, tenant_id: uuid.UUID) -> MarketSponsorship:
        row = await self._locked(sponsorship_id)
        self._require_side(row, tenant_id, Party.CREATOR)
        if row.state != SponsorshipState.OFFERED:
            raise _closed(row)
        await self._close(row, SponsorshipEnd.DECLINED)
        await self._system_message(row, "SPONSOR_DECLINED")
        await self._event(row, "SPONSOR_DECLINED", Party.CREATOR)
        return row

    async def submit_post(
        self, sponsorship_id: uuid.UUID, tenant_id: uuid.UUID, *, platform: str, url: str
    ) -> MarketSponsorship:
        row = await self._locked(sponsorship_id)
        self._require_side(row, tenant_id, Party.CREATOR)
        if row.state != SponsorshipState.FUNDED or row.contract_id is None:
            raise _state_conflict(row, SponsorshipState.FUNDED)
        now = utc_now()
        if row.post_due_at is not None and row.post_due_at <= now:
            raise ConflictError(
                "The day to post has passed",
                details={"reason": "post_due_passed"},
                message_bn="পোস্টের সময় শেষ",
            )
        post = await self._contracts.add_post(row.contract_id, platform=platform, url=url)
        row.post_id = post.id
        row.post_url = post.url
        row.post_platform = post.platform
        row.submitted_at = now
        row.review_due_at = now + timedelta(days=REVIEW_DAYS)
        row.change_note = None
        row.state = SponsorshipState.POST_SUBMITTED
        row.version += 1
        await self._db.flush()
        await self._system_message(row, "SPONSOR_POST_SUBMITTED")
        await self._event(row, "SPONSOR_POST_SUBMITTED", Party.CREATOR)
        return row

    async def cancel(self, sponsorship_id: uuid.UUID, tenant_id: uuid.UUID) -> MarketSponsorship:
        """The creator gives the sponsored post up before posting: the seller is refunded."""
        row = await self._locked(sponsorship_id)
        self._require_side(row, tenant_id, Party.CREATOR)
        if row.state != SponsorshipState.FUNDED:
            raise _state_conflict(row, SponsorshipState.FUNDED)
        await self._refund(row, SponsorshipEnd.CREATOR_CANCELLED)
        await self._system_message(row, "SPONSOR_CANCELLED")
        await self._event(row, "SPONSOR_CANCELLED", Party.CREATOR)
        return row

    # ------------------------------------------------------------- seller ---

    async def withdraw(self, sponsorship_id: uuid.UUID, tenant_id: uuid.UUID) -> MarketSponsorship:
        row = await self._locked(sponsorship_id)
        self._require_side(row, tenant_id, Party.SELLER)
        if row.state != SponsorshipState.OFFERED:
            raise _closed(row)
        await self._close(row, SponsorshipEnd.WITHDRAWN)
        await self._system_message(row, "SPONSOR_WITHDRAWN")
        await self._event(row, "SPONSOR_WITHDRAWN", Party.SELLER)
        return row

    async def approve(self, sponsorship_id: uuid.UUID, tenant_id: uuid.UUID) -> MarketSponsorship:
        row = await self._locked(sponsorship_id)
        self._require_side(row, tenant_id, Party.SELLER)
        if row.state != SponsorshipState.POST_SUBMITTED:
            raise _state_conflict(row, SponsorshipState.POST_SUBMITTED)
        await self._release(row, row.fee_paisa, SponsorshipEnd.APPROVED)
        await self._system_message(row, "SPONSOR_APPROVED")
        await self._event(row, "SPONSOR_RELEASED", Party.SELLER)
        return row

    async def request_changes(
        self, sponsorship_id: uuid.UUID, tenant_id: uuid.UUID, note: str
    ) -> MarketSponsorship:
        row = await self._locked(sponsorship_id)
        self._require_side(row, tenant_id, Party.SELLER)
        if row.state != SponsorshipState.POST_SUBMITTED:
            raise _state_conflict(row, SponsorshipState.POST_SUBMITTED)
        text = _text(note, MAX_NOTE, field="note")
        if row.change_requests >= MAX_CHANGE_REQUESTS:
            raise ConflictError(
                "Approve the post or open a dispute",
                details={"reason": "change_limit", "limit": MAX_CHANGE_REQUESTS},
                message_bn="পোস্টটি অনুমোদন করুন বা বিরোধ খুলুন",
            )
        now = utc_now()
        row.change_requests += 1
        row.change_note = text
        row.state = SponsorshipState.FUNDED
        row.review_due_at = None
        floor = now + timedelta(days=RESUBMIT_DAYS)
        if row.post_due_at is None or row.post_due_at < floor:
            row.post_due_at = floor
        row.version += 1
        await self._db.flush()
        await self._system_message(row, "SPONSOR_CHANGES_REQUESTED")
        await self._event(row, "SPONSOR_CHANGES_REQUESTED", Party.SELLER)
        return row

    async def require_post_free(self, post_id: uuid.UUID) -> None:
        """A post under review (or in a dispute) cannot be removed."""
        held = await self._db.scalar(
            sa.select(MarketSponsorship.id).where(
                MarketSponsorship.post_id == post_id,
                MarketSponsorship.state.in_(
                    (SponsorshipState.POST_SUBMITTED, SponsorshipState.DISPUTED)
                ),
            )
        )
        if held is not None:
            raise ConflictError(
                "This post is waiting for the seller's approval",
                details={"reason": "sponsored_post_in_review"},
                message_bn="পোস্টটি বিক্রেতার অনুমোদনের অপেক্ষায়",
            )

    # ----------------------------------------------------------- disputes ---

    async def _for_dispute(self, contract_id: uuid.UUID, states: tuple[str, ...]) -> list[Any]:
        with allow_cross_tenant("market sponsorship: the contract's sponsored posts"):
            return list(
                (
                    await self._db.scalars(
                        sa.select(MarketSponsorship)
                        .where(
                            MarketSponsorship.contract_id == contract_id,
                            MarketSponsorship.state.in_(states),
                        )
                        .with_for_update()
                    )
                ).all()
            )

    async def has_disputed(self, dispute_id: uuid.UUID) -> bool:
        with allow_cross_tenant("market sponsorship: held by a dispute"):
            found = await self._db.scalar(
                sa.select(MarketSponsorship.id).where(
                    MarketSponsorship.dispute_id == dispute_id,
                    MarketSponsorship.state == SponsorshipState.DISPUTED,
                )
            )
        return found is not None

    async def on_dispute_opened(self, dispute: Any) -> int:
        """A deal dispute holds the contract's funded sponsorships."""
        if dispute.contract_id is None or str(dispute.kind) not in DISPUTE_KINDS:
            return 0
        rows = await self._for_dispute(
            dispute.contract_id, (SponsorshipState.FUNDED, SponsorshipState.POST_SUBMITTED)
        )
        for row in rows:
            row.disputed_from = row.state
            row.state = SponsorshipState.DISPUTED
            row.dispute_id = dispute.id
            row.version += 1
        await self._db.flush()
        return len(rows)

    async def _restore(self, row: MarketSponsorship) -> None:
        now = utc_now()
        row.state = row.disputed_from or SponsorshipState.FUNDED
        row.disputed_from = None
        row.dispute_id = None
        if row.state == SponsorshipState.POST_SUBMITTED:
            floor = now + timedelta(days=1)
            if row.review_due_at is None or row.review_due_at < floor:
                row.review_due_at = floor
        else:
            floor = now + timedelta(days=RESUBMIT_DAYS)
            if row.post_due_at is None or row.post_due_at < floor:
                row.post_due_at = floor
        row.version += 1
        await self._db.flush()

    async def _held(self, dispute: Any) -> list[MarketSponsorship]:
        if dispute.contract_id is None:
            return []
        return [
            row
            for row in await self._for_dispute(dispute.contract_id, (SponsorshipState.DISPUTED,))
            if row.dispute_id == dispute.id
        ]

    async def on_dispute_withdrawn(self, dispute: Any) -> int:
        rows = await self._held(dispute)
        for row in rows:
            await self._restore(row)
        return len(rows)

    async def after_dispute(
        self,
        dispute: Any,
        *,
        outcome: str,
        adjustment_direction: str | None,
        adjustment_paisa: int,
    ) -> int:
        """Mediation's decision on the money a dispute held (§3.11)."""
        rows = await self._held(dispute)
        by_seller = str(dispute.opened_by_side) == Party.SELLER
        for row in rows:
            if outcome == "PARTIAL":
                if str(adjustment_direction or "") != "CREDIT_CREATOR" or adjustment_paisa <= 0:
                    raise ValidationError(
                        "Give the creator's share of the sponsored fee",
                        details={"field": "adjustment_paisa", "reason": "sponsor_share"},
                    )
                await self._release(row, adjustment_paisa, SponsorshipEnd.DISPUTE)
                await self._event(row, "SPONSOR_RELEASED", Party.SYSTEM)
            elif (outcome == "UPHELD") == by_seller:
                # Upheld for the seller: no fee for the post.
                await self._refund(row, SponsorshipEnd.DISPUTE)
                await self._event(row, "SPONSOR_REFUNDED", Party.SYSTEM)
            elif outcome == "UPHELD" or by_seller:
                # Upheld for the creator, or the seller's complaint rejected.
                await self._release(row, row.fee_paisa, SponsorshipEnd.DISPUTE)
                await self._event(row, "SPONSOR_RELEASED", Party.SYSTEM)
            else:
                # A creator's complaint rejected: the deal goes on where it was.
                await self._restore(row)
        return len(rows)

    # ----------------------------------------------------------------- jobs ---

    async def _due(self, state: SponsorshipState, column: Any, now: datetime) -> list[Any]:
        return list(
            (
                await self._db.scalars(
                    sa.select(MarketSponsorship)
                    .where(MarketSponsorship.state == state, column <= now)
                    .order_by(column)
                    .limit(_DUE_BATCH)
                    .with_for_update(skip_locked=True)
                )
            ).all()
        )

    async def run_due(self, now: datetime | None = None) -> dict[str, int]:
        """Expired offers close, missed posts refund, unanswered posts are approved."""
        now = now or utc_now()
        counts = {"expired": 0, "post_missed": 0, "auto_approved": 0}
        for row in await self._due(
            SponsorshipState.OFFERED, MarketSponsorship.offer_expires_at, now
        ):
            await self._close(row, SponsorshipEnd.EXPIRED)
            await self._event(row, "SPONSOR_EXPIRED", Party.SYSTEM)
            counts["expired"] += 1
        for row in await self._due(SponsorshipState.FUNDED, MarketSponsorship.post_due_at, now):
            await self._refund(row, SponsorshipEnd.POST_MISSED)
            await self._system_message(row, "SPONSOR_POST_MISSED")
            await self._event(row, "SPONSOR_REFUNDED", Party.SYSTEM)
            counts["post_missed"] += 1
        for row in await self._due(
            SponsorshipState.POST_SUBMITTED, MarketSponsorship.review_due_at, now
        ):
            await self._release(row, row.fee_paisa, SponsorshipEnd.AUTO_APPROVED)
            await self._system_message(row, "SPONSOR_AUTO_APPROVED")
            await self._event(row, "SPONSOR_RELEASED", Party.SYSTEM)
            await self._event(row, "SPONSOR_AUTO_APPROVED", Party.SYSTEM)
            counts["auto_approved"] += 1
        return counts


async def market_sponsorships_due(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """WP-M6.4 job (every 15 minutes): offers past 14 days, posts past due, posts
    the seller did not answer in 3 days. Bounded batches, idempotent."""
    from app.core.config import get_settings
    from app.db.session import system_session

    async with system_session("market: sponsored posts due") as db:
        counts = await SponsorshipService(db, get_settings()).run_due()
    log.info("market sponsorships due", extra=counts)
    return counts
