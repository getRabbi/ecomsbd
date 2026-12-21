"""What an admin may put in a promotion, and the rules it cannot be saved without."""

from __future__ import annotations

import uuid
from datetime import timedelta
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.fees.quote import DealType
from app.promotions.models import PromotionType
from app.tenants.models import BusinessCategory

__all__ = [
    "MAX_DAYS",
    "Audience",
    "AudienceKind",
    "Benefit",
    "Conditions",
    "CreditGrant",
    "FeePercentOff",
    "FeeSetBps",
    "PackPercentOff",
    "PlanTrial",
    "PromotionBody",
    "needs_phone",
]

MAX_DAYS = 180
_Cap = Annotated[int, Field(ge=1, le=10_000_000)]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class AudienceKind(StrEnum):
    NEW_SHOPS = "NEW_SHOPS"
    ALL = "ALL"
    NO_DEAL_YET = "NO_DEAL_YET"
    SHOPS = "SHOPS"
    DISTRICTS = "DISTRICTS"
    CATEGORIES = "CATEGORIES"


class Audience(_Frozen):
    kind: AudienceKind
    #: NEW_SHOPS: signed up at most this many days ago.
    signup_days: int | None = Field(default=None, ge=1, le=365)
    shops: tuple[uuid.UUID, ...] = Field(default=(), max_length=1000)
    districts: tuple[str, ...] = Field(default=(), max_length=64)
    categories: tuple[BusinessCategory, ...] = ()

    @model_validator(mode="after")
    def _has_its_list(self) -> Audience:
        needed = {
            AudienceKind.NEW_SHOPS: self.signup_days,
            AudienceKind.SHOPS: self.shops,
            AudienceKind.DISTRICTS: self.districts,
            AudienceKind.CATEGORIES: self.categories,
        }
        if self.kind in needed and not needed[self.kind]:
            raise ValueError(f"say which, for {self.kind}")
        return self


class FeePercentOff(_Frozen):
    kind: Literal["FEE_PERCENT_OFF"] = "FEE_PERCENT_OFF"
    percent: int = Field(ge=1, le=100)
    #: The most one deal saves.
    cap_paisa: _Cap


class FeeSetBps(_Frozen):
    kind: Literal["FEE_SET_BPS"] = "FEE_SET_BPS"
    bps: int = Field(ge=0, le=2500)
    cap_paisa: _Cap


class CreditGrant(_Frozen):
    kind: Literal["CREDIT_GRANT"] = "CREDIT_GRANT"
    sms: int = Field(default=0, ge=0, le=100_000)
    calls: int = Field(default=0, ge=0, le=100_000)
    valid_days: int = Field(default=30, ge=1, le=MAX_DAYS)

    @model_validator(mode="after")
    def _gives_something(self) -> CreditGrant:
        if not (self.sms or self.calls):
            raise ValueError("give SMS, calls or both")
        return self


class PackPercentOff(_Frozen):
    """Web only: Google Play fixes its own prices."""

    kind: Literal["PACK_PERCENT_OFF"] = "PACK_PERCENT_OFF"
    percent: int = Field(ge=1, le=90)
    cap_paisa: _Cap


class PlanTrial(_Frozen):
    """A paid plan free for its ``trial_days`` in the Pricing Book (the days live there)."""

    kind: Literal["PLAN_TRIAL"] = "PLAN_TRIAL"
    plan: Literal["starter", "pro"] = "starter"


Benefit = Annotated[
    FeePercentOff | FeeSetBps | CreditGrant | PackPercentOff | PlanTrial,
    Field(discriminator="kind"),
]


class Conditions(_Frozen):
    #: The creator's price must be at least this. Not checked on commission contracts,
    #: whose value nobody knows when they start.
    min_deal_paisa: int = Field(default=0, ge=0, le=100_000_000)
    first_deal_only: bool = False
    deal_types: tuple[DealType, ...] = Field(default=tuple(DealType), min_length=1)
    #: FEE_HOLIDAY: each shop's own window, from its signup. Empty = the promotion's dates.
    days_after_signup: int | None = Field(default=None, ge=1, le=90)
    #: The most one shop saves over all its deals.
    shop_cap_paisa: int | None = Field(default=None, ge=1, le=100_000_000)
    #: REFERRAL: the new shop's deal that earns the reward.
    trigger_min_paisa: int | None = Field(default=None, ge=1, le=100_000_000)


class PromotionBody(_Frozen):
    type: PromotionType
    name_en: str = Field(min_length=1, max_length=80)
    name_bn: str = Field(min_length=1, max_length=80)
    rule_en: str = Field(min_length=1, max_length=200)
    rule_bn: str = Field(min_length=1, max_length=200)
    audience: Audience
    benefit: Benefit
    conditions: Conditions = Conditions()
    valid_from: AwareDatetime
    valid_to: AwareDatetime
    max_redemptions: int = Field(ge=1, le=1_000_000)
    per_shop_limit: int = Field(ge=1, le=1000)
    budget_paisa: int = Field(ge=1, le=10_000_000_000)
    advertised: bool
    holdout_bps: int = Field(ge=0, le=5000)
    channel: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def _fits_together(self) -> PromotionBody:
        if self.type in (PromotionType.AD_BONUS, PromotionType.ADMIN_GRANT):
            raise ValueError("the ad bonus and admin grants are not promotions")
        if (self.type is PromotionType.PLAN_TRIAL) != isinstance(self.benefit, PlanTrial):
            raise ValueError("a plan trial gives a plan, and only a plan trial does")
        if self.type is PromotionType.PLAN_TRIAL:
            if self.per_shop_limit != 1:
                raise ValueError("a shop starts a trial once")
            return self
        if not timedelta(0) < self.valid_to - self.valid_from <= timedelta(days=MAX_DAYS):
            raise ValueError(f"it runs for at most {MAX_DAYS} days")
        if self.advertised and self.holdout_bps:
            raise ValueError("an advertised offer is for everyone: no comparison group")
        fee = isinstance(self.benefit, FeePercentOff | FeeSetBps)
        if self.type is not PromotionType.COUPON and not fee:
            raise ValueError("only a coupon gives SMS, calls or cheaper packs")
        if self.type is PromotionType.COUPON and self.per_shop_limit != 1:
            raise ValueError("a shop uses a code once")
        if self.type is PromotionType.FEE_HOLIDAY and self.conditions.shop_cap_paisa is None:
            raise ValueError("a fee holiday needs the most one shop may save")
        if self.type is PromotionType.REFERRAL and self.conditions.trigger_min_paisa is None:
            raise ValueError("a referral needs the deal that earns it")
        if self.conditions.days_after_signup and self.type is not PromotionType.FEE_HOLIDAY:
            raise ValueError("days after signup belong to a fee holiday")
        return self


def needs_phone(kind: str) -> bool:
    """Decision D3: one welcome offer and one holiday per person, so a phone is proved first."""
    return kind in (
        PromotionType.WELCOME_DEAL,
        PromotionType.FEE_HOLIDAY,
        PromotionType.PLAN_TRIAL,
    )
