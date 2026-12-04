"""Promo-code detection in text (V5 spec §3.4 ``CODE``). Pure functions.

Deterministic and bounded: the text is normalised (Bangla digits → ASCII,
upper case), split into words of letters and digits, and every single word and
every pair of neighbouring words joined by a space or a dash ("RIMA 10",
"rima-10") is looked up **exactly** in the shop's own set of active codes. No
fuzzy matching, no guessing, no model: a code that is not one of this shop's
active codes is never found, whatever the customer wrote.
"""

from __future__ import annotations

import re

__all__ = ["detect_codes", "normalize_code"]

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_WORD = re.compile(r"[A-Z0-9]+")
#: Only a space or a dash may join two halves of one code.
_JOINER = re.compile(r"^[ \-]$")


def normalize_code(raw: str) -> str:
    """Upper case, Bangla digits to ASCII, no spaces, dashes, dots or underscores."""
    return re.sub(r"[\s\-_.]", "", raw.translate(_BN_DIGITS).upper())


def detect_codes(text: str | None, codes: set[str] | frozenset[str]) -> list[tuple[str, int]]:
    """``(code, position)`` of each of ``codes`` found in ``text``, in text order, once each."""
    if not text or not codes:
        return []
    upper = text.translate(_BN_DIGITS).upper()
    words = [(match.group(), match.start(), match.end()) for match in _WORD.finditer(upper)]
    found: dict[str, int] = {}
    for index, (word, start, end) in enumerate(words):
        if word in codes and word not in found:
            found[word] = start
        if index + 1 < len(words):
            following, next_start, _ = words[index + 1]
            if _JOINER.match(upper[end:next_start]):
                joined = word + following
                if joined in codes and joined not in found:
                    found[joined] = start
    return sorted(found.items(), key=lambda item: item[1])
