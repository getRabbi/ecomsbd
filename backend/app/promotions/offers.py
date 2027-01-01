"""A seller's side of promotions: the codes they type, what they hold, what a deal costs.

A code for fees or packs is kept as a claim until a deal or a pack payment uses it; a code
for SMS and calls is given at once. Every answer says exactly what is wrong, in both
languages, so the web and the phone app show the same words.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import RateLimiter
from app.core.clock import business_date, ensure_utc, utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, RateLimitedError
from app.core.security import SecretHasher
from app.credits import packs
from app.credits.models import PackSource
from app.db.tenancy import allow_cross_tenant
from app.fees import rates as fee_rates
from app.fees.quote import DealType, discount_of, fee_of, quote
from app.fees.rates import Rates
from app.pricing.schema import PackKind
from app.pricing.service import active
from app.promotions.codes import normalise
from app.promotions.engine import (
    CREDIT,
    PACK,
    Candidate,
    Deal,
    Promotions,
    Refusal,
    in_holdout,
    to_bps,
)
from app.promotions.models import (
    OPEN_STATES,
    CouponCode,
    LedgerKind,
    Promotion,
    PromotionClaim,
    PromotionRedemption,
    PromotionStatus,
    PromotionType,
    RedemptionState,
)
from app.promotions.schema import CreditGrant, needs_phone
from app.promotions.stats import credit_cost

__all__ = ["CodeContext", "CodeResult", "OfferService", "brief", "site_offers"]

WRONG_PER_SHOP = 10
WRONG_PER_IP = 50
_HOUR = 3600

_MONTHS_BN = [
    "জানুয়ারি",
    "ফেব্রুয়ারি",
    "মার্চ",
    "এপ্রিল",
    "মে",
    "জুন",
    "জুলাই",
    "আগস্ট",
    "সেপ্টেম্বর",
    "অক্টোবর",
    "নভেম্বর",
    "ডিসেম্বর",
]
_DIGITS_BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


@dataclass(frozen=True, slots=True)
class CodeContext:
    """Where the code is typed, and the deal or pack it is for."""

    place: Literal["DEAL", "WORKSTATION", "PACK"]
    deal_type: DealType | None = None
    amount_paisa: int | None = None
    pack_code: str | None = None


@dataclass(frozen=True, slots=True)
class CodeResult:
    valid: bool
    #: OK, APPLIED, or why not: UNKNOWN, NOT_STARTED, ENDED, NOT_RUNNING, USED_UP, USED,
    #: TAKEN, AUDIENCE, DEAL_TYPE, MIN_DEAL, NOT_FIRST_DEAL, OTHER_PLACE.
    result: str
    message_en: str
    message_bn: str
    #: What it takes off this deal or pack, when the amount is known.
    saved_paisa: int | None = None
    sms: int = 0
    calls: int = 0
    promotion: dict[str, Any] | None = None


def _taka(paisa: int) -> tuple[str, str]:
    text = f"৳{paisa / 100:,.2f}".removesuffix(".00")
    return text, text.translate(_DIGITS_BN)


def _day(moment: datetime) -> tuple[str, str]:
    day = business_date(at=ensure_utc(moment))
    return f"{day.day} {day:%b}", f"{day.day} {_MONTHS_BN[day.month - 1]}".translate(_DIGITS_BN)


def brief(promotion: Promotion, *, ends_at: datetime | None = None) -> dict[str, Any]:
    """What a seller may know about a promotion."""
    return {
        "id": promotion.id,
        "type": promotion.type,
        "name_en": promotion.name_en,
        "name_bn": promotion.name_bn,
        "rule_en": promotion.rule_en,
        "rule_bn": promotion.rule_bn,
        "ends_at": ends_at or ensure_utc(promotion.valid_to),
    }


async def site_offers(db: AsyncSession, now: datetime) -> list[dict[str, Any]]:
    """Advertised offers that really run now, for the public site."""
    rows = await db.scalars(
        sa.select(Promotion)
        .where(
            Promotion.advertised.is_(True),
            Promotion.status == PromotionStatus.ACTIVE,
            Promotion.valid_from <= now,
            Promotion.valid_to > now,
            Promotion.used_paisa < Promotion.budget_paisa,
        )
        .order_by(Promotion.created_at, Promotion.id)
    )
    return [
        {
            **brief(row),
            "id": str(row.id),
            "ends_at": row.valid_to.isoformat(),
            # One per person, unlocked by proving a phone: said where it is advertised.
            "needs_phone": needs_phone(row.type),
        }
        for row in rows
    ]


def _why_not(reason: str, promotion: Promotion) -> tuple[str, str]:
    if reason == "NOT_STARTED":
        en, bn = _day(promotion.valid_from)
        return f"This code starts on {en}", f"কোডটি {bn} থেকে চলবে"
    if reason == "ENDED":
        if ensure_utc(promotion.valid_to) <= utc_now():
            en, bn = _day(promotion.valid_to)
            return f"This code ended on {en}", f"কোডটির মেয়াদ {bn} শেষ হয়েছে"
        return "This code has ended", "কোডটি আর চালু নেই"
    if reason == "AUDIENCE":
        return {
            "NEW_SHOPS": ("This code is only for new shops", "কোডটি শুধু নতুন দোকানের জন্য"),
            "NO_DEAL_YET": (
                "This code is only for shops with no creator deal yet",
                "কোডটি শুধু সেই দোকানের জন্য যারা এখনো ক্রিয়েটর ডিল করেনি",
            ),
        }.get(
            promotion.audience["kind"],
            ("This code is not for your shop", "কোডটি আপনার দোকানের জন্য নয়"),
        )
    if reason == "MIN_DEAL":
        en, bn = _taka(int(promotion.conditions["min_deal_paisa"]))
        return f"This code needs a deal of {en} or more", f"কোডটির জন্য ডিল {bn} বা বেশি হতে হবে"
    return {
        "NOT_RUNNING": ("This code is paused", "কোডটি এখন বন্ধ আছে"),
        "USED_UP": ("This code has been used up", "কোডটির সীমা শেষ হয়ে গেছে"),
        "USED": ("You already used this code", "আপনি কোডটি আগেই ব্যবহার করেছেন"),
        "TAKEN": ("Another shop used this code", "অন্য একটি দোকান কোডটি ব্যবহার করেছে"),
        "DEAL_TYPE": (
            "This code is for another kind of deal",
            "কোডটি অন্য ধরনের ডিলের জন্য",
        ),
        "NOT_FIRST_DEAL": ("This code is for a first deal", "কোডটি শুধু প্রথম ডিলের জন্য"),
    }[reason]


_PLACE = {
    "DEAL": ("Use this code when you make a creator deal", "ক্রিয়েটর ডিল করার সময় কোডটি দিন"),
    "WORKSTATION": ("Use this code on the Workstation page", "ওয়ার্কস্টেশন পেজে কোডটি দিন"),
    "PACK": (
        "Use this code when you buy a pack on the website",
        "ওয়েবসাইটে প্যাক কেনার সময় কোডটি দিন",
    ),
}


def _place_of(benefit: dict[str, Any]) -> str:
    return {"CREDIT_GRANT": "WORKSTATION", "PACK_PERCENT_OFF": "PACK"}.get(benefit["kind"], "DEAL")


class OfferService:
    def __init__(
        self, db: AsyncSession, settings: Settings, *, limiter: RateLimiter | None = None
    ) -> None:
        self.db = db
        self.settings = settings
        self.engine = Promotions(db, settings)
        self._limiter = limiter

    # ------------------------------------------------------------------- codes ---

    async def _find(
        self, tenant_id: uuid.UUID, raw: str, client_ip: str | None
    ) -> tuple[CouponCode, Promotion] | None:
        """The code's row; a wrong one counts towards the hourly limits."""
        limiter = self._limiter or RateLimiter()
        address = SecretHasher(self.settings).ip_hash(client_ip) or "unknown"
        limits = (
            ("promo-code", str(tenant_id), WRONG_PER_SHOP),
            ("promo-code-ip", address, WRONG_PER_IP),
        )
        for scope, who, limit in limits:
            seen = await limiter.peek(scope, who, limit=limit, window_seconds=_HOUR)
            if not seen.allowed:
                raise RateLimitedError(
                    "Too many wrong codes. Try again in an hour.",
                    message_bn="অনেকবার ভুল কোড দেওয়া হয়েছে। এক ঘণ্টা পরে চেষ্টা করুন।",
                    retry_after_seconds=seen.retry_after_seconds,
                )
        code = normalise(raw)
        found = None
        if code is not None:
            found = (
                await self.db.execute(
                    sa.select(CouponCode, Promotion)
                    .join(Promotion, Promotion.id == CouponCode.promotion_id)
                    .where(
                        CouponCode.code_normalised == code,
                        Promotion.status != PromotionStatus.DRAFT,
                    )
                )
            ).first()
        if found is None:
            for scope, who, limit in limits:
                await limiter.hit(scope, who, limit=limit, window_seconds=_HOUR)
            return None
        return found[0], found[1]

    @staticmethod
    def _claim_key(coupon: CouponCode, tenant_id: uuid.UUID) -> str:
        return f"code:{coupon.id}:{tenant_id}"

    async def _claim(self, coupon: CouponCode, tenant_id: uuid.UUID) -> PromotionClaim | None:
        row: PromotionClaim | None = await self.db.scalar(
            sa.select(PromotionClaim).where(
                PromotionClaim.tenant_id == tenant_id,
                PromotionClaim.claim_key == self._claim_key(coupon, tenant_id),
            )
        )
        return row

    async def check(
        self, tenant_id: uuid.UUID, raw: str, context: CodeContext, *, client_ip: str | None
    ) -> CodeResult:
        found = await self._find(tenant_id, raw, client_ip)
        if found is None:
            return CodeResult(False, "UNKNOWN", "No such code", "এমন কোনো কোড নেই")
        return await self._judge(tenant_id, *found, context)

    async def _judge(
        self, tenant_id: uuid.UUID, coupon: CouponCode, promotion: Promotion, context: CodeContext
    ) -> CodeResult:
        now = utc_now()
        view = brief(promotion)

        def no(reason: str) -> CodeResult:
            return CodeResult(False, reason, *_why_not(reason, promotion), promotion=view)

        place = _place_of(promotion.benefit)
        if place != context.place:
            return CodeResult(False, "OTHER_PLACE", *_PLACE[place], promotion=view)
        claim = await self._claim(coupon, tenant_id)
        if claim is not None and claim.used_at is not None:
            return no("USED")
        if claim is None and coupon.single_use and coupon.used_count:
            return no("TAKEN")
        deal = (
            Deal(context.deal_type, context.amount_paisa) if context.deal_type is not None else None
        )
        with allow_cross_tenant("promotions: one shop's code"):
            shop = await self.engine.shop(tenant_id, now)
            reason = await self.engine.refusal(promotion, shop, deal, now)
        if reason is not None:
            return no(reason)
        return await self._value(promotion, context, view, tenant_id)

    async def _value(
        self,
        promotion: Promotion,
        context: CodeContext,
        view: dict[str, Any],
        tenant_id: uuid.UUID,
    ) -> CodeResult:
        """What a good code is worth here."""
        benefit = promotion.benefit
        ends_en, ends_bn = _day(promotion.valid_to)
        if benefit["kind"] == "CREDIT_GRANT":
            sms, calls = int(benefit["sms"]), int(benefit["calls"])
            en = " and ".join(f"{n:,} {u}" for n, u in ((sms, "SMS"), (calls, "calls")) if n)
            bn = " ও ".join(f"{n:,} {u}" for n, u in ((sms, "এসএমএস"), (calls, "কল")) if n)
            return CodeResult(
                True,
                "OK",
                f"This code gives you {en}",
                f"কোডটি দিলে পাবেন {bn.translate(_DIGITS_BN)}",
                sms=sms,
                calls=calls,
                promotion=view,
            )
        saved = None
        cap = int(benefit["cap_paisa"])
        if benefit["kind"] == "PACK_PERCENT_OFF":
            sold = (await active(self.db)).body.packs
            price = next((p.price_paisa for p in sold if p.code == context.pack_code), None)
            if price is not None:
                saved = min(cap, fee_of(price, int(benefit["percent"]) * 100))
            what = ("this pack", "এই প্যাকে")
        else:
            what = ("this deal", "এই ডিলে")
            bps = (await fee_rates.current(self.db, tenant_id)).seller_fee_bps
            rate = to_bps(benefit, bps)
            if context.amount_paisa is not None and rate is not None:
                saved = discount_of(context.amount_paisa, bps, rate, cap)
        if saved is not None:
            en, bn = _taka(saved)
            text = (f"You save {en} on {what[0]}", f"{what[1]} আপনার {bn} বাঁচবে")
        else:
            en, bn = _taka(cap)
            text = (
                f"Saves up to {en}. The code ends on {ends_en}.",
                f"সর্বোচ্চ {bn} ছাড়। কোডের মেয়াদ {ends_bn} পর্যন্ত।",
            )
        return CodeResult(True, "OK", *text, saved_paisa=saved, promotion=view)

    async def apply(
        self, tenant_id: uuid.UUID, raw: str, context: CodeContext, *, client_ip: str | None
    ) -> CodeResult:
        """Use a code. SMS and calls arrive now; a fee or pack code is kept for the shop's
        next deal or pack. The same code again gives the same answer."""
        found = await self._find(tenant_id, raw, client_ip)
        if found is None:
            return CodeResult(False, "UNKNOWN", "No such code", "এমন কোনো কোড নেই")
        coupon, promotion = found
        result = await self._judge(tenant_id, coupon, promotion, context)
        if not result.valid or await self._claim(coupon, tenant_id) is not None:
            return result
        savepoint = await self.db.begin_nested()
        claim = PromotionClaim(
            tenant_id=tenant_id,
            promotion_id=promotion.id,
            coupon_code_id=coupon.id,
            claim_key=self._claim_key(coupon, tenant_id),
            expires_at=promotion.valid_to,
        )
        try:
            self.db.add(claim)
            await self.db.flush()
            if not await self._count_use(coupon):
                raise ConflictError("taken")
            await savepoint.commit()
        except (IntegrityError, ConflictError) as exc:
            # The same shop sent it twice, or another shop took a single-use code first.
            await savepoint.rollback()
            if isinstance(exc, IntegrityError):
                return result
            return CodeResult(False, "TAKEN", *_why_not("TAKEN", promotion))
        if promotion.benefit["kind"] != "CREDIT_GRANT":
            return result
        if await self._give_credit(tenant_id, promotion, claim):
            return CodeResult(**{**_fields(result), "result": "APPLIED"})
        await self.db.delete(claim)
        await self.db.flush()
        await self.engine.changed(
            sa.update(CouponCode)
            .where(CouponCode.id == coupon.id)
            .values(used_count=CouponCode.used_count - 1)
        )
        return CodeResult(False, "USED_UP", *_why_not("USED_UP", promotion))

    async def _count_use(self, coupon: CouponCode) -> bool:
        stmt = sa.update(CouponCode).where(CouponCode.id == coupon.id)
        if coupon.single_use:
            stmt = stmt.where(CouponCode.used_count == 0)
        return await self.engine.changed(stmt.values(used_count=CouponCode.used_count + 1))

    async def _give_credit(
        self, tenant_id: uuid.UUID, promotion: Promotion, claim: PromotionClaim
    ) -> bool:
        now = utc_now()
        benefit = CreditGrant.model_validate(promotion.benefit)
        cost = credit_cost((await active(self.db)).body, benefit)
        if not await self.engine.take_budget(promotion.id, cost):
            await self.engine.exhausted(promotion.id)
            return False
        for kind, units in ((PackKind.SMS, benefit.sms), (PackKind.CALLS, benefit.calls)):
            if units:
                await packs.grant(
                    self.db,
                    kind,
                    tenant_id,
                    units=units,
                    source=PackSource.PROMO,
                    grant_key=f"promo:{claim.id}",
                    reason=promotion.name_en,
                    granted_by="promotion",
                    expires_at=now + timedelta(days=benefit.valid_days),
                    now=now,
                )
        claim.used_at = now
        row = PromotionRedemption(
            tenant_id=tenant_id,
            promotion_id=promotion.id,
            claim_id=claim.id,
            coupon_code_id=claim.coupon_code_id,
            deal_type=CREDIT,
            deal_id=claim.id,
            state=RedemptionState.CONSUMED,
            reserved_paisa=cost,
            consumed_paisa=cost,
            closed_at=now,
            flags={},
        )
        self.db.add(row)
        await self.db.flush()
        await self.engine.write(
            LedgerKind.GRANT, row, cost, "credit", sms=benefit.sms, calls=benefit.calls
        )
        await self.engine.exhausted(promotion.id, only_if_empty=True)
        return True

    # ------------------------------------------------------------------- packs ---

    async def pack_offer(self, tenant_id: uuid.UUID, price_paisa: int) -> Candidate | None:
        """The saved code that makes a pack cheapest."""
        return (await self.pack_offers(tenant_id, [price_paisa]))[0]

    async def pack_offers(
        self, tenant_id: uuid.UUID, prices_paisa: Sequence[int]
    ) -> list[Candidate | None]:
        """:meth:`pack_offer` for each of these prices; the codes are read once."""
        now = utc_now()
        best: list[Candidate | None] = [None] * len(prices_paisa)
        with allow_cross_tenant("promotions: one shop's pack codes"):
            shop = None
            for promotion, claim in await self.engine.offers(tenant_id, now):
                if promotion.benefit["kind"] != "PACK_PERCENT_OFF" or claim is None:
                    continue
                shop = shop or await self.engine.shop(tenant_id, now)
                if await self.engine.refusal(promotion, shop, None, now, claim=claim):
                    continue
                for i, price_paisa in enumerate(prices_paisa):
                    off = min(
                        int(promotion.benefit["cap_paisa"]),
                        fee_of(price_paisa, int(promotion.benefit["percent"]) * 100),
                    )
                    so_far = best[i]
                    if off and (so_far is None or off > so_far.discount_paisa):
                        best[i] = Candidate(promotion, 0, off, claim)
        return best

    async def reserve_pack(
        self, tenant_id: uuid.UUID, price_paisa: int, payment_id: uuid.UUID
    ) -> PromotionRedemption | None:
        offer = await self.pack_offer(tenant_id, price_paisa)
        if offer is None:
            return None
        now = utc_now()
        with allow_cross_tenant("promotions: one shop's pack payment"):
            shop = await self.engine.shop(tenant_id, now)
            return await self.engine.reserve_one(
                offer, shop, Deal(PACK, price_paisa, id=payment_id), now
            )

    # --------------------------------------------------------------- what I get ---

    async def quote(self, tenant_id: uuid.UUID, deal: Deal) -> dict[str, Any]:
        """The seller's total for a creator price, with the shop's best offer."""
        rates = await fee_rates.current(self.db, tenant_id)
        best, locked = await self.engine.preview(tenant_id, deal, bps=rates.seller_fee_bps)
        return self._quoted(deal, rates, best, locked)

    async def hire_quotes(
        self, tenant_id: uuid.UUID, amounts_paisa: Iterable[int]
    ) -> dict[int, dict[str, Any]]:
        """:meth:`quote` of a hire at each of these prices, from one set of reads. No creator
        is chosen yet; the hire page asks again with the creator."""
        rates = await fee_rates.current(self.db, tenant_id)
        deals = [Deal(DealType.HIRE, amount) for amount in sorted(set(amounts_paisa))]
        offers = await self.engine.previews(tenant_id, deals, bps=rates.seller_fee_bps)
        return {
            deal.amount_paisa or 0: self._quoted(deal, rates, best, locked)
            for deal, (best, locked) in zip(deals, offers, strict=True)
        }

    def _quoted(
        self, deal: Deal, rates: Rates, best: Candidate | None, locked: Refusal | None
    ) -> dict[str, Any]:
        amount = deal.amount_paisa or 0
        promotion = None
        if best is not None:
            promotion = {
                **brief(best.promotion),
                # A contract pays per order: its offer lasts until this much is saved.
                "up_to_paisa": best.discount_paisa,
            }
        return {
            "type": deal.type,
            "vat_included": True,
            **asdict(
                quote(
                    amount,
                    rates,
                    discount_paisa=best.discount_paisa if best and amount else 0,
                    promotion=promotion,
                )
            ),
            "locked": brief(locked.promotion)
            if locked is not None and self.settings.promo_phone_pepper
            else None,
        }

    async def mine(self, tenant_id: uuid.UUID) -> dict[str, Any]:
        """The offers this shop can use now and how much of each is left."""
        now = utc_now()
        items = []
        with allow_cross_tenant("promotions: one shop's offers, per person"):
            shop = await self.engine.shop(tenant_id, now)
            offers = await self.engine.offers(tenant_id, now)
            await self.engine.read_uses(shop, (promotion for promotion, _ in offers))
            for promotion, claim in offers:
                if claim is None and in_holdout(promotion.id, tenant_id, promotion.holdout_bps):
                    continue
                reason = await self.engine.refusal(promotion, shop, None, now, claim=claim)
                if reason not in (None, "VERIFY_PHONE"):
                    continue
                if reason and not self.settings.promo_phone_pepper:
                    continue  # Nobody can prove a phone yet: do not offer it.
                first_only = promotion.conditions.get("first_deal_only")
                if claim is None and first_only and shop.deals:
                    continue
                uses = await self.engine.uses(promotion, shop)
                ends = claim.expires_at if claim else self.engine.window_end(promotion, shop.tenant)
                items.append(
                    {
                        **brief(promotion, ends_at=ensure_utc(ends)),
                        "from": "OFFER"
                        if claim is None
                        else ("REWARD" if promotion.type == PromotionType.REFERRAL else "CODE"),
                        "use_at": _place_of(promotion.benefit),
                        "needs_phone": reason == "VERIFY_PHONE",
                        "uses_left": 1 if claim else max(0, promotion.per_shop_limit - uses),
                        "cap_paisa": promotion.benefit.get("cap_paisa"),
                        "left_paisa": await self.engine.room(promotion, shop),
                    }
                )
            past = await self.db.execute(
                sa.select(
                    Promotion,
                    PromotionRedemption.state,
                    PromotionRedemption.deal_type,
                    PromotionRedemption.deal_id,
                    PromotionRedemption.consumed_paisa,
                )
                .join(PromotionRedemption, PromotionRedemption.promotion_id == Promotion.id)
                .where(
                    PromotionRedemption.tenant_id == tenant_id,
                    PromotionRedemption.state.in_(OPEN_STATES),
                )
            )
        phone, saved, used, waiting = shop.phone, 0, {}, []
        for promotion, state, deal_type, deal_id, paisa in past.tuples():
            used[promotion.id] = promotion
            saved += int(paisa) if deal_type != CREDIT else 0
            if state == RedemptionState.HELD and deal_id:
                waiting.append(str(deal_id))
        return {
            "items": items,
            #: What the ``promotion_id`` on a deal, statement or order refers to.
            "used": [brief(row) for row in used.values()],
            #: Deals that paid the normal fee while an admin checks their discount.
            "held": waiting,
            "saved_paisa": saved,
            "phone": {
                "available": self.settings.promo_phone_pepper is not None,
                "verified": phone is not None,
                "last2": phone.last2 if phone is not None else None,
            },
        }


def _fields(result: CodeResult) -> dict[str, Any]:
    return {name: getattr(result, name) for name in CodeResult.__dataclass_fields__}
