"""Deal chat: threads, messages, offers (WP-M2.2, spec §3.2 CUSTOM, §3.14).

* One thread per (listing, creator). A creator opens it from a live deal; a
  seller opens it with a creator who has finished onboarding.
* Text is masked **on write** until an ACTIVE contract exists between the two
  workspaces (decision M15): the stored body is the masked one.
* An offer is a message carrying ``TermsV1``: the offered commission on the
  listing's other terms as they are that moment, so both sides see and accept
  the whole deal. The other side accepts (a new contract, or a new version of
  the existing one), declines or counters. A newer offer in the thread
  supersedes any open one.
* Each side has an unread counter; ``market.message.created`` notifies the
  recipient (pushes follow the market caps and quiet hours).
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import AppError, ConflictError, ErrorCode, NotFoundError, ValidationError
from app.db.tenancy import allow_cross_tenant
from app.market.ai import MarketAi
from app.market.contracts import ContractService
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
from app.market.listings import image_type
from app.market.masking import mask_contacts
from app.market.terms import TermsV1, check_bounds, with_commission_of

__all__ = ["MAX_ATTACHMENT_BYTES", "MAX_BODY", "ThreadService"]

MAX_BODY = 2000
#: Text messages the smart-reply model reads (WP-M6.3).
SMART_REPLY_CONTEXT = 10
#: Images in deal chat, as the spec allows (≤ 5 MB).
MAX_ATTACHMENT_BYTES = 5_000_000


def _side_of(thread: MarketThread, tenant_id: uuid.UUID) -> Party:
    if tenant_id == thread.seller_tenant_id:
        return Party.SELLER
    if tenant_id == thread.creator_tenant_id:
        return Party.CREATOR
    raise NotFoundError("Thread not found")  # pragma: no cover - the party guard filters first


class ThreadService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self._db = db
        self._settings = settings
        self._contracts = ContractService(db, settings)

    # ---------------------------------------------------------------- open ---

    async def open(
        self,
        tenant_id: uuid.UUID,
        *,
        listing_id: uuid.UUID,
        creator_tenant_id: uuid.UUID | None = None,
        creator_handle: str | None = None,
    ) -> MarketThread:
        listing = await self._contracts.listing(listing_id)
        if listing.tenant_id == tenant_id:
            if creator_tenant_id is None and creator_handle:
                creator_tenant_id = (
                    await self._contracts.creator_by_handle(creator_handle)
                ).tenant_id
            if creator_tenant_id is None:
                raise ValidationError(
                    "Choose a creator", details={"field": "creator", "reason": "required"}
                )
            profile = await self._contracts.profile(creator_tenant_id)
            if profile is None or profile.onboarding_completed_at is None:
                raise NotFoundError("Creator not found")
        else:
            # A creator opens a thread about a live deal (or one it has a contract on).
            creator_tenant_id = tenant_id
            if listing.status != "ACTIVE":
                has_contract = await self._db.scalar(
                    sa.select(MarketContract.id).where(
                        MarketContract.listing_id == listing.id,
                        MarketContract.creator_tenant_id == tenant_id,
                    )
                )
                if has_contract is None:
                    raise NotFoundError("Deal not found")
        await self._contracts.require_not_self(listing.tenant_id, creator_tenant_id)
        thread = await self._db.scalar(
            sa.select(MarketThread).where(
                MarketThread.listing_id == listing.id,
                MarketThread.creator_tenant_id == creator_tenant_id,
            )
        )
        if thread is not None:
            return thread
        contract_id = await self._db.scalar(
            sa.select(MarketContract.id).where(
                MarketContract.listing_id == listing.id,
                MarketContract.creator_tenant_id == creator_tenant_id,
                MarketContract.status.in_((ContractStatus.ACTIVE, ContractStatus.PAUSED)),
            )
        )
        thread = MarketThread(
            seller_tenant_id=listing.tenant_id,
            creator_tenant_id=creator_tenant_id,
            listing_id=listing.id,
            contract_id=contract_id,
            seller_unread=0,
            creator_unread=0,
        )
        self._db.add(thread)
        await self._db.flush()
        return thread

    async def threads(self) -> list[MarketThread]:
        return list(
            (
                await self._db.scalars(
                    sa.select(MarketThread)
                    .order_by(
                        MarketThread.last_message_at.desc().nulls_last(),
                        MarketThread.created_at.desc(),
                    )
                    .limit(200)
                )
            ).all()
        )

    async def get(self, thread_id: uuid.UUID) -> MarketThread:
        thread = await self._db.get(MarketThread, thread_id)
        if thread is None:
            raise NotFoundError("Thread not found")
        return thread

    async def last_messages(self, thread_ids: list[uuid.UUID]) -> dict[uuid.UUID, MarketMessage]:
        if not thread_ids:
            return {}
        latest = (
            sa.select(MarketMessage.thread_id, sa.func.max(MarketMessage.created_at).label("at"))
            .where(MarketMessage.thread_id.in_(thread_ids))
            .group_by(MarketMessage.thread_id)
            .subquery()
        )
        rows = (
            await self._db.scalars(
                sa.select(MarketMessage).join(
                    latest,
                    sa.and_(
                        MarketMessage.thread_id == latest.c.thread_id,
                        MarketMessage.created_at == latest.c.at,
                    ),
                )
            )
        ).all()
        return {row.thread_id: row for row in rows}

    async def messages(
        self, thread_id: uuid.UUID, tenant_id: uuid.UUID, *, limit: int = 50
    ) -> tuple[MarketThread, list[MarketMessage]]:
        """The newest ``limit`` messages, oldest first; the reader's side is marked read."""
        thread = await self.get(thread_id)
        side = _side_of(thread, tenant_id)
        rows = list(
            (
                await self._db.scalars(
                    sa.select(MarketMessage)
                    .where(MarketMessage.thread_id == thread.id)
                    .order_by(MarketMessage.created_at.desc(), MarketMessage.id.desc())
                    .limit(limit)
                )
            ).all()
        )
        if side is Party.SELLER and thread.seller_unread:
            thread.seller_unread = 0
        elif side is Party.CREATOR and thread.creator_unread:
            thread.creator_unread = 0
        await self._db.flush()
        return thread, list(reversed(rows))

    @staticmethod
    def deal_id(thread: MarketThread) -> uuid.UUID:
        """The listing a commission offer is about; a hire's chat has none."""
        if thread.listing_id is None:
            raise ConflictError(
                "Commission offers belong to a deal's chat",
                details={"reason": "hire_thread"},
                message_bn="কমিশনের অফার ডিলের চ্যাটে দিন",
            )
        return thread.listing_id

    async def unmasked(self, thread: MarketThread) -> bool:
        """Contact details flow freely once the two have an ACTIVE contract, or a V6
        hire the creator accepted (spec V6 §2.10.1)."""
        from app.hires.models import STARTED, Hire, HireState

        hired = await self._db.scalar(
            sa.select(Hire.id)
            .where(
                Hire.seller_tenant_id == thread.seller_tenant_id,
                Hire.creator_tenant_id == thread.creator_tenant_id,
                Hire.state.in_((HireState.ACCEPTED, *STARTED)),
            )
            .limit(1)
        )
        if hired is not None:
            return True
        return (
            await self._db.scalar(
                sa.select(MarketContract.id)
                .where(
                    MarketContract.seller_tenant_id == thread.seller_tenant_id,
                    MarketContract.creator_tenant_id == thread.creator_tenant_id,
                    MarketContract.status == ContractStatus.ACTIVE,
                )
                .limit(1)
            )
        ) is not None

    # -------------------------------------------------------- smart replies ---

    async def smart_replies(
        self, thread_id: uuid.UUID, tenant_id: uuid.UUID, ai: MarketAi
    ) -> list[str]:
        """WP-M6.3: three replies to pick from (never sent by themselves).

        The model reads the listing title and the last :data:`SMART_REPLY_CONTEXT`
        text messages as stored (masked before a contract); the answer is masked
        again while the thread is masked, so a suggestion never carries a
        contact detail the chat would hide. Off, out of allowance or down → ``[]``.
        """
        from app.market.models import MarketListing

        thread = await self.get(thread_id)
        side = _side_of(thread, tenant_id)
        rows = list(
            (
                await self._db.scalars(
                    sa.select(MarketMessage)
                    .where(
                        MarketMessage.thread_id == thread.id,
                        MarketMessage.kind == str(MessageKind.TEXT),
                    )
                    .order_by(MarketMessage.created_at.desc(), MarketMessage.id.desc())
                    .limit(SMART_REPLY_CONTEXT)
                )
            ).all()
        )
        with allow_cross_tenant("market chat: the deal's title for smart replies"):
            title = await self._db.scalar(
                sa.select(MarketListing.title_en).where(MarketListing.id == thread.listing_id)
            )
        messages = [
            ("me" if row.sender_tenant_id == tenant_id else "them", row.body or "")
            for row in reversed(rows)
            if row.body
        ]
        answer = await ai.smart_replies(
            tenant_id, side=str(side), listing_title=title or "", messages=messages
        )
        if answer is None:
            return []
        if await self.unmasked(thread):
            return answer.replies
        return [mask_contacts(reply).text for reply in answer.replies]

    # ---------------------------------------------------------------- write ---

    async def _post(
        self,
        thread: MarketThread,
        side: Party,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID | None,
        kind: MessageKind,
        body: str | None,
        masked: bool = False,
        offer_terms: dict[str, Any] | None = None,
        reply_to: uuid.UUID | None = None,
        attachments: list[str] | None = None,
    ) -> MarketMessage:
        message = MarketMessage(
            seller_tenant_id=thread.seller_tenant_id,
            creator_tenant_id=thread.creator_tenant_id,
            thread_id=thread.id,
            sender_tenant_id=tenant_id,
            sender_user_id=user_id,
            kind=kind,
            body=body,
            body_masked=masked,
            offer_terms=offer_terms,
            offer_state=OfferState.OPEN if kind == MessageKind.OFFER else None,
            offer_reply_to=reply_to,
            attachments=attachments or [],
        )
        self._db.add(message)
        thread.last_message_at = utc_now()
        if side is Party.SELLER:
            thread.creator_unread = MarketThread.creator_unread + 1
        else:
            thread.seller_unread = MarketThread.seller_unread + 1
        await self._db.flush()
        await self._db.refresh(thread)
        recipient = thread.creator_tenant_id if side is Party.SELLER else thread.seller_tenant_id
        await enqueue(
            self._db,
            OutboxTopic.MARKET_MESSAGE_CREATED,
            {
                "thread_id": str(thread.id),
                "message_id": str(message.id),
                "kind": str(kind),
                "to": str(Party.CREATOR if side is Party.SELLER else Party.SELLER),
            },
            tenant_id=recipient,
        )
        return message

    async def send(
        self, thread_id: uuid.UUID, tenant_id: uuid.UUID, user_id: uuid.UUID, body: str
    ) -> MarketMessage:
        thread = await self.get(thread_id)
        side = _side_of(thread, tenant_id)
        text = (body or "").strip()
        if not text:
            raise ValidationError(
                "Write a message", details={"field": "body", "reason": "required"}
            )
        if len(text) > MAX_BODY:
            raise ValidationError(
                "The message is too long", details={"field": "body", "reason": "length"}
            )
        masked = False
        if not await self.unmasked(thread):
            result = mask_contacts(text)
            text, masked = result.text, result.masked
        return await self._post(
            thread,
            side,
            tenant_id=tenant_id,
            user_id=user_id,
            kind=MessageKind.TEXT,
            body=text,
            masked=masked,
        )

    async def attach(
        self, thread_id: uuid.UUID, tenant_id: uuid.UUID, user_id: uuid.UUID, content: bytes
    ) -> MarketMessage:
        thread = await self.get(thread_id)
        side = _side_of(thread, tenant_id)
        if len(content) > MAX_ATTACHMENT_BYTES:
            raise ValidationError(
                "The image is larger than 5 MB",
                details={"field": "image", "reason": "size"},
                message_bn="ছবিটি ৫ MB-এর বেশি",
            )
        kind = image_type(content)
        if kind is None:
            raise ValidationError(
                "Use a JPEG, PNG or WebP image",
                details={"field": "image", "reason": "type"},
                message_bn="JPEG, PNG বা WebP ছবি দিন",
            )
        if not self._settings.r2_configured:
            raise AppError(
                "Images cannot be stored right now", code=ErrorCode.AUDIO_STORAGE_NOT_CONFIGURED
            )
        from app.common.object_storage import ObjectStorage

        content_type, extension = kind
        key = f"market/threads/{thread.id}/{uuid.uuid4().hex}.{extension}"
        await ObjectStorage(self._settings).put(key, content, content_type)
        return await self._post(
            thread,
            side,
            tenant_id=tenant_id,
            user_id=user_id,
            kind=MessageKind.ATTACHMENT,
            body=None,
            attachments=[key],
        )

    # --------------------------------------------------------------- offers ---

    async def _offer_terms(
        self, thread: MarketThread, raw: Any, *, on_listing: bool = False
    ) -> TermsV1:
        """``on_listing``: only the commission is taken from ``raw``, the rest from the deal."""
        try:
            terms = TermsV1.model_validate(raw)
        except Exception as exc:  # pydantic.ValidationError
            raise ValidationError(
                "The offer terms are not valid",
                details={"field": "terms", "reason": "shape"},
                message_bn="অফারের শর্ত সঠিক নয়",
            ) from exc
        listing = await self._contracts.listing(self.deal_id(thread))
        if on_listing and (own := await self._contracts.listing_terms(listing)) is not None:
            terms = with_commission_of(own, terms)
        problems = check_bounds(
            terms, price_paisa=listing.display_price_paisa, settings=self._settings
        )
        if problems:
            raise ValidationError(
                "The offer is outside the marketplace limits",
                details={"field": "terms", "reason": problems[0], "problems": problems},
                message_bn="অফারটি মার্কেটপ্লেসের সীমার বাইরে",
            )
        return terms

    async def _supersede_open_offers(self, thread: MarketThread) -> None:
        rows = (
            await self._db.scalars(
                sa.select(MarketMessage).where(
                    MarketMessage.thread_id == thread.id,
                    MarketMessage.kind == MessageKind.OFFER,
                    MarketMessage.offer_state == OfferState.OPEN,
                )
            )
        ).all()
        for row in rows:
            row.offer_state = OfferState.SUPERSEDED

    async def offer(
        self,
        thread_id: uuid.UUID,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        raw_terms: Any,
        *,
        reply_to: uuid.UUID | None = None,
    ) -> MarketMessage:
        thread = await self.get(thread_id)
        side = _side_of(thread, tenant_id)
        terms = await self._offer_terms(thread, raw_terms, on_listing=True)
        await self._supersede_open_offers(thread)
        if terms.basis == "FIXED":
            summary = f"OFFER FIXED {terms.fixed_paisa_per_unit}"
        else:
            summary = f"OFFER PERCENT {terms.rate_bps}"
        return await self._post(
            thread,
            side,
            tenant_id=tenant_id,
            user_id=user_id,
            kind=MessageKind.OFFER,
            body=summary,
            offer_terms=terms.dump(),
            reply_to=reply_to,
        )

    async def _open_offer(
        self, message_id: uuid.UUID, tenant_id: uuid.UUID
    ) -> tuple[MarketMessage, MarketThread, Party]:
        message = await self._db.get(MarketMessage, message_id)
        if message is None or message.kind != MessageKind.OFFER:
            raise NotFoundError("Offer not found")
        thread = await self.get(message.thread_id)
        side = _side_of(thread, tenant_id)
        if message.offer_state != OfferState.OPEN:
            raise AppError(
                code=ErrorCode.MARKET_OFFER_CLOSED, details={"reason": str(message.offer_state)}
            )
        if message.sender_tenant_id == tenant_id:
            raise ConflictError(
                "The other side answers your offer",
                details={"reason": "own_offer"},
                message_bn="আপনার অফারের উত্তর অন্য পক্ষ দেবে",
            )
        return message, thread, side

    async def accept_offer(
        self, message_id: uuid.UUID, tenant_id: uuid.UUID, user_id: uuid.UUID
    ) -> tuple[MarketMessage, MarketContract]:
        message, thread, side = await self._open_offer(message_id, tenant_id)
        terms = TermsV1.model_validate(message.offer_terms)
        listing = await self._contracts.listing(self.deal_id(thread), lock=True)
        existing = await self._db.scalar(
            sa.select(MarketContract).where(
                MarketContract.listing_id == listing.id,
                MarketContract.creator_tenant_id == thread.creator_tenant_id,
                MarketContract.status.in_((ContractStatus.ACTIVE, ContractStatus.PAUSED)),
            )
        )
        if existing is not None:
            contract = await self._contracts.apply_offer(existing, terms, actor=side)
        else:
            if side is Party.CREATOR:
                await self._contracts.require_ready(tenant_id)
            contract = await self._contracts.start(
                listing,
                thread.creator_tenant_id,
                source=ContractSource.CUSTOM_OFFER,
                terms=terms,
                terms_version=0,
                origin=TermsOrigin.PRIVATE,
                actor=side,
            )
        message.offer_state = OfferState.ACCEPTED
        thread.contract_id = contract.id
        await self._db.flush()
        await self._contracts.system_message(thread, "OFFER_ACCEPTED")
        return message, contract

    async def decline_offer(self, message_id: uuid.UUID, tenant_id: uuid.UUID) -> MarketMessage:
        message, thread, _side = await self._open_offer(message_id, tenant_id)
        message.offer_state = OfferState.DECLINED
        await self._db.flush()
        await self._contracts.system_message(thread, "OFFER_DECLINED")
        return message

    async def counter_offer(
        self, message_id: uuid.UUID, tenant_id: uuid.UUID, user_id: uuid.UUID, raw_terms: Any
    ) -> MarketMessage:
        message, thread, _side = await self._open_offer(message_id, tenant_id)
        # Validate before closing the old one.
        await self._offer_terms(thread, raw_terms, on_listing=True)
        message.offer_state = OfferState.COUNTERED
        await self._db.flush()
        return await self.offer(thread.id, tenant_id, user_id, raw_terms, reply_to=message.id)
