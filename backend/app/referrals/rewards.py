"""The referral reward: one deal at the REFERRAL promotion's lower fee for both shops.

It is earned by the new shop's first settled creator deal of the promotion's minimum, with
a creator who is not the same people. A shop invited by a creator earns its own deal; the
creator gets the visibility boost (decision D5).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.audit import AuditAction, record_audit
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import ensure_utc
from app.core.config import Settings, get_settings
from app.core.context import use_context
from app.core.logging import get_logger
from app.creators.models import MarketReferral
from app.creators.models import ReferralState as CreatorReferralState
from app.creators.referrals import BOOST_DAYS
from app.db.session import session_scope, system_session
from app.db.tenancy import allow_cross_tenant
from app.fees.settled import SettledDeal, settled_events
from app.promotions.models import (
    Promotion,
    PromotionClaim,
    PromotionStatus,
    PromotionType,
)
from app.promotions.people import links
from app.referrals.models import (
    Referral,
    ReferralCreditState,
    ReferralHoldReason,
    ReferralState,
    ReferralVoidReason,
)
from app.tenants.models import Tenant, TenantKind, TenantStatus

__all__ = ["CLAIM_DAYS", "referral_offer", "reward_due"]

log = get_logger("app.referrals")

#: How long an earned reward waits for a deal.
CLAIM_DAYS = 90


async def referral_offer(db: AsyncSession, now: datetime) -> Promotion | None:
    """The referral promotion that runs now."""
    row: Promotion | None = await db.scalar(
        sa.select(Promotion).where(
            Promotion.type == PromotionType.REFERRAL,
            Promotion.status == PromotionStatus.ACTIVE,
            Promotion.valid_from <= now,
            Promotion.valid_to > now,
        )
    )
    return row


async def reward_due(now: datetime, *, settings: Settings | None = None) -> int:
    """Hourly: every waiting referral whose new shop has earned it, each on its own."""
    settings = settings or get_settings()
    async with system_session("referrals: who may have earned the reward") as db:
        offer = await referral_offer(db, now)
        if offer is None:
            return 0
        waiting = {
            Referral: list(
                await db.execute(
                    sa.select(Referral.id, Referral.referred_tenant_id, Referral.created_at).where(
                        Referral.state == ReferralState.PENDING
                    )
                )
            ),
            MarketReferral: list(
                await db.execute(
                    sa.select(
                        MarketReferral.id,
                        MarketReferral.referred_tenant_id,
                        MarketReferral.created_at,
                    )
                    .join(Tenant, Tenant.id == MarketReferral.referred_tenant_id)
                    .where(
                        MarketReferral.state == CreatorReferralState.PENDING,
                        Tenant.kind == TenantKind.SELLER,
                    )
                )
            ),
        }
        rows = [(model, *row) for model, found in waiting.items() for row in found]
        if not rows:
            return 0
        smallest = int(offer.conditions["trigger_min_paisa"])
        deals = [
            deal
            for deal in await settled_events(
                db, min(ensure_utc(at) for *_, at in rows), now, shops={row[2] for row in rows}
            )
            if deal.paisa >= smallest
        ]
    rewarded = 0
    for model, referral_id, shop, joined in rows:
        own = [d for d in deals if d.tenant_id == shop and d.at >= ensure_utc(joined)]
        if not own:
            continue
        try:
            async with system_session("referrals: reward one referral") as db:
                given = await _reward(db, settings, model, referral_id, own, now)
            for tenant_id in given:
                await _tell(tenant_id, offer, referral_id)
            rewarded += bool(given)
        except Exception:
            log.exception("referral reward failed", extra={"referral_id": str(referral_id)})
    return rewarded


async def _reward(
    db: AsyncSession,
    settings: Settings,
    model: type[Referral] | type[MarketReferral],
    referral_id: uuid.UUID,
    deals: Iterable[SettledDeal],
    now: datetime,
) -> list[uuid.UUID]:
    """The shops that got the reward now."""
    offer = await db.scalar(
        sa.select(Promotion)
        .where(Promotion.type == PromotionType.REFERRAL, Promotion.status == PromotionStatus.ACTIVE)
        .with_for_update()
    )
    row: Referral | MarketReferral | None = await db.get(model, referral_id, with_for_update=True)
    if (
        offer is None
        or row is None
        or row.state != ReferralState.PENDING
        or not await FeatureFlagService(db).is_enabled(
            FlagKey.REFERRALS_ENABLED, tenant_id=row.referred_tenant_id
        )
    ):
        return []
    with allow_cross_tenant("referrals: are these the same people"):
        same_people = await links(
            db, settings, row.tenant_id, row.referred_tenant_id, now=now, network=False
        )
        earned = None
        for deal in [] if same_people else deals:
            if not await links(db, settings, deal.tenant_id, deal.creator_tenant_id, now=now):
                earned = deal
                break
    if same_people:
        row.state = str(ReferralState.VOID)
        row.void_reason = str(ReferralVoidReason.LINKED)
        return []
    if earned is None:
        return []
    shops = [row.referred_tenant_id]
    if isinstance(row, Referral):
        referrer = await db.get(Tenant, row.tenant_id)
        if referrer is not None and referrer.status == TenantStatus.ACTIVE:
            shops.append(row.tenant_id)
    if not await _budget_left(db, offer, len(shops), now):
        log.warning("referral reward waits: no budget", extra={"referral_id": str(row.id)})
        return []
    for tenant_id in shops:
        db.add(
            PromotionClaim(
                tenant_id=tenant_id,
                promotion_id=offer.id,
                claim_key=f"referral:{row.id}:{tenant_id}",
                expires_at=now + timedelta(days=CLAIM_DAYS),
            )
        )
    row.state = str(ReferralState.REWARDED)
    row.rewarded_at = now
    if isinstance(row, Referral):
        row.qualifying_deal = f"{earned.type}:{earned.id}".lower()
        row.referred_credit_state = str(ReferralCreditState.GRANTED)
        if row.tenant_id in shops:
            row.referrer_credit_state = str(ReferralCreditState.GRANTED)
        else:
            row.referrer_credit_state = str(ReferralCreditState.HELD)
            row.referrer_hold_reason = str(ReferralHoldReason.SHOP_NOT_ACTIVE)
    else:
        row.qualified_at = now
        row.reward_until = now + timedelta(days=BOOST_DAYS)
    await db.flush()
    for tenant_id in shops:
        await record_audit(
            db,
            AuditAction.REFERRAL_REWARDED,
            entity_type="referral",
            entity_id=row.id,
            context={"promotion_id": str(offer.id), "deal": f"{earned.type}:{earned.id}"},
            tenant_id=tenant_id,
        )
    return shops


async def _budget_left(db: AsyncSession, offer: Promotion, more: int, now: datetime) -> bool:
    """Rewards given but not used yet are promises too."""
    with allow_cross_tenant("referrals: rewards waiting for a deal"):
        waiting = int(
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(PromotionClaim)
                .where(
                    PromotionClaim.promotion_id == offer.id,
                    PromotionClaim.used_at.is_(None),
                    PromotionClaim.expires_at > now,
                )
            )
            or 0
        )
    cap = int(offer.benefit["cap_paisa"])
    return (
        offer.used_paisa + (waiting + more) * cap <= offer.budget_paisa
        and offer.redemption_count + waiting + more <= offer.max_redemptions
    )


async def _tell(tenant_id: uuid.UUID, offer: Promotion, referral_id: uuid.UUID) -> None:
    from app.promotions.jobs import notify_shop

    params = {
        "event": "REWARD",
        "name_en": offer.name_en,
        "name_bn": offer.name_bn,
        "cap_paisa": int(offer.benefit["cap_paisa"]),
    }
    with use_context(tenant_id=tenant_id):
        async with session_scope() as db:
            await notify_shop(db, params, dedupe_key=f"referral:{referral_id}")
