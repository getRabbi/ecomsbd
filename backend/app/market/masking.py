"""Contact masking in deal chat before a contract (V5 spec §3.14, decision M15).

Until an ACTIVE contract exists between a seller and a creator, a message's
phone numbers (Bangla or ASCII digits, any spacing, ``+88``), long account-style
numbers (bKash/Nagad/bank), emails and ``wa.me`` / ``m.me`` / ``t.me`` /
``facebook.com/messages`` links are replaced by ``••••`` **on write**. The
original text is never stored. Pure functions, no I/O.

Detection runs on a copy whose Bangla digits are mapped to ASCII one character
for one character, so every match position is also a position in the original.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["MASK", "NOTICE_BN", "NOTICE_EN", "MaskResult", "mask_contacts", "masked_note"]

MASK = "••••"
NOTICE_BN = "ডিল শুরু হওয়ার পর নম্বর শেয়ার করা যাবে — এতে আপনার পেমেন্ট সুরক্ষিত থাকে"
NOTICE_EN = "Numbers can be shared once the deal starts — this keeps your payment protected"

_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
#: What people put between digits to dodge a filter: spaces, dashes, dots, brackets.
_SEP = r"[\s\-.()/_]*"

#: A BD mobile number: optional +88 / 88, optional 0, then 1[3-9] and 8 digits.
_PHONE = re.compile(
    rf"(?<!\d)(?:\+{_SEP})?(?:8{_SEP}8{_SEP})?(?:0{_SEP})?1{_SEP}[3-9](?:{_SEP}\d){{8}}(?!\d)"
)
#: Any other run of 10 or more digits (wallet, bank or card numbers).
_LONG_NUMBER = re.compile(rf"(?<!\d)\d(?:{_SEP}\d){{9,}}(?!\d)")
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
_CHAT_LINK = re.compile(
    r"(?:https?://)?(?:www\.)?"
    r"(?:wa\.me|wa\.link|m\.me|t\.me|telegram\.me|api\.whatsapp\.com|chat\.whatsapp\.com"
    r"|(?:[a-z]+\.)?facebook\.com/messages|messenger\.com)"
    r"(?:/[^\s]*)?",
    re.IGNORECASE,
)
_PATTERNS = (_CHAT_LINK, _EMAIL, _PHONE, _LONG_NUMBER)


@dataclass(frozen=True, slots=True)
class MaskResult:
    text: str
    masked: bool


def _spans(normalized: str) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    for pattern in _PATTERNS:
        found.extend(match.span() for match in pattern.finditer(normalized))
    found.sort()
    merged: list[tuple[int, int]] = []
    for start, end in found:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def mask_contacts(text: str) -> MaskResult:
    """``text`` with every contact detail replaced by :data:`MASK`."""
    normalized = text.translate(_DIGITS)
    spans = _spans(normalized)
    if not spans:
        return MaskResult(text, False)
    parts: list[str] = []
    cursor = 0
    for start, end in spans:
        # Keep the whitespace a match swallowed at its edges.
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        parts.append(text[cursor:start])
        parts.append(MASK)
        cursor = end
    parts.append(text[cursor:])
    return MaskResult("".join(parts), True)


def masked_note(raw: str | None, limit: int) -> str | None:
    """A note one side writes to the other before a deal: one line, contacts masked.

    Used on write, and again on read for rows from before notes were masked."""
    text = mask_contacts(" ".join((raw or "").split())).text
    return text[:limit] or None
