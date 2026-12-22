"""Reading, drafting and publishing the Pricing Book.

* :func:`active` is what every price in the product reads. It is cached for a minute per
  process; the process that publishes drops its cache at commit, the worker on
  ``pricing.published``.
* :class:`PricingService` is the admin side. Anything worse for the people who pay is
  refused unless it starts at least ``MARKET_TERMS_NOTICE_DAYS`` days from now.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from pydantic import ValidationError as BodyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.audit import AuditAction, record_audit
from app.common.outbox import OutboxEvent, OutboxTopic, enqueue
from app.core.clock import ensure_utc, utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.pricing.models import PricingState, PricingVersion
from app.pricing.schema import Change, Pack, PriceBody, changes

__all__ = [
    "CACHE_SECONDS",
    "PricingService",
    "Version",
    "activate_due",
    "active",
    "parse_body",
    "pick",
    "play_pack",
    "reset_pricing_cache",
    "upcoming",
]

CACHE_SECONDS = 60


@dataclass(frozen=True, slots=True)
class Version:
    """A published version, detached from any session."""

    id: uuid.UUID
    number: int
    effective_from: datetime
    body: PriceBody


_cache: tuple[float, tuple[Version, ...]] | None = None


def reset_pricing_cache() -> None:
    global _cache
    _cache = None


def pick(versions: tuple[Version, ...], at: datetime) -> Version:
    """The version in force at ``at``: the last one to have begun."""
    begun = [v for v in versions if v.effective_from <= at]
    if not begun:
        raise LookupError("The Pricing Book has no version for that day")
    return max(begun, key=lambda v: (v.effective_from, v.number))


async def _book(db: AsyncSession) -> tuple[Version, ...]:
    global _cache
    now = time.monotonic()
    if _cache is not None and now - _cache[0] < CACHE_SECONDS:
        return _cache[1]
    rows = (
        await db.execute(
            sa.select(
                PricingVersion.id,
                PricingVersion.number,
                PricingVersion.effective_from,
                PricingVersion.body,
            ).where(PricingVersion.number.is_not(None), PricingVersion.effective_from.is_not(None))
        )
    ).all()
    versions = tuple(
        Version(id=r[0], number=r[1], effective_from=r[2], body=PriceBody.model_validate(r[3]))
        for r in rows
    )
    _cache = (now, versions)
    return versions


async def active(db: AsyncSession, at: datetime | None = None) -> Version:
    """The version in force now (or at ``at``)."""
    return pick(await _book(db), ensure_utc(at) if at is not None else utc_now())


async def upcoming(db: AsyncSession, at: datetime | None = None) -> Version | None:
    """The next version to begin after now (or ``at``), if one is scheduled."""
    moment = ensure_utc(at) if at is not None else utc_now()
    later = [v for v in await _book(db) if v.effective_from > moment]
    return min(later, key=lambda v: (v.effective_from, v.number)) if later else None


async def metered_from(db: AsyncSession, at: datetime | None = None) -> datetime | None:
    """When SMS and calls start to be counted: ``at`` itself once they are, a scheduled
    day while they are still free, or None when no published version counts them."""
    moment = ensure_utc(at) if at is not None else utc_now()
    if (await active(db, moment)).body.benefits.metered:
        return moment
    days = [
        v.effective_from
        for v in await _book(db)
        if v.effective_from > moment and v.body.benefits.metered
    ]
    return min(days, default=None)


async def play_pack(db: AsyncSession, product_id: str) -> tuple[Version, Pack] | None:
    """The pack a Play product stands for: today's book first, then the newest older one,
    as a buyer may have paid just before the pack was taken out."""
    now = utc_now()
    first = await active(db, now)
    older = sorted(
        (v for v in await _book(db) if v.effective_from <= now),
        key=lambda v: v.number,
        reverse=True,
    )
    for version in (first, *older):
        for pack in version.body.packs:
            if pack.play_product_id == product_id:
                return version, pack
    return None


def parse_body(raw: dict[str, Any], settings: Settings) -> PriceBody:
    """A body within its bounds, or a 422 that names the fields."""
    try:
        body = PriceBody.model_validate(raw)
    except BodyError as exc:
        raise ValidationError(
            "Some prices are outside their limits",
            details={
                "fields": [
                    {"field": ".".join(str(p) for p in e["loc"]), "problem": e["msg"]}
                    for e in exc.errors()
                ]
            },
        ) from None
    if body.creator_fee_bps and settings.market_settlement_mode == "DIRECT":
        raise ValidationError(
            "A creator fee cannot be collected while sellers pay creators directly",
            details={"field": "creator_fee_bps", "reason": "direct_settlement"},
        )
    return body


class PricingService:
    def __init__(self, db: AsyncSession, settings: Settings, *, actor: str) -> None:
        self._db = db
        self._settings = settings
        self._actor = actor[:120]

    # ------------------------------------------------------------------ read ---

    async def versions(self) -> list[PricingVersion]:
        """Newest first; the draft on top."""
        rows = await self._db.scalars(
            sa.select(PricingVersion).order_by(
                PricingVersion.number.is_(None).desc(), PricingVersion.number.desc()
            )
        )
        return list(rows)

    async def _in_state(self, state: PricingState) -> PricingVersion | None:
        row: PricingVersion | None = await self._db.scalar(
            sa.select(PricingVersion).where(PricingVersion.state == state).with_for_update()
        )
        return row

    async def draft(self) -> PricingVersion:
        row = await self._in_state(PricingState.DRAFT)
        if row is None:
            raise NotFoundError("There is no draft")
        return row

    async def in_force(self) -> PricingVersion:
        """The version in force, straight from the table."""
        row = await self._db.scalar(
            sa.select(PricingVersion)
            .where(PricingVersion.number.is_not(None), PricingVersion.effective_from <= utc_now())
            .order_by(PricingVersion.effective_from.desc(), PricingVersion.number.desc())
            .limit(1)
        )
        if row is None:
            raise NotFoundError("The Pricing Book is empty")
        return row

    async def compare(self, body: PriceBody) -> list[Change]:
        """What ``body`` changes against the version in force."""
        return changes(PriceBody.model_validate((await self.in_force()).body), body)

    # ----------------------------------------------------------------- write ---

    async def create_draft(self, raw: dict[str, Any] | None) -> PricingVersion:
        """A draft from ``raw``, or a copy of the version in force."""
        if await self._in_state(PricingState.DRAFT) is not None:
            raise ConflictError("There is already a draft", details={"reason": "draft_exists"})
        source = raw if raw is not None else (await self.in_force()).body
        row = PricingVersion(
            state=PricingState.DRAFT,
            body=parse_body(source, self._settings).dump(),
            created_by=self._actor,
        )
        self._db.add(row)
        await self._db.flush()
        await self._audit(AuditAction.ADMIN_PRICING_DRAFTED, row, "new draft", {})
        return row

    async def update_draft(self, raw: dict[str, Any]) -> PricingVersion:
        row = await self.draft()
        before = PriceBody.model_validate(row.body)
        body = parse_body(raw, self._settings)
        row.body = body.dump()
        await self._db.flush()
        await self._audit(
            AuditAction.ADMIN_PRICING_DRAFTED,
            row,
            "draft edited",
            {"changes": [c.model_dump(mode="json") for c in changes(before, body)]},
        )
        return row

    async def publish(
        self, *, effective_from: datetime | None, reason: str, replace_scheduled: bool = False
    ) -> PricingVersion:
        return await self._publish(
            await self.draft(), effective_from, reason, replace_scheduled=replace_scheduled
        )

    async def rollback(
        self,
        to_number: int,
        *,
        effective_from: datetime | None,
        reason: str,
        replace_scheduled: bool = False,
    ) -> PricingVersion:
        """Publish an old version's body again, as a new version and by the same rules."""
        old = await self._db.scalar(
            sa.select(PricingVersion).where(PricingVersion.number == to_number)
        )
        if old is None:
            raise NotFoundError("There is no such version")
        # Never a DRAFT: one may be open, and rolling back must not touch it.
        row = PricingVersion(state=PricingState.RETIRED, body=old.body, created_by=self._actor)
        return await self._publish(
            row,
            effective_from,
            reason,
            replace_scheduled=replace_scheduled,
            context={"rollback_to": to_number},
        )

    async def announce(self, reason: str) -> PricingVersion:
        """Tell shops about the version in force when nobody has: a version that a migration
        wrote sends no notice of its own."""
        row = await self.in_force()
        before = await self._db.scalar(
            sa.select(PricingVersion)
            .where(
                PricingVersion.number < row.number,
                PricingVersion.effective_from.is_not(None),
            )
            .order_by(PricingVersion.number.desc())
            .limit(1)
        )
        told = await self._db.scalar(
            sa.select(OutboxEvent.id).where(OutboxEvent.dedupe_key == _notice_key(row, True))
        )
        if before is None or told is not None:
            raise ConflictError(
                "This version was already announced", details={"reason": "announced"}
            )
        diff = changes(PriceBody.model_validate(before.body), PriceBody.model_validate(row.body))
        await self._audit(
            AuditAction.ADMIN_PRICING_PUBLISHED,
            row,
            reason,
            {"number": row.number, "announced": True},
        )
        await _announce(self._db, row, before, diff, started=True)
        return row

    async def _publish(
        self,
        row: PricingVersion,
        effective_from: datetime | None,
        reason: str,
        *,
        replace_scheduled: bool,
        context: dict[str, Any] | None = None,
    ) -> PricingVersion:
        now = utc_now()
        wanted = ensure_utc(effective_from) if effective_from is not None else now
        begins_now = wanted <= now
        start = max(wanted, now)
        body = parse_body(row.body, self._settings)
        waiting = await self._in_state(PricingState.SCHEDULED)
        if waiting is not None and waiting.effective_from is not None:
            if waiting.effective_from <= now:
                # It has begun and the five-minute job has not marked it yet.
                await activate_due(self._db)
            elif not replace_scheduled:
                raise ConflictError(
                    "Another version is already scheduled",
                    details={
                        "reason": "scheduled_exists",
                        "number": waiting.number,
                        "effective_from": waiting.effective_from.isoformat(),
                    },
                )
            else:
                waiting.state = PricingState.RETIRED
                waiting.effective_from = None
                await self._db.flush()
        current = await self.in_force()
        diff = changes(PriceBody.model_validate(current.body), body)
        worse = [c.key for c in diff if c.worse]
        earliest = now + timedelta(days=self._settings.market_terms_notice_days)
        if worse and start < earliest:
            raise ValidationError(
                "Changes that cost people more need notice",
                details={
                    "reason": "notice",
                    "worse": worse,
                    "notice_days": self._settings.market_terms_notice_days,
                    "earliest": earliest.isoformat(),
                },
            )
        last = await self._db.scalar(sa.select(sa.func.max(PricingVersion.number)))
        row.number = int(last or 0) + 1
        row.reason = reason.strip()[:300]
        row.published_by = self._actor
        row.published_at = now
        row.effective_from = start
        self._db.add(row)
        if begins_now:
            await _start(self._db, row)
        else:
            row.state = PricingState.SCHEDULED
            await self._db.flush()
        await self._audit(
            AuditAction.ADMIN_PRICING_PUBLISHED,
            row,
            row.reason,
            {
                **(context or {}),
                "number": row.number,
                "effective_from": start.isoformat(),
                "changes": [c.model_dump(mode="json") for c in diff],
            },
        )
        await _announce(self._db, row, current, diff, started=begins_now)
        _drop_cache_at_commit(self._db)
        return row

    async def _audit(
        self, action: AuditAction, row: PricingVersion, reason: str, context: dict[str, Any]
    ) -> None:
        await record_audit(
            self._db,
            action,
            entity_type="pricing_version",
            entity_id=row.id,
            reason=reason,
            context={"admin": self._actor, **context},
        )


async def _start(db: AsyncSession, row: PricingVersion) -> None:
    """``row`` is the ACTIVE one from here on (the old one leaves that state first)."""
    await db.execute(
        sa.update(PricingVersion)
        .where(PricingVersion.state == PricingState.ACTIVE)
        .values(state=PricingState.RETIRED)
    )
    row.state = PricingState.ACTIVE
    await db.flush()


def _notice_key(row: PricingVersion, started: bool) -> str:
    return f"pricing:{row.number}:{'started' if started else 'scheduled'}"


async def _announce(
    db: AsyncSession,
    row: PricingVersion,
    before: PricingVersion,
    diff: list[Change],
    *,
    started: bool,
) -> None:
    await enqueue(
        db,
        OutboxTopic.PRICING_PUBLISHED,
        {
            "number": row.number,
            "from_number": before.number,
            "effective_from": row.effective_from.isoformat() if row.effective_from else None,
            "started": started,
            "keys": [c.key for c in diff],
        },
        dedupe_key=_notice_key(row, started),
    )


def _drop_cache_at_commit(db: AsyncSession) -> None:
    """Dropping it earlier would let another request cache the old book again."""

    def drop(_session: Any) -> None:
        from app.site.config import reset_site_config_cache

        reset_pricing_cache()
        reset_site_config_cache()

    sa.event.listen(db.sync_session, "after_commit", drop, once=True)


async def activate_due(db: AsyncSession) -> int | None:
    """Mark a scheduled version that has begun as ACTIVE and announce it; its number.

    The new prices apply from ``effective_from`` on whether or not this ran.
    """
    row = await db.scalar(
        sa.select(PricingVersion)
        .where(
            PricingVersion.state == PricingState.SCHEDULED,
            PricingVersion.effective_from <= utc_now(),
        )
        .with_for_update()
    )
    if row is None:
        return None
    before = await db.scalar(
        sa.select(PricingVersion).where(PricingVersion.state == PricingState.ACTIVE)
    )
    await _start(db, row)
    if before is not None:
        diff = changes(PriceBody.model_validate(before.body), PriceBody.model_validate(row.body))
        await _announce(db, row, before, diff, started=True)
    _drop_cache_at_commit(db)
    return row.number
