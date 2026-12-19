"""Coupon codes: how they are written, read back and made."""

from __future__ import annotations

import re
import secrets

from app.common.phone import normalize_digits

__all__ = ["ALPHABET", "fold", "normalise", "random_code"]

#: No 0/O, 1/I/L: read aloud or typed from a screenshot without mistakes.
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_SEPARATORS = re.compile(r"[\s\-]+")
_SHAPE = re.compile(r"^[A-Z0-9]{5,12}$")
#: An admin may still write a shared code like EID10: look-alikes compare as equal.
_LOOKALIKES = str.maketrans({"O": "0", "I": "1", "L": "1"})


def fold(raw: str | None) -> str:
    """Upper case, Bangla digits to ASCII, spaces and dashes dropped, look-alikes folded."""
    text = _SEPARATORS.sub("", normalize_digits(raw or "")).upper()
    return text.translate(_LOOKALIKES)


def normalise(raw: str | None) -> str | None:
    """The form codes are compared in, or ``None`` when it cannot be a code."""
    text = fold(raw)
    return text if _SHAPE.match(text) else None


def random_code(prefix: str = "", length: int = 8) -> str:
    """``prefix`` and random letters, ``length`` in all but never fewer than 6 random."""
    size = max(6, length - len(prefix))
    return prefix + "".join(secrets.choice(ALPHABET) for _ in range(size))
