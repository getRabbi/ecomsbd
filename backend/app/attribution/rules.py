"""``rules.decide`` v1: which contract an order counts for (V5 spec §3.4, decision M4).

Pure and versioned (``RULE_VERSION`` is stored on every attribution):

1. Any ``CODE`` wins. Several codes: the one typed in a field (the composer's
   "Creator code", the draft review, the landing form) beats the chat text;
   among text codes, the first in text order.
2. Else a ``LANDING`` / ``REF_LINK`` token whose click is inside the
   contract's attribution window (the latest such click).
3. Else ``SELLER_TAG``.
4. Else nothing. A ``CLAIM`` is only ever decided for an order with no
   attribution (``AttributionService.decide_claim``), never here.

Eligibility (the contract was ACTIVE at click / order time, the order is the
listing seller's, the code is this seller's) is checked before a candidate
reaches this function: this one only orders them.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.attribution.models import AttributionMethod

__all__ = ["CLICK_SKEW", "RULE_VERSION", "Candidate", "Decision", "decide"]

RULE_VERSION = 1
#: A click stamped a moment after the order (clock skew) still counts.
CLICK_SKEW = timedelta(minutes=5)

#: Where a code was found. FIELD beats TEXT.
FIELD = "FIELD"
TEXT = "TEXT"


@dataclass(frozen=True, slots=True)
class Candidate:
    method: AttributionMethod
    contract_id: uuid.UUID
    #: ``FIELD`` or ``TEXT`` for a code; free for the others.
    origin: str = FIELD
    #: Position of a text code in the chat (lower = earlier).
    position: int = 0
    #: When the shopper clicked (LANDING / REF_LINK).
    clicked_at: datetime | None = None
    window_days: int = 7
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Decision:
    candidate: Candidate
    rule_version: int = RULE_VERSION

    @property
    def method(self) -> AttributionMethod:
        return self.candidate.method

    @property
    def contract_id(self) -> uuid.UUID:
        return self.candidate.contract_id


def decide(candidates: list[Candidate], *, order_at: datetime) -> Decision | None:
    codes = [c for c in candidates if c.method == AttributionMethod.CODE]
    if codes:
        fields = [c for c in codes if c.origin == FIELD]
        if fields:
            return Decision(fields[0])
        return Decision(min(codes, key=lambda c: c.position))
    tokens = [
        c
        for c in candidates
        if c.method in (AttributionMethod.LANDING, AttributionMethod.REF_LINK)
        and c.clicked_at is not None
        and order_at - timedelta(days=c.window_days) <= c.clicked_at <= order_at + CLICK_SKEW
    ]
    if tokens:
        return Decision(max(tokens, key=lambda c: c.clicked_at or order_at))
    tags = [c for c in candidates if c.method == AttributionMethod.SELLER_TAG]
    if tags:
        return Decision(tags[-1])
    return None
