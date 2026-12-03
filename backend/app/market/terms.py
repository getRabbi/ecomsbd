"""Deal terms (``TermsV1``, spec §3.3).

Terms are versioned JSON on ``market_listing_terms``. Every change writes a new
version; contracts keep the version they were made under. :func:`classify`
says whether a new version improves or reduces the deal for creators, which
decides (M2) whether it may reach existing contracts at once or only after the
creator accepts or ``MARKET_TERMS_NOTICE_DAYS`` pass.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import Settings

__all__ = [
    "Eligibility",
    "TermsChange",
    "TermsTier",
    "TermsV1",
    "check_bounds",
    "classify",
    "commission_at_price",
]


class TermsTier(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_delivered_in_month: int = Field(ge=1)
    rate_bps: int = Field(ge=0, le=10_000)


class Eligibility(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_level: int = Field(default=1, ge=1, le=4)
    districts: list[str] | None = None


class TermsV1(BaseModel):
    """The deal a listing offers. Amounts in paisa, rates in basis points."""

    model_config = ConfigDict(extra="forbid")

    schema_: Literal[1] = Field(default=1, alias="schema")
    scope: Literal["LISTING_PRODUCTS", "WHOLE_ORDER"] = "LISTING_PRODUCTS"
    basis: Literal["PERCENT", "FIXED"] = "PERCENT"
    rate_bps: int | None = Field(default=None, ge=0, le=10_000)
    fixed_paisa_per_unit: int | None = Field(default=None, ge=0)
    tiers: list[TermsTier] = Field(default_factory=list)
    cap_paisa_per_order: int | None = Field(default=None, ge=0)
    new_customer_bonus_paisa: int = Field(default=0, ge=0)
    customer_discount_bps: int = Field(default=0, ge=0, le=3000)
    attribution_window_days: int = Field(default=7, ge=1, le=30)
    hold_days_override: int | None = Field(default=None, ge=0, le=90)
    samples_allowed: bool = False
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    eligibility: Eligibility = Field(default_factory=Eligibility)

    @model_validator(mode="after")
    def _shape(self) -> TermsV1:
        if self.basis == "PERCENT" and self.rate_bps is None:
            raise ValueError("rate_bps is required for a PERCENT deal")
        if self.basis == "FIXED" and self.fixed_paisa_per_unit is None:
            raise ValueError("fixed_paisa_per_unit is required for a FIXED deal")
        previous: TermsTier | None = None
        for tier in self.tiers:
            if previous is not None and (
                tier.min_delivered_in_month <= previous.min_delivered_in_month
                or tier.rate_bps <= previous.rate_bps
            ):
                raise ValueError("tiers must increase on both delivered count and rate")
            previous = tier
        if self.valid_from and self.valid_until and self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")
        return self

    def dump(self) -> dict[str, object]:
        return self.model_dump(mode="json", by_alias=True)


def commission_at_price(terms: TermsV1, price_paisa: int) -> int:
    """Per delivered unit at ``price_paisa``, before tiers, caps and bonuses."""
    if terms.basis == "FIXED":
        value = terms.fixed_paisa_per_unit or 0
    else:
        value = price_paisa * (terms.rate_bps or 0) // 10_000
    if terms.cap_paisa_per_order is not None:
        value = min(value, terms.cap_paisa_per_order)
    return value


def check_bounds(terms: TermsV1, *, price_paisa: int, settings: Settings) -> list[str]:
    """§3.3 bounds from configuration. Returns problems, empty when valid."""
    problems: list[str] = []
    if terms.basis == "PERCENT":
        rate = terms.rate_bps or 0
        if not settings.market_min_commission_bps <= rate <= settings.market_max_commission_bps:
            problems.append("rate_bps_out_of_bounds")
    elif (terms.fixed_paisa_per_unit or 0) < settings.market_min_commission_paisa:
        problems.append("fixed_below_minimum")
    if commission_at_price(terms, price_paisa) < settings.market_min_commission_paisa:
        problems.append("commission_below_minimum")
    for tier in terms.tiers:
        if tier.rate_bps > settings.market_max_commission_bps:
            problems.append("tier_rate_out_of_bounds")
            break
    if terms.attribution_window_days > 30:
        problems.append("window_out_of_bounds")
    if (
        terms.hold_days_override is not None
        and terms.hold_days_override < settings.market_hold_default_days
    ):
        # The override may only lengthen the computed hold (§3.3).
        problems.append("hold_override_shortens")
    return problems


class TermsChange(StrEnum):
    #: First version.
    NEW = "NEW"
    IMPROVEMENT = "IMPROVEMENT"
    REDUCTION = "REDUCTION"
    NEUTRAL = "NEUTRAL"


def classify(old: TermsV1 | None, new: TermsV1, *, price_paisa: int) -> TermsChange:
    """Better or worse for the creator.

    A reduction anywhere (lower commission at the display price, a lower cap,
    a smaller bonus, a shorter window, a longer hold, stricter eligibility)
    makes the whole change a REDUCTION: it then needs the creator's consent or
    the notice period before it reaches existing contracts.
    """
    if old is None:
        return TermsChange.NEW
    worse = better = False

    def compare(before: float, after: float, *, higher_is_better: bool = True) -> None:
        nonlocal worse, better
        if after == before:
            return
        if (after > before) == higher_is_better:
            better = True
        else:
            worse = True

    compare(commission_at_price(old, price_paisa), commission_at_price(new, price_paisa))
    compare(
        old.cap_paisa_per_order if old.cap_paisa_per_order is not None else float("inf"),
        new.cap_paisa_per_order if new.cap_paisa_per_order is not None else float("inf"),
    )
    compare(old.new_customer_bonus_paisa, new.new_customer_bonus_paisa)
    compare(old.attribution_window_days, new.attribution_window_days)
    compare(old.hold_days_override or 0, new.hold_days_override or 0, higher_is_better=False)
    compare(old.eligibility.min_level, new.eligibility.min_level, higher_is_better=False)
    old_tiers = {t.min_delivered_in_month: t.rate_bps for t in old.tiers}
    for tier in new.tiers:
        if tier.min_delivered_in_month in old_tiers:
            compare(old_tiers[tier.min_delivered_in_month], tier.rate_bps)
        else:
            better = True
    if any(t not in {x.min_delivered_in_month for x in new.tiers} for t in old_tiers):
        worse = True
    if (old.eligibility.districts or None) != (new.eligibility.districts or None):
        if new.eligibility.districts and (
            old.eligibility.districts is None
            or not set(new.eligibility.districts) >= set(old.eligibility.districts)
        ):
            worse = True
        else:
            better = True
    if worse:
        return TermsChange.REDUCTION
    return TermsChange.IMPROVEMENT if better else TermsChange.NEUTRAL
