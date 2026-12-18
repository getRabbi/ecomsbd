"""The body of a Pricing Book version, with the bounds an admin may not cross, and the
rule of what counts as worse for the people who pay."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "AdBonus",
    "Benefits",
    "Change",
    "CostBasis",
    "FairUse",
    "Pack",
    "PackKind",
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


class PriceBody(_Frozen):
    #: On top of the creator's price, VAT included.
    seller_fee_bps: int = Field(ge=0, le=2500)
    #: Taken from a hire's payout. Commission and sponsored deals have no creator fee.
    creator_fee_bps: int = Field(ge=0, le=2000)
    #: The VAT rate inside the fee: shown, never added.
    vat_bps: int = Field(ge=0, le=2500)
    benefits: Benefits
    ad_bonus: AdBonus
    packs: tuple[Pack, ...] = Field(min_length=1, max_length=20, strict=False)
    fair_use: FairUse
    cost_basis: CostBasis

    @model_validator(mode="after")
    def _one_pack_per_code(self) -> PriceBody:
        codes = [pack.code for pack in self.packs]
        if len(set(codes)) != len(codes):
            raise ValueError("each pack needs its own code")
        return self

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class Change(_Frozen):
    key: str
    old: Any
    new: Any
    worse: bool


#: Keys where more is worse; for the other compared numbers less is worse.
_COSTS = ("seller_fee_bps", "creator_fee_bps")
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
    return out


def _pack(pack: Pack) -> dict[str, Any]:
    return {"kind": str(pack.kind), "units": pack.units, "price_paisa": pack.price_paisa}
