"""Which promotion a deal gets, and what becomes of it.

A deal gets one fee promotion at most: the one that leaves the lowest fee. On a tie the one
that spends the least of what the seller holds: an automatic offer, then a referral reward,
then a code.

* :meth:`Promotions.reserve` when the deal is made: sets the discount aside in the budget.
* :meth:`Promotions.settle` when it is paid: consumes what was really saved, frees the rest.
* :meth:`Promotions.release` when it is called off: everything goes back.
* A commission contract settles order by order: :meth:`Promotions.take` per delivered order,
  :meth:`Promotions.give_back` for one that came back, until the cap or the end of the offer.

A suspicious use is HELD: the deal pays the normal fee, and an admin's yes
(``app.promotions.review``) pays the difference back.

The limits are per person, so the methods read across workspaces: each opens its own
``allow_cross_tenant`` and names the shop in every query.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import ensure_utc, utc_now
from app.core.config import Settings
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.fees.quote import DealType, discount_of
from app.pricing.service import active
from app.promotions.models import (
    OPEN_STATES,
    LedgerKind,
    Promotion,
    PromotionClaim,
    PromotionLedger,
    PromotionPhone,
    PromotionRedemption,
    PromotionStatus,
    PromotionType,
    RedemptionState,
)
from app.promotions.people import links, proved_phones, same_person_shops
from app.promotions.schema import AudienceKind, Conditions, PromotionBody, needs_phone
from app.tenants.models import Tenant

__all__ = [
    "CREDIT",
    "PACK",
    "Candidate",
    "Deal",
    "Promotions",
    "Refusal",
    "Shop",
    "body_of",
    "in_holdout",
    "to_bps",
]

log = get_logger("app.promotions")

#: ``deal_type`` of the two uses that are not creator deals.
PACK = "PACK"
CREDIT = "CREDIT"
#: This many promoted deals with young shops in 30 days: the creator's next ones are held.
FARM_DEALS = 5
FARM_DAYS = 30

_AUTOMATIC = (PromotionType.WELCOME_DEAL, PromotionType.FEE_HOLIDAY)
_ORDER = {PromotionType.REFERRAL: 1, PromotionType.COUPON: 2}


@dataclass(frozen=True, slots=True)
class Deal:
    type: str
    #: The creator's price; ``None`` for a commission contract, whose value comes later.
    amount_paisa: int | None
    creator_tenant_id: uuid.UUID | None = None
    id: uuid.UUID | None = None
    #: The hire this contract belongs to: not an earlier deal of the shop.
    besides: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class Candidate:
    promotion: Promotion
    to_bps: int
    #: What this deal would save; for a commission contract, the most it can save.
    discount_paisa: int
    claim: PromotionClaim | None = None

    @property
    def order(self) -> int:
        return _ORDER.get(PromotionType(self.promotion.type), 0)


@dataclass(frozen=True, slots=True)
class Refusal:
    """Why a promotion does not apply, for a message a seller can act on."""

    promotion: Promotion
    #: NOT_STARTED, ENDED, NOT_RUNNING, AUDIENCE, DEAL_TYPE, MIN_DEAL, NOT_FIRST_DEAL,
    #: VERIFY_PHONE, USED or USED_UP.
    reason: str


@dataclass(slots=True)
class Shop:
    """What the checks need to know about a shop, read once."""

    tenant: Tenant
    person_key: str | None
    #: Every shop of the same person, this one included.
    shops: set[uuid.UUID]
    deals: int
    phone: PromotionPhone | None = None
    #: ``{promotion: [(shop, person, paisa set aside)]}`` once read for a list of offers
    #: (:meth:`Promotions.read_uses`). ``None`` = ask each time, as a reservation must.
    uses: dict[uuid.UUID, list[tuple[uuid.UUID, str | None, int]]] | None = None


def body_of(row: Promotion) -> PromotionBody:
    return PromotionBody.model_validate(
        {name: getattr(row, name) for name in PromotionBody.model_fields}
    )


def to_bps(benefit: dict[str, Any], bps: int) -> int | None:
    """The fee rate a benefit leaves, never above today's; ``None`` for SMS and packs."""
    if benefit["kind"] == "FEE_SET_BPS":
        return min(bps, int(benefit["bps"]))
    if benefit["kind"] == "FEE_PERCENT_OFF":
        return (bps * (100 - int(benefit["percent"])) + 50) // 100
    return None


def in_holdout(promotion_id: uuid.UUID, tenant_id: uuid.UUID, holdout_bps: int) -> bool:
    """A shop is always in the same group of one promotion, and in unrelated ones of others."""
    digest = hashlib.sha256(f"{promotion_id}:{tenant_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 10_000 < holdout_bps


def _kept_out(candidate: Candidate, tenant_id: uuid.UUID) -> bool:
    return candidate.claim is None and in_holdout(
        candidate.promotion.id, tenant_id, candidate.promotion.holdout_bps
    )


def _shown(
    found: list[Candidate], refused: list[Refusal], tenant_id: uuid.UUID
) -> tuple[Candidate | None, Refusal | None]:
    """The offer a shop sees for a deal, and the one that only waits for a proved phone."""
    best = next((c for c in found if not _kept_out(c, tenant_id)), None)
    locked = next(
        (
            r
            for r in refused
            if r.reason == "VERIFY_PHONE"
            and not in_holdout(r.promotion.id, tenant_id, r.promotion.holdout_bps)
        ),
        None,
    )
    return best, locked


class Promotions:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def changed(self, statement: Any) -> bool:
        result = await self.db.execute(statement.execution_options(synchronize_session=False))
        return bool(cast("CursorResult[Any]", result).rowcount)

    # ------------------------------------------------------------- who and what ---

    async def shop(self, tenant_id: uuid.UUID, now: datetime, deal: Deal | None = None) -> Shop:
        """Two reads. Runs under ``allow_cross_tenant``: every part names its shop."""
        made = [stmt.scalar_subquery() for stmt in self._deals_made(tenant_id, deal)]
        last = (
            proved_phones(tenant_id)
            .with_only_columns(PromotionPhone.id)
            .limit(1)
            .correlate(None)
            .scalar_subquery()
        )
        found = (
            await self.db.execute(
                sa.select(Tenant, PromotionPhone, *made)
                .outerjoin(PromotionPhone, PromotionPhone.id == last)
                .where(Tenant.id == tenant_id)
            )
        ).first()
        if found is None:
            raise LookupError(f"shop {tenant_id}")
        tenant, phone, *deals = found
        key = phone.person_key if phone is not None else None
        return Shop(
            tenant=tenant,
            person_key=key,
            shops=await same_person_shops(self.db, tenant_id, key, now=now),
            deals=sum(int(n or 0) for n in deals),
            phone=phone,
        )

    @staticmethod
    def _deals_made(tenant_id: uuid.UUID, now_making: Deal | None) -> list[sa.Select[Any]]:
        """Creator deals this shop really made: accepted, not only offered."""
        from app.hires.models import Hire
        from app.market.deal_models import ContractSource, MarketContract
        from app.market.sponsor_models import MarketSponsorship

        this = [i for i in (now_making.id, now_making.besides) if i] if now_making else []
        counts: list[sa.Select[Any]] = []
        for model, seller, made in (
            (
                MarketContract,
                MarketContract.seller_tenant_id,
                # These two are counted as the sponsored post or the hire they belong to.
                MarketContract.source.not_in([ContractSource.SPONSORED, ContractSource.HIRE]),
            ),
            (
                MarketSponsorship,
                MarketSponsorship.seller_tenant_id,
                MarketSponsorship.accepted_at.is_not(None),
            ),
            (Hire, Hire.seller_tenant_id, Hire.accepted_at.is_not(None)),
        ):
            counts.append(
                sa.select(sa.func.count(model.id)).where(
                    seller == tenant_id, made, model.id.not_in(this)
                )
            )
        return counts

    async def read_uses(self, shop: Shop, promotions: Iterable[Promotion]) -> None:
        """The person's open uses of these promotions, in one read instead of two for each.
        Only to show or to choose offers: a reservation counts again under its lock."""
        found: dict[uuid.UUID, list[tuple[uuid.UUID, str | None, int]]]
        found = {promotion.id: [] for promotion in promotions}
        if found:
            theirs: sa.ColumnElement[bool] = PromotionRedemption.tenant_id.in_(shop.shops)
            if shop.person_key is not None:
                theirs = sa.or_(theirs, PromotionRedemption.person_key == shop.person_key)
            rows = await self.db.execute(
                sa.select(
                    PromotionRedemption.promotion_id,
                    PromotionRedemption.tenant_id,
                    PromotionRedemption.person_key,
                    PromotionRedemption.reserved_paisa,
                ).where(
                    PromotionRedemption.promotion_id.in_(found),
                    theirs,
                    PromotionRedemption.state.in_(OPEN_STATES),
                )
            )
            for promotion_id, tenant_id, person, paisa in rows.tuples():
                found[promotion_id].append((tenant_id, person, int(paisa)))
        shop.uses = found

    async def _used(self, promotion: Promotion, shop: Shop, *, person: bool) -> tuple[int, int]:
        """``(uses, paisa set aside)`` by the person, or only by this shop."""
        if shop.uses is None or promotion.id not in shop.uses:
            if person:
                return await self.used(promotion, shop.shops, shop.person_key)
            return await self.used(promotion, {shop.tenant.id})
        rows = shop.uses[promotion.id]
        paisa = [amount for tenant, _, amount in rows if person or tenant == shop.tenant.id]
        return len(paisa), sum(paisa)

    async def used(
        self, promotion: Promotion, shops: set[uuid.UUID], person_key: str | None = None
    ) -> tuple[int, int]:
        """``(uses, paisa set aside)`` of one promotion by these shops, or with this phone:
        a deleted account no longer links its shop to the person, the use still does."""
        theirs: sa.ColumnElement[bool] = PromotionRedemption.tenant_id.in_(shops)
        if person_key is not None:
            theirs = sa.or_(theirs, PromotionRedemption.person_key == person_key)
        row = (
            await self.db.execute(
                sa.select(
                    sa.func.count(),
                    sa.func.coalesce(sa.func.sum(PromotionRedemption.reserved_paisa), 0),
                ).where(
                    PromotionRedemption.promotion_id == promotion.id,
                    theirs,
                    PromotionRedemption.state.in_(OPEN_STATES),
                )
            )
        ).one()
        return int(row[0]), int(row[1])

    async def uses(self, promotion: Promotion, shop: Shop) -> int:
        """What counts against ``per_shop_limit``: the person's uses, or only the shop's."""
        return (await self._used(promotion, shop, person=needs_phone(promotion.type)))[0]

    @staticmethod
    def window_end(promotion: Promotion, tenant: Tenant) -> datetime:
        """When this shop's offer ends."""
        days = promotion.conditions.get("days_after_signup")
        end = ensure_utc(promotion.valid_to)
        return min(end, ensure_utc(tenant.created_at) + timedelta(days=days)) if days else end

    @staticmethod
    def in_audience(promotion: Promotion, shop: Shop, now: datetime) -> bool:
        audience, tenant = promotion.audience, shop.tenant
        match AudienceKind(audience["kind"]):
            case AudienceKind.ALL:
                return True
            case AudienceKind.NEW_SHOPS:
                age = now - ensure_utc(tenant.created_at)
                return age <= timedelta(days=int(audience["signup_days"]))
            case AudienceKind.NO_DEAL_YET:
                return shop.deals == 0
            case AudienceKind.SHOPS:
                return str(tenant.id) in audience["shops"]
            case AudienceKind.DISTRICTS:
                district = (tenant.pickup_district or "").strip().lower()
                return district in {d.strip().lower() for d in audience["districts"]}
            case AudienceKind.CATEGORIES:
                return tenant.business_category in audience["categories"]

    async def refusal(
        self,
        promotion: Promotion,
        shop: Shop,
        deal: Deal | None,
        now: datetime,
        *,
        claim: PromotionClaim | None = None,
    ) -> str | None:
        """Why this promotion does not apply now (see :class:`Refusal`), or ``None``."""
        if claim is not None and promotion.type == PromotionType.REFERRAL:
            # A reward stays good until it expires, whatever happens to the campaign.
            if promotion.status == PromotionStatus.PAUSED:
                return "NOT_RUNNING"
        elif now < ensure_utc(promotion.valid_from):
            return "NOT_STARTED"
        elif promotion.status == PromotionStatus.ENDED or now >= ensure_utc(promotion.valid_to):
            return "ENDED"
        elif promotion.status == PromotionStatus.EXHAUSTED:
            return "USED_UP"
        elif promotion.status != PromotionStatus.ACTIVE:
            return "NOT_RUNNING"
        elif claim is None and not self.in_audience(promotion, shop, now):
            return "AUDIENCE"
        elif now >= self.window_end(promotion, shop.tenant):
            return "ENDED"
        conditions = Conditions.model_validate(promotion.conditions)
        if deal is not None and deal.type in set(DealType):
            if deal.type not in conditions.deal_types:
                return "DEAL_TYPE"
            if deal.amount_paisa is not None and deal.amount_paisa < conditions.min_deal_paisa:
                return "MIN_DEAL"
            if conditions.first_deal_only and shop.deals:
                return "NOT_FIRST_DEAL"
        if claim is None:
            personal = needs_phone(promotion.type)
            uses = await self.uses(promotion, shop)
            if uses >= promotion.per_shop_limit or await self.room(promotion, shop) == 0:
                return "USED"
            if personal and shop.person_key is None:
                return "VERIFY_PHONE"
        return None

    async def room(self, promotion: Promotion, shop: Shop) -> int | None:
        """What is left of the most one person may save; ``None`` = no such cap."""
        cap = promotion.conditions.get("shop_cap_paisa")
        if cap is None:
            return None
        _, spent = await self._used(promotion, shop, person=True)
        return max(0, int(cap) - spent)

    # -------------------------------------------------------------- candidates ---

    async def offers(
        self, tenant_id: uuid.UUID, now: datetime
    ) -> list[tuple[Promotion, PromotionClaim | None]]:
        """The running automatic offers, then what the shop holds."""
        kinds = [str(kind) for kind in _AUTOMATIC]
        rows = await self.db.execute(
            sa.select(Promotion, PromotionClaim)
            .outerjoin(
                PromotionClaim,
                sa.and_(
                    PromotionClaim.promotion_id == Promotion.id,
                    PromotionClaim.tenant_id == tenant_id,
                    PromotionClaim.used_at.is_(None),
                    PromotionClaim.expires_at > now,
                ),
            )
            .where(
                sa.or_(
                    PromotionClaim.id.is_not(None),
                    sa.and_(Promotion.type.in_(kinds), Promotion.status == PromotionStatus.ACTIVE),
                )
            )
        )
        automatic: dict[uuid.UUID, Promotion] = {}
        held: list[tuple[Promotion, PromotionClaim]] = []
        for promotion, claim in rows.tuples():
            if promotion.type in kinds and promotion.status == PromotionStatus.ACTIVE:
                automatic[promotion.id] = promotion
            if claim is not None:
                held.append((promotion, claim))
        held.sort(key=lambda pair: (ensure_utc(pair[1].expires_at), pair[1].id))
        first = sorted(automatic.values(), key=lambda row: (ensure_utc(row.created_at), row.id))
        return [*((row, None) for row in first), *held]

    async def candidates(
        self, tenant_id: uuid.UUID, deal: Deal, *, bps: int, now: datetime
    ) -> tuple[list[Candidate], list[Refusal]]:
        """What applies to this deal, best first, and why the others do not."""
        return (await self.candidates_for(tenant_id, [deal], bps=bps, now=now))[0]

    async def candidates_for(
        self, tenant_id: uuid.UUID, deals: Sequence[Deal], *, bps: int, now: datetime
    ) -> list[tuple[list[Candidate], list[Refusal]]]:
        """:meth:`candidates` of deals that differ only in type and amount, from one set of
        reads."""
        out: list[tuple[list[Candidate], list[Refusal]]] = [([], []) for _ in deals]
        with allow_cross_tenant("promotions: the offers of one shop, per person"):
            offers = await self.offers(tenant_id, now) if deals else []
            if not offers:
                return out
            shop = await self.shop(tenant_id, now, deals[0])
            await self.read_uses(shop, (promotion for promotion, _ in offers))
            for promotion, claim in offers:
                rate = to_bps(promotion.benefit, bps)
                if rate is None:
                    continue
                for deal, (found, refused) in zip(deals, out, strict=True):
                    reason = await self.refusal(promotion, shop, deal, now, claim=claim)
                    if reason is not None:
                        refused.append(Refusal(promotion, reason))
                        continue
                    cap = int(promotion.benefit["cap_paisa"])
                    room = await self.room(promotion, shop)
                    cap = cap if room is None else min(cap, room)
                    if deal.amount_paisa is not None:
                        off = discount_of(deal.amount_paisa, bps, rate, cap)
                    else:
                        off = cap if rate < bps else 0
                    if off > 0:
                        found.append(Candidate(promotion, rate, off, claim))
        for deal, (found, _refused) in zip(deals, out, strict=True):
            # A contract's value is unknown: there the lowest rate wins, then the larger cap.
            known = deal.amount_paisa is not None
            found.sort(key=lambda c: (0 if known else c.to_bps, -c.discount_paisa, c.order))
        return out

    async def preview(
        self, tenant_id: uuid.UUID, deal: Deal, *, bps: int, now: datetime | None = None
    ) -> tuple[Candidate | None, Refusal | None]:
        """What the seller sees before the deal: the offer it gets, and the one that only
        waits for a proved phone."""
        now = now or utc_now()
        best, locked = _shown(*await self.candidates(tenant_id, deal, bps=bps, now=now), tenant_id)
        if (best or locked) and await self.linked(tenant_id, deal, now):
            return None, None
        return best, locked

    async def previews(
        self, tenant_id: uuid.UUID, deals: Sequence[Deal], *, bps: int
    ) -> list[tuple[Candidate | None, Refusal | None]]:
        """:meth:`preview` of several amounts from one set of reads, before a creator is
        chosen: whether shop and creator are the same people is asked for the real deal."""
        found = await self.candidates_for(tenant_id, deals, bps=bps, now=utc_now())
        return [_shown(candidates, refused, tenant_id) for candidates, refused in found]

    async def linked(self, tenant_id: uuid.UUID, deal: Deal, now: datetime) -> list[str]:
        if deal.creator_tenant_id is None:
            return []
        with allow_cross_tenant("promotions: are the shop and the creator the same people"):
            return await links(self.db, self.settings, tenant_id, deal.creator_tenant_id, now=now)

    # ------------------------------------------------------------------ budget ---

    async def take_budget(self, promotion_id: uuid.UUID, paisa: int) -> bool:
        """Set ``paisa`` aside, if the budget and the number of uses allow it. One
        conditional ``UPDATE``; it also locks the row until commit, so the per-person
        limits checked after it cannot race."""
        return await self.changed(
            sa.update(Promotion)
            .where(
                Promotion.id == promotion_id,
                Promotion.used_paisa + paisa <= Promotion.budget_paisa,
                Promotion.redemption_count < Promotion.max_redemptions,
            )
            .values(
                used_paisa=Promotion.used_paisa + paisa,
                redemption_count=Promotion.redemption_count + 1,
                updated_at=utc_now(),
            )
        )

    async def free_budget(self, promotion_id: uuid.UUID, paisa: int, *, uses: int = 0) -> None:
        await self.changed(
            sa.update(Promotion)
            .where(Promotion.id == promotion_id)
            .values(
                used_paisa=Promotion.used_paisa - paisa,
                redemption_count=Promotion.redemption_count - uses,
                updated_at=utc_now(),
            )
        )

    async def exhausted(self, promotion_id: uuid.UUID, *, only_if_empty: bool = False) -> None:
        """The budget or the uses ran out: stop, and tell the operator once."""
        stmt = sa.update(Promotion).where(
            Promotion.id == promotion_id, Promotion.status == PromotionStatus.ACTIVE
        )
        if only_if_empty:
            stmt = stmt.where(
                sa.or_(
                    Promotion.used_paisa >= Promotion.budget_paisa,
                    Promotion.redemption_count >= Promotion.max_redemptions,
                )
            )
        if await self.changed(stmt.values(status=PromotionStatus.EXHAUSTED, updated_at=utc_now())):
            log.warning("promotion exhausted", extra={"promotion_id": str(promotion_id)})
            await enqueue(
                self.db,
                OutboxTopic.PROMOTION_CHANGED,
                {"event": "EXHAUSTED", "promotion_id": str(promotion_id)},
                tenant_id=self.settings.feedback_notify_tenant_id,
            )

    async def write(
        self,
        kind: LedgerKind,
        row: PromotionRedemption,
        paisa: int,
        key: str,
        *,
        sms: int = 0,
        calls: int = 0,
        **context: Any,
    ) -> None:
        """One ledger row."""
        promotion = await self.db.get_one(Promotion, row.promotion_id)
        self.db.add(
            PromotionLedger(
                tenant_id=row.tenant_id,
                kind=kind,
                type=promotion.type,
                promotion_id=row.promotion_id,
                amount_paisa=paisa,
                sms_segments=sms,
                calls=calls,
                pricing_version_id=(await active(self.db)).id,
                dedupe_key=f"{kind}:{row.id}:{key}".lower()[:120],
                context={
                    "redemption_id": str(row.id),
                    "deal_type": row.deal_type,
                    "deal_id": str(row.deal_id),
                    **context,
                },
            )
        )
        await self.db.flush()

    # --------------------------------------------------------------- lifecycle ---

    async def reserve(
        self, tenant_id: uuid.UUID, deal: Deal, *, bps: int, now: datetime | None = None
    ) -> PromotionRedemption | None:
        """Give the deal its best promotion. ``None`` = the normal fee.

        A HELD use is returned too: the caller charges the normal fee for it.
        """
        now = now or utc_now()
        found, _ = await self.candidates(tenant_id, deal, bps=bps, now=now)
        if not found or await self.linked(tenant_id, deal, now):
            return None
        with allow_cross_tenant("promotions: reserve for one shop's deal"):
            shop = await self.shop(tenant_id, now, deal)
            for candidate in found:
                if _kept_out(candidate, tenant_id):
                    await self._note_holdout(candidate, tenant_id, deal)
                    continue
                taken = await self.reserve_one(candidate, shop, deal, now)
                if taken is not None:
                    return taken
        return None

    async def reserve_one(
        self, candidate: Candidate, shop: Shop, deal: Deal, now: datetime
    ) -> PromotionRedemption | None:
        """One candidate, if its budget and limits still allow it. Runs under
        ``allow_cross_tenant``."""
        promotion, claim, paisa = candidate.promotion, candidate.claim, candidate.discount_paisa
        if not await self.take_budget(promotion.id, paisa):
            await self.exhausted(promotion.id)
            return None
        # The promotion's row is ours now: another deal of the same person, made at the same
        # moment, has either committed and is counted here, or waits for us.
        if claim is not None:
            free = await self.changed(
                sa.update(PromotionClaim)
                .where(PromotionClaim.id == claim.id, PromotionClaim.used_at.is_(None))
                .values(used_at=now, updated_at=now)
            )
        else:
            uses = await self.uses(promotion, shop)
            room = await self.room(promotion, shop)
            free = uses < promotion.per_shop_limit and (room is None or room >= paisa)
        if not free:
            await self.free_budget(promotion.id, paisa, uses=1)
            return None
        flags = await self._suspicious(deal, now)
        window = None
        if deal.type == DealType.COMMISSION:
            window = claim.expires_at if claim else self.window_end(promotion, shop.tenant)
        row = PromotionRedemption(
            tenant_id=shop.tenant.id,
            promotion_id=promotion.id,
            claim_id=claim.id if claim else None,
            coupon_code_id=claim.coupon_code_id if claim else None,
            person_key=shop.person_key,
            deal_type=str(deal.type),
            deal_id=deal.id,
            creator_tenant_id=deal.creator_tenant_id,
            state=RedemptionState.HELD if flags else RedemptionState.RESERVED,
            to_bps=candidate.to_bps,
            reserved_paisa=paisa,
            consumed_paisa=0,
            credited_paisa=0,
            by_credit=bool(flags),
            window_ends_at=window,
            flags=flags,
        )
        self.db.add(row)
        await self.db.flush()
        await self.write(LedgerKind.HOLD if flags else LedgerKind.RESERVE, row, paisa, "start")
        await self.exhausted(promotion.id, only_if_empty=True)
        if flags:
            await enqueue(
                self.db,
                OutboxTopic.PROMOTION_CHANGED,
                {"event": "HELD", "promotion_id": str(promotion.id), "use": str(row.id)},
                tenant_id=self.settings.feedback_notify_tenant_id,
            )
        return row

    async def _note_holdout(self, candidate: Candidate, tenant_id: uuid.UUID, deal: Deal) -> None:
        """Once per shop: the comparison group is the shops that would have had the offer."""
        known = await self.db.scalar(
            sa.select(PromotionRedemption.id).where(
                PromotionRedemption.promotion_id == candidate.promotion.id,
                PromotionRedemption.tenant_id == tenant_id,
                PromotionRedemption.state == RedemptionState.HOLDOUT,
            )
        )
        if known is None:
            self.db.add(
                PromotionRedemption(
                    tenant_id=tenant_id,
                    promotion_id=candidate.promotion.id,
                    deal_type=str(deal.type),
                    deal_id=deal.id,
                    creator_tenant_id=deal.creator_tenant_id,
                    state=RedemptionState.HOLDOUT,
                )
            )
            await self.db.flush()

    async def _suspicious(self, deal: Deal, now: datetime) -> dict[str, Any]:
        """A creator with many promoted deals from young shops may be farming them."""
        if deal.creator_tenant_id is None:
            return {}
        rows = await self.db.execute(
            sa.select(PromotionRedemption.created_at, Tenant.created_at)
            .join(Tenant, Tenant.id == PromotionRedemption.tenant_id)
            .where(
                PromotionRedemption.creator_tenant_id == deal.creator_tenant_id,
                PromotionRedemption.state.in_(OPEN_STATES),
                PromotionRedemption.created_at >= now - timedelta(days=FARM_DAYS),
            )
        )
        young = sum(
            ensure_utc(used) - ensure_utc(signed_up) < timedelta(days=FARM_DAYS)
            for used, signed_up in rows.tuples()
        )
        return {"creator_young_shop_deals": young} if young >= FARM_DEALS else {}

    async def of_deal(
        self, deal_type: str, deal_id: uuid.UUID, *, lock: bool = False
    ) -> PromotionRedemption | None:
        stmt = sa.select(PromotionRedemption).where(
            PromotionRedemption.deal_type == str(deal_type),
            PromotionRedemption.deal_id == deal_id,
            PromotionRedemption.state != RedemptionState.HOLDOUT,
        )
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        with allow_cross_tenant("promotions: the use of one deal"):
            row: PromotionRedemption | None = await self.db.scalar(stmt)
        return row

    async def settle(
        self,
        deal_type: str,
        deal_id: uuid.UUID,
        amount_paisa: int,
        *,
        bps: int,
        discount_paisa: int | None = None,
    ) -> None:
        """The deal settled at ``amount_paisa`` of creator price. Called again when a recheck
        lowers the price: the difference goes back to the budget.

        ``discount_paisa`` is what the caller already took off the fee, when its own rule for
        a partial price differs from :func:`app.fees.quote.discount_of`.
        """
        row = await self.of_deal(deal_type, deal_id, lock=True)
        if row is None or row.state == RedemptionState.RELEASED:
            return
        with allow_cross_tenant("promotions: one deal settled"):
            row.settled_amount_paisa = amount_paisa
            await self.db.flush()
            if row.state == RedemptionState.HELD or row.credited_at is not None:
                # Waits for the review, or was already paid back after it: a later recheck
                # does not take that back.
                return
            off = discount_paisa
            if off is None or row.by_credit:
                off = discount_of(amount_paisa, bps, row.to_bps, row.reserved_paisa)
            off = min(off, row.reserved_paisa)
            if off == 0 and row.consumed_paisa == 0:
                await self.finish(row)
                return
            if row.state == RedemptionState.RESERVED:
                await self.write(LedgerKind.CONSUME, row, off, "settled")
            back = row.reserved_paisa - off
            if back:
                await self.free_budget(row.promotion_id, back)
                await self.write(LedgerKind.RELEASE, row, back, f"to:{off}")
            row.consumed_paisa = row.reserved_paisa = off
            row.state = RedemptionState.CONSUMED
            row.closed_at = row.closed_at or utc_now()
            await self.db.flush()
            if row.by_credit:
                await self.credit(row, off)

    async def release(self, deal_type: str, deal_id: uuid.UUID) -> None:
        """The deal was called off before it settled: as if it never took the offer."""
        row = await self.of_deal(deal_type, deal_id, lock=True)
        if row is None or row.state not in (RedemptionState.RESERVED, RedemptionState.HELD):
            return
        with allow_cross_tenant("promotions: one deal called off"):
            await self.finish(row)

    async def take_again(self, deal_type: str, deal_id: uuid.UUID, paisa: int) -> bool:
        """A payment arrived after its offer was released: set the same amount aside again.
        False, with nothing changed, when the budget or the code has been used since."""
        row = await self.of_deal(deal_type, deal_id, lock=True)
        if row is None or row.state != RedemptionState.RELEASED:
            return row is not None and row.state == RedemptionState.RESERVED
        now = utc_now()
        with allow_cross_tenant("promotions: a released offer taken again"):
            if not await self.take_budget(row.promotion_id, paisa):
                return False
            if row.claim_id is not None and not await self.changed(
                sa.update(PromotionClaim)
                .where(PromotionClaim.id == row.claim_id, PromotionClaim.used_at.is_(None))
                .values(used_at=now, updated_at=now)
            ):
                await self.free_budget(row.promotion_id, paisa, uses=1)
                return False
            row.state = RedemptionState.RESERVED
            row.reserved_paisa = paisa
            row.closed_at = None
            await self.db.flush()
            await self.write(LedgerKind.RESERVE, row, paisa, f"again:{now.isoformat()}")
            await self.exhausted(row.promotion_id, only_if_empty=True)
        return True

    async def finish(self, row: PromotionRedemption, *, reopen: bool = True) -> None:
        """Nothing more will be consumed: the rest goes back. A use that saved nothing does
        not count, and its code or reward can be used again (unless ``reopen`` is off)."""
        back = row.reserved_paisa - row.consumed_paisa
        unused = row.consumed_paisa == 0
        await self.free_budget(row.promotion_id, back, uses=1 if unused else 0)
        if back:
            await self.write(LedgerKind.RELEASE, row, back, "end")
        row.reserved_paisa = row.consumed_paisa
        row.state = RedemptionState.RELEASED if unused else RedemptionState.CONSUMED
        row.closed_at = utc_now()
        await self.db.flush()
        if reopen and unused and row.claim_id is not None:
            await self.changed(
                sa.update(PromotionClaim)
                .where(PromotionClaim.id == row.claim_id)
                .values(used_at=None, updated_at=utc_now())
            )

    async def credit(self, row: PromotionRedemption, paisa: int) -> None:
        """Pay a cleared discount back: into the wallet in ESCROW, else off the next fee
        invoice (:meth:`app.market_ledger.fees.FeeInvoiceService.issue` adds it up)."""
        from app.market_ledger.book import promo_credit_lines
        from app.market_ledger.models import EntryKind, SettlementMode
        from app.market_ledger.modes import settlement_mode_for
        from app.market_ledger.service import LedgerService

        if paisa <= 0:
            return
        escrow = (
            await settlement_mode_for(self.db, self.settings, row.tenant_id)
            == SettlementMode.ESCROW
        )
        if escrow:
            await LedgerService(self.db).post(
                EntryKind.PROMO_CREDIT,
                f"promo-credit:{row.id}",
                promo_credit_lines(row.tenant_id, self.settings.market_platform_tenant_id, paisa),
                memo="Discount cleared after review",
                ref_type="promotion_redemption",
                ref_id=row.id,
            )
        row.credited_to = "WALLET" if escrow else "INVOICE"
        row.credited_paisa = paisa
        row.credited_at = utc_now()
        await self.db.flush()

    # ----------------------------------------------------- commission contracts ---

    async def take(
        self, contract_id: uuid.UUID, commission_id: uuid.UUID, amount_paisa: int, *, bps: int
    ) -> tuple[int, uuid.UUID | None]:
        """One delivered order of a contract: ``(discount, promotion)``; ``(0, None)`` when
        it has none, its window ended, its cap is used, or it waits for a review."""
        row = await self.of_deal(DealType.COMMISSION, contract_id, lock=True)
        now = utc_now()
        if (
            row is None
            or row.state != RedemptionState.RESERVED
            or (row.window_ends_at is not None and ensure_utc(row.window_ends_at) <= now)
        ):
            return 0, None
        room = row.reserved_paisa - row.consumed_paisa
        off = discount_of(amount_paisa, bps, row.to_bps, room)
        if off == 0:
            return 0, None
        with allow_cross_tenant("promotions: one order of a contract"):
            row.consumed_paisa += off
            await self.write(LedgerKind.CONSUME, row, off, str(commission_id))
            if off == room:
                row.state = RedemptionState.CONSUMED
                row.closed_at = now
                await self.db.flush()
        return off, row.promotion_id

    async def give_back(self, contract_id: uuid.UUID, commission_id: uuid.UUID, paisa: int) -> None:
        """The order came back, so its discount did not happen. While the contract's window
        is open the amount is set aside again for its next orders."""
        row = await self.of_deal(DealType.COMMISSION, contract_id, lock=True)
        if row is None or paisa <= 0:
            return
        still_open = row.window_ends_at is None or ensure_utc(row.window_ends_at) > utc_now()
        with allow_cross_tenant("promotions: one order of a contract came back"):
            # Once per order, though both a return and support may take it back.
            if await self.db.scalar(
                sa.select(PromotionLedger.id).where(
                    PromotionLedger.tenant_id == row.tenant_id,
                    PromotionLedger.dedupe_key == f"release:{row.id}:{commission_id}",
                )
            ):
                return
            paisa = min(paisa, row.consumed_paisa)
            row.consumed_paisa -= paisa
            await self.write(LedgerKind.RELEASE, row, paisa, str(commission_id))
            if still_open:
                await self.write(LedgerKind.RESERVE, row, paisa, str(commission_id))
                row.state = RedemptionState.RESERVED
                row.closed_at = None
            else:
                row.reserved_paisa -= paisa
                unused = row.reserved_paisa == 0
                await self.free_budget(row.promotion_id, paisa, uses=1 if unused else 0)
                if unused:
                    row.state = RedemptionState.RELEASED
            await self.db.flush()

    async def close_windows(self, now: datetime) -> int:
        """Contracts whose offer ended: what they did not use goes back to the budget."""
        rows = (
            await self.db.scalars(
                sa.select(PromotionRedemption)
                .where(
                    PromotionRedemption.state == RedemptionState.RESERVED,
                    PromotionRedemption.window_ends_at <= now,
                )
                .limit(500)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for row in rows:
            await self.finish(row)
        return len(rows)
