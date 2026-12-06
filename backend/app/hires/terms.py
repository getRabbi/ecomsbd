"""Hire terms per pricing model (V6 spec §2.3, WP-H0.2).

Terms are versioned JSON frozen on the hire when it is made; ``settle()`` reads
only these. Amounts in paisa, rates in paisa per unit, shares in basis points.
``model`` is the discriminator: ``FLAT``, ``CPM``, ``FLAT_PLUS_CPM``, ``CPC``,
``CPA`` (V5 commission terms; a V5 contract is created for the hire) and
``HYBRID`` (one of the first four + CPA).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from app.hires.formats import CPM_MODELS, Format
from app.market.terms import TermsV1

__all__ = [
    "LICENCES",
    "SETTLE_DAYS",
    "AnyTerms",
    "CpaTerms",
    "CpcTerms",
    "CpmTerms",
    "FlatPlusCpmTerms",
    "FlatTerms",
    "HireTerms",
    "HybridTerms",
    "check_format",
    "funding_paisa",
    "parse_terms",
    "pricing_models",
    "ugc_price_paisa",
]

#: Days after publish when views are read (spec H4); default 7.
SETTLE_DAYS = (7, 14, 30)
#: UGC usage licences and their price multipliers in tenths (spec §2.8).
LICENCES: dict[str, int] = {
    "ORGANIC_90D": 10,
    "PAID_ADS_90D": 15,
    "PAID_ADS_1Y": 20,
    "PERPETUAL": 30,
}
_MAX_PAISA = 10_000_000_000  # ৳10 crore: far above any hire, below any overflow


class _Terms(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_: Literal[1] = Field(default=1, alias="schema")
    settle_days: Literal[7, 14, 30] = 7

    def dump(self) -> dict[str, object]:
        return self.model_dump(mode="json", by_alias=True)


class FlatTerms(_Terms):
    model: Literal["FLAT"] = "FLAT"
    price_paisa: int = Field(gt=0, le=_MAX_PAISA)
    #: The content must stay up this long, or the holdback goes back to the seller.
    min_live_days: int = Field(default=30, ge=1, le=365)
    #: UGC only (spec §2.8): the licence the price was multiplied for.
    licence: Literal["ORGANIC_90D", "PAID_ADS_90D", "PAID_ADS_1Y", "PERPETUAL"] | None = None


class CpmTerms(_Terms):
    model: Literal["CPM"] = "CPM"
    rate_per_1000_paisa: int = Field(gt=0, le=_MAX_PAISA)
    cap_paisa: int = Field(gt=0, le=_MAX_PAISA)
    #: Views the creator promises; missing it pays pro rata, never more than the cap.
    min_guarantee_views: int | None = Field(default=None, ge=1)


class FlatPlusCpmTerms(_Terms):
    model: Literal["FLAT_PLUS_CPM"] = "FLAT_PLUS_CPM"
    base_paisa: int = Field(gt=0, le=_MAX_PAISA)
    rate_per_1000_paisa: int = Field(gt=0, le=_MAX_PAISA)
    threshold_views: int = Field(default=0, ge=0)
    cap_paisa: int = Field(gt=0, le=_MAX_PAISA)
    min_live_days: int = Field(default=30, ge=1, le=365)

    @model_validator(mode="after")
    def _cap_covers_base(self) -> FlatPlusCpmTerms:
        if self.cap_paisa < self.base_paisa:
            raise ValueError("cap_paisa must be at least base_paisa")
        return self


class CpcTerms(_Terms):
    model: Literal["CPC"] = "CPC"
    rate_per_click_paisa: int = Field(gt=0, le=_MAX_PAISA)
    cap_paisa: int = Field(gt=0, le=_MAX_PAISA)


class CpaTerms(_Terms):
    model: Literal["CPA"] = "CPA"
    #: V5 commission terms for the hire's own contract (spec H1).
    commission: TermsV1


BaseTerms = Annotated[
    FlatTerms | CpmTerms | FlatPlusCpmTerms | CpcTerms, Field(discriminator="model")
]


class HybridTerms(_Terms):
    model: Literal["HYBRID"] = "HYBRID"
    base: BaseTerms
    cpa: CpaTerms

    @model_validator(mode="after")
    def _one_settle_day(self) -> HybridTerms:
        # The parts are read on the hire's settle day; a part may not carry another.
        self.base.settle_days = self.settle_days
        self.cpa.settle_days = self.settle_days
        return self


AnyTerms = FlatTerms | CpmTerms | FlatPlusCpmTerms | CpcTerms | CpaTerms | HybridTerms
HireTerms = Annotated[AnyTerms, Field(discriminator="model")]
_ADAPTER: TypeAdapter[AnyTerms] = TypeAdapter(HireTerms)


def parse_terms(raw: dict[str, Any]) -> AnyTerms:
    """Validate stored or submitted terms (raises ``pydantic.ValidationError``)."""
    return _ADAPTER.validate_python(raw)


def pricing_models(terms: AnyTerms) -> tuple[str, ...]:
    """The models a terms object uses: ``("HYBRID", base, "CPA")`` for a hybrid."""
    if isinstance(terms, HybridTerms):
        return ("HYBRID", terms.base.model, "CPA")
    return (terms.model,)


def check_format(fmt: Format, platform: str | None, terms: AnyTerms) -> list[str]:
    """Reasons ``terms`` cannot price ``fmt`` on ``platform``; empty when allowed.

    A hybrid needs ``HYBRID`` in the format and its base model allowed on the
    platform. CPM-family models need the platform in the format's
    ``cpm_platforms`` (spec H3); the manifest check comes at hire time.
    """
    problems: list[str] = []
    models = pricing_models(terms)
    if not fmt.allows(models[0], platform):
        problems.append("PRICING_NOT_ALLOWED" if models[0] not in CPM_MODELS else "CPM_NOT_ALLOWED")
    if isinstance(terms, HybridTerms):
        base = terms.base.model
        if not fmt.allows(base, platform):
            problems.append("CPM_NOT_ALLOWED" if base in CPM_MODELS else "PRICING_NOT_ALLOWED")
    if isinstance(terms, FlatTerms) and terms.licence is not None and not fmt.licensed:
        problems.append("LICENCE_NOT_ALLOWED")
    if fmt.licensed and isinstance(terms, FlatTerms) and terms.licence is None:
        problems.append("LICENCE_REQUIRED")
    return problems


def ugc_price_paisa(base_paisa: int, licence: str) -> int:
    """UGC base price × licence multiplier (spec §2.8), exact in paisa."""
    return base_paisa * LICENCES[licence] // 10


def funding_paisa(terms: AnyTerms) -> int:
    """What the seller funds for the hire's own money (spec §2.7, §2.10.7).

    FLAT the price, CPM / FLAT_PLUS_CPM / CPC the cap; CPA nothing (the V5
    contract pays commissions from delivered orders); a hybrid its base part.
    The seller fee on top is :func:`app.hires.settlement.fee_paisa`.
    """
    if isinstance(terms, FlatTerms):
        return terms.price_paisa
    if isinstance(terms, CpmTerms | FlatPlusCpmTerms | CpcTerms):
        return terms.cap_paisa
    if isinstance(terms, HybridTerms):
        return funding_paisa(terms.base)
    return 0
