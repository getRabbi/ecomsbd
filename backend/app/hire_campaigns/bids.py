"""Applications, sealed bids, counters and invites (V6 WP-H2.2, spec §2.5, H2).

A brief with a fixed price takes **applications** (pitch + samples, the brief's
terms); a bidding brief takes **bids** per item (terms, delivery date, revisions).
Both are :class:`HireCampaignBid` rows (``kind``): one row per creator and item, seen by
the seller and by that creator only (``PartyOwned``), so nobody sees another
creator's price. A bid can be edited once and withdrawn until it is accepted. Open
bids per creator are capped by level. The seller shortlists, counters or declines;
accepting makes a hire (WP-H2.3).

Written text is masked (M15): no phone, wallet number or chat link before a hire.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import business_date, utc_now
from app.core.config import Settings
from app.core.errors import AppError, ConflictError, ErrorCode, NotFoundError, ValidationError
from app.creator_profiles.service import cpm_allowed, validated_terms
from app.creators.handles import normalize_handle
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.hire_campaigns.brief import Brief
from app.hire_campaigns.eligibility import eligible, facts_for, needs_funding, wanted_platforms
from app.hire_campaigns.models import (
    OPEN_BIDS,
    BidKind,
    BidState,
    CounterState,
    HireCampaign,
    HireCampaignBid,
    HireCampaignCounter,
    HireCampaignInvite,
    HireCampaignItem,
    HireCampaignState,
    Visibility,
)
from app.hire_campaigns.service import accepting
from app.hires.access import DIRECT_MIN_CREATOR_LEVEL, creator_problem
from app.hires.events import bid_event, invite_event
from app.hires.formats import CPM_MODELS
from app.hires.terms import AnyTerms, funding_paisa, pricing_models
from app.market.contracts import ContractService
from app.market.deal_models import Party
from app.market.masking import mask_contacts
from app.market_ledger.modes import escrow_sellers

__all__ = ["BID_CAPS", "BidService", "bid_band"]

#: Open applications and bids a creator may have at once, by level (spec §2.5).
BID_CAPS = {1: 5, 2: 10, 3: 20, 4: 40}
MAX_INVITES = 20


#: Open briefs read for one creator's feed.
MAX_OPENINGS = 200


@dataclass(slots=True)
class Opening:
    """One open brief for one creator."""

    campaign: HireCampaign
    brief: Brief
    #: Why the creator may not apply; empty when they may.
    reasons: list[str]
    #: Bids so far, exactly: for the ranking; creators only ever see :func:`bid_band`.
    bids: int
    invited: bool
    #: This creator already bid or applied.
    answered: bool


def bid_band(count: int) -> str:
    """Creators see roughly how many bid, never how many exactly (V5 k = 5)."""
    for edge in (5, 10, 25, 50):
        if count < edge:
            return f"<{edge}"
    return "50+"


def _state_error(state: str) -> ConflictError:
    return ConflictError(code=ErrorCode.HIRE_INVALID_STATE, details={"state": state})


class BidService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    # --------------------------------------------------------- creator ---

    async def campaign_for_creator(
        self, campaign_id: uuid.UUID, creator_tenant_id: uuid.UUID
    ) -> tuple[HireCampaign, list[HireCampaignItem]]:
        """An open campaign that is public, or that invited this creator."""
        with allow_cross_tenant("opportunity: the campaign a creator may read"):
            row = await self.db.scalar(
                sa.select(HireCampaign).where(
                    HireCampaign.id == campaign_id, HireCampaign.state == HireCampaignState.OPEN
                )
            )
            if row is None:
                raise NotFoundError()
            if row.visibility == Visibility.INVITE_ONLY and not await self.db.scalar(
                sa.select(HireCampaignInvite.id).where(
                    HireCampaignInvite.campaign_id == row.id,
                    HireCampaignInvite.creator_tenant_id == creator_tenant_id,
                )
            ):
                raise NotFoundError()
            items = await self.db.scalars(
                sa.select(HireCampaignItem)
                .where(HireCampaignItem.campaign_id == row.id)
                .order_by(HireCampaignItem.position)
            )
            return row, [*items.all()]

    async def reasons(self, campaign: HireCampaign, creator_tenant_id: uuid.UUID) -> list[str]:
        brief = Brief.model_validate(campaign.brief)
        facts = await facts_for(self.db, creator_tenant_id)
        direct = needs_funding(brief) and await self._pays_directly(campaign)
        return eligible(facts, brief.requirements, wanted_platforms(brief), direct=direct)

    async def _pays_directly(self, campaign: HireCampaign) -> bool:
        return not await escrow_sellers(self.db, self.settings, [campaign.tenant_id])

    async def submit(
        self,
        campaign_id: uuid.UUID,
        creator_tenant_id: uuid.UUID,
        *,
        item_id: uuid.UUID,
        platform: str | None,
        terms: dict[str, Any] | None,
        delivery_date: date | None,
        revisions: int,
        pitch: str,
        samples: Sequence[str],
    ) -> HireCampaignBid:
        campaign, items = await self.campaign_for_creator(campaign_id, creator_tenant_id)
        if campaign.pricing_mode == "SWARM":
            raise ConflictError(
                "Join this campaign instead: it pays one fixed price per slot",
                code=ErrorCode.HIRE_INVALID_STATE,
                details={"reason": "join_instead"},
                message_bn="এই ক্যাম্পেইনে যোগ দিন: প্রতি স্লটে একই দাম",
            )
        if not accepting(campaign):
            raise _state_error("apply_until_past")
        await ContractService(self.db, self.settings).require_not_self(
            campaign.tenant_id, creator_tenant_id
        )
        problems = await self.reasons(campaign, creator_tenant_id)
        if problems:
            raise AppError(code=ErrorCode.MARKET_NOT_ELIGIBLE, details={"reasons": problems})
        await self._cap(creator_tenant_id)
        item = next((i for i in items if i.id == item_id), None)
        if item is None:
            raise NotFoundError()
        kind, priced, due = await self._priced(
            campaign, item, creator_tenant_id, platform, terms, delivery_date
        )
        row = HireCampaignBid(
            seller_tenant_id=campaign.tenant_id,
            creator_tenant_id=creator_tenant_id,
            campaign_id=campaign.id,
            item_id=item.id,
            kind=kind,
            format=item.format,
            platform=platform,
            terms=priced.dump(),
            pricing_model=pricing_models(priced)[0],
            funding_paisa=funding_paisa(priced),
            delivery_date=due,
            revisions=revisions,
            pitch=mask_contacts(pitch).text,
            samples=list(samples),
            state=BidState.SUBMITTED,
            edit_count=0,
            version=1,
        )
        try:
            async with self.db.begin_nested():
                self.db.add(row)
                await self.db.flush()
        except IntegrityError as exc:
            raise ConflictError(
                "You already have a bid here", details={"reason": "bid_exists"}
            ) from exc
        await bid_event(self.db, row, "RECEIVED", Party.CREATOR)
        return row

    async def _cap(self, creator_tenant_id: uuid.UUID) -> None:
        level = await self.db.scalar(
            sa.select(CreatorProfile.level).where(CreatorProfile.tenant_id == creator_tenant_id)
        )
        cap = BID_CAPS.get(int(level or 1), BID_CAPS[1])
        count = await self.db.scalar(
            sa.select(sa.func.count())
            .select_from(HireCampaignBid)
            .where(
                HireCampaignBid.creator_tenant_id == creator_tenant_id,
                HireCampaignBid.state.in_(OPEN_BIDS),
            )
        )
        if int(count or 0) >= cap:
            raise ConflictError(
                "You have reached the open bids for your level",
                details={"reason": "bid_cap", "cap": cap},
                message_bn="আপনার লেভেলের জন্য খোলা বিডের সীমা শেষ",
            )

    async def _priced(
        self,
        campaign: HireCampaign,
        item: HireCampaignItem,
        creator_tenant_id: uuid.UUID,
        platform: str | None,
        raw: dict[str, Any] | None,
        delivery_date: date | None,
    ) -> tuple[BidKind, AnyTerms, date]:
        brief = Brief.model_validate(campaign.brief)
        if (platform is None) != (not item.platforms) or (
            platform is not None and platform not in item.platforms
        ):
            raise ValidationError(
                "Pick a platform from the brief", details={"field": "platform", "reason": "unknown"}
            )
        last = brief.timeline.draft_due.date()
        due = delivery_date or last
        if not business_date() < due <= last:
            raise ValidationError(
                "The draft is due by the brief's date",
                details={"field": "delivery_date", "reason": "range", "latest": last.isoformat()},
            )
        if campaign.pricing_mode == "FIXED":
            if raw is not None:
                raise ValidationError(
                    "This brief has a fixed price", details={"field": "terms", "reason": "fixed"}
                )
            raw, kind = dict(brief.fixed_terms or {}), BidKind.APPLICATION
        else:
            if raw is None:
                raise ValidationError(
                    "Name your price", details={"field": "terms", "reason": "required"}
                )
            kind = BidKind.BID
        terms = validated_terms(item.format, platform, {**raw, "settle_days": campaign.settle_days})
        await self._check_terms(campaign, brief, creator_tenant_id, platform, terms)
        return kind, terms, due

    async def _check_terms(
        self,
        campaign: HireCampaign,
        brief: Brief,
        creator_tenant_id: uuid.UUID,
        platform: str | None,
        terms: AnyTerms,
    ) -> None:
        models = pricing_models(terms)
        if models[0] not in brief.pricing_models:
            raise ValidationError(
                "The brief does not take this price model",
                details={"field": "terms.model", "reason": "not_in_brief"},
            )
        if funding_paisa(terms) > campaign.per_creator_max_paisa:
            raise ValidationError(
                "Above the brief's maximum per creator",
                details={"field": "terms", "reason": "above_per_creator_max"},
            )
        if funding_paisa(terms) and not needs_funding(brief):
            # The brief also takes commission only, so its own reasons left this out.
            level = await self.db.scalar(
                sa.select(CreatorProfile.level).where(CreatorProfile.tenant_id == creator_tenant_id)
            )
            if int(level or 1) < DIRECT_MIN_CREATOR_LEVEL and await self._pays_directly(campaign):
                raise AppError(
                    code=ErrorCode.MARKET_NOT_ELIGIBLE, details={"reasons": ["PROTECTED_ONLY"]}
                )
        if CPM_MODELS & set(models):
            with allow_cross_tenant("bid: does the creator have verified views on the platform"):
                allowed = await cpm_allowed(self.db, creator_tenant_id, platform)
            if not allowed:
                raise AppError(code=ErrorCode.HIRE_CPM_NOT_ALLOWED, details={"platform": platform})

    async def edit(
        self,
        bid: HireCampaignBid,
        *,
        terms: dict[str, Any] | None,
        delivery_date: date | None,
        revisions: int | None,
        pitch: str | None,
        samples: Sequence[str] | None,
    ) -> HireCampaignBid:
        """Once, while the campaign takes bids and the seller has not answered."""
        campaign, items = await self.campaign_for_creator(bid.campaign_id, bid.creator_tenant_id)
        if bid.state not in (BidState.SUBMITTED, BidState.SHORTLISTED) or not accepting(campaign):
            raise _state_error(bid.state)
        if bid.edit_count >= 1:
            raise ConflictError(
                "A bid can be changed once",
                details={"reason": "edit_used"},
                message_bn="একটি বিড একবারই বদলানো যায়",
            )
        item = next(i for i in items if i.id == bid.item_id)
        raw = terms if terms is not None else (None if bid.kind == "APPLICATION" else bid.terms)
        _, priced, due = await self._priced(
            campaign,
            item,
            bid.creator_tenant_id,
            bid.platform,
            raw,
            delivery_date or bid.delivery_date,
        )
        bid.terms = priced.dump()
        bid.pricing_model = pricing_models(priced)[0]
        bid.funding_paisa = funding_paisa(priced)
        bid.delivery_date = due
        if revisions is not None:
            bid.revisions = revisions
        if pitch is not None:
            bid.pitch = mask_contacts(pitch).text
        if samples is not None:
            bid.samples = list(samples)
        bid.agreed_at = None
        bid.edit_count += 1
        bid.version += 1
        await self.db.flush()
        return bid

    async def withdraw(self, bid: HireCampaignBid) -> HireCampaignBid:
        if bid.state not in OPEN_BIDS:
            raise _state_error(bid.state)
        await self._drop_counters(bid, CounterState.SUPERSEDED)
        bid.state = BidState.WITHDRAWN
        await self.db.flush()
        return bid

    async def answer_counter(self, bid: HireCampaignBid, *, accept: bool) -> HireCampaignBid:
        """Accepting a counter makes its terms the bid's; the seller still hires."""
        counter = await self.open_counter(bid.id)
        if bid.state != BidState.COUNTERED or counter is None:
            raise _state_error(bid.state)
        if accept and counter.expires_at <= utc_now():
            raise _state_error("counter_expired")
        counter.state = CounterState.ACCEPTED if accept else CounterState.DECLINED
        counter.answered_at = utc_now()
        if accept:
            terms = validated_terms(bid.format, bid.platform, counter.terms)
            bid.terms = terms.dump()
            bid.pricing_model = pricing_models(terms)[0]
            bid.funding_paisa = funding_paisa(terms)
            bid.agreed_at = utc_now()
            bid.version += 1
        bid.state = BidState.SHORTLISTED
        await self.db.flush()
        event = "COUNTER_ACCEPTED" if accept else "COUNTER_DECLINED"
        await bid_event(self.db, bid, event, Party.CREATOR)
        return bid

    # ---------------------------------------------------------- shared ---

    async def get(self, bid_id: uuid.UUID) -> HireCampaignBid:
        """Party-scoped: only the seller and the bidding creator find it (H2)."""
        row = await self.db.get(HireCampaignBid, bid_id)
        if row is None:
            raise NotFoundError()
        return row

    async def open_counter(self, bid_id: uuid.UUID) -> HireCampaignCounter | None:
        row: HireCampaignCounter | None = await self.db.scalar(
            sa.select(HireCampaignCounter).where(
                HireCampaignCounter.bid_id == bid_id, HireCampaignCounter.state == CounterState.OPEN
            )
        )
        return row

    async def _drop_counters(self, bid: HireCampaignBid, state: CounterState) -> None:
        counter = await self.open_counter(bid.id)
        if counter is not None:
            counter.state = state
            counter.answered_at = utc_now()

    async def bids(
        self, *, campaign_id: uuid.UUID | None = None, state: str | None = None
    ) -> list[HireCampaignBid]:
        stmt = sa.select(HireCampaignBid).order_by(HireCampaignBid.created_at.desc()).limit(500)
        if campaign_id is not None:
            stmt = stmt.where(HireCampaignBid.campaign_id == campaign_id)
        if state is not None:
            stmt = stmt.where(HireCampaignBid.state == state)
        return [*(await self.db.scalars(stmt)).all()]

    # ---------------------------------------------------------- seller ---

    async def shortlist(self, bid: HireCampaignBid, on: bool) -> HireCampaignBid:
        wanted = (BidState.SUBMITTED, BidState.SHORTLISTED) if on else (BidState.SHORTLISTED,)
        if bid.state not in wanted or (not on and bid.agreed_at is not None):
            raise _state_error(bid.state)
        bid.state = BidState.SHORTLISTED if on else BidState.SUBMITTED
        await self.db.flush()
        return bid

    async def counter(
        self,
        bid: HireCampaignBid,
        *,
        terms: dict[str, Any],
        message: str | None,
        user_id: uuid.UUID,
    ) -> HireCampaignCounter:
        """New terms for the creator to accept or decline. Not on a fixed price."""
        campaign = await self.db.get(HireCampaign, bid.campaign_id)
        if campaign is None:
            raise NotFoundError()
        if bid.kind != BidKind.BID or bid.state not in OPEN_BIDS:
            raise _state_error(bid.state)
        if campaign.state not in (
            HireCampaignState.OPEN,
            HireCampaignState.REVIEWING,
            HireCampaignState.RUNNING,
        ):
            raise _state_error(campaign.state)
        priced = validated_terms(
            bid.format, bid.platform, {**terms, "settle_days": campaign.settle_days}
        )
        brief = Brief.model_validate(campaign.brief)
        await self._check_terms(campaign, brief, bid.creator_tenant_id, bid.platform, priced)
        await self._drop_counters(bid, CounterState.SUPERSEDED)
        row = HireCampaignCounter(
            seller_tenant_id=bid.seller_tenant_id,
            creator_tenant_id=bid.creator_tenant_id,
            bid_id=bid.id,
            terms=priced.dump(),
            message=mask_contacts(message).text if message else None,
            state=CounterState.OPEN,
            offered_by_user_id=user_id,
            expires_at=utc_now() + timedelta(hours=self.settings.hire_accept_hours),
        )
        self.db.add(row)
        bid.state = BidState.COUNTERED
        bid.agreed_at = None
        await self.db.flush()
        await bid_event(self.db, bid, "COUNTERED", Party.SELLER)
        return row

    async def decline(self, bid: HireCampaignBid, reason: str | None) -> HireCampaignBid:
        if bid.state not in OPEN_BIDS:
            raise _state_error(bid.state)
        await self._drop_counters(bid, CounterState.SUPERSEDED)
        bid.state = BidState.DECLINED
        bid.decline_reason = mask_contacts(reason).text[:300] if reason else None
        await self.db.flush()
        await bid_event(self.db, bid, "DECLINED", Party.SELLER)
        return bid

    async def invite(
        self, campaign: HireCampaign, handles: Sequence[str], note: str | None
    ) -> dict[str, list[dict[str, str]]]:
        """Up to 20 at once; each handle is invited or skipped with a reason."""
        if not accepting(campaign):
            raise _state_error(campaign.state)
        sent: list[dict[str, str]] = []
        skipped: list[dict[str, str]] = []
        text = mask_contacts(note).text if note else None
        for handle in list(dict.fromkeys(normalize_handle(h) for h in handles))[:MAX_INVITES]:
            reason = await self._invite_one(campaign, handle, text)
            (skipped if reason else sent).append(
                {"handle": handle, **({"reason": reason} if reason else {})}
            )
        await self.db.flush()
        return {"sent": sent, "skipped": skipped}

    async def _invite_one(
        self, campaign: HireCampaign, handle: str, note: str | None
    ) -> str | None:
        with allow_cross_tenant("campaign invite: the creator behind a public handle"):
            found = (
                await self.db.execute(
                    sa.select(CreatorProfile.tenant_id, CreatorProfile.level).where(
                        CreatorProfile.handle == handle,
                        CreatorProfile.onboarding_completed_at.is_not(None),
                        CreatorProfile.storefront_enabled,
                    )
                )
            ).first()
        if found is None:
            return "not_found"
        creator, level = found
        exists = await self.db.scalar(
            sa.select(HireCampaignInvite.id).where(
                HireCampaignInvite.campaign_id == campaign.id,
                HireCampaignInvite.creator_tenant_id == creator,
            )
        )
        if exists is not None:
            return "already_invited"
        try:
            await ContractService(self.db, self.settings).require_not_self(
                campaign.tenant_id, creator
            )
        except AppError:
            return "self_deal"
        with allow_cross_tenant("campaign invite: the creator's invites today"):
            today: datetime = utc_now() - timedelta(hours=24)
            received = await self.db.scalar(
                sa.select(sa.func.count())
                .select_from(HireCampaignInvite)
                .where(
                    HireCampaignInvite.creator_tenant_id == creator,
                    HireCampaignInvite.created_at >= today,
                )
            )
        problem = await creator_problem(self.db, creator)
        if problem is not None:
            # No 18+ attestation yet: commission deals only (§2.10.4).
            return "not_ready" if problem == "adult_attestation" else problem
        if (
            level < DIRECT_MIN_CREATOR_LEVEL
            and needs_funding(Brief.model_validate(campaign.brief))
            and await self._pays_directly(campaign)
        ):
            return "creator_level"
        if int(received or 0) >= self.settings.market_invites_per_creator_daily:
            return "creator_invite_cap"
        self.db.add(
            HireCampaignInvite(
                seller_tenant_id=campaign.tenant_id,
                creator_tenant_id=creator,
                campaign_id=campaign.id,
                note=note,
            )
        )
        await invite_event(self.db, campaign, creator)
        return None

    # ----------------------------------------------------------- feed ----

    async def openings(
        self, creator_tenant_id: uuid.UUID, *, limit: int = MAX_OPENINGS
    ) -> list[Opening]:
        """Open briefs this creator may read, newest first, with what decides their order
        (``discovery.hire.match`` ranks them, H5 §4.4)."""
        now = utc_now()
        facts = await facts_for(self.db, creator_tenant_id)
        with allow_cross_tenant("opportunities: open campaigns for a creator"):
            invited = {
                *(
                    await self.db.scalars(
                        sa.select(HireCampaignInvite.campaign_id).where(
                            HireCampaignInvite.creator_tenant_id == creator_tenant_id
                        )
                    )
                ).all()
            }
            rows = (
                await self.db.scalars(
                    sa.select(HireCampaign)
                    .where(
                        HireCampaign.state == HireCampaignState.OPEN,
                        HireCampaign.apply_until > now,
                        sa.or_(
                            HireCampaign.visibility == Visibility.PUBLIC,
                            HireCampaign.id.in_(invited),
                        ),
                    )
                    .order_by(HireCampaign.published_at.desc())
                    .limit(limit)
                )
            ).all()
            mine = HireCampaignBid.creator_tenant_id == creator_tenant_id
            counts = {
                campaign: (int(total), int(own))
                for campaign, total, own in (
                    await self.db.execute(
                        sa.select(
                            HireCampaignBid.campaign_id,
                            sa.func.count().filter(HireCampaignBid.state != BidState.WITHDRAWN),
                            sa.func.count().filter(mine),
                        )
                        .where(HireCampaignBid.campaign_id.in_([r.id for r in rows]))
                        .group_by(HireCampaignBid.campaign_id)
                    )
                ).all()
            }
        held = await escrow_sellers(self.db, self.settings, {r.tenant_id for r in rows})
        out = []
        for row in rows:
            brief = Brief.model_validate(row.brief)
            direct = row.tenant_id not in held and needs_funding(brief)
            total, own = counts.get(row.id, (0, 0))
            out.append(
                Opening(
                    campaign=row,
                    brief=brief,
                    reasons=eligible(
                        facts, brief.requirements, wanted_platforms(brief), direct=direct
                    ),
                    bids=total,
                    invited=row.id in invited,
                    answered=own > 0,
                )
            )
        return out
