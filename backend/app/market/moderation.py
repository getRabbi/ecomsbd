"""Listing moderation (WP-M1.2).

Deterministic rules first: a prohibited category, or a prohibited keyword (bn /
en / Banglish, whole words) anywhere in the listing's words, holds it for
review. With ``market_ai_copilot_enabled`` the model is also asked; a REVIEW
answer holds it too. The model can only hold a listing back, never publish one
the rules held (ML never decides alone, locked decision M8). A person in the
admin queue approves or rejects with a reason.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.market.ai import MarketAi
from app.market.models import MarketListing, ModerationState
from app.market.taxonomy import get_taxonomy

__all__ = ["ModerationResult", "listing_text", "moderate"]


@dataclass(frozen=True, slots=True)
class ModerationResult:
    state: ModerationState
    reason: str | None


def listing_text(listing: MarketListing) -> str:
    return "\n".join(
        part
        for part in (
            listing.title_en,
            listing.title_bn,
            listing.description_en,
            listing.description_bn,
            " ".join(listing.tags or []),
        )
        if part
    )


async def moderate(
    listing: MarketListing, *, tenant_id: uuid.UUID, ai: MarketAi | None
) -> ModerationResult:
    taxonomy = get_taxonomy()
    category = taxonomy.get(listing.category)
    if category is None:
        return ModerationResult(ModerationState.FLAGGED, "category:unknown")
    if category.prohibited:
        return ModerationResult(ModerationState.FLAGGED, f"category:{category.slug}")
    text = listing_text(listing)
    hits = taxonomy.prohibited_hits(text)
    if hits:
        return ModerationResult(ModerationState.FLAGGED, "keywords:" + ",".join(hits[:5]))
    if ai is not None:
        verdict = await ai.moderation(tenant_id, text=text)
        if verdict is not None and verdict.verdict == "REVIEW":
            return ModerationResult(ModerationState.FLAGGED, f"assist:{verdict.reason[:120]}")
    return ModerationResult(ModerationState.PASSED, None)
