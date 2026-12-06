"""Creator referrals (V5 §6.7, WP-M6.3).

A creator shares ``ecomsbd.com/earn?ref=<handle>``; a person who creates a
creator workspace from it is recorded as referred (one row per referred
workspace, owned by the referrer). The reward at launch is a **visibility
boost**, never money (money rewards wait for ESCROW, §6.7):

* ``PENDING``: signed up through the link.
* ``QUALIFIED`` → ``REWARDED``: the nightly run found a commission of the
  referred creator past its hold (``RELEASABLE`` or later), i.e. a real,
  delivered, unreturned sale. The referrer's recommended-creator score gets
  × :data:`REFERRAL_BOOST` until ``reward_until`` (:data:`BOOST_DAYS`).
  Boosts do not stack: one active reward is enough.
* ``VOID``: still ``PENDING`` after :data:`QUALIFY_DAYS` (``EXPIRED``).

A link with an unknown handle, a creator who has not finished onboarding, or
a referrer who shares an owner with the new workspace records nothing, and
sign-up never fails because of the link. ML never reads this table to move
money (§1.2 invariant 6): the boost is a ranking factor only.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.logging import get_logger
from app.creators.handles import normalize_handle
from app.creators.models import CreatorProfile, MarketReferral, ReferralState
from app.db.tenancy import allow_cross_tenant

__all__ = [
    "BOOST_DAYS",
    "QUALIFY_DAYS",
    "REFERRAL_BOOST",
    "boosted_creators",
    "qualify_referrals",
    "record_referral",
    "referral_summary",
]

log = get_logger(__name__)

REFERRAL_BOOST = 1.05
BOOST_DAYS = 30
QUALIFY_DAYS = 180
REWARD_BOOST = "BOOST"
#: A commission in one of these states is past its hold and was not voided.
_QUALIFYING = ("RELEASABLE", "RELEASED", "STATEMENTED", "SETTLED", "PAID_OUT")
_CHUNK = 1000


async def record_referral(
    db: AsyncSession, *, referrer_handle: str | None, referred_tenant_id: uuid.UUID
) -> MarketReferral | None:
    """Record that ``referred_tenant_id`` came from ``referrer_handle``'s link.

    Returns ``None`` (and records nothing) for an empty, unknown or
    not-onboarded handle, the workspace itself, or a referrer that shares an
    owner with the new workspace.
    """
    from app.referrals.service import ReferralService

    raw = (referrer_handle or "").strip().lstrip("@")
    if not raw or len(raw) > 24:
        return None
    handle = normalize_handle(raw)
    with allow_cross_tenant("creator referral: the referrer's profile"):
        referrer = await db.scalar(sa.select(CreatorProfile).where(CreatorProfile.handle == handle))
        if (
            referrer is None
            or referrer.onboarding_completed_at is None
            or referrer.tenant_id == referred_tenant_id
            or await ReferralService._share_an_owner(db, referrer.tenant_id, referred_tenant_id)
        ):
            return None
        existing = await db.scalar(
            sa.select(MarketReferral).where(MarketReferral.referred_tenant_id == referred_tenant_id)
        )
        if existing is not None:
            return existing
        row = MarketReferral(
            tenant_id=referrer.tenant_id,
            referred_tenant_id=referred_tenant_id,
            state=str(ReferralState.PENDING),
            reward_kind=REWARD_BOOST,
        )
        db.add(row)
        await db.flush()
    log.info("creator referral recorded", extra={"referral_id": str(row.id)})
    return row


async def qualify_referrals(db: AsyncSession, now: datetime) -> dict[str, int]:
    """Nightly: reward PENDING referrals whose referred creator has a sale past
    its hold; expire the ones older than :data:`QUALIFY_DAYS`. Idempotent."""
    from app.commissions.models import MarketCommission

    counts = {"rewarded": 0, "expired": 0}
    pending = list(
        (
            await db.scalars(
                sa.select(MarketReferral).where(MarketReferral.state == str(ReferralState.PENDING))
            )
        ).all()
    )
    for start in range(0, len(pending), _CHUNK):
        chunk = pending[start : start + _CHUNK]
        qualified = set(
            (
                await db.scalars(
                    sa.select(MarketCommission.creator_tenant_id)
                    .where(
                        MarketCommission.creator_tenant_id.in_(
                            [row.referred_tenant_id for row in chunk]
                        ),
                        MarketCommission.state.in_(_QUALIFYING),
                    )
                    .distinct()
                )
            ).all()
        )
        for row in chunk:
            if row.referred_tenant_id in qualified:
                row.state = str(ReferralState.REWARDED)
                row.qualified_at = now
                row.rewarded_at = now
                row.reward_until = now + timedelta(days=BOOST_DAYS)
                counts["rewarded"] += 1
            elif _aware(row.created_at) <= now - timedelta(days=QUALIFY_DAYS):
                row.state = str(ReferralState.VOID)
                row.void_reason = "EXPIRED"
                counts["expired"] += 1
    await db.flush()
    return counts


async def boosted_creators(db: AsyncSession, ids: Sequence[str]) -> set[str]:
    """Creators (tenant id strings) with an unexpired referral boost."""
    now = utc_now()
    out: set[str] = set()
    uuids = [uuid.UUID(i) for i in ids]
    with allow_cross_tenant("discovery: creators with a referral boost"):
        for start in range(0, len(uuids), _CHUNK):
            out |= {
                str(t)
                for t in (
                    await db.scalars(
                        sa.select(MarketReferral.tenant_id)
                        .where(
                            MarketReferral.tenant_id.in_(uuids[start : start + _CHUNK]),
                            MarketReferral.state == str(ReferralState.REWARDED),
                            MarketReferral.reward_kind == REWARD_BOOST,
                            MarketReferral.reward_until > now,
                        )
                        .distinct()
                    )
                ).all()
            }
    return out


async def referral_summary(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, Any]:
    """The referrer's own view: its code, boost and referred creators. A
    referred creator shows by handle once onboarded (handles are public),
    otherwise with no name at all."""
    profile = await db.scalar(
        sa.select(CreatorProfile).where(CreatorProfile.tenant_id == tenant_id)
    )
    rows = list(
        (
            await db.scalars(
                sa.select(MarketReferral)
                .where(MarketReferral.tenant_id == tenant_id)
                .order_by(MarketReferral.created_at.desc())
                .limit(200)
            )
        ).all()
    )
    handles: dict[uuid.UUID, str] = {}
    if rows:
        with allow_cross_tenant("creator referral: referred creators' public handles"):
            handles = {
                tid: str(handle)
                for tid, handle in (
                    await db.execute(
                        sa.select(CreatorProfile.tenant_id, CreatorProfile.handle).where(
                            CreatorProfile.tenant_id.in_([r.referred_tenant_id for r in rows]),
                            CreatorProfile.onboarding_completed_at.is_not(None),
                            CreatorProfile.handle.is_not(None),
                        )
                    )
                ).all()
            }
    now = utc_now()
    active = [
        _aware(r.reward_until)
        for r in rows
        if r.state == ReferralState.REWARDED and r.reward_until and _aware(r.reward_until) > now
    ]
    counts = {str(state): 0 for state in ReferralState}
    for row in rows:
        counts[row.state] = counts.get(row.state, 0) + 1
    code = profile.handle if profile is not None and profile.onboarding_completed_at else None
    return {
        "code": code,
        "path": f"/earn?ref={code}" if code else None,
        "boost_until": max(active) if active else None,
        "boost_days": BOOST_DAYS,
        "counts": counts,
        "items": [
            {
                "id": row.id,
                "handle": handles.get(row.referred_tenant_id),
                "state": row.state,
                "created_at": row.created_at,
                "rewarded_at": row.rewarded_at,
                "reward_until": row.reward_until,
            }
            for row in rows
        ],
    }


def _aware(value: datetime) -> datetime:
    from datetime import UTC

    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
