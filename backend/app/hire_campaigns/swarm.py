"""Swarm campaigns (V6 WP-H4, spec §5, H12, §2.10.7).

One brief, one fixed FLAT price, ``slots`` creators. Never an auction (H12): a
creator who meets the requirements **joins** and is hired at once.

* **Publish** moves ``slots × (price + seller fee)`` from the wallet into the
  reserve (``HIRE_FUND``, one entry per campaign); the fee rate is frozen on the
  campaign so every slot costs the same.
* **Join**: the requirements, the creator's capacity and 18+ (as any hire), one
  slot per creator; the hire is ACCEPTED and FUNDED from that money at once.
* A swarm hire cancelled while the intake is open gives its money back to the
  campaign and its slot is free again; later, it is refunded like any hire.
* When the intake ends (``apply_until``, close or cancel) the unfilled slots'
  money goes back to the wallet (``HIRE_REFUND``).

Money only moves with ``market_escrow_enabled`` (fake rail until the payment
partner: ``BLOCKED: PAYMENT_PARTNER_REQUIRED`` for live use).
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import AppError, ConflictError, ErrorCode, NotFoundError, ValidationError
from app.db.tenancy import allow_cross_tenant
from app.fees import rates as fee_rates
from app.hire_campaigns.brief import Brief
from app.hire_campaigns.models import (
    HireCampaign,
    HireCampaignState,
    SlotState,
    SwarmSlot,
)
from app.hires.events import campaign_event
from app.hires.models import Hire
from app.hires.settlement import fee_paisa
from app.hires.terms import funding_paisa, parse_terms
from app.market_ledger.book import reserve_lines, unreserve_lines
from app.market_ledger.escrow import EscrowService
from app.market_ledger.models import AccountKind, EntryKind
from app.market_ledger.service import LedgerService
from app.payment_rails.port import PaymentRail

__all__ = [
    "SWARM",
    "SwarmService",
    "intake_open",
    "refund_pool",
    "release_slot",
    "slot_price",
    "swarm_view",
]

SWARM = "SWARM"
_REF = "hire_campaign"


def intake_open(campaign: HireCampaign) -> bool:
    """Creators may still join (time and state; a full swarm is still open)."""
    return campaign.state == HireCampaignState.OPEN and campaign.apply_until > utc_now()


def slot_price(campaign: HireCampaign) -> int:
    """The fixed price of one slot (the brief's FLAT terms)."""
    return funding_paisa(parse_terms(campaign.brief.get("fixed_terms") or {}))


def swarm_view(campaign: HireCampaign) -> dict[str, Any] | None:
    """What both sides read about the slots; the money only for the seller's view."""
    if campaign.pricing_mode != SWARM or campaign.slots is None:
        return None
    return {
        "slots": campaign.slots,
        "slots_filled": campaign.slots_filled,
        "slots_left": max(0, campaign.slots - campaign.slots_filled),
        "slot_price_paisa": slot_price(campaign),
    }


async def refund_pool(db: AsyncSession, campaign: HireCampaign, *, actor: str = "SYSTEM") -> int:
    """The intake ended: the money of unfilled slots goes back to the wallet."""
    amount = campaign.swarm_pool_paisa
    if campaign.pricing_mode != SWARM or amount <= 0:
        return 0
    await LedgerService(db).post(
        EntryKind.HIRE_REFUND,
        f"swarm-refund:{campaign.id}",
        unreserve_lines(campaign.tenant_id, amount),
        created_by=actor,
        ref_type=_REF,
        ref_id=campaign.id,
    )
    campaign.swarm_refunded_paisa += amount
    campaign.swarm_pool_paisa = 0
    await db.flush()
    await campaign_event(db, campaign, "SLOTS_REFUNDED")
    return amount


async def release_slot(db: AsyncSession, hire: Hire) -> bool:
    """A swarm hire is cancelled: while the intake is open its money returns to the
    campaign and the slot opens again. ``False`` = refund it to the wallet as usual."""
    if hire.campaign_id is None:
        return False
    with allow_cross_tenant("swarm: the campaign and slot of a cancelled hire"):
        campaign = await db.scalar(
            sa.select(HireCampaign).where(HireCampaign.id == hire.campaign_id).with_for_update()
        )
        slot = await db.scalar(
            sa.select(SwarmSlot).where(
                SwarmSlot.hire_id == hire.id, SwarmSlot.state == SlotState.FILLED
            )
        )
        if campaign is None or slot is None or not intake_open(campaign):
            return False
        campaign.swarm_pool_paisa += hire.reserved_paisa
        campaign.slots_filled = max(0, campaign.slots_filled - 1)
        slot.state = SlotState.RELEASED
        slot.released_at = utc_now()
        hire.reserved_paisa = 0
        await db.flush()
    return True


class SwarmService:
    def __init__(
        self, db: AsyncSession, settings: Settings, *, rail: PaymentRail | None = None
    ) -> None:
        self.db = db
        self.settings = settings
        self.rail = rail
        self.ledger = LedgerService(db)

    async def _cost(self, campaign: HireCampaign) -> tuple[int, fee_rates.Rates]:
        brief = Brief.model_validate(campaign.brief)
        if brief.slots is None:
            raise ValidationError("A swarm needs slots", details={"field": "slots"})
        rates = await fee_rates.current(self.db, campaign.tenant_id)
        price = slot_price(campaign)
        return brief.slots * (price + fee_paisa(price, rates.seller_fee_bps)), rates

    async def check_wallet(self, campaign: HireCampaign) -> int:
        """ESCROW on and enough in the wallet for every slot and its fee."""
        await EscrowService(self.db, self.settings, rail=self.rail).require_enabled(
            campaign.tenant_id
        )
        cost, _rates = await self._cost(campaign)
        await self.ledger.lock(campaign.tenant_id, AccountKind.SELLER_WALLET)
        wallet = await self.ledger.balance(campaign.tenant_id, AccountKind.SELLER_WALLET)
        if wallet < cost:
            raise AppError(
                code=ErrorCode.MARKET_INSUFFICIENT_BALANCE,
                details={"available_paisa": wallet, "needed_paisa": cost},
            )
        return cost

    async def fund(self, campaign: HireCampaign, *, actor: str = "SYSTEM") -> None:
        """The campaign opens: every slot's price and fee into the reserve (§2.10.7)."""
        if campaign.pricing_mode != SWARM or campaign.swarm_funded_paisa > 0:
            return
        cost = await self.check_wallet(campaign)
        _cost, rates = await self._cost(campaign)
        await self.ledger.post(
            EntryKind.HIRE_FUND,
            f"swarm-fund:{campaign.id}",
            reserve_lines(campaign.tenant_id, cost),
            created_by=actor,
            ref_type=_REF,
            ref_id=campaign.id,
        )
        campaign.swarm_fee_bps = rates.seller_fee_bps
        campaign.pricing_version_id = rates.version_id
        campaign.swarm_funded_paisa = cost
        campaign.swarm_pool_paisa = cost
        campaign.slots = Brief.model_validate(campaign.brief).slots
        await self.db.flush()

    async def join(
        self,
        campaign_id: uuid.UUID,
        creator_tenant_id: uuid.UUID,
        *,
        platform: str | None,
        user_id: uuid.UUID,
    ) -> tuple[SwarmSlot, Hire]:
        from app.hire_campaigns.bids import BidService
        from app.hires.service import HireService
        from app.market.contracts import ContractService

        bids = BidService(self.db, self.settings)
        campaign, items = await bids.campaign_for_creator(campaign_id, creator_tenant_id)
        if campaign.pricing_mode != SWARM:
            raise ConflictError(
                "This campaign takes applications or bids",
                code=ErrorCode.HIRE_INVALID_STATE,
                details={"reason": "not_swarm"},
                message_bn="এই ক্যাম্পেইনে আবেদন বা বিড করতে হয়",
            )
        with allow_cross_tenant("swarm join: lock the campaign's slots"):
            await self.db.execute(
                sa.select(HireCampaign.id).where(HireCampaign.id == campaign.id).with_for_update()
            )
            await self.db.refresh(campaign)
        if not intake_open(campaign):
            raise ConflictError(
                code=ErrorCode.HIRE_INVALID_STATE, details={"state": "apply_until_past"}
            )
        if campaign.slots is None or campaign.slots_filled >= campaign.slots:
            raise ConflictError(
                "Every slot is taken",
                code=ErrorCode.HIRE_INVALID_STATE,
                details={"reason": "slots_full"},
                message_bn="সব স্লট পূর্ণ হয়ে গেছে",
            )
        await ContractService(self.db, self.settings).require_not_self(
            campaign.tenant_id, creator_tenant_id
        )
        problems = await bids.reasons(campaign, creator_tenant_id)
        if problems:
            raise AppError(code=ErrorCode.MARKET_NOT_ELIGIBLE, details={"reasons": problems})
        item = items[0] if items else None
        if item is None:
            raise NotFoundError()
        if item.platforms and platform not in item.platforms:
            raise ValidationError(
                "Pick one of the brief's platforms",
                details={"field": "platform", "reason": "not_in_brief"},
                message_bn="ব্রিফের একটি প্ল্যাটফর্ম বেছে নিন",
            )
        if not item.platforms:
            platform = None
        with allow_cross_tenant("swarm join: one slot per creator"):
            taken = await self.db.scalar(
                sa.select(SwarmSlot.id).where(
                    SwarmSlot.campaign_id == campaign.id,
                    SwarmSlot.creator_tenant_id == creator_tenant_id,
                )
            )
        if taken is not None:
            raise ConflictError(
                "You already have a slot here",
                details={"reason": "joined"},
                message_bn="এখানে আপনার একটি স্লট আছে",
            )
        hire = await HireService(self.db, self.settings, rail=self.rail).from_swarm(
            campaign, item, creator_tenant_id, platform=platform, user_id=user_id
        )
        # The seller's campaign row changes in the creator's request: sanctioned here.
        with allow_cross_tenant("swarm join: the campaign's slot count and money"):
            campaign.swarm_pool_paisa -= hire.reserved_paisa
            campaign.slots_filled += 1
            slot = SwarmSlot(
                seller_tenant_id=campaign.tenant_id,
                creator_tenant_id=creator_tenant_id,
                campaign_id=campaign.id,
                position=campaign.slots_filled,
                platform=platform,
                hire_id=hire.id,
                state=SlotState.FILLED,
                joined_at=utc_now(),
            )
            try:
                async with self.db.begin_nested():
                    self.db.add(slot)
                    await self.db.flush()
            except IntegrityError as exc:  # pragma: no cover - the lock above serialises joins
                raise ConflictError(
                    "You already have a slot here", details={"reason": "joined"}
                ) from exc
        return slot, hire

    async def slots(self, campaign_id: uuid.UUID) -> list[SwarmSlot]:
        rows = await self.db.scalars(
            sa.select(SwarmSlot)
            .where(SwarmSlot.campaign_id == campaign_id)
            .order_by(SwarmSlot.joined_at)
        )
        return [*rows.all()]
