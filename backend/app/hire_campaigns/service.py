"""Campaign lifecycle (V6 WP-H2.1, spec §2.5, §2.10.5).

``DRAFT → OPEN → REVIEWING → RUNNING → CLOSED``; ``CANCELLED`` only while no hire
is funded. Publishing checks the brief, the plan's ``hire_active_campaigns`` and
moderation (V5 rules: prohibited category or words, the optional classifier can
only hold back); a held brief waits in ``PENDING_REVIEW`` for support. A published
brief is fixed: creators price what they read. Only ``apply_until`` may move, later.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import AppError, ConflictError, ErrorCode, NotFoundError, ValidationError
from app.entitlements.catalog import Entitlement
from app.entitlements.service import EntitlementService
from app.hire_campaigns.brief import Brief, brief_text, problems
from app.hire_campaigns.models import (
    ACTIVE_STATES,
    HireCampaign,
    HireCampaignItem,
    HireCampaignState,
)
from app.market.ai import MarketAi
from app.market.models import MarketListing
from app.market.taxonomy import get_taxonomy
from app.products.models import Product

__all__ = ["HireCampaignService", "accepting", "creator_view"]

S = HireCampaignState


def accepting(campaign: HireCampaign, now: datetime | None = None) -> bool:
    """Open and before ``apply_until`` (the job moves it to REVIEWING soon after)."""
    return campaign.state == S.OPEN and campaign.apply_until > (now or utc_now())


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
        if not accepting(row):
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
        row.state = S.OPEN if approve else S.REJECTED
        row.published_at = utc_now() if approve else None
        await self.db.flush()
        return row

    async def close(self, row: HireCampaign) -> HireCampaign:
        """Stop taking applications; hires already made go on."""
        if row.state not in (S.OPEN, S.REVIEWING, S.RUNNING):
            raise _state_error(row)
        row.state = S.CLOSED
        row.closed_at = utc_now()
        await self.db.flush()
        return row

    async def cancel(self, row: HireCampaign) -> HireCampaign:
        if row.state in (S.CLOSED, S.CANCELLED, S.RUNNING):
            raise _state_error(row)
        row.state = S.CANCELLED
        row.closed_at = utc_now()
        await self.db.flush()
        return row


def creator_view(row: HireCampaign) -> dict[str, Any]:
    """What a creator reads: the brief without the seller's total budget."""
    brief = {k: v for k, v in row.brief.items() if k not in ("budget_paisa", "template_key")}
    return {
        "id": row.id,
        "state": row.state,
        "accepting": accepting(row),
        "published_at": row.published_at,
        "brief": brief,
    }
