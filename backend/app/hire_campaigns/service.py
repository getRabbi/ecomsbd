"""Campaign lifecycle (V6 WP-H2.1, spec §2.5, §2.10.5).

``DRAFT → OPEN → REVIEWING → RUNNING → CLOSED``; ``CANCELLED`` only while no hire
is funded. Publishing checks the brief, that the shop can hire for paid work, the plan's ``hire_active_campaigns`` and
moderation (V5 rules: prohibited category or words, the optional classifier can
only hold back); a held brief waits in ``PENDING_REVIEW`` for support. A published
brief is fixed: creators price what they read. Only ``apply_until`` may move, later.

Hiring does not stop the intake: an OPEN campaign keeps taking bids until
``apply_until`` and is RUNNING (a hire is under way) or REVIEWING after it.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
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
from app.entitlements.catalog import Entitlement
from app.entitlements.service import EntitlementService
from app.hire_campaigns.brief import Brief, brief_text, problems
from app.hire_campaigns.eligibility import pays_creators
from app.hire_campaigns.models import (
    ACTIVE_STATES,
    OPEN_BIDS,
    BidState,
    CounterState,
    HireCampaign,
    HireCampaignBid,
    HireCampaignCounter,
    HireCampaignItem,
    HireCampaignState,
)
from app.hire_campaigns.swarm import (
    SWARM,
    SwarmService,
    intake_open,
    refund_pool,
    swarm_view,
)
from app.hires.access import require_hiring
from app.hires.events import bid_event, campaign_event
from app.hires.models import STARTED, Hire, HireState
from app.market.ai import MarketAi
from app.market.deal_models import Party
from app.market.models import MarketListing
from app.market.taxonomy import get_taxonomy
from app.products.models import Product

__all__ = ["HireCampaignService", "accepting", "campaigns_due", "creator_view", "sync_phase"]

S = HireCampaignState


def accepting(campaign: HireCampaign, now: datetime | None = None) -> bool:
    """Open and before ``apply_until`` (the job moves it to REVIEWING soon after);
    a swarm also needs a free slot."""
    open_ = campaign.state == S.OPEN and campaign.apply_until > (now or utc_now())
    return open_ and (campaign.slots is None or campaign.slots_filled < campaign.slots)


def _state_error(campaign: HireCampaign) -> ConflictError:
    return ConflictError(code=ErrorCode.HIRE_INVALID_STATE, details={"state": campaign.state})


class HireCampaignService:
    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        *,
        entitlements: EntitlementService | None = None,
        ai: MarketAi | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.entitlements = entitlements
        self.ai = ai

    async def get(self, campaign_id: uuid.UUID) -> HireCampaign:
        row = await self.db.get(HireCampaign, campaign_id)
        if row is None:
            raise NotFoundError()
        return row

    async def all(self, *, state: str | None = None) -> list[HireCampaign]:
        stmt = sa.select(HireCampaign).order_by(HireCampaign.created_at.desc()).limit(200)
        if state:
            stmt = stmt.where(HireCampaign.state == state)
        return [*(await self.db.scalars(stmt)).all()]

    async def create(self, tenant_id: uuid.UUID, brief: Brief) -> HireCampaign:
        row = HireCampaign(tenant_id=tenant_id, state=S.DRAFT)
        await self._write(row, brief)
        return row

    async def update(self, row: HireCampaign, brief: Brief) -> HireCampaign:
        if row.state not in (S.DRAFT, S.REJECTED):
            raise _state_error(row)
        await self._write(row, brief)
        row.state = S.DRAFT
        row.moderation_reason = None
        row.version += 1
        await self.db.flush()
        return row

    async def extend(self, row: HireCampaign, apply_until: datetime) -> HireCampaign:
        """Give creators longer; never shorter, and never past the draft date."""
        if not intake_open(row):
            raise _state_error(row)
        brief = Brief.model_validate(row.brief)
        if not row.apply_until < apply_until < brief.timeline.draft_due:
            raise ValidationError(
                "The new date must be later, and before the draft date",
                details={"field": "apply_until", "reason": "range"},
            )
        brief.timeline.apply_until = apply_until
        row.brief = brief.dump()
        row.apply_until = apply_until
        row.version += 1
        await self.db.flush()
        return row

    async def _write(self, row: HireCampaign, brief: Brief) -> None:
        category = get_taxonomy().get(brief.category)
        if category is None:
            raise ValidationError(
                "Unknown category", details={"field": "category", "reason": "unknown"}
            )
        row.title = brief.title
        row.category = brief.category
        row.objective = brief.objective
        row.visibility = brief.visibility
        row.pricing_mode = brief.pricing_mode
        row.brief = brief.dump()
        row.budget_paisa = brief.budget_paisa
        row.per_creator_max_paisa = min(brief.per_creator_max_paisa, brief.budget_paisa)
        row.settle_days = brief.settle_days
        row.apply_until = brief.timeline.apply_until
        row.template_key = brief.template_key
        items = await self._items(row.tenant_id, brief)
        self.db.add(row)
        await self.db.flush()
        await self.db.execute(
            sa.delete(HireCampaignItem).where(HireCampaignItem.campaign_id == row.id)
        )
        for item in items:
            item.campaign_id = row.id
            self.db.add(item)
        await self.db.flush()

    async def _items(self, tenant_id: uuid.UUID, brief: Brief) -> list[HireCampaignItem]:
        """The seller's own products and deals only: another shop's id is "not found"."""
        out = []
        for position, item in enumerate(brief.items):
            ids: dict[str, uuid.UUID | None] = {"product_id": None, "listing_id": None}
            for name, model in (("product_id", Product), ("listing_id", MarketListing)):
                raw = getattr(item, name)
                if raw is None:
                    continue
                field = f"items.{position}.{name}"
                try:
                    wanted = uuid.UUID(raw)
                except ValueError as exc:
                    raise ValidationError(
                        "Unknown product", details={"field": field, "reason": "unknown"}
                    ) from exc
                found = await self.db.scalar(
                    sa.select(model.id).where(model.id == wanted, model.tenant_id == tenant_id)
                )
                if found is None:
                    raise ValidationError(
                        "Unknown product", details={"field": field, "reason": "unknown"}
                    )
                ids[name] = wanted
            out.append(
                HireCampaignItem(
                    tenant_id=tenant_id,
                    position=position,
                    format=item.format,
                    platforms=list(item.platforms),
                    **ids,
                )
            )
        return out

    async def items(self, campaign_id: uuid.UUID) -> list[HireCampaignItem]:
        rows = await self.db.scalars(
            sa.select(HireCampaignItem)
            .where(HireCampaignItem.campaign_id == campaign_id)
            .order_by(HireCampaignItem.position)
        )
        return [*rows.all()]

    async def publish(self, row: HireCampaign) -> HireCampaign:
        if row.state != S.DRAFT:
            raise _state_error(row)
        brief = Brief.model_validate(row.brief)
        found = problems(brief, now=utc_now())
        if found:
            raise ValidationError("The brief is not ready", details={**found[0], "problems": found})
        swarm = SwarmService(self.db, self.settings) if brief.pricing_mode == SWARM else None
        if swarm is not None:
            if not await FeatureFlagService(self.db).is_enabled(
                FlagKey.HIRE_SWARM_ENABLED, tenant_id=row.tenant_id
            ):
                raise ForbiddenError(code=ErrorCode.HIRE_DISABLED, details={"feature": "swarm"})
            if self.entitlements is not None:
                await self.entitlements.require(row.tenant_id, Entitlement.HIRE_SWARM)
            await swarm.check_wallet(row)
        elif pays_creators(brief):
            await require_hiring(self.db, self.settings, row.tenant_id)
        if self.entitlements is not None:
            active = await self.db.scalar(
                sa.select(sa.func.count())
                .select_from(HireCampaign)
                .where(
                    HireCampaign.tenant_id == row.tenant_id, HireCampaign.state.in_(ACTIVE_STATES)
                )
            )
            await self.entitlements.require_within_limit(
                row.tenant_id, Entitlement.HIRE_ACTIVE_CAMPAIGNS, current_count=int(active or 0)
            )
        reason = await self._moderate(row.tenant_id, brief)
        row.moderation_reason = reason
        row.state = S.PENDING_REVIEW if reason else S.OPEN
        row.published_at = None if reason else utc_now()
        await self.db.flush()
        if swarm is not None and not reason:
            await swarm.fund(row)
        return row

    async def _moderate(self, tenant_id: uuid.UUID, brief: Brief) -> str | None:
        taxonomy = get_taxonomy()
        category = taxonomy.get(brief.category)
        if category is None or category.prohibited:
            return f"category:{brief.category}"
        text = brief_text(brief)
        hits = taxonomy.prohibited_hits(text)
        if hits:
            return ("keywords:" + ",".join(hits[:5]))[:200]
        if self.ai is not None:
            verdict = await self.ai.moderation(tenant_id, text=text)
            if verdict is not None and verdict.verdict == "REVIEW":
                return f"assist:{verdict.reason[:120]}"
        return None

    async def decide(self, row: HireCampaign, *, approve: bool, reason: str) -> HireCampaign:
        """Support's decision on a held brief (admin session)."""
        if row.state != S.PENDING_REVIEW:
            raise _state_error(row)
        row.moderation_reason = None if approve else reason[:200]
        if approve and row.apply_until <= utc_now():
            raise AppError(code=ErrorCode.HIRE_INVALID_STATE, details={"state": "apply_until_past"})
        if approve and row.pricing_mode == SWARM:
            # The slots are funded when the swarm opens; a short wallet keeps it held.
            await SwarmService(self.db, self.settings).fund(row)
        row.state = S.OPEN if approve else S.REJECTED
        row.published_at = utc_now() if approve else None
        await self.db.flush()
        await campaign_event(self.db, row, "APPROVED" if approve else "REJECTED")
        return row

    async def close(self, row: HireCampaign) -> HireCampaign:
        """Stop taking applications; hires already made go on."""
        if row.state not in (S.OPEN, S.REVIEWING, S.RUNNING):
            raise _state_error(row)
        await _close(self.db, row, S.CLOSED)
        return row

    async def cancel(self, row: HireCampaign) -> HireCampaign:
        """Only while no hire is funded (§2.5); unpaid offers go with the campaign."""
        from app.hires.service import HireService

        if row.state in (S.CLOSED, S.CANCELLED):
            raise _state_error(row)
        if await self.db.scalar(
            sa.select(Hire.id).where(Hire.campaign_id == row.id, Hire.state.in_(STARTED)).limit(1)
        ):
            raise ConflictError(
                "A hire is already paid for; close the campaign instead",
                code=ErrorCode.HIRE_INVALID_STATE,
                details={"state": row.state, "reason": "hire_funded"},
                message_bn="একটি হায়ারের টাকা দেওয়া হয়ে গেছে; ক্যাম্পেইনটি বন্ধ করুন",
            )
        await _close(self.db, row, S.CANCELLED)
        await HireService(self.db, self.settings).cancel_unfunded(row.id)
        return row


async def _close(db: AsyncSession, row: HireCampaign, state: HireCampaignState) -> None:
    row.state = state
    row.closed_at = utc_now()
    await expire_bids(db, row)
    await refund_pool(db, row)
    await db.flush()


async def expire_bids(db: AsyncSession, row: HireCampaign) -> int:
    """Nobody can be hired from this campaign any more: open bids end, so they stop
    counting against the creators' caps, and each bidder is told."""
    bids = (
        await db.scalars(
            sa.select(HireCampaignBid).where(
                HireCampaignBid.campaign_id == row.id, HireCampaignBid.state.in_(OPEN_BIDS)
            )
        )
    ).all()
    if bids:
        await db.execute(
            sa.update(HireCampaignCounter)
            .where(
                HireCampaignCounter.bid_id.in_([b.id for b in bids]),
                HireCampaignCounter.state == CounterState.OPEN,
            )
            .values(state=CounterState.SUPERSEDED, answered_at=utc_now())
            .execution_options(synchronize_session=False)
        )
    for bid in bids:
        bid.state = BidState.EXPIRED
        await bid_event(db, bid, "CLOSED", Party.SYSTEM)
    await db.flush()
    return len(bids)


async def sync_phase(db: AsyncSession, row: HireCampaign, now: datetime | None = None) -> None:
    """After a hire started or ended, or ``apply_until`` passed: RUNNING while a hire
    is under way, else REVIEWING. An open intake is left alone."""
    open_intake = row.state == S.OPEN and row.apply_until > (now or utc_now())
    if row.state not in (S.OPEN, S.REVIEWING, S.RUNNING) or open_intake:
        return
    hired = await db.scalar(
        sa.select(Hire.id).where(Hire.campaign_id == row.id, Hire.state.in_(STARTED)).limit(1)
    )
    row.state = S.RUNNING if hired else S.REVIEWING
    await db.flush()


async def campaigns_due(db: AsyncSession, now: datetime | None = None) -> dict[str, int]:
    """Part of ``hires_sla`` (system session): the end of the intake, unanswered
    counters, and bids nobody can be hired on because the draft date has passed."""
    now = now or utc_now()
    counts = {"intake_ended": 0, "counters_expired": 0, "bids_expired": 0}
    ended = await db.scalars(
        sa.select(HireCampaign)
        .where(HireCampaign.state == S.OPEN, HireCampaign.apply_until <= now)
        .limit(500)
    )
    for row in ended.all():
        await sync_phase(db, row, now)
        await refund_pool(db, row)
        counts["intake_ended"] += 1
    counters = await db.execute(
        sa.select(HireCampaignCounter, HireCampaignBid)
        .join(HireCampaignBid, HireCampaignBid.id == HireCampaignCounter.bid_id)
        .where(
            HireCampaignCounter.state == CounterState.OPEN, HireCampaignCounter.expires_at <= now
        )
        .limit(500)
    )
    for counter, bid in counters.tuples().all():
        counter.state = CounterState.EXPIRED
        if bid.state == BidState.COUNTERED:
            bid.state = BidState.SHORTLISTED
            await bid_event(db, bid, "COUNTER_EXPIRED", Party.SYSTEM)
        counts["counters_expired"] += 1
    reviewing = await db.scalars(
        sa.select(HireCampaign)
        .where(
            HireCampaign.state.in_((S.REVIEWING, S.RUNNING)),
            sa.or_(
                HireCampaign.state == S.REVIEWING,
                sa.exists().where(
                    HireCampaignBid.campaign_id == HireCampaign.id,
                    HireCampaignBid.state.in_(OPEN_BIDS),
                ),
            ),
        )
        .order_by(HireCampaign.apply_until)
        .limit(500)
    )
    for row in reviewing.all():
        if Brief.model_validate(row.brief).timeline.draft_due > now:
            continue
        counts["bids_expired"] += await expire_bids(db, row)
        unpaid = await db.scalar(
            sa.select(Hire.id)
            .where(
                Hire.campaign_id == row.id,
                Hire.state.in_((HireState.OFFERED, HireState.ACCEPTED)),
            )
            .limit(1)
        )
        if row.state == S.REVIEWING and unpaid is None:
            row.state = S.CLOSED
            row.closed_at = now
    await db.flush()
    return counts


def creator_view(row: HireCampaign) -> dict[str, Any]:
    """What a creator reads: the brief without the seller's total budget."""
    brief = {k: v for k, v in row.brief.items() if k not in ("budget_paisa", "template_key")}
    return {
        "id": row.id,
        "state": row.state,
        "accepting": accepting(row),
        "published_at": row.published_at,
        "brief": brief,
        "swarm": swarm_view(row),
    }
