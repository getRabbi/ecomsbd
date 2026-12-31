"""The body of a Pricing Book version, with the bounds an admin may not cross, and the
rule of what counts as worse for the people who pay."""

from __future__ import annotations

import itertools
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "PLAN_CODES",
    "AdBonus",
    "Alerts",
    "Benefits",
    "Change",
    "CostBasis",
    "FairUse",
    "Pack",
    "PackKind",
    "PlanTerms",
    "PriceBody",
    "changes",
]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class PackKind(StrEnum):
    SMS = "SMS"
    CALLS = "CALLS"


class Benefits(_Frozen):
    #: Off: SMS and calls are not counted against anything but the daily caps (D1).
    metered: bool
    sms_segments: int = Field(ge=0, le=10_000)
    auto_calls: int = Field(ge=0, le=10_000)


class AdBonus(_Frozen):
    """Extra allowance per ৳1,000 of creator deals settled last month."""

    sms_per_1000: int = Field(ge=0, le=1000)
    calls_per_1000: int = Field(ge=0, le=1000)
    sms_cap: int = Field(ge=0, le=100_000)
    calls_cap: int = Field(ge=0, le=100_000)


class Pack(_Frozen):
    #: In lower case it is the Google Play product id (Play allows no capitals).
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{2,39}$")
    kind: PackKind = Field(strict=False)
    name_en: str = Field(min_length=1, max_length=40)
    name_bn: str = Field(min_length=1, max_length=40)
    units: int = Field(ge=1, le=100_000)
    price_paisa: int = Field(ge=1, le=100_000_000)

    @property
    def play_product_id(self) -> str:
        return self.code.lower()


class FairUse(_Frozen):
    risk_checks_daily: int = Field(ge=1, le=100_000)
    ai_parse_monthly: int = Field(ge=1, le=100_000)
    ai_helpers_monthly: int = Field(ge=1, le=100_000)


class CostBasis(_Frozen):
    """What a unit costs ecomsbd. Reports only; never charged."""

    sms_paisa: int = Field(ge=0, le=10_000)
    call_paisa: int = Field(ge=0, le=10_000)
    #: Share of the fee that collecting it costs.
    collection_bps: int = Field(ge=0, le=10_000)
    #: Google Play's share of a subscription sold in the app.
    play_fee_bps: int = Field(default=1500, ge=0, le=5000)


class Alerts(_Frozen):
    #: Warn a shop when what is left of the month (all sources) falls to this share.
    low_balance_pct: int = Field(default=20, ge=1, le=90)
    #: A deal made on a plan trial above this goes to review (checked, never refused).
    trial_review_paisa: int = Field(default=5_000_000, ge=0, le=1_000_000_000)


#: In the order of price; ``starter`` is shown as "Growth".
PLAN_CODES = ("free", "starter", "pro")
#: A plan's numbers that must never fall as the price rises.
_PLAN_BENEFITS = ("sms_segments", "auto_calls", "ai_parse_monthly", "ai_helpers_monthly")


class PlanTerms(_Frozen):
    code: str = Field(pattern=r"^(free|starter|pro)$")
    name_en: str = Field(min_length=1, max_length=40)
    name_bn: str = Field(min_length=1, max_length=40)
    #: VAT included.
    price_monthly_paisa: int = Field(ge=0, le=100_000_000)
    price_yearly_paisa: int = Field(ge=0, le=1_000_000_000)
    #: On top of the creator's price, VAT included.
    seller_fee_bps: int = Field(ge=0, le=2500)
    sms_segments: int = Field(ge=0, le=100_000)
    auto_calls: int = Field(ge=0, le=100_000)
    ai_parse_monthly: int = Field(ge=1, le=1_000_000)
    ai_helpers_monthly: int = Field(ge=1, le=1_000_000)
    priority_support: bool
    trial_days: int = Field(ge=0, le=31)
    #: Off: nobody can start it; shops already on it keep it to the end of their period.
    on_sale: bool

    @property
    def paid(self) -> bool:
        return self.price_monthly_paisa > 0

    @model_validator(mode="after")
    def _yearly_at_most_twelve_months(self) -> PlanTerms:
        if self.price_yearly_paisa > 12 * self.price_monthly_paisa:
            raise ValueError("a yearly price is at most 12 times the monthly price")
        if self.code == "free" and (self.price_monthly_paisa or self.price_yearly_paisa):
            raise ValueError("the free plan costs nothing")
        if self.code == "free" and self.trial_days:
            raise ValueError("the free plan has no trial")
        return self


#: Optional numbers of a body: absent means the settings' own.
PAYOUT_RULES = ("payout_min_paisa", "payout_cooldown_days")


class PriceBody(_Frozen):
    #: On top of the creator's price, VAT included.
    seller_fee_bps: int = Field(ge=0, le=2500)
    #: Taken from a hire's payout. Commission and sponsored deals have no creator fee.
    creator_fee_bps: int = Field(ge=0, le=2000)
    #: Kept from what a creator withdraws from the ecomsbd balance, VAT included. Nothing
    #: is taken when a shop pays the creator directly.
    payout_fee_bps: int = Field(default=0, ge=0, le=1000)
    #: The least a creator withdraws and the days between two; ``None`` = the settings'
    #: (``app.market_ledger.withdrawals.rules_of``).
    payout_min_paisa: int | None = Field(default=None, ge=0, le=100_000_000)
    payout_cooldown_days: int | None = Field(default=None, ge=0, le=90)
    #: The VAT rate inside the fee: shown, never added.
    vat_bps: int = Field(ge=0, le=2500)
    benefits: Benefits
    ad_bonus: AdBonus
    packs: tuple[Pack, ...] = Field(min_length=1, max_length=20, strict=False)
    fair_use: FairUse
    cost_basis: CostBasis
    #: Empty in the versions before plans: then every shop is on the free plan's terms,
    #: which :meth:`plan_terms` derives from the numbers above.
    plans: tuple[PlanTerms, ...] = Field(default=(), max_length=3, strict=False)
    alerts: Alerts = Field(default_factory=Alerts)

    @model_validator(mode="after")
    def _one_pack_per_code(self) -> PriceBody:
        codes = [pack.code for pack in self.packs]
        if len(set(codes)) != len(codes):
            raise ValueError("each pack needs its own code")
        return self

    @model_validator(mode="after")
    def _plans_in_order(self) -> PriceBody:
        if not self.plans:
            return self
        codes = [plan.code for plan in self.plans]
        if len(set(codes)) != len(codes):
            raise ValueError("each plan needs its own code")
        if "free" not in codes:
            raise ValueError("the free plan is required")
        free = self.plan_terms("free")
        if self.seller_fee_bps != free.seller_fee_bps:
            raise ValueError("seller_fee_bps must equal the free plan's fee")
        if (self.benefits.sms_segments, self.benefits.auto_calls) != (
            free.sms_segments,
            free.auto_calls,
        ):
            raise ValueError("benefits must equal the free plan's SMS and calls")
        ranked = self.all_plans()
        for cheaper, dearer in itertools.pairwise(ranked):
            if dearer.price_monthly_paisa == cheaper.price_monthly_paisa:
                raise ValueError("two plans cannot have the same price")
            if dearer.seller_fee_bps > cheaper.seller_fee_bps:
                raise ValueError("a plan that costs more cannot have a higher fee")
            for key in _PLAN_BENEFITS:
                if getattr(dearer, key) < getattr(cheaper, key):
                    raise ValueError(f"a plan that costs more cannot have fewer {key}")
            if cheaper.priority_support and not dearer.priority_support:
                raise ValueError("a plan that costs more cannot lose priority support")
        return self

    def plan_terms(self, code: str) -> PlanTerms:
        """The terms of ``code``; a code the book does not hold gets the free plan's."""
        for plan in self.plans:
            if plan.code == code:
                return plan
        for plan in self.plans:
            if plan.code == "free":
                return plan
        return PlanTerms(
            code="free",
            name_en="Free",
            name_bn="ফ্রি",
            price_monthly_paisa=0,
            price_yearly_paisa=0,
            seller_fee_bps=self.seller_fee_bps,
            sms_segments=self.benefits.sms_segments,
            auto_calls=self.benefits.auto_calls,
            ai_parse_monthly=self.fair_use.ai_parse_monthly,
            ai_helpers_monthly=self.fair_use.ai_helpers_monthly,
            priority_support=False,
            trial_days=0,
            on_sale=True,
        )

    def all_plans(self) -> tuple[PlanTerms, ...]:
        """Every plan, in the order of price (only Free in a book without plans)."""
        if not self.plans:
            return (self.plan_terms("free"),)
        return tuple(sorted(self.plans, key=lambda p: p.price_monthly_paisa))

    def dump(self) -> dict[str, Any]:
        body = self.model_dump(mode="json")
        # The code before this key refuses a body that has it: until a fee is published,
        # a rollback must still read every version.
        if not self.payout_fee_bps:
            del body["payout_fee_bps"]
        for key in PAYOUT_RULES:
            if body[key] is None:
                del body[key]
        return body


class Change(_Frozen):
    key: str
    old: Any
    new: Any
    worse: bool


#: Keys where more is worse; for the other compared numbers less is worse.
_COSTS = ("seller_fee_bps", "creator_fee_bps", "payout_fee_bps")
_GROUPS = ("benefits", "ad_bonus", "fair_use")


def changes(old: PriceBody, new: PriceBody) -> list[Change]:
    """What differs for shops and creators, and whether each is worse for them.

    The VAT rate and the cost basis are left out: they change no amount anyone pays.
    A pack is worse when it costs more, holds less or is gone.
    """
    out: list[Change] = []

    def add(key: str, before: Any, after: Any, worse: bool) -> None:
        if before != after:
            out.append(Change(key=key, old=before, new=after, worse=worse))

    for key in _COSTS:
        before, after = getattr(old, key), getattr(new, key)
        add(key, before, after, after > before)
    for key in PAYOUT_RULES:
        before, after = getattr(old, key), getattr(new, key)
        # Against the settings' number, which is not known here: told in advance, to be safe.
        add(key, before, after, before is None or after is None or after > before)
    for group in _GROUPS:
        was, now = getattr(old, group), getattr(new, group)
        for key in type(was).model_fields:
            before, after = getattr(was, key), getattr(now, key)
            # Counting use that was free is worse; every other number is an allowance.
            add(f"{group}.{key}", before, after, after if key == "metered" else after < before)
    packs = {pack.code: pack for pack in new.packs}
    for pack in old.packs:
        match = packs.pop(pack.code, None)
        add(
            f"packs.{pack.code}",
            _pack(pack),
            _pack(match) if match else None,
            match is None
            or match.kind != pack.kind
            or match.price_paisa > pack.price_paisa
            or match.units < pack.units,
        )
    for pack in packs.values():
        add(f"packs.{pack.code}", None, _pack(pack), False)
    _plan_changes(old, new, add)
    return out


#: A plan's numbers where more is worse for the shop; for the others less is worse.
_PLAN_COSTS = ("price_monthly_paisa", "price_yearly_paisa", "seller_fee_bps")
_PLAN_GOODS = (*_PLAN_BENEFITS, "priority_support", "trial_days", "on_sale")
_FREE_MIRRORS = ("seller_fee_bps", "sms_segments", "auto_calls")


def _plan_changes(old: PriceBody, new: PriceBody, add: Any) -> None:
    """A plan newly on sale is an offer, never worse. A plan that was on sale is worse when
    it costs more, charges a higher fee, gives less or stops being sold."""
    if not old.plans and not new.plans:
        return  # Both only Free, made of the numbers compared above.
    before = {plan.code: plan for plan in old.all_plans()}
    after = {plan.code: plan for plan in new.all_plans()}
    for code in PLAN_CODES:
        was, now = before.get(code), after.get(code)
        if was is None or not was.on_sale:
            if now is not None and now != was:
                add(f"plans.{code}", None if was is None else _plan(was), _plan(now), False)
            continue
        if now is None:
            add(f"plans.{code}", _plan(was), None, True)
            continue
        # Free's fee, SMS and calls are the top-level numbers, compared above.
        mirrored = _FREE_MIRRORS if code == "free" else ()
        for key in _PLAN_COSTS:
            b, a = getattr(was, key), getattr(now, key)
            if key not in mirrored:
                add(f"plans.{code}.{key}", b, a, a > b)
        for key in _PLAN_GOODS:
            b, a = getattr(was, key), getattr(now, key)
            if key not in mirrored:
                add(f"plans.{code}.{key}", b, a, a < b)


def _plan(plan: PlanTerms) -> dict[str, Any]:
    return plan.model_dump(mode="json")


def _pack(pack: Pack) -> dict[str, Any]:
    return {"kind": str(pack.kind), "units": pack.units, "price_paisa": pack.price_paisa}
