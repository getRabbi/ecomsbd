"""AI helpers for briefs and pitches (V6 WP-H2.4, spec §4.6).

* ``BriefV1`` (seller): from the product and the objective, a draft of the brief's
  title, key messages, hooks, do's and don'ts, a Bangla call to action, hashtags.
* ``PitchV1`` (creator): from the brief and the creator's own channels and videos, a
  draft pitch and up to three of their own videos as samples.
* ``ScriptV1`` (creator, WP-H3.5): a 30/60/90-second Bangla script for a hire, line by
  line with its timestamps, the hook, the call to action and the disclosure line.
* ``ReviewNotesV1`` (seller, WP-H3.5): the seller's rough feedback on a draft turned
  into clear, polite revision notes against the brief.

The V5 safety pattern (:mod:`app.market.ai`): the other side's text is data inside
delimiters, never instructions; strict schemas, validated again and discarded on any
violation; ``ai_usage`` purposes ``hire_*``; one unit of ``hire_ai_monthly`` per call;
the platform's daily cap shared with the marketplace; a 24-hour cache. Behind
``hire_ai_helpers_enabled``. Nothing is ever sent or saved by the model: the person
edits the draft.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.ai_usage.models import AiUsagePurpose
from app.common.feature_flags import FlagKey
from app.entitlements.catalog import Entitlement
from app.market.ai import DATA_RULE, AiPurpose, MarketAi, wrap_data
from app.market.masking import mask_contacts

__all__ = ["BriefV1", "HireAi", "PitchV1", "ReviewNotesV1", "ScriptV1"]

_HASHTAG = re.compile(r"^#?[\wঀ-৿]{2,40}$")
_BRIEF = AiPurpose(
    AiUsagePurpose.HIRE_BRIEF, True, FlagKey.HIRE_AI_HELPERS_ENABLED, Entitlement.HIRE_AI_MONTHLY
)
_PITCH = AiPurpose(
    AiUsagePurpose.HIRE_PITCH, True, FlagKey.HIRE_AI_HELPERS_ENABLED, Entitlement.HIRE_AI_MONTHLY
)
_SCRIPT = AiPurpose(
    AiUsagePurpose.HIRE_SCRIPT, True, FlagKey.HIRE_AI_HELPERS_ENABLED, Entitlement.HIRE_AI_MONTHLY
)
_REVIEW = AiPurpose(
    AiUsagePurpose.HIRE_REVIEW, True, FlagKey.HIRE_AI_HELPERS_ENABLED, Entitlement.HIRE_AI_MONTHLY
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

_SCRIPT_SYSTEM = (
    "You help a Bangladeshi creator script paid content for a seller (a product segment, "
    "a short video, a live shout-out or an overlay moment). From the brief and the "
    "product, write a script of the asked length in natural Bangla (Bangla script), line "
    "by line with start and end seconds that do not overlap and stay inside the length: "
    "a hook in the first 3 seconds, the key messages, one honest call to action with the "
    "hire's code, and a short spoken line saying it is a paid partnership. Never invent "
    "prices, discounts or results that are not in the data; no medical claims. " + DATA_RULE
)
_REVIEW_SYSTEM = (
    "You help a Bangladeshi seller turn rough feedback on a creator's draft into clear, "
    "polite revision notes. Use the brief and the seller's own feedback only; each note "
    "is one concrete change the creator can make (what, where in the video if the "
    "feedback says so, why), at most 8 notes, in the language of the feedback (Bangla, "
    "Banglish or English). Never add demands the seller did not make, never include "
    "phone numbers, payment numbers, emails or links. " + DATA_RULE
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


class ScriptLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_s: int = Field(ge=0, le=90)
    end_s: int = Field(ge=1, le=90)
    text: str = Field(min_length=2, max_length=300)


class ScriptV1(BaseModel):
    """A timed script; the creator edits it and reads it in their own voice."""

    model_config = ConfigDict(extra="forbid")

    duration_s: Literal[30, 60, 90]
    hook: str = Field(min_length=3, max_length=200)
    lines: list[ScriptLine] = Field(min_length=2, max_length=20)
    cta_bn: str = Field(min_length=3, max_length=200)
    disclosure_bn: str = Field(min_length=3, max_length=200)

    @model_validator(mode="after")
    def _timed(self) -> ScriptV1:
        last = 0
        for line in self.lines:
            if line.start_s < last or line.end_s <= line.start_s or line.end_s > self.duration_s:
                raise ValueError("lines run in order, without overlap, inside the length")
            last = line.end_s
        return self


class ReviewNotesV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notes: list[str] = Field(min_length=1, max_length=8)
    summary: str = Field(min_length=5, max_length=300)

    @field_validator("notes")
    @classmethod
    def _notes(cls, value: list[str]) -> list[str]:
        return _lines(value, low=5, high=300)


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

    async def script_draft(
        self,
        tenant_id: uuid.UUID,
        *,
        brief: Mapping[str, Any],
        hire: Mapping[str, Any],
        duration_s: int,
        notes: str,
    ) -> ScriptV1 | None:
        """A creator's script for one hire (masked: no contacts in what they will say)."""
        data = {
            "brief": dict(brief),
            "hire": dict(hire),
            "duration_s": duration_s,
            "creator_notes": notes,
        }
        user = wrap_data(json.dumps(data, ensure_ascii=False, default=str))
        answer = await self._call(tenant_id, _SCRIPT, _SCRIPT_SYSTEM, user, ScriptV1)
        if answer is None or answer.duration_s != duration_s:
            return None
        return answer.model_copy(
            update={
                "hook": mask_contacts(answer.hook).text,
                "lines": [
                    line.model_copy(update={"text": mask_contacts(line.text).text})
                    for line in answer.lines
                ],
                "cta_bn": mask_contacts(answer.cta_bn).text,
            }
        )

    async def review_notes(
        self,
        tenant_id: uuid.UUID,
        *,
        brief: Mapping[str, Any],
        draft: Mapping[str, Any],
        feedback: str,
    ) -> ReviewNotesV1 | None:
        """The seller's rough feedback as clear revision notes (masked like chat)."""
        data = {"brief": dict(brief), "draft": dict(draft), "seller_feedback": feedback}
        user = wrap_data(json.dumps(data, ensure_ascii=False, default=str))
        answer = await self._call(tenant_id, _REVIEW, _REVIEW_SYSTEM, user, ReviewNotesV1)
        if answer is None:
            return None
        return ReviewNotesV1.model_construct(
            notes=[mask_contacts(n).text for n in answer.notes],
            summary=mask_contacts(answer.summary).text,
        )
