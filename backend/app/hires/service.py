"""Hires from the offer to secured money (V6 WP-H2.3, spec §2.5-§2.7, §2.10).

A hire starts from an accepted **bid** or application, or as a **direct** offer (a
rate-card package or custom terms):

* a direct offer waits for the creator (``HIRE_ACCEPT_HOURS``); a bid is the
  creator's yes already, so accepting it makes an ACCEPTED hire at once — except
  an unprotected one, which both sides must agree to in so many words (§2.7);
* **ESCROW**: the seller funds the price or the cap plus the seller fee from the
  wallet into the reserve (``HIRE_FUND``) → FUNDED;
* **DIRECT-Unprotected**: the seller pays an advance (at most half) to the creator
  and the creator says it arrived → CONFIRMED (without an advance: at once);
* **commission only** (CPA): nothing to fund → CONFIRMED at once.

When it starts the hire gets its link and code and, for a CPA part, its V5 contract.
Until a draft is in, either side may cancel: everything funded goes back (§2.6).
Every step is a state in :data:`app.hires.models.TRANSITIONS`, an append-only
``hire_events`` row and a ``hire.changed`` event.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import DHAKA, business_date, utc_now
from app.core.config import Settings
from app.core.errors import AppError, ConflictError, ErrorCode, NotFoundError, ValidationError
from app.core.ids import new_id
from app.creator_profiles.models import RateCard, RateCardPackage
from app.creator_profiles.service import cpm_allowed, validated_terms
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.fees import rates as fee_rates
from app.fees.quote import DealType
from app.hire_campaigns.brief import Brief
from app.hire_campaigns.models import (
    BidState,
    HireCampaign,
    HireCampaignBid,
    HireCampaignItem,
    HireCampaignState,
)
from app.hire_campaigns.service import sync_phase
from app.hires import tracking
from app.hires.access import protection_for, require_creator
from app.hires.events import hire_event
from app.hires.formats import CPM_MODELS, get_formats
from app.hires.models import (
    BEFORE_DRAFT,
    STARTED,
    TRANSITIONS,
    Hire,
    HireEvent,
    HireMilestone,
    HireSource,
    HireState,
    MilestoneKind,
    MilestoneState,
    Protection,
)
from app.hires.settlement import fee_paisa
from app.hires.terms import (
    AnyTerms,
    CpaTerms,
    FlatTerms,
    HybridTerms,
    funding_paisa,
    parse_terms,
    pricing_models,
)
from app.hires.threads import hire_thread
from app.market.contracts import ContractService
from app.market.deal_models import (
    ContractSource,
    ContractStatus,
    MarketContract,
    Party,
    TermsOrigin,
)
from app.market.masking import mask_contacts
from app.market.models import MarketListing
from app.market.taxonomy import get_taxonomy
from app.market.terms import TermsV1, check_bounds
from app.market_ledger.book import reserve_lines, unreserve_lines
from app.market_ledger.escrow import EscrowService
from app.market_ledger.models import AccountKind, EntryKind
from app.market_ledger.service import LedgerService
from app.payment_rails.port import PaymentRail
from app.products.models import Product
from app.promotions.engine import Deal, Promotions
from app.promotions.offers import OfferService

__all__ = ["MAX_ADVANCE_BPS", "HireService", "end_of_day", "payer_of", "side_of"]

S = HireState
MAX_ADVANCE_BPS = 5000
_REF = "hire"
#: What a creator keeps reading from the campaign's brief; never the seller's budget.
_BRIEF_KEYS = (
    "objective",
    "category",
    "key_messages",
    "dos",
    "donts",
    "references",
    "samples_offered",
)


def end_of_day(day: date) -> datetime:
    """The last second of a Bangladesh day: a draft "by Friday" may come on Friday."""
    return datetime.combine(day, time(23, 59, 59), tzinfo=DHAKA)


def side_of(hire: Hire, tenant_id: uuid.UUID) -> Party:
    return Party.SELLER if tenant_id == hire.seller_tenant_id else Party.CREATOR


def payer_of(kind: str) -> Party:
    return Party.CREATOR if kind == MilestoneKind.RETURN else Party.SELLER


def _state_error(state: str, **details: Any) -> ConflictError:
    return ConflictError(code=ErrorCode.HIRE_INVALID_STATE, details={"state": state, **details})


def _consent() -> ConflictError:
    return ConflictError(
        "Say yes to a hire without protected payment first: ecomsbd cannot recover the money",
        details={"reason": "unprotected_consent"},
        message_bn="আগে সুরক্ষা ছাড়া হায়ারে সম্মতি দিন: ecomsbd এই টাকা ফেরত এনে দিতে পারবে না",
    )


def _cpa_part(terms: AnyTerms) -> TermsV1 | None:
    if isinstance(terms, CpaTerms):
        return terms.commission
    return terms.cpa.commission if isinstance(terms, HybridTerms) else None


class HireService:
    def __init__(
        self, db: AsyncSession, settings: Settings, *, rail: PaymentRail | None = None
    ) -> None:
        self.db = db
        self.settings = settings
        self.contracts = ContractService(db, settings)
        self.ledger = LedgerService(db)
        self.rail = rail

    # ----------------------------------------------------------------- reads ---

    async def get(self, hire_id: uuid.UUID, *, lock: bool = False) -> Hire:
        """Party-scoped: only the seller and the hired creator find it."""
        stmt = sa.select(Hire).where(Hire.id == hire_id)
        row = await self.db.scalar(stmt.with_for_update() if lock else stmt)
        if row is None:
            raise NotFoundError("Hire not found")
        return row

    async def hires(
        self, *, states: Sequence[str] | None = None, campaign_id: uuid.UUID | None = None
    ) -> list[Hire]:
        stmt = sa.select(Hire).order_by(Hire.created_at.desc()).limit(200)
        if states:
            stmt = stmt.where(Hire.state.in_(states))
        if campaign_id is not None:
            stmt = stmt.where(Hire.campaign_id == campaign_id)
        return [*(await self.db.scalars(stmt)).all()]

    async def events(self, hire_id: uuid.UUID) -> list[HireEvent]:
        rows = await self.db.scalars(
            sa.select(HireEvent)
            .where(HireEvent.hire_id == hire_id)
            .order_by(HireEvent.created_at, HireEvent.id)
        )
        return [*rows.all()]

    async def milestones(self, hire_id: uuid.UUID) -> list[HireMilestone]:
        rows = await self.db.scalars(
            sa.select(HireMilestone)
            .where(HireMilestone.hire_id == hire_id)
            .order_by(HireMilestone.created_at)
        )
        return [*rows.all()]

    # ----------------------------------------------------------------- moves ---

    async def move(self, hire: Hire, to: HireState, event: str, actor: Party, **data: Any) -> None:
        """The only way a hire's state changes."""
        before = HireState(hire.state)
        if to not in TRANSITIONS[before]:
            raise _state_error(before)
        hire.state = to
        await self._note(hire, event, actor, before=before, **data)
        if to == S.DISPUTED and actor is Party.SYSTEM:
            # A rule (not a party) sent it here: its dispute opens on its own (H3.5).
            from app.hires.disputes import HireDisputes

            await HireDisputes(self.db, self.settings, self).on_system_dispute(hire, event, before)

    async def _note(
        self, hire: Hire, event: str, actor: Party, *, before: str | None = None, **data: Any
    ) -> None:
        """A timeline row and its outbox event (``before`` is ``None`` without a move)."""
        hire.version += 1
        self.db.add(
            HireEvent(
                seller_tenant_id=hire.seller_tenant_id,
                creator_tenant_id=hire.creator_tenant_id,
                hire_id=hire.id,
                event=event,
                actor=str(actor),
                from_state=before,
                to_state=hire.state,
                data=data,
            )
        )
        await self.db.flush()
        await hire_event(self.db, hire, event, actor)

    async def _end(
        self, hire: Hire, to: HireState, event: str, actor: Party, reason: str | None = None
    ) -> None:
        hire.ended_at = utc_now()
        hire.ended_by = str(actor)
        hire.end_reason = mask_contacts(reason).text[:300] if reason else None
        if hire.promotion_id is not None:
            await Promotions(self.db, self.settings).release(DealType.HIRE, hire.id)
        await self.move(hire, to, event, actor)
        await self._sync_campaign(hire)

    async def _sync_campaign(self, hire: Hire) -> None:
        if hire.campaign_id is None:
            return
        with allow_cross_tenant("hire: the campaign it belongs to changes phase"):
            campaign = await self.db.get(HireCampaign, hire.campaign_id)
            if campaign is not None:
                await sync_phase(self.db, campaign)

    # ---------------------------------------------------------------- create ---

    async def quote(
        self, seller_tenant_id: uuid.UUID, creator_tenant_id: uuid.UUID, terms: AnyTerms
    ) -> dict[str, Any]:
        """What the seller pays and how it is held, before they say yes (§2.7)."""
        funding = funding_paisa(terms)
        offer = await OfferService(self.db, self.settings).quote(
            seller_tenant_id,
            Deal(
                DealType.HIRE if funding else DealType.COMMISSION,
                funding or None,
                creator_tenant_id=creator_tenant_id,
            ),
        )
        out: dict[str, Any] = {
            "funding_paisa": funding,
            "fee_bps": offer["seller_fee_bps"],
            "fee_gross_paisa": offer["fee_gross_paisa"],
            "discount_paisa": offer["discount_paisa"],
            "fee_paisa": offer["fee_paisa"],
            "fee_vat_paisa": offer["fee_vat_paisa"],
            "total_paisa": offer["seller_total_paisa"],
            "promotion": offer["promotion"],
            "locked": offer["locked"],
            "max_advance_paisa": 0,
            "protection": None,
            "problem": None,
        }
        try:
            protection = await protection_for(
                self.db, self.settings, seller_tenant_id, creator_tenant_id, funding
            )
        except ConflictError as exc:
            out["problem"] = (exc.details or {}).get("reason")
            return out
        out["protection"] = protection
        if protection is Protection.DIRECT_UNPROTECTED:
            out["max_advance_paisa"] = funding * MAX_ADVANCE_BPS // 10_000
        return out

    async def _create(
        self,
        seller_tenant_id: uuid.UUID,
        creator_tenant_id: uuid.UUID,
        *,
        source: HireSource,
        title: str,
        fmt: str,
        platform: str | None,
        terms: AnyTerms,
        brief: dict[str, Any],
        revisions: int,
        draft_due_at: datetime,
        user_id: uuid.UUID,
        accept_unprotected: bool,
        advance_bps: int,
        listing_id: uuid.UUID | None = None,
        product_id: uuid.UUID | None = None,
        publish_from: datetime | None = None,
        publish_by: datetime | None = None,
        bid: HireCampaignBid | None = None,
        campaign_id: uuid.UUID | None = None,
        announce: bool = True,
    ) -> Hire:
        await self.contracts.require_not_self(seller_tenant_id, creator_tenant_id)
        await require_creator(self.db, creator_tenant_id)
        await self._check_cpa(seller_tenant_id, terms, listing_id)
        funding = funding_paisa(terms)
        protection = await protection_for(
            self.db, self.settings, seller_tenant_id, creator_tenant_id, funding
        )
        direct = protection is Protection.DIRECT_UNPROTECTED
        if direct and not accept_unprotected:
            raise _consent()
        now = utc_now()
        rates = await fee_rates.current(self.db, seller_tenant_id)
        hire_id = new_id()
        from app.billing.plans import flag_trial_deal

        await flag_trial_deal(self.db, seller_tenant_id, "HIRE", hire_id, funding)
        promo = None
        # A swarm's slots were priced and reserved at publish: no offers on them. A hire
        # paid only by commission gets its offer on the contract (``_open_contract``).
        if funding and source is not HireSource.SWARM:
            promo = await Promotions(self.db, self.settings).reserve(
                seller_tenant_id,
                Deal(DealType.HIRE, funding, creator_tenant_id=creator_tenant_id, id=hire_id),
                bps=rates.seller_fee_bps,
            )
        discount = promo.reserved_paisa if promo is not None and not promo.by_credit else 0
        hire = Hire(
            id=hire_id,
            seller_tenant_id=seller_tenant_id,
            creator_tenant_id=creator_tenant_id,
            campaign_id=bid.campaign_id if bid else campaign_id,
            bid_id=bid.id if bid else None,
            source=source,
            state=S.OFFERED,
            title=title[:120],
            format=fmt,
            platform=platform,
            brief=brief,
            terms=terms.dump(),
            pricing_model=pricing_models(terms)[0],
            licence=terms.licence if isinstance(terms, FlatTerms) else None,
            funding_paisa=funding,
            pricing_version_id=rates.version_id,
            seller_fee_bps=rates.seller_fee_bps,
            seller_plan_code=rates.plan_code,
            seller_fee_paisa=fee_paisa(funding, rates.seller_fee_bps) - discount,
            fee_discount_paisa=discount,
            promotion_id=promo.promotion_id if promo is not None else None,
            promo_to_bps=promo.to_bps if promo is not None and discount else None,
            creator_fee_bps=rates.creator_fee_bps,
            protection=protection,
            seller_unprotected_ok_at=now if direct else None,
            advance_paisa=funding * min(advance_bps, MAX_ADVANCE_BPS) // 10_000 if direct else 0,
            reserved_paisa=0,
            refunded_paisa=0,
            listing_id=listing_id,
            product_id=product_id,
            revisions_allowed=revisions,
            respond_by=now + timedelta(hours=self.settings.hire_accept_hours),
            draft_due_at=draft_due_at,
            publish_from=publish_from,
            publish_by=publish_by,
            contract_owned=False,
            offered_by_user_id=user_id,
            version=1,
        )
        self.db.add(hire)
        await self.db.flush()
        await hire_thread(self.db, hire)
        if bid is not None and not direct:
            # The bid (or the accepted counter) is the creator's yes to these terms.
            await self._accepted(hire, "HIRED", Party.SELLER)
        elif announce:
            await self._note(hire, "OFFERED", Party.SELLER)
        return hire

    async def _check_cpa(
        self, seller_tenant_id: uuid.UUID, terms: AnyTerms, listing_id: uuid.UUID | None
    ) -> None:
        """Commission on delivered orders needs one of the seller's live deals (H1)."""
        listing = await self.db.get(MarketListing, listing_id) if listing_id else None
        if listing_id is not None and (listing is None or listing.tenant_id != seller_tenant_id):
            raise ValidationError(
                "Unknown deal", details={"field": "listing_id", "reason": "unknown"}
            )
        commission = _cpa_part(terms)
        if commission is None:
            return
        if listing is None:
            raise ValidationError(
                "Pick the deal the commission is paid on",
                details={"field": "listing_id", "reason": "required_for_commission"},
                message_bn="কোন ডিলে কমিশন হবে তা বেছে নিন",
            )
        await self.contracts.require_open(listing)
        found = check_bounds(
            commission, price_paisa=listing.display_price_paisa, settings=self.settings
        )
        if found:
            raise ValidationError(
                "The commission is outside the marketplace limits",
                details={"field": "terms", "reason": found[0], "problems": found},
                message_bn="কমিশন মার্কেটপ্লেসের সীমার বাইরে",
            )

    async def from_bid(
        self,
        bid_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        listing_id: uuid.UUID | None = None,
        accept_unprotected: bool = False,
        advance_bps: int = MAX_ADVANCE_BPS,
    ) -> Hire:
        bid = await self.db.scalar(
            sa.select(HireCampaignBid).where(HireCampaignBid.id == bid_id).with_for_update()
        )
        campaign = await self.db.get(HireCampaign, bid.campaign_id) if bid else None
        if bid is None or campaign is None:
            raise NotFoundError()
        if bid.state not in (BidState.SUBMITTED, BidState.SHORTLISTED):
            raise _state_error(bid.state)
        if campaign.state not in (
            HireCampaignState.OPEN,
            HireCampaignState.REVIEWING,
            HireCampaignState.RUNNING,
        ):
            raise _state_error(campaign.state)
        if bid.delivery_date <= business_date():
            raise _state_error("delivery_date_past")
        await self._check_budget(campaign, bid.funding_paisa)
        item = await self.db.get(HireCampaignItem, bid.item_id)
        brief = Brief.model_validate(campaign.brief)
        posts = get_formats().require(bid.format).publishes
        hire = await self._create(
            campaign.tenant_id,
            bid.creator_tenant_id,
            source=HireSource(bid.kind),
            title=campaign.title,
            fmt=bid.format,
            platform=bid.platform,
            terms=parse_terms(bid.terms),
            brief={k: v for k, v in campaign.brief.items() if k in _BRIEF_KEYS},
            revisions=bid.revisions,
            draft_due_at=end_of_day(bid.delivery_date),
            user_id=user_id,
            accept_unprotected=accept_unprotected,
            advance_bps=advance_bps,
            listing_id=listing_id or (item.listing_id if item else None),
            product_id=item.product_id if item else None,
            publish_from=brief.timeline.publish_from if posts else None,
            publish_by=brief.timeline.publish_until if posts else None,
            bid=bid,
        )
        bid.state = BidState.ACCEPTED
        bid.hire_id = hire.id
        await self.db.flush()
        return hire

    async def from_swarm(
        self,
        campaign: HireCampaign,
        item: HireCampaignItem,
        creator_tenant_id: uuid.UUID,
        *,
        platform: str | None,
        user_id: uuid.UUID,
    ) -> Hire:
        """A creator joined a swarm (H4, H12): hired at the brief's fixed price and
        funded at once from the money the campaign reserved when it opened."""
        brief = Brief.model_validate(campaign.brief)
        terms = parse_terms(brief.fixed_terms or {})
        protection = await protection_for(
            self.db, self.settings, campaign.tenant_id, creator_tenant_id, funding_paisa(terms)
        )
        if protection is not Protection.ESCROW:
            raise ConflictError(
                "A swarm slot is paid from held money only",
                code=ErrorCode.HIRE_INVALID_STATE,
                details={"reason": "escrow_required"},
                message_bn="সোয়ার্ম স্লটের টাকা শুধু জমা রাখা টাকা থেকে দেওয়া হয়",
            )
        posts = get_formats().require(item.format).publishes
        hire = await self._create(
            campaign.tenant_id,
            creator_tenant_id,
            source=HireSource.SWARM,
            title=campaign.title,
            fmt=item.format,
            platform=platform,
            terms=terms,
            brief={k: v for k, v in campaign.brief.items() if k in _BRIEF_KEYS},
            revisions=self.settings.hire_max_revisions,
            draft_due_at=brief.timeline.draft_due,
            user_id=user_id,
            accept_unprotected=False,
            advance_bps=0,
            listing_id=item.listing_id,
            product_id=item.product_id,
            publish_from=brief.timeline.publish_from if posts else None,
            publish_by=brief.timeline.publish_until if posts else None,
            campaign_id=campaign.id,
            announce=False,
        )
        # Every slot costs what was reserved for it at publish, whatever the price now.
        if campaign.swarm_fee_bps is not None:
            hire.seller_fee_bps = campaign.swarm_fee_bps
            hire.pricing_version_id = campaign.pricing_version_id
        hire.seller_fee_paisa = fee_paisa(hire.funding_paisa, hire.seller_fee_bps)
        cost = hire.funding_paisa + hire.seller_fee_paisa
        if cost > campaign.swarm_pool_paisa:
            raise ConflictError(
                "Every slot is taken",
                code=ErrorCode.HIRE_INVALID_STATE,
                details={"reason": "slots_full"},
                message_bn="সব স্লট পূর্ণ হয়ে গেছে",
            )
        await self._accepted(hire, "JOINED", Party.CREATOR)
        hire.reserved_paisa = cost
        await self._start(hire, S.FUNDED, "FUNDED", Party.SYSTEM)
        return hire

    async def _check_budget(self, campaign: HireCampaign, funding: int) -> None:
        committed = await self.db.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(Hire.funding_paisa), 0)).where(
                Hire.campaign_id == campaign.id,
                Hire.state.in_((S.OFFERED, S.ACCEPTED, *STARTED)),
            )
        )
        left = campaign.budget_paisa - int(committed or 0)
        if funding > left:
            raise ConflictError(
                "This hire would go over the campaign's budget",
                details={"reason": "over_budget", "left_paisa": max(0, left)},
                message_bn="এই হায়ার ক্যাম্পেইনের বাজেট ছাড়িয়ে যাবে",
            )

    async def creator_for(self, handle: str) -> CreatorProfile:
        profile = await self.contracts.creator_by_handle(handle)
        if not profile.storefront_enabled:
            raise NotFoundError("Creator not found")
        return profile

    async def package_terms(
        self, creator_tenant_id: uuid.UUID, package_id: uuid.UUID, *, rush: bool = False
    ) -> tuple[RateCardPackage, AnyTerms, int]:
        """A published package's own terms and delivery days; ``rush`` adds its price."""
        with allow_cross_tenant("direct hire: a package on the creator's public rate card"):
            package = await self.db.scalar(
                sa.select(RateCardPackage)
                .join(RateCard, RateCard.id == RateCardPackage.rate_card_id)
                .where(
                    RateCardPackage.id == package_id,
                    RateCardPackage.tenant_id == creator_tenant_id,
                    RateCardPackage.active,
                    RateCard.published,
                )
            )
        if package is None:
            raise NotFoundError("Package not found")
        raw, days = dict(package.terms), package.delivery_days
        extras = package.extras or {}
        if rush:
            if not extras.get("rush_days") or raw.get("model") != "FLAT":
                raise ValidationError(
                    "This package has no rush option", details={"field": "rush", "reason": "none"}
                )
            raw["price_paisa"] = int(raw["price_paisa"]) + int(extras.get("rush_paisa") or 0)
            days = int(extras["rush_days"])
        terms = await self.custom_terms(creator_tenant_id, package.format, package.platform, raw)
        return package, terms, days

    async def custom_terms(
        self, creator_tenant_id: uuid.UUID, fmt: str, platform: str | None, raw: dict[str, Any]
    ) -> AnyTerms:
        known = get_formats().get(fmt)
        if known is not None and (platform is None) != (not known.platforms):
            raise ValidationError(
                "Pick a platform for this format",
                details={"field": "platform", "reason": "required" if platform is None else "none"},
            )
        terms = validated_terms(fmt, platform, raw)
        if CPM_MODELS & set(pricing_models(terms)):
            with allow_cross_tenant("direct hire: does the creator have verified views there"):
                allowed = await cpm_allowed(self.db, creator_tenant_id, platform)
            if not allowed:
                raise AppError(code=ErrorCode.HIRE_CPM_NOT_ALLOWED, details={"platform": platform})
        return terms

    async def offer(
        self,
        seller_tenant_id: uuid.UUID,
        creator_tenant_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        terms: AnyTerms,
        fmt: str,
        platform: str | None,
        draft_due: date,
        instructions: str,
        title: str | None = None,
        package: RateCardPackage | None = None,
        revisions: int = 2,
        references: Sequence[str] = (),
        listing_id: uuid.UUID | None = None,
        product_id: uuid.UUID | None = None,
        accept_unprotected: bool = False,
        advance_bps: int = MAX_ADVANCE_BPS,
    ) -> Hire:
        """A direct offer: the creator answers within ``HIRE_ACCEPT_HOURS``."""
        if not business_date() < draft_due <= business_date() + timedelta(days=90):
            raise ValidationError(
                "The draft is due within 90 days, from tomorrow",
                details={"field": "draft_due", "reason": "range"},
                message_bn="ড্রাফটের তারিখ আগামীকাল থেকে ৯০ দিনের মধ্যে দিন",
            )
        hits = get_taxonomy().prohibited_hits(" ".join([title or "", instructions, *references]))
        if hits:
            raise ValidationError(
                "ecomsbd does not allow paid posts about this",
                details={"field": "instructions", "reason": "prohibited", "words": hits[:5]},
                message_bn="এই বিষয়ে পেইড পোস্ট করা যায় না",
            )
        if product_id is not None and not await self.db.scalar(
            sa.select(Product.id).where(
                Product.id == product_id, Product.tenant_id == seller_tenant_id
            )
        ):
            raise ValidationError(
                "Unknown product", details={"field": "product_id", "reason": "unknown"}
            )
        await self._offer_cap(creator_tenant_id)
        name = title or (package.title if package else None) or get_formats().require(fmt).name_en
        return await self._create(
            seller_tenant_id,
            creator_tenant_id,
            source=HireSource.RATE_CARD if package else HireSource.CUSTOM,
            title=mask_contacts(name).text,
            fmt=fmt,
            platform=platform,
            terms=terms,
            brief={
                "instructions": mask_contacts(instructions).text,
                "references": list(references),
            },
            revisions=package.revisions if package else revisions,
            draft_due_at=end_of_day(draft_due),
            user_id=user_id,
            accept_unprotected=accept_unprotected,
            advance_bps=advance_bps,
            listing_id=listing_id,
            product_id=product_id,
        )

    async def _offer_cap(self, creator_tenant_id: uuid.UUID) -> None:
        """V5's invite cap, so nobody floods a creator with offers."""
        with allow_cross_tenant("direct hire: the creator's offers today"):
            received = await self.db.scalar(
                sa.select(sa.func.count())
                .select_from(Hire)
                .where(
                    Hire.creator_tenant_id == creator_tenant_id,
                    Hire.source.in_((HireSource.RATE_CARD, HireSource.CUSTOM)),
                    Hire.created_at >= utc_now() - timedelta(hours=24),
                )
            )
        if int(received or 0) >= self.settings.market_invites_per_creator_daily:
            raise ConflictError(
                "This creator has many offers today; try tomorrow",
                details={"reason": "creator_offer_cap"},
                message_bn="ক্রিয়েটর আজ অনেক অফার পেয়েছেন; কাল চেষ্টা করুন",
            )

    # ---------------------------------------------------------------- answer ---

    async def accept(self, hire: Hire, *, accept_unprotected: bool) -> Hire:
        if hire.state != S.OFFERED:
            raise _state_error(hire.state)
        if hire.respond_by <= utc_now():
            raise _state_error("respond_by_past")
        await require_creator(self.db, hire.creator_tenant_id, own=True)
        if hire.protection == Protection.DIRECT_UNPROTECTED:
            if not accept_unprotected:
                raise _consent()
            hire.creator_unprotected_ok_at = utc_now()
        await self._accepted(hire, "ACCEPTED", Party.CREATOR)
        return hire

    async def _accepted(self, hire: Hire, event: str, actor: Party) -> None:
        now = utc_now()
        hire.accepted_at = now
        hire.fund_by = now + timedelta(hours=self.settings.hire_accept_hours)
        await self.move(hire, S.ACCEPTED, event, actor)
        if hire.advance_paisa > 0:
            self._add_milestone(hire, MilestoneKind.ADVANCE, hire.advance_paisa, hire.fund_by)
            await self.db.flush()
        elif hire.protection != Protection.ESCROW:
            await self._start(hire, S.CONFIRMED, "CONFIRMED", Party.SYSTEM)

    def _add_milestone(
        self, hire: Hire, kind: MilestoneKind, amount_paisa: int, due_at: datetime
    ) -> None:
        self.db.add(
            HireMilestone(
                seller_tenant_id=hire.seller_tenant_id,
                creator_tenant_id=hire.creator_tenant_id,
                hire_id=hire.id,
                kind=kind,
                amount_paisa=amount_paisa,
                state=MilestoneState.DUE,
                due_at=due_at,
            )
        )

    async def decline(self, hire: Hire, reason: str | None) -> Hire:
        if hire.state != S.OFFERED:
            raise _state_error(hire.state)
        await self._end(hire, S.DECLINED, "DECLINED", Party.CREATOR, reason)
        return hire

    # ----------------------------------------------------------------- money ---

    async def fund(self, hire: Hire, *, actor: str) -> Hire:
        """ESCROW (§2.7, §2.10.7): the price or cap and the fee on it, at once."""
        if hire.state != S.ACCEPTED or hire.protection != Protection.ESCROW:
            raise _state_error(hire.state, protection=hire.protection)
        seller = hire.seller_tenant_id
        await EscrowService(self.db, self.settings, rail=self.rail).require_enabled(seller)
        cost = hire.funding_paisa + hire.seller_fee_paisa
        await self.ledger.lock(seller, AccountKind.SELLER_WALLET)
        wallet = await self.ledger.balance(seller, AccountKind.SELLER_WALLET)
        if wallet < cost:
            raise AppError(
                code=ErrorCode.MARKET_INSUFFICIENT_BALANCE,
                details={"available_paisa": wallet, "needed_paisa": cost},
            )
        await self.ledger.post(
            EntryKind.HIRE_FUND,
            f"hire-fund:{hire.id}",
            reserve_lines(seller, cost),
            created_by=actor,
            ref_type=_REF,
            ref_id=hire.id,
        )
        hire.reserved_paisa = cost
        await self._start(hire, S.FUNDED, "FUNDED", Party.SELLER)
        return hire

    async def _refund(self, hire: Hire, *, actor: str) -> None:
        """Everything still reserved goes back to the wallet, the fee included; a
        swarm slot's money goes back to its campaign while the intake is open (H4)."""
        amount = hire.reserved_paisa
        if amount <= 0:
            return
        if hire.source == HireSource.SWARM:
            from app.hire_campaigns.swarm import release_slot

            if await release_slot(self.db, hire):
                return
        await self.ledger.post(
            EntryKind.HIRE_REFUND,
            f"hire-refund:{hire.id}:cancel",
            unreserve_lines(hire.seller_tenant_id, amount),
            created_by=actor,
            ref_type=_REF,
            ref_id=hire.id,
        )
        hire.refunded_paisa += amount
        hire.reserved_paisa = 0

    async def _locked_milestone(self, hire: Hire, milestone_id: uuid.UUID) -> HireMilestone:
        row = await self.db.scalar(
            sa.select(HireMilestone)
            .where(HireMilestone.id == milestone_id, HireMilestone.hire_id == hire.id)
            .with_for_update()
        )
        if row is None:
            raise NotFoundError()
        return row

    async def mark_paid(
        self, hire: Hire, milestone_id: uuid.UUID, *, side: Party, trx_ref: str | None
    ) -> HireMilestone:
        """The payer says the money was sent (DIRECT: ecomsbd never holds it)."""
        row = await self._locked_milestone(hire, milestone_id)
        if payer_of(row.kind) is not side or row.state != MilestoneState.DUE:
            raise _state_error(row.state, milestone=row.kind)
        row.state = MilestoneState.MARKED
        row.marked_at = utc_now()
        row.trx_ref = " ".join((trx_ref or "").split())[:40] or None
        await self._note(hire, f"{row.kind}_MARKED", side)
        return row

    async def answer_paid(
        self, hire: Hire, milestone_id: uuid.UUID, *, side: Party, received: bool
    ) -> HireMilestone:
        """The payee says whether it arrived. An arrived advance starts the work."""
        row = await self._locked_milestone(hire, milestone_id)
        if payer_of(row.kind) is side or row.state != MilestoneState.MARKED:
            raise _state_error(row.state, milestone=row.kind)
        if not received:
            row.state = MilestoneState.DUE
            row.refused_at = utc_now()
            await self._note(hire, f"{row.kind}_NOT_RECEIVED", side)
            return row
        row.state = MilestoneState.CONFIRMED
        row.confirmed_at = utc_now()
        if row.kind == MilestoneKind.ADVANCE and hire.state == S.ACCEPTED:
            await self._start(hire, S.CONFIRMED, "CONFIRMED", side)
        else:
            await self._note(hire, f"{row.kind}_RECEIVED", side)
        return row

    # ----------------------------------------------------------------- start ---

    async def _start(self, hire: Hire, to: HireState, event: str, actor: Party) -> None:
        """Money is secured: the creator gets the link, the code and the go-ahead."""
        await self._open_contract(hire)
        with allow_cross_tenant("hire start: the creator's handle for the default code"):
            handle = await self.db.scalar(
                sa.select(CreatorProfile.handle).where(
                    CreatorProfile.tenant_id == hire.creator_tenant_id
                )
            )
        await tracking.open_tracking(self.db, hire, handle)
        hire.started_at = utc_now()
        await self.move(hire, to, event, actor)
        await self._sync_campaign(hire)

    async def _open_contract(self, hire: Hire) -> None:
        """The CPA part runs on a V5 contract with the hire's private terms (H1)."""
        commission = _cpa_part(parse_terms(hire.terms))
        if commission is None or hire.listing_id is None:
            return
        listing = await self.contracts.listing(hire.listing_id, lock=True)
        contract = await self.db.scalar(
            sa.select(MarketContract).where(
                MarketContract.listing_id == listing.id,
                MarketContract.creator_tenant_id == hire.creator_tenant_id,
                MarketContract.status.in_((ContractStatus.ACTIVE, ContractStatus.PAUSED)),
            )
        )
        if contract is None:
            contract = await self.contracts.start(
                listing,
                hire.creator_tenant_id,
                source=ContractSource.HIRE,
                terms=commission,
                terms_version=0,
                origin=TermsOrigin.PRIVATE,
                actor=Party.SELLER,
            )
            hire.contract_owned = True
            if not hire.funding_paisa:
                await self.contracts.reserve_promotion(contract, besides=hire.id)
        else:
            if contract.status == ContractStatus.PAUSED:
                paused_by = Party(contract.paused_by or Party.SELLER)
                await self.contracts.resume(contract.id, side=paused_by)
            await self.contracts.apply_offer(contract, commission, actor=Party.SELLER)
        hire.v5_contract_id = contract.id

    # ---------------------------------------------------------------- cancel ---

    async def cancel(
        self, hire: Hire, *, side: Party, reason: str | None, actor: str = "SYSTEM"
    ) -> Hire:
        """Before a draft (§2.6): either side, with everything funded returned. After
        approval the seller may too once the creator is ``HIRE_PUBLISH_LATE_DAYS`` late."""
        if hire.state == S.OFFERED and side is not Party.CREATOR:
            await self._end(hire, S.CANCELLED, "WITHDRAWN", side, reason)
            return hire
        late = False
        if hire.state == S.DRAFT_APPROVED and side is Party.SELLER:
            from app.hires.deliverables import DeliverableService

            late = await DeliverableService(self.db, self.settings, self).late(hire)
        if hire.state not in BEFORE_DRAFT and not late:
            raise _state_error(hire.state)
        back_by = utc_now() + timedelta(days=self.settings.market_statement_due_days)
        for row in await self.milestones(hire.id):
            if row.state == MilestoneState.MARKED:
                raise ConflictError(
                    "First the creator says whether the advance arrived",
                    details={"reason": "advance_marked"},
                    message_bn="আগে ক্রিয়েটর জানাবেন অগ্রিম টাকা এসেছে কি না",
                )
            if row.state == MilestoneState.DUE:
                row.state = MilestoneState.VOID
            elif row.kind == MilestoneKind.ADVANCE and row.state == MilestoneState.CONFIRMED:
                self._add_milestone(hire, MilestoneKind.RETURN, row.amount_paisa, back_by)
        await self._refund(hire, actor=actor)
        await tracking.disable(self.db, hire)
        if hire.contract_owned and hire.v5_contract_id is not None:
            await self.contracts.end(hire.v5_contract_id, side=side, reason="HIRE_CANCELLED")
        await self._end(hire, S.CANCELLED, "LATE_CANCELLED" if late else "CANCELLED", side, reason)
        return hire

    async def cancel_unfunded(self, campaign_id: uuid.UUID) -> None:
        """The campaign is cancelled: its offers and unpaid hires go with it."""
        rows = await self.db.scalars(
            sa.select(Hire).where(
                Hire.campaign_id == campaign_id, Hire.state.in_((S.OFFERED, S.ACCEPTED))
            )
        )
        for hire in rows.all():
            await self.cancel(hire, side=Party.SELLER, reason=None)

    # ------------------------------------------------------------------- due ---

    async def _due(self, state: HireState, column: Any, until: datetime, *more: Any) -> list[Hire]:
        rows = await self.db.scalars(
            sa.select(Hire)
            .where(Hire.state == state, column <= until, *more)
            .order_by(column)
            .limit(500)
            .with_for_update(skip_locked=True)
        )
        return [*rows.all()]

    async def run_due(self, now: datetime | None = None) -> dict[str, int]:
        """``hires_sla`` (system session): unanswered offers, unpaid hires, reminders."""
        now = now or utc_now()
        counts = {"offers_expired": 0, "unpaid_expired": 0, "draft_reminders": 0}
        for hire in await self._due(S.OFFERED, Hire.respond_by, now):
            await self._end(hire, S.EXPIRED, "OFFER_EXPIRED", Party.SYSTEM)
            counts["offers_expired"] += 1
        # A seller who says the advance was sent waits for the creator's answer.
        answering = sa.exists().where(
            HireMilestone.hire_id == Hire.id, HireMilestone.state == MilestoneState.MARKED
        )
        for hire in await self._due(S.ACCEPTED, Hire.fund_by, now, ~answering):
            for row in await self.milestones(hire.id):
                row.state = MilestoneState.VOID
            await self._end(hire, S.EXPIRED, "FUNDING_EXPIRED", Party.SYSTEM)
            counts["unpaid_expired"] += 1
        soon = now + timedelta(hours=24)
        for state in (S.FUNDED, S.CONFIRMED, S.IN_PROGRESS):
            for hire in await self._due(
                state, Hire.draft_due_at, soon, Hire.draft_reminded_at.is_(None)
            ):
                hire.draft_reminded_at = now
                await self._note(hire, "DRAFT_DUE", Party.SYSTEM)
                counts["draft_reminders"] += 1
        return counts
