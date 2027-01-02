"""What a message says was paid already, is still due, or was taken off (audit P0-03).

"Total: 1200 / Paid: 200 / Balance: 1000" holds one total and two payment lines. They are
read by their own words, in English, Bangla and Banglish, before the lines are read as
names and items, so "Paid" can never become a product and ৳1,200 can never be collected
from a customer who has ৳1,000 left to pay. Input here already has English digits.

A label takes the amount beside it: the one after it ("paid 200"), or the one before it
when the line is written that way round ("200 paid, 1000 due"). Between the two only words
that say nothing else may stand, so "New Balance 574 3500 tk" stays a shoe.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from app.common.money import paisa_from_taka

__all__ = ["Payments", "is_payment_name", "names_payment", "take_payments"]


def _bn(pattern: str) -> str:
    """Both spellings of the letters NFC takes apart (one sign, or letter and dot)."""
    out = unicodedata.normalize("NFC", pattern)
    for base, whole in (
        ("\N{BENGALI LETTER YA}", "\N{BENGALI LETTER YYA}"),
        ("\N{BENGALI LETTER DDA}", "\N{BENGALI LETTER RRA}"),
    ):
        out = out.replace(
            f"{base}\N{BENGALI SIGN NUKTA}", f"(?:{whole}|{base}\N{BENGALI SIGN NUKTA})"
        )
    return out


_BENGALI = "\N{BENGALI SIGN CANDRABINDU}-\N{BENGALI LETTER RA WITH LOWER DIAGONAL}"
#: A word starts and ends here. Digits may touch it: "200paid", "advance200".
_FROM = rf"(?<![^\W\d_])(?<![{_BENGALI}])"
_TO = rf"(?![^\W\d_])(?![{_BENGALI}])"

#: "I gave / sent it": a payment that happened, never one that is promised.
_GAVE = (
    r"(?:di(?:y|e)e?ch?h?[iy]|diyes[iy]|dis[iy]|dich[iy]|disilam|dilam|dieci|send|sent|given"
    r"|patha(?:y|i)e?ch?h?i|pathaisi|pathalam|pathiyech?h?i|pathiyesi"
    r"|দিয়েছি|দিয়েছি|দিছি|দিসি|দিলাম|পাঠিয়েছি|পাঠাইছি|পাঠালাম|পাঠিয়ে দিয়েছি)"
)
_DID = (
    r"(?:done|received|complete[d]?|successful|confirmed|korech?h?i|koresi|ko?r(?:ch?h?|s)i|korlam"
    r"|hoyech?h?e|hoise|hoyese|hoye\s+gech?h?e|করেছি|করছি|করলাম|করা হয়েছে|হয়েছে|হইছে|হয়ে গেছে|পেয়েছি)"
)
_METHOD = r"(?:b-?kash|bikash|nagad|nogod|rocket|upay|bank|card|বিকাশ|নগদ|রকেট|উপায়|ব্যাংক|ব্যাঙ্ক|কার্ড)"
_PAID = (
    r"(?:already\s+paid|pre-?\s?paid|paid|advanced?|adv|deposit(?:ed)?"
    r"|booking\s+(?:money|amount|payment)|[oa]?grim|ogreem|porishodh|porisodh|joma\s+"
    + _GAVE
    + r"|paid\s+up"
    r"|অগ্রিম|অগ্রীম|এডভান্স|অ্যাডভান্স|এ্যাডভান্স|আডভান্স|এডভ্যান্স|অ্যাডভ্যান্স"
    r"|পেইড|পরিশোধিত|পরিশোধ|বুকিং\s+মানি|জমা)"
)
_DUE = (
    r"(?:balance|remaining|remainder|remains?|outstanding|dues?|unpaid\s+amount|rest|b[ao]a?k[iy]"
    r"|bokeya|bokea|বাকি|বাকী|বকেয়া|ব্যালেন্স|ব্যালান্স|ডিউ|অবশিষ্ট)"
)
_OFF = r"(?:discount(?:ed)?|less|ডিসকাউন্ট|ছাড়)"
_TOTAL = (
    r"(?:(?:grand|sub|net)\s*-?\s*total|total|cod|price|bill|collect(?:able)?"
    r"|(?:total|net|amount)\s+payable|(?:sh?orbo)?mot|dam|সর্বমোট|মোট|টোটাল|দাম|মূল্য|বিল)"
)
_ALL = r"(?:fully|full|purota|puro(?:puri)?|whole|সম্পূর্ণ|সম্পুর্ণ|পুরোটা|পুরো|পুরাটা|সব)"
_MONEY_WORD = r"(?:taka|tk|payment|amount|money|টাকা|পেমেন্ট)"
_NONE = r"(?:nai|nei|nil|none|zero|no|নাই|নেই)"

#: In the order they are tried at one place: the longer phrase first.
_WORD_RE = re.compile(
    _bn(
        rf"(?i){_FROM}(?:"
        rf"(?P<nodue>no\s+(?:due|balance|baki)s?|(?:{_DUE})\s*[:=-]?\s*{_NONE})"
        rf"|(?P<nopaid>un-?paid(?!\s+amount)|not\s+(?:yet\s+)?paid|no\s+(?:advance|payment)"
        rf"|{_PAID}\s*[:=-]?\s*{_NONE})"
        rf"|(?P<full>{_ALL}\s+(?:{_MONEY_WORD}\s+)?(?:{_METHOD}\s*(?:e|te|এ|তে)?\s+)?"
        rf"(?:{_PAID}|{_GAVE}|payment\s+{_DID}|পেমেন্ট\s+{_DID})|paid\s+in\s+full)"
        rf"|(?P<paid>{_PAID})|(?P<due>{_DUE})|(?P<off>{_OFF})|(?P<total>{_TOTAL})"
        rf"|(?P<payment>payments?|পেমেন্ট)|(?P<gave>{_GAVE}))(?:টা|টুকু)?{_TO}"
    )
)
#: Ordinary words too: they count only where nothing else was said before them in the
#: line ("Arm rest 500", "New Balance 3500").
_WEAK_RE = re.compile(r"(?i)(?:balance|rest|less|deposit(?:ed)?|remains?)")

#: A count or a share, not money: "বাকি ২ টা", "50% advance", "2 din".
_NOT_MONEY = (
    r"(?!\s*(?:%|(?:ta|ti|pcs?|pieces?|percent|days?|din|টা|টি|পিস|জন|দিন|পার্সেন্ট)"
    + _TO
    + r"))(?!/\d)"
)
_MONEY_RE = re.compile(
    _bn(
        r"(?i)(?<![\d.,])(?P<before>(?:৳|tk\.?|taka|bdt)\s*)?"
        r"(?P<m>\d{1,3}(?:,\d{2,3}){1,4}+|\d{1,7})(?P<part>\.\d{1,2})?(?![,.]{0,3}\d)"
        + _NOT_MONEY
        + r"(?P<k>k(?![a-z]))?(?P<after>\s*(?:৳|/-|/=|tk\b\.?|taka\b|bdt\b|টাকা))?"
        r"(?![^\W\d_])"
    )
)
#: "1200 - 200 advance = 1000": what is left, written as a sum.
_RESULT_RE = re.compile(
    r"=\s*(?=(?:৳|tk\.?|taka|bdt)?\s*\d[\d,.]*\s*(?:৳|/-|tk\.?|taka|bdt|টাকা)?\s*$)"
)
_TRX_RE = re.compile(
    _bn(
        rf"(?i){_FROM}(?:trx|txn|transaction|ট্রানজেকশন|ট্রান্সজেকশন)\s*(?:id|no|number|আইডি)?\s*[:#=-]?\s*"
        r"(?=[a-z\d]*\d)[a-z\d]{6,20}(?![a-z\d])"
    )
)
#: Separators between things said one after another, never the comma inside "1,200".
_PIECE_RE = re.compile(r"\s*(?:(?<!\d),|,(?!\d)|[;|।])\s*")
_LETTERS_RE = re.compile(rf"(?:[^\W\d_]|[{_BENGALI}])+")

#: Words that may stand beside a payment without saying anything else.
_GLUE = frozenset(
    unicodedata.normalize("NFC", word)
    for word in [
        "is",
        "was",
        "has",
        "have",
        "been",
        "already",
        "agei",
        "age",
        "diye",
        "cost",
        "value",
        "amount",
        "money",
        "taka",
        "tk",
        "bdt",
        "by",
        "in",
        "via",
        "through",
        "with",
        "on",
        "to",
        "of",
        "for",
        "from",
        "the",
        "be",
        "will",
        "now",
        "only",
        "matro",
        "cash",
        "delivery",
        "kora",
        "kore",
        "korech",
        "e",
        "te",
        "ta",
        "ar",
        "and",
        "me",
        "ami",
        "amar",
        "apnake",
        "apu",
        "apa",
        "bhai",
        "vai",
        "bhaiya",
        "sir",
        "dibo",
        "dite",
        "debo",
        "hobe",
        "korte",
        "still",
        "left",
        "adjusted",
        "ache",
        "achhe",
        "ase",
        "theke",
        "pay",
        "payable",
        "payment",
        "payments",
        "method",
        "system",
        "status",
        "personal",
        "agent",
        "merchant",
        "number",
        "yes",
        "ok",
        "okay",
        "customer",
        "deya",
        "dewa",
        "dea",
        "টাকা",
        "আছে",
        "করা",
        "করে",
        "এ",
        "এর",
        "তে",
        "আর",
        "মাত্র",
        "দিবো",
        "দেব",
        "দেবো",
        "দিব",
        "হবে",
        "দিতে",
        "পেমেন্ট",
        "ক্যাশ",
        "অন",
        "ডেলিভারি",
        "মাধ্যমে",
        "বাবদ",
        "আমি",
        "আমার",
        "ভাই",
        "আপু",
        "আপা",
        "আপনাকে",
        "এখন",
        "হিসেবে",
        "থেকে",
        "কাস্টমার",
        "দেওয়া",
        "দেয়া",
    ]
)
_GLUE_RE = re.compile(_bn(rf"(?i){_FROM}(?:{_METHOD}|{_GAVE}|{_DID}){_TO}"))

_MIN_PLAIN_PAISA = 1_000
_MAX_PAISA = 100_000_000


@dataclass(slots=True)
class Payments:
    """Every amount the message calls paid, due or taken off, once each."""

    paid: list[int] = field(default_factory=list)
    due: list[int] = field(default_factory=list)
    off: list[int] = field(default_factory=list)
    #: "Full paid", "পুরো টাকা দিয়েছি".
    full: bool = False
    #: Something was paid, and the message does not say how much.
    unclear: bool = False

    @property
    def stated(self) -> bool:
        return bool(self.paid or self.due or self.full or self.unclear)

    def _add(self, kind: str, paisa: int) -> None:
        into = {"paid": self.paid, "due": self.due, "off": self.off}[kind]
        if paisa not in into:
            into.append(paisa)


@dataclass(slots=True)
class _Mark:
    kind: str
    start: int
    end: int
    paisa: int = 0
    taken: bool = False


def _only_glue(text: str) -> bool:
    left = _GLUE_RE.sub(" ", text)
    return all(
        unicodedata.normalize("NFC", word).casefold() in _GLUE for word in _LETTERS_RE.findall(left)
    )


def _amount(match: re.Match[str]) -> int | None:
    raw = match.group("m").replace(",", "")
    if len(raw) > 1 and raw.startswith("0"):
        return None  # the beginning of a phone number
    try:
        value = Decimal(raw + (match.group("part") or "")) * (1000 if match.group("k") else 1)
        paisa = paisa_from_taka(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    marked = match.group("before") or match.group("after") or match.group("k")
    if paisa > _MAX_PAISA or (0 < paisa < _MIN_PLAIN_PAISA and not marked):
        return None
    return paisa


def _marks(piece: str) -> list[_Mark]:
    marks: list[_Mark] = []
    for match in _WORD_RE.finditer(piece):
        marks.append(_Mark(match.lastgroup or "", match.start(), match.end()))
    ends = {mark.end for mark in marks}
    for match in _MONEY_RE.finditer(piece):
        start = match.start()
        if start and piece[start - 1].isalpha() and start not in ends:
            continue  # "A52": a model's name
        paisa = _amount(match)
        if paisa is not None:
            marks.append(_Mark("money", start, match.end(), paisa))
    marks.sort(key=lambda mark: mark.start)
    kept: list[_Mark] = []
    for mark in marks:
        before = piece[kept[-1].end if kept else 0 : mark.start]
        if (
            mark.kind in ("paid", "due", "off")
            and _WEAK_RE.fullmatch(piece[mark.start : mark.end])
            and not _only_glue(before)
        ):
            continue
        last = kept[-1] if kept else None
        # "Balance due", "total paid", "paid in advance": one label in several words.
        if (
            last is not None
            and mark.kind in ("paid", "due")
            and last.kind in (mark.kind, "total", "payment", "gave")
            and _only_glue(before)
        ):
            last.kind, last.end = mark.kind, mark.end
            continue
        if (
            last is not None
            # "advance disi 200": still the label of the amount that follows.
            and (last.kind == "paid" if mark.kind == "gave" else mark.kind == "payment")
            and last.kind != "money"
            and _only_glue(before)
        ):
            last.end = mark.end
            continue
        kept.append(mark)
    return kept


def _link(piece: str, marks: list[_Mark]) -> list[tuple[_Mark, _Mark | None]]:
    """Each label with its amount, or ``None``."""
    labels = [i for i, mark in enumerate(marks) if mark.kind in ("paid", "due", "off", "total")]
    found: dict[int, _Mark] = {}

    def claim(index: int, step: int) -> bool:
        other = index + step
        if not 0 <= other < len(marks) or marks[other].kind != "money" or marks[other].taken:
            return False
        low, high = sorted((index, other))
        if not _only_glue(piece[marks[low].end : marks[high].start]):
            return False
        marks[other].taken = True
        found[index] = marks[other]
        return True

    last = next(
        (m.kind for m in reversed(marks) if m.kind in ("money", "paid", "due", "off", "total")), ""
    )
    first = 1 if last == "money" else -1
    for step in (first, -first):
        for index in labels:
            # "Total 1200 paid": nothing stands before the total, so the 1200 is its own.
            if index not in found and step == -1 and first == -1 and marks[index].kind == "total":
                if not claim(index, -1):
                    claim(index, 1)
            elif index not in found:
                claim(index, step)
    return [(marks[i], found.get(i)) for i in labels]


def _take(piece: str, found: Payments) -> list[str]:
    """What is left of one piece after its payment words, as zero or more lines."""
    marks = _marks(piece)
    kinds = {mark.kind for mark in marks}
    if not kinds & {"paid", "due", "off", "full", "nodue", "nopaid", "payment", "gave"}:
        return [piece]
    cuts: list[tuple[int, int]] = []

    def cut(*of: _Mark) -> None:
        cuts.append((min(mark.start for mark in of), max(mark.end for mark in of)))

    result = _RESULT_RE.search(piece)
    money = [mark for mark in marks if mark.kind == "money"]
    if result is not None and len(money) >= 3 and kinds & {"paid", "off"}:
        found._add("due", money[-1].paisa)
        cuts.append((result.start(), money[-1].end))
        marks.remove(money[-1])

    if "due" in kinds:
        # "baki 1000 cod te": how the rest is paid, not a second amount.
        for mark, after in list(zip(marks, [*marks[1:], None], strict=True)):
            word = piece[mark.start : mark.end].casefold()
            if word == "cod" and (after is None or after.kind != "money"):
                marks.remove(mark)
                cut(mark)
    lines: list[str] = []
    bare: list[tuple[int, int]] = []
    linked = _link(piece, marks)
    totals = {id(amount) for label, amount in linked if label.kind == "total" and amount}
    for label, amount in linked:
        if label.kind == "total":
            if amount is not None and amount.start < label.start:
                # "1200 total" reads as a total only the other way round.
                lines.append(
                    f"{piece[label.start : label.end]} {piece[amount.start : amount.end].strip()}"
                )
                cut(amount, label)
        elif amount is not None:
            found._add(label.kind, amount.paisa)
            cut(label, amount)
        elif label.kind == "paid":
            at = marks.index(label)
            beside = marks[at - 1] if at else None
            if beside is not None and id(beside) in totals:
                found.full = True  # "Total 1200 paid"
                cut(label)
            else:
                bare.append((label.start, label.end))
    for index, mark in enumerate(marks):
        if mark.kind == "full":
            # "Full paid 1200" and "1200 full paid" name the same whole.
            found.full = True
            near = [
                m for m in marks[max(index - 1, 0) : index + 2] if m.kind == "money" and not m.taken
            ]
            if (
                near
                and "total" not in kinds
                and _only_glue(piece[min(near[0].end, mark.end) : max(near[0].start, mark.start)])
            ):
                found._add("paid", near[0].paisa)
                cut(mark, near[0])
            else:
                cut(mark)
        elif mark.kind == "nodue":
            found._add("due", 0)
            cut(mark)
        elif mark.kind == "nopaid":
            cut(mark)
        elif mark.kind == "money" and not mark.taken and "?" not in piece:
            # "bKash 200 disi", "200 taka diyechi", "bKash: 200".
            _gave(piece, marks, index, found, cuts)

    left = _without(piece, cuts)
    share = re.search(r"\d+\s*%", piece) is not None
    said = re.sub(r"\d+\s*%", " ", _without(piece, [*cuts, *bare]))
    if _only_glue(said) and not any(ch.isdigit() for ch in said):
        # Nothing but the payment was said here. "Paid", "Payment: done": how much?
        if (
            "?" not in piece
            and not cuts
            and (bare or ("payment" in kinds and _DONE_RE.search(piece)))
        ):
            found.unclear = True
        return lines
    if bare and share:
        found.unclear = True  # "Saree 2500, 50% advance"
    return [*lines, left] if cuts else [piece]


_DONE_RE = re.compile(_bn(rf"(?i){_FROM}(?:{_DID}|{_PAID}|{_GAVE}){_TO}"))
_HAS_METHOD_RE = re.compile(_bn(rf"(?i){_FROM}{_METHOD}"))


def _gave(
    piece: str, marks: list[_Mark], index: int, found: Payments, cuts: list[tuple[int, int]]
) -> None:
    """An amount with no label that the customer says they sent."""
    mark = marks[index]
    method = _HAS_METHOD_RE.search(piece) is not None
    marked = not piece[mark.start : mark.end].strip().replace(",", "").replace(".", "").isdigit()
    after = marks[index + 1] if index + 1 < len(marks) else None
    before = marks[index - 1] if index else None
    if (
        after is not None
        and after.kind == "gave"
        and (method or marked)
        and _only_glue(piece[mark.end : after.start])
    ):
        found._add("paid", mark.paisa)
        cuts.append((mark.start, after.end))
        return
    if (
        before is not None
        and before.kind in ("gave", "payment")
        and method
        and _only_glue(piece[before.end : mark.start])
    ):
        found._add("paid", mark.paisa)
        cuts.append((before.start, mark.end))
        return
    rest = piece[: mark.start] + " " + piece[mark.end :]
    if method and len(marks) == 1 and _only_glue(rest):
        found._add("paid", mark.paisa)
        cuts.append((mark.start, mark.end))
    elif before is not None and before.kind == "payment" and _only_glue(rest):
        # "Payment: 1200": paid, or to be paid? Not a product either way.
        found.unclear = True
        cuts.append((before.start, mark.end))


def _without(piece: str, cuts: list[tuple[int, int]]) -> str:
    left = piece
    for start, end in sorted(cuts, reverse=True):
        left = f"{left[:start]} {left[end:]}"
    return re.sub(r"\s{2,}", " ", re.sub(r"[(\[]\s*[)\]]", " ", left)).strip(" ,;|+&-–—=:()[]")


def names_payment(label: str) -> bool:
    """Whether a label ("Customer paid") is about a payment."""
    return any(m.lastgroup in ("paid", "due", "off") for m in _WORD_RE.finditer(label))


def take_payments(line: str, found: Payments) -> list[str]:
    """``line`` without what it says about payments, which goes into ``found``.

    A line that says nothing about them comes back exactly as it was.
    """
    clean = _TRX_RE.sub(" ", line)
    if _WORD_RE.search(clean) is None and _HAS_METHOD_RE.search(clean) is None:
        return [line]
    pieces = [piece for piece in _PIECE_RE.split(clean) if piece.strip()]
    kept = [_take_piece(piece, found) for piece in pieces]
    if all(left == [piece] for piece, left in zip(pieces, kept, strict=True)) and clean == line:
        return [line]
    rest = ", ".join(left[-1] for left in kept if left and left[-1])
    return [*(line for left in kept for line in left[:-1]), *([rest] if rest else [])]


def _take_piece(piece: str, found: Payments) -> list[str]:
    if _HAS_METHOD_RE.search(piece) and not _WORD_RE.search(piece):
        # "bKash: 200"
        marks = _marks(piece)
        cuts: list[tuple[int, int]] = []
        if len(marks) == 1 and "?" not in piece:
            _gave(piece, marks, 0, found, cuts)
        return [] if cuts else [piece]
    return _take(piece, found)


def is_payment_name(name: str) -> bool:
    """Whether an item's name is only a payment or a total ("Paid", "Balance due")."""
    if not any(m.lastgroup for m in _WORD_RE.finditer(name)):
        return False
    return _only_glue(_WORD_RE.sub(" ", name))
