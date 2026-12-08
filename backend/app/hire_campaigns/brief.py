"""The campaign brief (V6 spec §2.5): validated, stored as JSON, shown to creators.

Pure: no I/O and no clock (``now`` is passed). Prices are the seller's; nothing
here predicts or suggests one.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from app.hires.formats import PRICING_MODELS, get_formats
from app.hires.terms import check_format, funding_paisa, parse_terms, pricing_models

__all__ = [
    "MAX_SLOTS",
    "Brief",
    "Item",
    "Requirements",
    "Timeline",
    "brief_text",
    "problems",
    "templates",
]

_TEMPLATES = Path(__file__).resolve().parent / "templates.yaml"
Line = Annotated[str, Field(min_length=1, max_length=200)]
#: A swarm brief's largest number of creators (spec §5 "many micro-creators").
MAX_SLOTS = 200


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: str = Field(max_length=24)
    platforms: list[str] = Field(default_factory=list, max_length=7)
    product_id: str | None = Field(default=None, max_length=36)
    listing_id: str | None = Field(default=None, max_length=36)


class Requirements(BaseModel):
    """Who may apply. Every field is checked against proven data where it exists."""

    model_config = ConfigDict(extra="forbid")

    niches: list[str] = Field(default_factory=list, max_length=8)
    districts: list[str] = Field(default_factory=list, max_length=64)
    languages: list[str] = Field(default_factory=list, max_length=5)
    min_followers: int | None = Field(default=None, ge=0)
    min_median_views: int | None = Field(default=None, ge=0)
    min_level: int = Field(default=1, ge=1, le=4)


class Timeline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    apply_until: datetime
    draft_due: datetime
    publish_from: datetime
    publish_until: datetime

    @model_validator(mode="after")
    def _ordered(self) -> Timeline:
        for value in (self.apply_until, self.draft_due, self.publish_from, self.publish_until):
            if value.tzinfo is None:
                raise ValueError("times need a timezone")
        if not self.apply_until < self.draft_due <= self.publish_until:
            raise ValueError("apply_until < draft_due <= publish_until")
        if self.publish_from > self.publish_until:
            raise ValueError("publish_from must not be after publish_until")
        return self


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=5, max_length=120)
    category: str = Field(max_length=60)
    objective: Literal["AWARENESS", "TRAFFIC", "SALES"]
    items: list[Item] = Field(min_length=1, max_length=6)
    pricing_mode: Literal["FIXED", "BIDDING", "SWARM"]
    pricing_models: list[str] = Field(min_length=1, max_length=6)
    #: ``FIXED`` and ``SWARM``: the terms every accepted creator gets.
    fixed_terms: dict[str, Any] | None = None
    #: ``SWARM`` only (H4): how many creators may join at the fixed price.
    slots: int | None = Field(default=None, ge=2, le=MAX_SLOTS)
    budget_paisa: int = Field(gt=0, le=10_000_000_000)
    per_creator_max_paisa: int = Field(gt=0, le=10_000_000_000)
    settle_days: Literal[7, 14, 30] = 7
    requirements: Requirements = Field(default_factory=Requirements)
    key_messages: list[Line] = Field(min_length=1, max_length=10)
    dos: list[Line] = Field(default_factory=list, max_length=10)
    donts: list[Line] = Field(default_factory=list, max_length=10)
    references: list[HttpUrl] = Field(default_factory=list, max_length=5)
    timeline: Timeline
    samples_offered: bool = False
    visibility: Literal["PUBLIC", "INVITE_ONLY"] = "PUBLIC"
    template_key: str | None = Field(default=None, max_length=40)

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def problems(brief: Brief, *, now: datetime) -> list[dict[str, str]]:
    """Why the brief cannot be published: ``[{field, reason}]``, empty when it can."""
    out: list[dict[str, str]] = []

    def add(field: str, reason: str) -> None:
        out.append({"field": field, "reason": reason})

    formats = get_formats()
    unknown = [m for m in brief.pricing_models if m not in PRICING_MODELS]
    if unknown:
        add("pricing_models", "unknown")
    for index, item in enumerate(brief.items):
        fmt = formats.get(item.format)
        where = f"items.{index}"
        if fmt is None:
            add(f"{where}.format", "unknown")
            continue
        if not set(item.platforms) <= set(fmt.platforms) or bool(item.platforms) != bool(
            fmt.platforms
        ):
            add(f"{where}.platforms", "not_for_format")
            continue
        targets: list[str | None] = [*item.platforms] or [None]
        if not any(fmt.allows(m, p) for m in brief.pricing_models for p in targets):
            add(f"{where}.format", "no_allowed_pricing")
        if brief.pricing_mode in ("FIXED", "SWARM") and brief.fixed_terms is not None:
            try:
                terms = parse_terms(brief.fixed_terms)
            except ValueError:
                continue
            if any(check_format(fmt, platform, terms) for platform in targets):
                add(f"{where}.format", "fixed_terms_not_allowed")
    if brief.per_creator_max_paisa > brief.budget_paisa:
        add("per_creator_max_paisa", "above_budget")
    if brief.pricing_mode == "SWARM":
        _swarm_problems(brief, add)
    elif brief.slots is not None:
        add("slots", "swarm_only")
    if brief.pricing_mode in ("FIXED", "SWARM"):
        if brief.fixed_terms is None:
            add("fixed_terms", "required")
        else:
            try:
                terms = parse_terms(brief.fixed_terms)
            except ValueError:
                add("fixed_terms", "invalid")
            else:
                if pricing_models(terms)[0] not in brief.pricing_models:
                    add("fixed_terms", "model_not_listed")
                if funding_paisa(terms) > brief.per_creator_max_paisa:
                    add("fixed_terms", "above_per_creator_max")
                if terms.settle_days != brief.settle_days:
                    add("fixed_terms", "settle_days_differ")
    elif brief.fixed_terms is not None:
        add("fixed_terms", "not_with_bidding")
    timeline = brief.timeline
    if timeline.apply_until < now + timedelta(hours=24):
        add("timeline.apply_until", "too_soon")
    if timeline.apply_until > now + timedelta(days=60):
        add("timeline.apply_until", "too_late")
    if timeline.publish_until > now + timedelta(days=180):
        add("timeline.publish_until", "too_late")
    return out


def _swarm_problems(brief: Brief, add: Any) -> None:
    """H12: one brief, one fixed price (FLAT, never an auction), ``slots`` creators;
    the budget is exactly ``slots × price`` (§2.10.7 funds it at publish)."""
    if brief.slots is None:
        add("slots", "required")
    if len(brief.items) != 1:
        add("items", "swarm_one_item")
    if brief.fixed_terms is None:
        return
    try:
        terms = parse_terms(brief.fixed_terms)
    except ValueError:
        return
    if pricing_models(terms) != ("FLAT",):
        add("fixed_terms", "swarm_flat_only")
        return
    price = funding_paisa(terms)
    if brief.slots is not None and brief.budget_paisa != brief.slots * price:
        add("budget_paisa", "swarm_slots_times_price")


def brief_text(brief: Brief) -> str:
    """Everything the seller wrote, for moderation."""
    return "\n".join(
        [brief.title, *brief.key_messages, *brief.dos, *brief.donts, *map(str, brief.references)]
    )


@lru_cache(maxsize=1)
def templates() -> list[dict[str, Any]]:
    raw = yaml.safe_load(_TEMPLATES.read_text(encoding="utf-8"))
    if raw.get("schema") != 1:
        raise ValueError("templates.yaml: unknown schema")
    formats = get_formats()
    for template in raw["templates"]:
        for code in template["formats"]:
            formats.require(code)
    return list(raw["templates"])
