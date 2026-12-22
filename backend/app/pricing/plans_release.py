"""The plans release (PLANS_PROMPT.md Q1 step 2): two Pricing Book versions, published
through :class:`~app.pricing.service.PricingService`, never by a migration.

a. Now (better for everyone): Growth and Pro on sale, the cheaper big packs, Free unchanged.
   It replaces the scheduled D1 version, if one waits.
b. Scheduled: Free 15 % and the SMS/call limits (D1) on one date, the D1 date when it is
   still at least the notice period away, else the next 1st of a month that is.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import ensure_utc, utc_now
from app.core.config import Settings
from app.pricing.models import PricingState, PricingVersion
from app.pricing.seed import plans_later, plans_now
from app.pricing.service import PricingService

__all__ = ["change_date", "first_of_month_on_or_after", "publish_plans"]

_DHAKA = ZoneInfo("Asia/Dhaka")


def first_of_month_on_or_after(at: datetime) -> datetime:
    """00:00 Asia/Dhaka on the first 1st of a month at or after ``at``."""
    local = ensure_utc(at).astimezone(_DHAKA)
    first = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if first < local:
        year, month = (first.year + 1, 1) if first.month == 12 else (first.year, first.month + 1)
        first = first.replace(year=year, month=month)
    return first.astimezone(ensure_utc(at).tzinfo)


def change_date(scheduled: datetime | None, notice_at: datetime, notice_days: int) -> datetime:
    """Part 1 §1.5 rule 1: the D1 date if it is still far enough, else the next 1st that is."""
    earliest = ensure_utc(notice_at) + timedelta(days=notice_days)
    if scheduled is not None and ensure_utc(scheduled) >= earliest:
        return ensure_utc(scheduled)
    return first_of_month_on_or_after(earliest)


async def publish_plans(
    db: AsyncSession, settings: Settings, *, actor: str, reason: str = "Plans and Free 15 %"
) -> tuple[PricingVersion, PricingVersion]:
    """Publish (a) now and schedule (b). Returns both rows. The caller commits."""
    import sqlalchemy as sa

    service = PricingService(db, settings, actor=actor)
    waiting = await db.scalar(
        sa.select(PricingVersion).where(PricingVersion.state == PricingState.SCHEDULED)
    )
    scheduled_at = waiting.effective_from if waiting is not None else None
    in_force = await service.in_force()
    now_body = plans_now(dict(in_force.body))
    await service.create_draft(now_body)
    first = await service.publish(
        effective_from=None,
        reason=f"{reason}: plans on sale, cheaper big packs",
        replace_scheduled=waiting is not None,
    )
    when = change_date(scheduled_at, utc_now(), settings.market_terms_notice_days)
    await service.create_draft(plans_later(now_body))
    second = await service.publish(
        effective_from=when, reason=f"{reason}: Free 15 % and SMS/call limits"
    )
    return first, second
