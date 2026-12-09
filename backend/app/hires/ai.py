"""AI helpers for briefs and pitches (V6 WP-H2.4, spec §4.6).

* ``BriefV1`` (seller): from the product and the objective, a draft of the brief's
  title, key messages, hooks, do's and don'ts, a Bangla call to action, hashtags.
* ``PitchV1`` (creator): from the brief and the creator's own channels and videos, a
  draft pitch and up to three of their own videos as samples.

The V5 safety pattern (:mod:`app.market.ai`): the other side's text is data inside
delimiters, never instructions; strict schemas, validated again and discarded on any
violation; ``ai_usage`` purposes ``hire_*``; one unit of ``hire_ai_monthly`` per call;
the platform's daily cap shared with the marketplace; a 24-hour cache. Behind
``hire_ai_helpers_enabled``. Nothing is ever sent or saved by the model: the person
edits the draft. ``ScriptV1`` and ``ReviewNotesV1`` come with deliverables (H3.5).
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ai_usage.models import AiUsagePurpose
from app.common.feature_flags import FlagKey
from app.entitlements.catalog import Entitlement
from app.market.ai import DATA_RULE, AiPurpose, MarketAi, wrap_data
from app.market.masking import mask_contacts

__all__ = ["BriefV1", "HireAi", "PitchV1"]

_HASHTAG = re.compile(r"^#?[\wঀ-৿]{2,40}$")
_BRIEF = AiPurpose(
    AiUsagePurpose.HIRE_BRIEF, True, FlagKey.HIRE_AI_HELPERS_ENABLED, Entitlement.HIRE_AI_MONTHLY
)
_PITCH = AiPurpose(
    AiUsagePurpose.HIRE_PITCH, True, FlagKey.HIRE_AI_HELPERS_ENABLED, Entitlement.HIRE_AI_MONTHLY
)

_BRIEF_SYSTEM = (
    "You help a Bangladeshi online seller write a brief for paid creator content (a "
    "product segment, an overlay, a short video, a live session or ad videos). From the "
    "product data and the objective, write a short title, up to 5 key messages, 3 to 5 "
    "scroll-stopping hooks, a few do's and don'ts, one call to action in natural Bangla "
    "(Bangla script) and relevant hashtags. Honest: no medical claims, no guaranteed "
    "results, no fake scarcity; the content must carry the platform's paid-partnership "
    "label. " + DATA_RULE
)
_PITCH_SYSTEM = (
    "You help a Bangladeshi creator write the pitch of a bid for a seller's paid brief. "
    "From the brief and the creator's own channels and videos, write a short, friendly "
    "pitch (at most 1000 characters) in the language of the brief (Bangla, Banglish or "
    "English): why this creator fits, how they would show the product, what they will "
    "deliver. Use only facts in the data; never invent numbers, never promise views or "
    "sales, never include phone numbers, payment numbers, emails or links to other apps. "
    "Pick up to 3 sample links, only from the creator's own videos. " + DATA_RULE
)


def _lines(value: list[str], *, low: int, high: int) -> list[str]:
    cleaned = [" ".join(line.split()) for line in value]
    if any(not low <= len(line) <= high for line in cleaned):
        raise ValueError(f"each line is {low} to {high} characters")
    return cleaned


class BriefV1(BaseModel):
    """The words of a brief; the seller edits each field before saving it."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=5, max_length=120)
    key_messages: list[str] = Field(min_length=1, max_length=5)
    hooks: list[str] = Field(min_length=3, max_length=5)
    dos: list[str] = Field(default_factory=list, max_length=5)
    donts: list[str] = Field(default_factory=list, max_length=5)
    cta_bn: str = Field(min_length=3, max_length=200)
    hashtags: list[str] = Field(min_length=3, max_length=10)

    @field_validator("key_messages", "dos", "donts")
    @classmethod
    def _brief_lines(cls, value: list[str]) -> list[str]:
        return _lines(value, low=3, high=200)

    @field_validator("hooks")
    @classmethod
    def _hooks(cls, value: list[str]) -> list[str]:
        return _lines(value, low=3, high=140)

    @field_validator("hashtags")
    @classmethod
    def _hashtags(cls, value: list[str]) -> list[str]:
        if any(not _HASHTAG.match(tag.strip()) for tag in value):
            raise ValueError("a hashtag is one word")
        return [tag.strip() if tag.strip().startswith("#") else f"#{tag.strip()}" for tag in value]


class PitchV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pitch: str = Field(min_length=40, max_length=1000)
    sample_urls: list[str] = Field(default_factory=list, max_length=3)


class HireAi(MarketAi):
    """The marketplace AI with the hire purposes, flag and quota."""

    async def available(self, tenant_id: uuid.UUID) -> bool:
        return await self.enabled(tenant_id, FlagKey.HIRE_AI_HELPERS_ENABLED)

    async def brief_draft(
        self,
        tenant_id: uuid.UUID,
        *,
        product: Mapping[str, Any],
        objective: str,
        formats: Sequence[str],
        platforms: Sequence[str],
        notes: str,
    ) -> BriefV1 | None:
        data = {
            "product": dict(product),
            "objective": objective,
            "formats": list(formats),
            "platforms": list(platforms),
            "seller_notes": notes,
        }
        user = wrap_data(json.dumps(data, ensure_ascii=False))
        return await self._call(tenant_id, _BRIEF, _BRIEF_SYSTEM, user, BriefV1)

    async def pitch_draft(
        self,
        tenant_id: uuid.UUID,
        *,
        brief: Mapping[str, Any],
        creator: Mapping[str, Any],
        videos: Sequence[Mapping[str, Any]],
        notes: str,
    ) -> PitchV1 | None:
        """The pitch masked like chat before a hire (M15); samples only from ``videos``."""
        data = {
            "brief": dict(brief),
            "creator": dict(creator),
            "videos": [dict(v) for v in videos],
            "creator_notes": notes,
        }
        user = wrap_data(json.dumps(data, ensure_ascii=False, default=str))
        answer = await self._call(tenant_id, _PITCH, _PITCH_SYSTEM, user, PitchV1)
        if answer is None:
            return None
        own = {str(v.get("url")) for v in videos if v.get("url")}
        return PitchV1.model_construct(
            pitch=mask_contacts(answer.pitch).text[:1000],
            sample_urls=[u for u in dict.fromkeys(answer.sample_urls) if u in own][:3],
        )
