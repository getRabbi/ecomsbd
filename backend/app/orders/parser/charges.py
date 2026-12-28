"""Money phrases that are not the COD: delivery charges and unit prices (QA-13).

"2 x Jamdani Saree @ 2500 each" and "Delivery charge 100" both hold an amount,
and neither is what the courier collects. They are recognised by their own
words, before the lines are read as names, items and totals, so a delivery
charge can never become a product and a price for one piece can never become
the total. Input here already has English digits (``normalize_digits``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.common.money import paisa_from_taka

__all__ = [
    "Delivery",
    "UnitPrice",
    "is_delivery_name",
    "money_spans",
    "strip_adjustments",
    "take_delivery",
    "take_unit_price",
]

_CURRENCY = r"(?:৳|/-|/=|tk\b\.?|taka\b|bdt\b|টাকা)"


def _money(name: str) -> str:
    """One amount with an optional marker on either side; the digits are group ``name``.

    The groups are counted and never tried again shorter, so a long row of
    "100,100,100" costs one look and not minutes.
    """
    return (
        rf"(?:(?:৳|tk\.?|taka|bdt)\s*)?(?P<{name}>\d{{1,3}}(?:,\d{{2,3}}){{1,4}}+|\d{{1,7}})(?:\.00?)?"
        rf"(?![,.]{{0,3}}\d)\s*{_CURRENCY}?"
    )


#: "য়" arrives precomposed or as letter + nukta; both spellings are listed.
_DELIVERY = (
    r"(?:home\s*)?(?:delivery|delevery|delivary|dalivery|shipping|shipment|courier"
    r"|ডেলিভারি|ডেলিভারী|ডেলিভেরি|শিপিং|কুরিয়ার|কুরিয়ার)"
)
_CHARGE = r"(?:charges?|fees?|costs?|চার্জ|চার্য|খরচ|ফি)"
_IS = r"\s*(?:[:=\-–—]|is\b|হলো|হচ্ছে)?\s*"
#: "Cash on delivery" says how the customer pays, never what delivery costs.
_COD_PHRASE_RE = re.compile(r"(?i)\bcash\s*on\s*delivery\b|ক্যাশ\s*অন\s*(?:ডেলিভারি|ডেলিভারী)")
_FREE = r"(?:free|ফ্রি|ফ্রী)"
_FREE_RE = re.compile(
    rf"(?i)(?:\b|(?<=\s)|^)(?:{_FREE}\s*{_DELIVERY}(?:\s*{_CHARGE})?"
    rf"|{_DELIVERY}(?:\s*{_CHARGE})?{_IS}{_FREE})"
)
#: What makes a delivery word about the parcel, not its price.
_NOT_PRICE = r"(?:address|date|time|man|boy|ঠিকানা|তারিখ|সময়|সময়)"
_INCLUDED_RE = re.compile(
    rf"(?i)[(\[]?\s*(?:"
    rf"(?:including|inclusive\s+of|included|includes|include|incl\.?|with)\s+(?:the\s+)?"
    rf"{_DELIVERY}(?!\s*{_NOT_PRICE})(?P<c1>\s*{_CHARGE})?(?:{_IS}{_money('m1')})?"
    rf"|{_DELIVERY}(?P<c2>\s*{_CHARGE})?(?:{_IS}{_money('m2')})?\s*"
    rf"(?:is\s+)?(?:already\s+)?(?:included|inclusive|including|include|সহ|সহকারে|shoho|soho)"
    rf")\s*[)\]]?"
)
_CHARGE_RE = re.compile(rf"(?i){_DELIVERY}\s*{_CHARGE}{_IS}{_money('m')}\s*(?:extra|alada|আলাদা)?")
#: "Delivery 100": the bare word needs the amount to end its part of the line,
#: so "Delivery 10 Mirpur" stays an address.
_BARE_RE = re.compile(
    rf"(?i)(?:^|(?<=[\s,;+&])){_DELIVERY}{_IS}{_money('m')}\s*(?:extra|alada|আলাদা)?\s*(?=$|[,;+&=)])"
)
#: "+ 100 delivery" / "100 tk delivery charge" on its own.
_BEFORE_RE = re.compile(rf"(?i)(?:^|[+&,;])\s*{_money('m')}\s*{_DELIVERY}(?:\s*{_CHARGE})?")
_MENTION_RE = re.compile(rf"(?i){_DELIVERY}\s*{_CHARGE}")
_PLACE_RE = re.compile(rf"(?i){_NOT_PRICE}")

#: ৳20 is the parser's floor for money ("delivery 2 din" is two days).
_MIN_PAISA = 2_000
_MAX_PAISA = 100_000_000
_MAX_DELIVERY_PAISA = 200_000


@dataclass(slots=True)
class Delivery:
    """What the message says about delivery: a charge, "free", "included" or nothing."""

    fee_paisa: int | None = None
    included: bool = False
    #: Two different charges, or a charge with no single amount.
    unclear: bool = False

    @property
    def stated(self) -> bool:
        return self.fee_paisa is not None or self.included


def _paisa(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        return paisa_from_taka(raw.replace(",", ""))
    except (ValueError, TypeError):
        return None


def _cut(line: str, match: re.Match[str], keep: str = "") -> str:
    return f"{line[: match.start()]} {keep} {line[match.end() :]}"


def _tidy(line: str) -> str:
    return re.sub(r"\s{2,}", " ", line).strip(" ,;|+&-–—=")


def is_delivery_name(name: str) -> bool:
    """Whether an item's name is only a delivery charge ("Delivery charge")."""
    left = re.sub(rf"(?i){_DELIVERY}|{_CHARGE}|{_FREE}|[\W\d_]+", "", name)
    return bool(re.search(rf"(?i){_DELIVERY}", name)) and not left


def take_delivery(line: str, found: Delivery) -> str:
    """``line`` without what it says about delivery, which goes into ``found``."""
    line = _COD_PHRASE_RE.sub("COD", line)

    def fee(value: int | None) -> None:
        if value is None:
            return
        if found.fee_paisa is not None and found.fee_paisa != value:
            found.fee_paisa, found.unclear = None, True
        elif not found.unclear:
            found.fee_paisa = value

    free = _FREE_RE.search(line)
    if free is not None:
        fee(0)
        return _tidy(_cut(line, free))
    included = _INCLUDED_RE.search(line)
    if included is not None:
        found.included = True
        amount = included.group("m1") or included.group("m2")
        rest = _cut(line, included)
        # "5100 including delivery charge 100" names the part; "Total with
        # delivery 5100" names the whole, so that amount stays on the line.
        named = included.group("c1") or included.group("c2")
        if amount is not None and named and money_spans(rest):
            fee(_paisa(amount))
            return _tidy(rest)
        return _tidy(_cut(line, included, amount or ""))
    for pattern in (_CHARGE_RE, _BARE_RE, _BEFORE_RE):
        match = pattern.search(line)
        value = _paisa(match.group("m")) if match is not None else None
        if match is None or value is None or not _MIN_PAISA <= value <= _MAX_DELIVERY_PAISA:
            continue
        fee(value)
        return _tidy(_cut(line, match, "+" if match.group().lstrip().startswith("+") else ""))
    if _MENTION_RE.search(line) and not _PLACE_RE.search(line):
        # "Delivery charge outside Dhaka 120, inside 60": a price list or a
        # question. Never a product and never the COD.
        found.unclear = True
        return ""
    return line


# ---------------------------------------------------------------- unit price --

_EACH = (
    r"(?:each|per\s*(?:pcs?|pieces?|unit)|/\s*(?:pcs?|pieces?|unit)|a\s+piece|kore|করে"
    r"|প্রতিটি|প্রতিটা|প্রতি\s*(?:পিস|টা|টি)|(?:এক|১|1)\s*(?:পিস|টা|টি)(?:র|এর)?\s*দাম)"
)
_UNIT_RES = (
    # "@ 2500", "@ 2500 each", "@2500/pc"
    re.compile(rf"(?i)@\s*{_money('m')}\s*{_EACH}?"),
    # "2500 each", "২৫০০ টাকা করে"
    re.compile(rf"(?i)(?<![\d,.])(?<![a-z]){_money('m')}\s*{_EACH}(?![a-z])"),
    # "each 2500", "প্রতি পিস ২৫০০"
    re.compile(rf"(?i)(?:^|(?<=\s)){_EACH}{_IS}{_money('m')}"),
)
#: "2 x 2500" / "2500 x 2" with no words between: pieces times price.
_TIMES_PRICE_RE = re.compile(rf"(?i)(?<![\w.,])(?P<q>\d{{1,2}})\s*[x×*]\s*{_money('m')}(?![\w])")
_PRICE_TIMES_RE = re.compile(rf"(?i)(?<![\w.,]){_money('m')}\s*[x×*]\s*(?P<q>\d{{1,2}})(?![\w])")


@dataclass(slots=True)
class UnitPrice:
    paisa: int
    #: The count written into the same phrase ("2 x 2500"), if any.
    quantity: int | None = None


def take_unit_price(line: str) -> tuple[str, UnitPrice | None]:
    """``line`` without its price for one piece, and that price.

    Only a price *said* to be for one piece counts: "2 pcs 2450" could be the
    price of one or of both, so it is left where it is.
    """
    for pattern in _UNIT_RES:
        match = pattern.search(line)
        value = _paisa(match.group("m")) if match is not None else None
        if match is not None and value is not None and _MIN_PAISA <= value <= _MAX_PAISA:
            return _tidy(_cut(line, match)), UnitPrice(value)
    for pattern in (_TIMES_PRICE_RE, _PRICE_TIMES_RE):
        match = pattern.search(line)
        if match is None:
            continue
        value, quantity = _paisa(match.group("m")), int(match.group("q"))
        # Under ৳100 beside another number is a dimension ("5 x 7", "90 x 90").
        if value is not None and 10_000 <= value <= _MAX_PAISA and 1 <= quantity <= 20:
            return _tidy(_cut(line, match)), UnitPrice(value, quantity)
    return line, None


# -------------------------------------------------------------------- amounts --

#: "500 ml", "20 inch": how much of something, never how much money.
_MEASURED = (
    r"(?:ml|gms?|grams?|g|kgs?|ltr|litres?|liters?|inch(?:es)?|cm|mm|ft|feet|gb|tb|mb|watts?"
    r"|mah|gsm|yards?|goj|মিলি|গ্রাম|কেজি|লিটার|ইঞ্চি|গজ|মিটার)"
)
_AMOUNT_IN_NAME_RE = re.compile(
    r"(?i)(?<![\w.])(?:৳|tk\.?|taka|bdt)?\s*"
    r"(?P<m>\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d{2,7}(?:\.\d{1,2})?)"
    rf"(?![\d.]*\d)(?!\s*{_MEASURED}(?![a-z]))(?![a-z](?!k\b|aka\b|dt\b))\s*{_CURRENCY}?"
)


def money_spans(text: str) -> list[tuple[int, int, int]]:
    """``(start, end, paisa)`` for every amount in a line that can be money.

    A number inside a word ("A52"), a measure ("500 ml") or one under ৳20
    ("iPhone 15 cover") belongs to the product's name and is not returned.
    """
    spans: list[tuple[int, int, int]] = []
    for match in _AMOUNT_IN_NAME_RE.finditer(text):
        value = _paisa(match.group("m"))
        if value is not None and _MIN_PAISA <= value <= _MAX_PAISA:
            spans.append((match.start(), match.end(), value))
    return spans


#: Money already paid or taken off. Never an item and never the COD.
_ADJUST_RE = re.compile(
    r"(?i)(?:^|(?<=[\s,;+&\-]))(?:advance(?:d)?(?:\s*(?:paid|payment))?|discount|less|ogrim"
    r"|অগ্রিম|এডভান্স|অ্যাডভান্স|ডিসকাউন্ট|ছাড়|ছাড়)"
    rf"{_IS}{_money('m')}"
)


def strip_adjustments(line: str) -> tuple[str, bool]:
    """``line`` without an advance or a discount, and whether it named one."""
    match = _ADJUST_RE.search(line)
    if match is None:
        return line, False
    return _tidy(_cut(line, match)), True
