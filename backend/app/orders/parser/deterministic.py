"""Deterministic order parser (Layer 1).

Master spec section 7.1 lists what this must attempt: Bangla digit
normalization, BD phone normalization, lines/colon parsing, likely-name
detection, longest-address candidate, amount/currency extraction, size/colour
patterns and product token matching.

The governing rule is section 7.1's "never auto-book" plus section 96's "never
lose order data". Concretely, that means this parser **would rather return an
empty field than a wrong one**. A blank address the seller fills in costs ten
seconds; a confidently wrong address that gets booked costs a parcel, a delivery
charge and a return charge.

Real input looks like this — no labels, no consistent order, mixed scripts::

    Nusrat
    01712345678
    Mirpur 10
    Black Abaya XL
    2 pcs
    1250

so the parser works line by line, classifying each line by what it contains
rather than by where it sits.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

from app.common.money import paisa_from_taka
from app.common.phone import extract_phones, normalize_digits
from app.orders.parser.base import (
    MAX_PARSE_INPUT_LENGTH,
    FieldConfidence,
    ParsedItem,
    ParsedOrder,
)
from app.orders.parser.charges import (
    Delivery,
    is_delivery_name,
    money_spans,
    take_delivery,
    take_unit_price,
)
from app.orders.parser.districts import find_district, is_district_only
from app.orders.parser.payments import (
    Payments,
    is_payment_name,
    names_payment,
    take_payments,
)

__all__ = [
    "AMOUNT_NOT_WRITTEN",
    "AMOUNT_UNCLEAR",
    "COLOR_EQUIVALENTS",
    "DELIVERY_SEPARATE",
    "DELIVERY_UNCLEAR",
    "MONEY_TAKEN_OFF",
    "PAID_IN_FULL",
    "PAYMENT_CONFLICT",
    "DeterministicOrderParser",
    "literal_item",
]

#: Amount warnings (QA-13): each says why the seller should look at the COD.
AMOUNT_UNCLEAR = "One amount for several pieces — check if it is for one or for all"
DELIVERY_SEPARATE = "Delivery charge is written separately — check that the COD includes it"
DELIVERY_UNCLEAR = "Delivery charge is not clear — check it"
AMOUNT_NOT_WRITTEN = "No total is written — the amount is the prices added up, check it"
MONEY_TAKEN_OFF = "An advance or a discount is mentioned — check the COD"
PAYMENT_CONFLICT = "The amounts for total, paid and due do not add up — check the COD"
PAID_IN_FULL = "The message says all of it is paid — check that nothing is left to collect"

# --------------------------------------------------------------------------- #
# Vocabulary
# --------------------------------------------------------------------------- #

#: Field labels sellers actually type, in Bangla and Banglish. A labelled line
#: is the strongest signal available, so these are checked first.
_LABELS: dict[str, tuple[str, ...]] = {
    "name": ("name", "নাম", "customer", "কাস্টমার", "ক্রেতা"),
    "phone": ("phone", "mobile", "number", "মোবাইল", "নাম্বার", "নম্বর", "ফোন", "contact"),
    "address": ("address", "ঠিকানা", "location", "এড্রেস", "ঠিকান"),
    "amount": ("amount", "total", "price", "cod", "taka", "tk", "দাম", "টাকা", "মোট", "মূল্য"),
    "product": ("product", "item", "order", "পণ্য", "প্রোডাক্ট", "আইটেম"),
    "note": ("note", "remark", "নোট", "মন্তব্য"),
    "quantity": ("qty", "quantity", "pcs", "piece", "পিস", "পরিমাণ"),
}

#: Labels typed in Latin letters. Matched as whole words only: "mot" is also how
#: "Motijheel" and "motor" begin.
_BANGLISH_LABELS: dict[str, str] = {
    "mot": "amount",
    "mot taka": "amount",
    "shorbomot": "amount",
    "sorbomot": "amount",
    "dam": "amount",
    "ponno": "product",
    "nam": "name",
    "thikana": "address",
}

#: Words that indicate a line is describing where to deliver.
_ADDRESS_HINTS = (
    "road",
    "rd",
    "house",
    "flat",
    "block",
    "sector",
    "lane",
    "village",
    "po",
    "thana",
    "upazila",
    "district",
    "dhaka",
    "chittagong",
    "chattogram",
    "sylhet",
    "khulna",
    "rajshahi",
    "barisal",
    "rangpur",
    "mymensingh",
    "mirpur",
    "uttara",
    "gulshan",
    "banani",
    "dhanmondi",
    "savar",
    "gazipur",
    "narayanganj",
    "bashundhara",
    "রোড",
    "বাসা",
    "ফ্ল্যাট",
    "ব্লক",
    "সেক্টর",
    "গ্রাম",
    "থানা",
    "জেলা",
    "ঢাকা",
    "মিরপুর",
    "উত্তরা",
    "গুলশান",
    "বনানী",
    "ধানমন্ডি",
    "সাভার",
    "চট্টগ্রাম",
)

#: Hints short enough to hide inside ordinary words ("rd" in "order", "po" in
#: "Polash") only count as whole words.
_SHORT_HINT_RE = re.compile(
    r"(?<![a-z])(?:" + "|".join(re.escape(h) for h in _ADDRESS_HINTS if len(h) <= 3) + r")(?![a-z])"
)
_LONG_HINTS = tuple(h for h in _ADDRESS_HINTS if len(h) > 3)


def _address_hits(lowered: str) -> int:
    """How many address hints a lower-cased line contains."""
    return len(_SHORT_HINT_RE.findall(lowered)) + sum(1 for h in _LONG_HINTS if h in lowered)


#: Clothing sizes, matched as whole tokens so "XL" in "XLARGE BAG" is not a size.
_SIZES = ("xs", "s", "m", "l", "xl", "xxl", "xxxl", "2xl", "3xl", "free size", "freesize")

_COLORS = (
    "black",
    "white",
    "red",
    "blue",
    "green",
    "yellow",
    "pink",
    "purple",
    "orange",
    "brown",
    "grey",
    "gray",
    "navy",
    "maroon",
    "beige",
    "cream",
    "gold",
    "silver",
    "কালো",
    "সাদা",
    "লাল",
    "নীল",
    "সবুজ",
    "হলুদ",
    "গোলাপি",
    "খয়েরি",
    # Banglish, as customers type colours in chat.
    "kalo",
    "sada",
    "lal",
    "nil",
    "sobuj",
    "holud",
    "golapi",
)

#: The English name of each colour word, so a Bangla or Banglish colour can be
#: compared with a catalogue that names its products in English.
COLOR_EQUIVALENTS: dict[str, str] = {
    "কালো": "black",
    "kalo": "black",
    "সাদা": "white",
    "sada": "white",
    "লাল": "red",
    "lal": "red",
    "নীল": "blue",
    "nil": "blue",
    "সবুজ": "green",
    "sobuj": "green",
    "হলুদ": "yellow",
    "holud": "yellow",
    "গোলাপি": "pink",
    "golapi": "pink",
    "খয়েরি": "brown",
    "gray": "grey",
}

#: Counted quantities as customers write them in chat ("XL দুইটা").
_QUANTITY_WORDS: dict[str, int] = {
    "একটা": 1,
    "একটি": 1,
    "একখানা": 1,
    "ekta": 1,
    "akta": 1,
    "দুইটা": 2,
    "দুইটি": 2,
    "দুটো": 2,
    "দুটি": 2,
    "দুইটো": 2,
    "duita": 2,
    "duto": 2,
    "duiti": 2,
    "তিনটা": 3,
    "তিনটি": 3,
    "tinta": 3,
    "tinti": 3,
    "চারটা": 4,
    "চারটি": 4,
    "charta": 4,
    "পাঁচটা": 5,
    "পাঁচটি": 5,
    "pachta": 5,
}

#: Words that say what the customer wants rather than what the product is
#: ("পাঞ্জাবিটা লাগবে", "order korte chai"). Dropped from product names, and a
#: line made only of them carries no order detail.
_FILLER_WORDS = frozenset(
    {
        "লাগবে",
        "লাগবো",
        "চাই",
        "দিবেন",
        "দিন",
        "দেন",
        "নিবো",
        "নিব",
        "নেব",
        "নিতে",
        "অর্ডার",
        "করতে",
        "করবো",
        "করব",
        "করুন",
        "প্লিজ",
        "আমার",
        "আমি",
        "আমাকে",
        "এই",
        "এটা",
        "ওই",
        "ওটা",
        "ভাই",
        "আপু",
        "ভাইয়া",
        "একটু",
        "আছে",
        "টা",
        "টি",
        "lagbe",
        "chai",
        "diben",
        "den",
        "nibo",
        "nebo",
        "order",
        "korte",
        "korbo",
        "please",
        "plz",
        "pls",
        "ami",
        "amar",
        "amake",
        "ei",
        "eta",
        "oi",
        "ota",
        "bhai",
        "vai",
        "apu",
        "ache",
        "ase",
        "need",
        "want",
        "buy",
        "kinbo",
        "kinte",
        "ta",
        "ti",
        "দিয়েন",
        "দেবেন",
        "পাঠাবেন",
        "diyen",
        "dien",
        "pathaben",
        "send",
        "din",
        "each",
        # "Cash on delivery" (written as COD) with no amount after it.
        "cod",
    }
)
#: "য়"/"ড়" arrive precomposed or as letter + nukta; accept both spellings.
_FILLER_WORDS = _FILLER_WORDS | frozenset(unicodedata.normalize("NFC", w) for w in _FILLER_WORDS)

#: Words that mark a line as the customer asking for something, never a name.
_INTENT_WORDS = frozenset(
    {
        "লাগবে",
        "চাই",
        "দিবেন",
        "নিবো",
        "নেব",
        "অর্ডার",
        "lagbe",
        "chai",
        "diben",
        "nibo",
        "nebo",
        "order",
        "need",
        "want",
    }
)

#: Whole lines that are conversation, not order detail.
_NOISE_LINES = frozenset(
    {
        "hi",
        "hello",
        "hey",
        "hlw",
        "helo",
        "salam",
        "assalamualaikum",
        "assalamu alaikum",
        "আসসালামু আলাইকুম",
        "আসসালামুয়ালাইকুম",
        "সালাম",
        "ok",
        "okay",
        "oke",
        "ঠিক আছে",
        "thanks",
        "thank you",
        "ধন্যবাদ",
        "ji",
        "জি",
        "হ্যাঁ",
        "yes",
        "no",
        "না",
    }
)

_EDGE_PUNCTUATION = ",.!?।:;()\"'"

#: Single-word greetings, so "hi apu" is conversation, not a name.
_GREETING_WORDS = frozenset(word for word in _NOISE_LINES if " " not in word)

#: The Bangla definite suffix on a noun ("পাঞ্জাবিটা" is "the panjabi").
_DEFINITE_SUFFIXES = ("টা", "টি", "খানা")

#: Currency markers. Their presence upgrades an amount from "a number" to
#: "an amount", which is the difference between MEDIUM and HIGH confidence.
_CURRENCY_TOKENS = ("৳", "tk", "taka", "bdt", "টাকা", "৳")

# A Bangla vowel sign is not a regex word character, so "২টি" never ends on a
# ``\b``: the counters end on a lookahead instead.
_QUANTITY_RE = re.compile(
    r"(?:^|\s)(?:(?P<qty1>\d{1,3})\s*(?:pcs?|pieces?|pc|টি|টা|খানা|পিস|ta|ti)(?=$|[\s,.!?।])"
    r"|(?:qty|quantity|পরিমাণ)\s*[:=-]?\s*(?P<qty2>\d{1,3})\b"
    r"|[x×]\s*(?P<qty3>\d{1,3})\b"
    # "2 x Jamdani Saree", "2x saree": a count before the name. "2XL" has no space.
    r"|(?P<qty4>\d{1,3})\s*[x×*]\s+(?=[^\W\d_]))",
    re.IGNORECASE,
)

#: ``Product: "Soap 2 pcs pack" x3``: what our own order form writes
#: (:func:`literal_item`). The quoted name is the product's, word for word, and
#: the number after it is the shopper's, whatever numbers the name holds.
_LITERAL_ITEM_RE = re.compile(
    r"^\s*Product:\s*\"(?P<name>.+)\"(?:\s*\((?P<option>.{0,120})\))?\s*x(?P<qty>\d{1,3})\s*$"
)


def literal_item(name: str, quantity: int, option: str | None = None) -> str:
    """One product line this parser reads back exactly (QA-01)."""
    label = f" ({' '.join(option.split())})" if option else ""
    return f'Product: "{" ".join(name.split())}"{label} x{quantity}'


_AMOUNT_RE = re.compile(
    r"(?<![\d.])(?:৳|tk\.?|taka|bdt)?\s*"
    r"(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d{2,7}(?:[,\s]\d{3})*(?:\.\d{1,2})?)\s*"
    r"(?:৳|tk\.?|taka|bdt|টাকা)?(?![\d.])",
    re.IGNORECASE,
)

_SIZE_RE = re.compile(
    r"(?:^|\s|,)(?:size\s*[:=-]?\s*)?("
    + "|".join(re.escape(s) for s in _SIZES)
    + r")(?=$|\s|,|\.)",
    re.IGNORECASE,
)

_LABEL_SPLIT_RE = re.compile(r"^\s*([^:：]{1,24})\s*[:：]\s*(.*)$")

#: ``name- karim`` / ``address — Mirpur``: a dash after a known label word.
_LABEL_DASH_RE = re.compile(r"^\s*(\S+(?:\s+\S+)?)\s*[-–—=]+\s*(\S.*)$")

#: ``number 01711223344`` / ``total 2450tk``: a phone or amount label followed
#: directly by digits, with no separator at all.
_LABEL_SPACE_RE = re.compile(r"^\s*(\S+(?:\s+\S+)?)\s+((?:\+|৳|tk\.?\s*)?\d.*)$", re.IGNORECASE)

#: "আমার নাম সুমি" / "my name is Rahim" / "amar nam karim", after at most two
#: words of greeting ("আপু ...").
_INLINE_NAME_RE = re.compile(
    r"^(?:\S+\s+){0,2}?(?:আমার\s+নাম|my\s+name\s+is|amar\s+nam|amar\s+name)"
    r"\s*(?:হলো|হল|hocche|holo|is)?\s*[:\-]?\s*(?P<value>[^\d,।]+)$",
    re.IGNORECASE,
)

#: A sentence boundary inside one line: "।", or "." / "!" after a word of at
#: least three letters followed by a non-digit — so "Rd. 5" and "Md. Rahim"
#: stay whole while "Dhaka. Black panjabi" splits.
_SENTENCE_SPLIT_RE = re.compile(r"।+\s*|(?<=[A-Za-z]{3})[.!?]+\s+(?=\D)|(?<=\d)\.\s+(?=[^\W\d_])")

#: "2 x Saree + 1 x Panjabi", "২টা শাড়ি আর ১টা পাঞ্জাবি": the next counted product.
_PRODUCT_JOIN_RE = re.compile(
    r"\s+(?:\+|&|and|ar|ও|এবং|আর)\s+(?=\d{1,3}\s*(?:[x×*]\s|pcs?\b|pieces?\b|ta\b|ti\b|টা|টি|পিস))",
    re.IGNORECASE,
)

#: "... total 5100" / "... COD 5100" closing a line that holds something else.
_SUM_AT_END_RE = re.compile(
    r"(?i)(?<=\S)[\s,;=]+(?=(?:grand\s+total|total|cod|সর্বমোট|মোট)\s*[:=-]?\s*(?:৳|tk\.?\s*)?\d[\d,.]*"
    r"\s*(?:৳|/-|tk\.?|taka|bdt|টাকা)?\s*$)"
)

#: Phone-shaped run, for cutting "Rahim 01812345678 Mirpur 10" into parts.
_PHONE_SPAN_RE = re.compile(r"(?:\+?88)?[\s\-]*01[3-9](?:[\s\-]*\d){8}")

#: The separators of a one-line chat message ("Rahim, 017..., Mirpur 10, 2 ta
#: t-shirt"): a comma that is not a thousands separator ("1,250", "1,00,000"),
#: a semicolon, a pipe, a dari, or a slash with a space beside it — so "R/A"
#: and "1/2" stay whole.
_FIELD_SPLIT_RE = re.compile(r"\s*(?:(?<!\d),|,(?!\d)|,(?!\d{3}(?!\d)|\d{2},\d)|[;|।]|\s/|/\s)\s*")
_FIELD_EDGES = " ,;/|"

#: Label words that open a name written without a colon: "Name Rahim".
_NAME_LABEL_WORDS = frozenset({"name", "nam", "নাম"})

#: Words that only introduce a phone number ("my number is", "আমার নাম্বার").
_PHONE_INTRO_WORDS = frozenset(
    {*_LABELS["phone"], "my", "is", "amar", "er", "hocche", "holo", "আমার", "হলো", "হচ্ছে"}
)

#: A lone district line is an address, but only a district: a guess.
_DISTRICT_ONLY_CONFIDENCE = FieldConfidence.LOW

#: Numbers that describe a measurement or a place, never an amount of money.
_MEASUREMENT_RE = re.compile(
    r"(?i)(?<![A-Za-z])(?:size|house|road|flat|block|sector|floor|apt|apartment|"
    r"সাইজ|বাসা|রোড|ব্লক|সেক্টর)\s*[:=#-]?\s*\d+\w*"
)

#: "90 x 100": two sides of a bedsheet.
_DIMENSION_RE = re.compile(r"(?<![\d.])\d{1,3}\s*[x×*]\s*\d{1,3}(?![\d.])", re.IGNORECASE)

#: A line that is only digits and separators is a phone or an amount, never a
#: product name.
_NUMERIC_ONLY_RE = re.compile(r"^[\d\s\-+(),.৳]+$")


class DeterministicOrderParser:
    """Rule-based parser. No network, no model, no external dependency."""

    name = "deterministic"

    def parse(self, text: str) -> ParsedOrder:
        original = text or ""
        result = ParsedOrder(source_text=original)

        if not original.strip():
            result.warnings.append("Nothing to parse")
            return result

        if len(original) > MAX_PARSE_INPUT_LENGTH:
            # Truncate for processing but keep the seller's full text on the
            # result, so nothing they pasted is lost (section 96).
            result.warnings.append(
                f"Text longer than {MAX_PARSE_INPUT_LENGTH} characters; "
                "only the beginning was parsed"
            )
            working = original[:MAX_PARSE_INPUT_LENGTH]
        else:
            working = original

        # One space between words: the patterns below allow any number of them, and
        # on a long run of spaces that adds up to minutes.
        normalized = "\n".join(
            " ".join(line.split()) for line in normalize_digits(working).splitlines()
        )
        literal, rest = self._literal_items(normalized.splitlines())
        lines = [
            segment
            for line in rest
            for segment in self._segments(line)
            if not self._is_noise(segment)
        ]

        # A delivery charge, an advance or a discount is money, but neither a
        # product nor the COD: it leaves the lines before they are read (QA-13).
        delivery = Delivery()
        payments = Payments()
        lines = self._take_charges(lines, delivery, payments)
        result.delivery_fee_paisa = delivery.fee_paisa
        result.delivery_included = delivery.included
        if delivery.unclear:
            result.warnings.append(DELIVERY_UNCLEAR)

        labelled, unlabelled = self._split_labelled(lines)

        self._extract_phones(normalized, labelled, result)
        self._extract_address(labelled, unlabelled, result)
        # Name and items are decided together: the same bare line could be
        # either, and resolving them independently lets one steal the other's.
        item_lines = self._extract_name_and_items(labelled, unlabelled, result, literal)
        # After the items: a price for one piece is not the COD.
        kind = self._extract_amount(labelled, unlabelled, item_lines, result)
        self._settle(labelled, payments, kind, result)
        if result.delivery_fee_paisa and result.cod_amount_paisa is None:
            # The charge is not an item any more, and phone apps from before QA-13 do
            # not read its own field: they show warnings, so it is never lost unseen.
            result.warnings.append(DELIVERY_SEPARATE)
        self._extract_notes(labelled, result)

        if result.is_empty:
            result.warnings.append("Could not read this text. Please enter the order manually.")
        return result

    def _literal_items(self, lines: list[str]) -> tuple[list[ParsedItem], list[str]]:
        """The order form's own product lines, and every other line."""
        items: list[ParsedItem] = []
        rest: list[str] = []
        for line in lines:
            match = _LITERAL_ITEM_RE.match(line)
            quantity = int(match.group("qty")) if match is not None else 0
            if match is None or quantity < 1:
                rest.append(line)
                continue
            name = match.group("name").strip()
            # The option picks the variant; without one, the name's own size or
            # colour does, as it does for a line written in chat.
            said = self._parse_item_line(match.group("option") or name)
            items.append(
                ParsedItem(
                    name=name,
                    quantity=quantity,
                    size=said.size if said else None,
                    color=said.color if said else None,
                )
            )
        return items, rest

    # -------------------------------------------------------------- segments --

    def _segments(self, line: str) -> list[str]:
        """Split one physical line into the parts a customer ran together.

        "Rahim 01812345678 Mirpur 10 Dhaka. Black panjabi XL 2 pcs" is a name,
        a phone, an address and a product on one line. Sentences are split
        first; a sentence that is a list of fields ("Rahim, 017..., Mirpur 10,
        2 ta t-shirt") is split at its separators (:meth:`_fields`); otherwise
        an unlabelled sentence is cut around its phone number. A
        ``Label: value`` sentence is never cut: its value belongs to its label.
        """
        parts: list[str] = []
        for sentence in (
            part
            for whole in _SENTENCE_SPLIT_RE.split(line)
            for part in _PRODUCT_JOIN_RE.split(whole)
        ):
            sentence = sentence.strip(" ,;|")
            if not sentence:
                continue
            spans = list(_PHONE_SPAN_RE.finditer(sentence))
            fields = self._fields(sentence, spans)
            if fields is not None:
                parts.extend(fields)
                continue
            labelled = _LABEL_SPLIT_RE.match(sentence) is not None or (
                DeterministicOrderParser._exact_label(sentence.split()[0]) == "phone"
            )
            if not spans or labelled or not sentence.replace(spans[0].group(), "").strip(" ,"):
                parts.append(sentence)
                continue
            cursor = 0
            for span in spans:
                before = sentence[cursor : span.start()]
                # "My number is 017..." — the words before the number only
                # introduce it, and kept they would be read as a name.
                if not all(
                    word.strip(_EDGE_PUNCTUATION) in _PHONE_INTRO_WORDS
                    for word in before.casefold().split()
                ):
                    parts.append(before)
                parts.append(span.group())
                cursor = span.end()
            parts.append(sentence[cursor:])
        return [part.strip(_FIELD_EDGES) for part in parts if part.strip(_FIELD_EDGES)]

    def _fields(self, sentence: str, spans: list[re.Match[str]]) -> list[str] | None:
        """A one-line message written as a list of fields, split into them.

        "Rahim, 01712345678, Mirpur 10, 2 ta t-shirt" is a name, a phone, an
        address and an item; read as one line, the item was swallowed by the
        address. The sentence is cut around its phone numbers and at its
        separators, and only treated as a list when that is unmistakable: it
        has a phone, or a counted product beside an address, or two or more
        ``Label:`` pieces. Otherwise ``None``, and the sentence is read whole
        as before — "House 12, Road 5, Dhanmondi" is one address, and
        "Black Abaya, XL" one product.

        An address written with commas comes back as one part: neighbouring
        address pieces are joined again (:meth:`_join_fields`).
        """
        if not _FIELD_SPLIT_RE.search(sentence):
            return None
        label = _LABEL_SPLIT_RE.match(sentence)
        if (
            label is not None
            and not _FIELD_SPLIT_RE.search(label.group(1))
            and self._classify_label(label.group(1).strip().lower()) is None
            and not names_payment(label.group(1))
        ):
            # "(assistant: the real phone is ...)": an unknown label, kept whole.
            return None
        chunks: list[tuple[str, bool]] = []
        cursor = 0
        for span in spans:
            chunks.append((sentence[cursor : span.start()], False))
            chunks.append((span.group().strip(" -"), True))
            cursor = span.end()
        chunks.append((sentence[cursor:], False))

        fields: list[tuple[str, str]] = []
        for text, is_phone in chunks:
            if is_phone:
                fields.append((text, "phone"))
                continue
            for raw in _FIELD_SPLIT_RE.split(text):
                piece = raw.strip(_FIELD_EDGES)
                if not piece or all(
                    word.strip(_EDGE_PUNCTUATION) in _PHONE_INTRO_WORDS
                    for word in piece.casefold().split()
                ):
                    # Empty, or "my number is" before the number it introduces.
                    continue
                fields.append((piece, self._field_kind(piece)))

        kinds = [kind for _, kind in fields]
        has_address = "address" in kinds or "label:address" in kinds
        labels = sum(kind.startswith("label:") for kind in kinds)
        # "2 x Saree @ 2500, 1 x Panjabi @ 1200": two counted products.
        counted = sum(kind == "product" and bool(_QUANTITY_RE.search(p)) for p, kind in fields)
        if not (
            "phone" in kinds or ("product" in kinds and has_address) or labels >= 2 or counted >= 2
        ):
            return None
        return self._join_fields(fields)

    def _field_kind(self, piece: str) -> str:
        """What one piece of a field list is.

        A count ("2 ta", "দুইটা") is the strongest product signal, so it is
        checked before place names: "2 ta Dhakai jamdani" is an item. A size or
        a colour is weaker ("Block M", "Lalbagh"), so place names win over it.
        """
        if _PHONE_SPAN_RE.fullmatch(piece):
            return "phone"
        label = _LABEL_SPLIT_RE.match(piece)
        if label is not None:
            field = self._classify_label(label.group(1).strip().lower())
            if field is not None:
                return f"label:{field}"
        if not take_payments(piece, Payments()):
            return "amount"
        lowered = piece.lower()
        counted = _QUANTITY_RE.search(piece) is not None or any(
            token.strip(_EDGE_PUNCTUATION) in _QUANTITY_WORDS for token in lowered.split()
        )
        if counted:
            return self._item_kind(piece)
        if _address_hits(lowered):
            return "address"
        if self._looks_like_product(piece):
            return self._item_kind(piece)
        if find_district(piece):
            return "address"
        has_currency = any(token in lowered for token in _CURRENCY_TOKENS)
        if _NUMERIC_ONLY_RE.match(piece) or (has_currency and _AMOUNT_RE.search(piece)):
            return "amount"
        return "other"

    def _item_kind(self, piece: str) -> str:
        """A product with a name, or only attributes ("XL", "2 pcs") of one."""
        item = self._parse_item_line(piece)
        return "product" if item is not None and item.name else "attribute"

    @staticmethod
    def _join_fields(fields: list[tuple[str, str]]) -> list[str]:
        """Join an address written across several pieces back into one part.

        Pieces are kept in order. An address piece continues the address just
        before it. A piece without place words continues it too when it sits
        between two address pieces ("House 12, Kalabagan, Dhaka"), between the
        address and the phone ("Kolatoli road, Hotel Motel zone. 017..."), or
        — in a message whose item is clearly marked — between the address and
        the item ("Mirpur 10, Shewrapara, 2 ta shirt"). Right after the phone and
        before an address, with the name already given before the phone, it
        starts the address ("Rahim, 017..., Shyamoli, Ring Road").
        """
        named_product = any(kind == "product" for _, kind in fields)
        parts: list[str] = []
        address_open = False
        for index, (piece, kind) in enumerate(fields):
            following = next((k for _, k in fields[index + 1 :] if k != "other"), None)
            if kind == "address" and address_open:
                parts[-1] = f"{parts[-1]}, {piece}"
                continue
            if kind in {"address", "label:address"}:
                parts.append(piece)
                address_open = True
                continue
            if kind == "other":
                if address_open and (
                    following in {"address", "phone"}
                    or (named_product and following in {"product", None})
                ):
                    parts[-1] = f"{parts[-1]}, {piece}"
                    continue
                if (
                    following == "address"
                    and index > 0
                    and fields[index - 1][1] == "phone"
                    and any(k == "other" for _, k in fields[: index - 1])
                ):
                    parts.append(piece)
                    address_open = True
                    continue
            parts.append(piece)
            address_open = False
        return parts

    # --------------------------------------------------------------- charges --

    def _take_charges(self, lines: list[str], delivery: Delivery, payments: Payments) -> list[str]:
        """The lines without delivery charges, payments and discounts.

        Labelled names, phones, addresses and notes are the customer's words and
        are left whole: "Address: House 5, delivery charge office" stays.
        """
        kept: list[str] = []
        for line in lines:
            match = _LABEL_SPLIT_RE.match(line)
            label = match.group(1).strip().lower() if match else ""
            field = self._classify_label(label) if match else None
            parts = [line]
            if field not in {"name", "phone", "address", "note"} or names_payment(label):
                line = take_delivery(line, delivery)
                parts = [
                    part
                    for left in take_payments(line, payments)
                    for part in _SUM_AT_END_RE.split(left, maxsplit=1)
                ]
            elif field == "note":
                # The note stays as it is written, and what it says was paid still counts.
                take_payments(line, payments)
            kept.extend(part for part in parts if part and not self._is_noise(part))
        return kept

    # ----------------------------------------------------------------- noise --

    def _is_noise(self, line: str) -> bool:
        """A greeting, a thank-you or a question with no order detail in it.

        Chat transcripts are full of these. Kept, they would be read as the
        customer's name or as a product called "hello".
        """
        folded = " ".join(line.casefold().strip(_EDGE_PUNCTUATION + " ").split())
        if folded in _NOISE_LINES:
            return True
        if any(char.isdigit() for char in line):
            return False
        if self._looks_like_product(line) or _address_hits(folded):
            return False
        if "?" in line:
            return True
        tokens = [token.strip(_EDGE_PUNCTUATION) for token in folded.split()]
        return bool(tokens) and all(
            not token or token in _FILLER_WORDS or token in _GREETING_WORDS for token in tokens
        )

    # ------------------------------------------------------------ labelling --

    def _split_labelled(self, lines: list[str]) -> tuple[dict[str, list[str]], list[str]]:
        """Separate ``Label: value`` lines from bare ones.

        A labelled line is unambiguous and is trusted; a bare line has to be
        classified by content, which is where the guessing risk lives.
        """
        labelled: dict[str, list[str]] = {}
        unlabelled: list[str] = []

        for line in lines:
            loose = self._loose_label(line)
            if loose is not None:
                field, value, label = loose
                labelled.setdefault(field, []).append(value)
                if field == "amount":
                    labelled.setdefault(self._amount_kind(label), []).append(value)
                continue
            match = _LABEL_SPLIT_RE.match(line)
            if match is None:
                unlabelled.append(line)
                continue

            raw_label = match.group(1).strip().lower()
            value = match.group(2).strip()
            named = self._classify_label(raw_label)

            if named is None or not value:
                # An unrecognised label is still content: "Delivery: Mirpur 10"
                # should not be dropped because "Delivery" is not in the list.
                unlabelled.append(line)
                continue
            labelled.setdefault(named, []).append(value)
            if named == "amount":
                labelled.setdefault(self._amount_kind(raw_label), []).append(value)

        return labelled, unlabelled

    @staticmethod
    def _amount_kind(raw_label: str) -> str:
        """Which amount a label names: the COD, the total, or only a price."""
        label = raw_label.casefold()
        if "cod" in label or "collect" in label:
            return "amount:cod"
        if re.search(r"sub\s*-?\s*total|সাব\s*-?\s*টোটাল", label):
            return "amount:price"
        if any(word in label for word in ("total", "amount", "মোট", "টোটাল")) or re.search(
            r"\b(?:sh?orbo)?mot\b", label
        ):
            return "amount:total"
        return "amount:price"

    @staticmethod
    def _classify_label(raw_label: str) -> str | None:
        for field, keywords in _LABELS.items():
            if any(keyword in raw_label for keyword in keywords):
                return field
        return _BANGLISH_LABELS.get(raw_label)

    @staticmethod
    def _exact_label(raw_label: str) -> str | None:
        """The field a label names when *every* word of it is a label word.

        Stricter than :meth:`_classify_label` on purpose: without a colon the
        label is only recognised when it cannot be part of the value, so
        "t-shirt" is never read as a label "t".
        """
        words = raw_label.casefold().strip(_EDGE_PUNCTUATION).split()
        fields: set[str] = set()
        for word in words:
            matched = {field for field, keywords in _LABELS.items() if word in keywords}
            if word in _BANGLISH_LABELS:
                matched.add(_BANGLISH_LABELS[word])
            if not matched:
                return None
            fields |= matched
        if len(fields) == 1:
            return fields.pop()
        # "phone number" / "মোবাইল নাম্বার": every word is a phone word.
        return "phone" if words and all(w in _LABELS["phone"] for w in words) else None

    def _loose_label(self, line: str) -> tuple[str, str, str] | None:
        """A label written without a colon: ``name- karim``, ``number 017...``,
        as ``(field, value, label)``.

        Also the inline "আমার নাম সুমি" introduction, which is a name label in
        sentence form.
        """
        inline = _INLINE_NAME_RE.match(line)
        if inline is not None:
            value = inline.group("value").strip(_EDGE_PUNCTUATION + " ")
            if value and len(value.split()) <= 3:
                return "name", value, "name"
        dash = _LABEL_DASH_RE.match(line)
        if dash is not None and ":" not in dash.group(1):
            field = self._exact_label(dash.group(1))
            if field is not None:
                return field, dash.group(2).strip(), dash.group(1)
        named = self._spaced_name(line)
        if named is not None:
            return "name", named, "name"
        space = _LABEL_SPACE_RE.match(line)
        if space is not None:
            field = self._exact_label(space.group(1))
            if field in {"phone", "amount"}:
                return field, space.group(2).strip(), space.group(1)
        return None

    def _spaced_name(self, line: str) -> str | None:
        """ "Name Rahim" / "নাম রহিম": a name label with only a space after it.

        Only one to three words of plain name follow; anything with a digit, a
        place word or a product signal is left to the other rules.
        """
        words = line.split()
        if not 2 <= len(words) <= 4:
            return None
        if words[0].casefold().strip(_EDGE_PUNCTUATION) not in _NAME_LABEL_WORDS:
            return None
        value = " ".join(words[1:]).strip(_EDGE_PUNCTUATION + " ")
        if (
            not value
            or any(char.isdigit() for char in value)
            or _address_hits(value.lower())
            or self._looks_like_product(value)
            or any(word.casefold() in _INTENT_WORDS for word in value.split())
        ):
            return None
        return value

    # --------------------------------------------------------------- phones --

    def _extract_phones(
        self, normalized: str, labelled: dict[str, list[str]], result: ParsedOrder
    ) -> None:
        # A labelled phone line wins; otherwise scan the whole text.
        source = " ".join(labelled.get("phone", [])) or normalized
        found = extract_phones(source)
        if not found and labelled.get("phone"):
            found = extract_phones(normalized)

        result.phones = [number.e164 for number in found]

        if len(found) == 1:
            result.selected_phone = found[0].e164
            result.confidence["phone"] = FieldConfidence.EXACT
        elif len(found) > 1:
            # Section 8: never silently choose. The seller picks.
            result.selected_phone = None
            result.confidence["phone"] = FieldConfidence.MEDIUM
            result.warnings.append(f"{len(found)} phone numbers found — choose the delivery number")
        else:
            result.confidence["phone"] = FieldConfidence.NONE
            result.warnings.append("No Bangladeshi mobile number found")

    # --------------------------------------------------------------- amount --

    def _extract_amount(
        self,
        labelled: dict[str, list[str]],
        unlabelled: list[str],
        item_lines: dict[str, ParsedItem],
        result: ParsedOrder,
    ) -> str | None:
        """The COD the message states, or nothing. Returns where it was read: the kind of
        label, ``"loose"`` for an amount without one, or ``None``.

        What the prices and the delivery charge add up to is a calculation, not
        a statement; pricing does it (``chat_orders.service.price_pasted``), so
        a total nobody wrote is never reported as written.
        """
        pieces = sum(item.quantity for item in result.items)
        separate_delivery = bool(result.delivery_fee_paisa) and not result.delivery_included
        for kind in ("amount:cod", "amount:total", "amount:price"):
            amount = self._first_amount(labelled[kind][0]) if labelled.get(kind) else None
            if amount is None:
                continue
            only = result.items[0] if len(result.items) == 1 else None
            if kind == "amount:price" and only is not None and only.unit_price_paisa is None:
                if pieces == 1:
                    only.unit_price_paisa = amount
                    if separate_delivery:
                        # The price of the one piece; delivery comes on top.
                        return None
                else:
                    self._unclear(result, AMOUNT_UNCLEAR)
            if kind != "amount:cod" and self._leaves_delivery_out(result, amount):
                self._unclear(result, DELIVERY_SEPARATE)
            result.cod_amount_paisa = amount
            # A labelled total is the seller's word. "Price: 2450" for two pieces is not.
            unclear = kind == "amount:price" and AMOUNT_UNCLEAR in result.warnings
            result.confidence["amount"] = FieldConfidence.LOW if unclear else FieldConfidence.EXACT
            return kind

        phone_digits = {phone.lstrip("+")[-10:] for phone in result.phones}
        candidates: list[tuple[int, bool]] = []
        #: Amounts on a product's own line that are that line's price.
        line_prices: list[tuple[int, bool]] = []

        for line in unlabelled:
            if self._looks_like_phone_line(line, phone_digits):
                continue
            lowered_line = line.lower()
            # An address line is full of numbers that are not money: house
            # numbers, road numbers, sector numbers.
            if line == result.address or _address_hits(lowered_line):
                continue
            item = item_lines.get(line)
            bare, unit = take_unit_price(line)
            # "size 40" is a measurement, not forty taka.
            bare = _DIMENSION_RE.sub(" ", _MEASUREMENT_RE.sub(" ", bare))
            has_currency = any(token in lowered_line for token in _CURRENCY_TOKENS)
            for raw in _AMOUNT_RE.findall(bare):
                value = self._to_paisa(raw)
                if value is None:
                    continue
                # Below ৳20 is far more likely a quantity or a size than a COD
                # amount; above ৳10,00,000 is not a realistic F-commerce order.
                if not (2_000 <= value <= 100_000_000):
                    continue
                if item is not None and unit is not None and value == unit.paisa * item.quantity:
                    continue  # "@ 2500 each = 5000": the line's own sum.
                if item is not None and value == item.unit_price_paisa:
                    line_prices.append((value, has_currency))
                else:
                    candidates.append((value, has_currency))

        # One price beside one product, and nothing about delivery: what the
        # customer pays, as these messages are written. Two priced products, or
        # a delivery charge on top, make them prices and leave the COD unsaid.
        if line_prices and not (len(line_prices) > 1 or separate_delivery or candidates):
            candidates = line_prices

        if not candidates:
            result.confidence["amount"] = FieldConfidence.NONE
            if len(line_prices) > 1:
                result.warnings.append(AMOUNT_NOT_WRITTEN)
            return None

        with_currency = [value for value, marked in candidates if marked]
        if with_currency:
            result.cod_amount_paisa = max(with_currency)
            # Unlabelled, so below HIGH: confidence >= HIGH means "came from a
            # label", which is what the enhanced parser trusts over a model.
            result.confidence["amount"] = FieldConfidence.MEDIUM
        else:
            # No currency marker: the largest plausible number is the usual answer,
            # but it is a guess, so it is reported as one.
            result.cod_amount_paisa = max(value for value, _ in candidates)
            result.confidence["amount"] = (
                FieldConfidence.MEDIUM if len(candidates) == 1 else FieldConfidence.LOW
            )
            if len(candidates) > 1:
                result.warnings.append("Several amounts found — check the COD value")
        if self._leaves_delivery_out(result, result.cod_amount_paisa):
            result.confidence["amount"] = FieldConfidence.LOW
            self._unclear(result, DELIVERY_SEPARATE)
        return "loose"

    # ------------------------------------------------------------- payments --

    def _settle(
        self,
        labelled: dict[str, list[str]],
        payments: Payments,
        kind: str | None,
        result: ParsedOrder,
    ) -> None:
        """The COD once the message says what was paid, is due or was taken off (P0-03).

        A written COD wins, then the amount written as due, then the total less what was
        paid. Only amounts that agree with each other are certain. Anything worked out,
        and anything that disagrees, is marked for the seller to check.
        """
        if not (payments.stated or payments.off):
            return
        result.payment_stated = payments.stated
        stated = result.cod_amount_paisa
        fee = 0 if result.delivery_included else (result.delivery_fee_paisa or 0)
        bare = self._totals(labelled, None if kind == "amount:cod" else stated, result)
        off = sum(payments.off)
        bare |= {total - off for total in bare}
        totals = bare | {total + fee for total in bare}
        # "Advance 200, paid 500": both together, or 500 in all.
        sums = {sum(payments.paid), max(payments.paid, default=0)}
        if payments.paid:
            result.paid_paisa = sum(payments.paid)

        def adds_up(cod: int, whole: set[int] = totals) -> bool:
            fits = [paid for paid in sorted(sums, reverse=True) if cod + paid in whole]
            if fits and payments.paid:
                result.paid_paisa = fits[0]
            return bool(fits)

        known = bool(totals) and bool(payments.paid or payments.off)
        if kind == "amount:cod" and stated is not None:
            agrees = payments.due == [stated]
            clash = (
                (bool(payments.due) and not agrees)
                or (payments.full and stated > 0)
                or (known and bool(payments.paid) and not adds_up(stated))
            )
            if clash:
                self._doubt(result, PAYMENT_CONFLICT, FieldConfidence.LOW)
            elif payments.stated and not (agrees or (known and adds_up(stated))):
                # "COD 1200, advance 200": before or after the advance?
                self._doubt(result, MONEY_TAKEN_OFF, FieldConfidence.LOW)
            elif payments.off and not adds_up(stated):
                result.warnings.append(MONEY_TAKEN_OFF)
            return
        if payments.due:
            self._settle_due(payments, known, totals, bare, adds_up, fee, result)
            return
        if not payments.stated:
            # A discount alone. A total that the prices less the discount make is after it.
            after = self._priced(result)
            if stated is None or after is None or stated not in {after - off, after - off + fee}:
                self._doubt(result, MONEY_TAKEN_OFF, FieldConfidence.MEDIUM)
            return
        if payments.full and not payments.paid:
            result.cod_amount_paisa = 0
            self._doubt(result, PAID_IN_FULL, FieldConfidence.MEDIUM)
            return
        if stated is None or not payments.paid:
            # No total to take it from, or no amount to take. Pricing may know the total.
            self._doubt(result, MONEY_TAKEN_OFF, FieldConfidence.LOW)
            return
        left = stated - sum(payments.paid)
        if left <= 0 < fee and left + fee >= 0:
            left += fee  # The goods are paid for; delivery is what is left.
        if left < 0:
            self._doubt(result, PAYMENT_CONFLICT, FieldConfidence.LOW)
            return
        result.cod_amount_paisa = left
        self._doubt(result, MONEY_TAKEN_OFF if left else PAID_IN_FULL, FieldConfidence.MEDIUM)

    def _settle_due(
        self,
        payments: Payments,
        known: bool,
        totals: set[int],
        bare: set[int],
        adds_up: Callable[..., bool],
        fee: int,
        result: ParsedOrder,
    ) -> None:
        """The amount written as due is the COD; the rest of the message only checks it."""
        due = max(payments.due)
        result.cod_amount_paisa = due
        fits = known and adds_up(due)
        if (
            len(payments.due) > 1
            or (payments.full and due > 0)
            or (known and not fits)
            or (bool(totals) and due > max(totals))
        ):
            self._doubt(result, PAYMENT_CONFLICT, FieldConfidence.LOW)
            return
        certain = fits or due in totals or (payments.full and due == 0)
        result.confidence["amount"] = FieldConfidence.EXACT if certain else FieldConfidence.HIGH
        if fee and not adds_up(due, {total + fee for total in bare}):
            # Is the delivery charge in what is due?
            self._doubt(result, DELIVERY_SEPARATE, FieldConfidence.MEDIUM)
        elif DELIVERY_SEPARATE in result.warnings:
            result.warnings.remove(DELIVERY_SEPARATE)
            if AMOUNT_UNCLEAR not in result.warnings:
                result.uncertain_fields.remove("amount")

    def _totals(
        self, labelled: dict[str, list[str]], stated: int | None, result: ParsedOrder
    ) -> set[int]:
        """What the whole order may cost by the message's own amounts."""
        if labelled.get("amount:total"):
            total = self._first_amount(labelled["amount:total"][0])
            if total is not None:
                return {total}
        pieces = sum(item.quantity for item in result.items) or 1
        price = (
            self._first_amount(labelled["amount:price"][0])
            if labelled.get("amount:price")
            else None
        )
        found = {stated, self._priced(result)}
        if price is not None:
            found |= {price, price * pieces}
        return {total for total in found if total is not None}

    @staticmethod
    def _priced(result: ParsedOrder) -> int | None:
        """The items at the prices written for them, when each has one."""
        prices = [item.unit_price_paisa for item in result.items]
        if not prices or any(price is None for price in prices):
            return None
        return sum((item.unit_price_paisa or 0) * item.quantity for item in result.items)

    def _doubt(self, result: ParsedOrder, warning: str, most: float) -> None:
        """The seller has to look at the COD, and nothing may call it certain."""
        self._unclear(result, warning)
        if result.cod_amount_paisa is not None:
            now = result.confidence.get("amount", FieldConfidence.NONE)
            result.confidence["amount"] = min(now, most) if now else most

    @staticmethod
    def _leaves_delivery_out(result: ParsedOrder, amount: int) -> bool:
        """A stated amount beside a separate delivery charge, unless the prices
        show that it already holds that charge."""
        fee = result.delivery_fee_paisa
        if not fee or result.delivery_included:
            return False
        prices = [item.unit_price_paisa for item in result.items]
        if not prices or any(price is None for price in prices):
            return True
        total = sum((item.unit_price_paisa or 0) * item.quantity for item in result.items)
        return amount != total + fee

    @staticmethod
    def _unclear(result: ParsedOrder, warning: str) -> None:
        if warning not in result.warnings:
            result.warnings.append(warning)
        if "amount" not in result.uncertain_fields:
            result.uncertain_fields.append("amount")

    @staticmethod
    def _looks_like_phone_line(line: str, phone_digits: set[str]) -> bool:
        digits = re.sub(r"\D", "", line)
        return bool(digits) and any(digits.endswith(tail) for tail in phone_digits)

    def _first_amount(self, text: str) -> int | None:
        # "5000 + 100 = 5100": what stands after the last "=" is the sum.
        match = _AMOUNT_RE.search(text.rsplit("=", 1)[-1]) or _AMOUNT_RE.search(text)
        return self._to_paisa(match.group(1)) if match else None

    @staticmethod
    def _to_paisa(raw: str) -> int | None:
        cleaned = raw.replace(",", "").replace(" ", "").strip()
        if not cleaned:
            return None
        try:
            return paisa_from_taka(cleaned)
        except (ValueError, TypeError):
            return None

    # -------------------------------------------------------------- address --

    def _extract_address(
        self,
        labelled: dict[str, list[str]],
        unlabelled: list[str],
        result: ParsedOrder,
    ) -> None:
        if labelled.get("address"):
            result.address = labelled["address"][0]
            result.district = find_district(result.address)
            result.confidence["address"] = FieldConfidence.EXACT
            return

        phone_digits = {phone.lstrip("+")[-10:] for phone in result.phones}
        scored: list[tuple[int, int, str]] = []
        district_only: list[str] = []

        for line in unlabelled:
            if _NUMERIC_ONLY_RE.match(line) or self._looks_like_phone_line(line, phone_digits):
                continue
            lowered = line.lower()
            if is_district_only(line):
                district_only.append(line)
                continue
            hits = _address_hits(lowered)
            if find_district(line) and not self._looks_like_product(line):
                # "খুলনা সোনাডাঙ্গা": a district plus an area is an address.
                hits += 1
            if hits:
                scored.append((hits, len(line), line))

        if scored:
            # Most place-name hits first, then the longest — section 7.1's
            # "longest-address candidate", but only among lines that actually
            # look like addresses.
            scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
            result.address = scored[0][2]
            result.district = find_district(result.address)
            # Picked by place-name hits, not a label: a guess however many hits
            # it has (HIGH and above is reserved for labelled fields).
            result.confidence["address"] = FieldConfidence.MEDIUM
            return

        if len(district_only) == 1:
            # "Tangail" on its own line: a delivery area, not a person. Only a
            # district, so it is offered as a guess the seller completes.
            result.address = district_only[0]
            result.district = find_district(result.address)
            result.confidence["address"] = _DISTRICT_ONLY_CONFIDENCE
            result.warnings.append("Only a district found — add the full address")
            return

        result.confidence["address"] = FieldConfidence.NONE
        result.warnings.append("No delivery address recognised")

    # ------------------------------------------------------- name / items --

    def _looks_like_product(self, line: str) -> bool:
        """Whether a line carries an unmistakable product signal.

        A size, a colour or a quantity is something a person's name never has,
        so these lines are products and are never offered as name candidates.
        """
        if _SIZE_RE.search(line) or _QUANTITY_RE.search(line):
            return True
        lowered = line.lower()
        if any(token.strip(_EDGE_PUNCTUATION) in _QUANTITY_WORDS for token in lowered.split()):
            return True
        return any(re.search(rf"(?:^|\s){re.escape(color)}(?=$|\s)", lowered) for color in _COLORS)

    def _extract_name_and_items(
        self,
        labelled: dict[str, list[str]],
        unlabelled: list[str],
        result: ParsedOrder,
        literal: list[ParsedItem],
    ) -> dict[str, ParsedItem]:
        """Decide which bare lines are the customer's name and which are items.
        Returns each bare line that became an item, with that item.

        Resolved in one place because the two compete for the same lines. A
        message like ``Red Abaya XL`` on its own is a product, not a person, and
        letting name detection run first would swallow it and leave the order
        with no items at all.

        The order of preference:

        1. a labelled ``Name:`` or ``Product:`` line is taken at its word;
        2. any line with a size, colour or quantity is a product;
        3. a ``qty:`` label anywhere means the remaining line is the product it
           counts;
        4. otherwise the first remaining candidate is the name and the rest are
           products, because these messages almost always open with the name.
        """
        phone_digits = {phone.lstrip("+")[-10:] for phone in result.phones}

        candidates: list[str] = []
        product_lines: list[str] = []
        #: Every product or candidate line in the order it was written, so a
        #: follow-up such as "XL দুইটা" attaches to the product before it.
        ordered: list[str] = []

        for line in unlabelled:
            if line == result.address:
                continue
            if _NUMERIC_ONLY_RE.match(line) or self._looks_like_phone_line(line, phone_digits):
                continue
            lowered = line.lower()
            if _address_hits(lowered):
                continue
            ordered.append(line)
            if self._looks_like_product(line):
                product_lines.append(line)
            else:
                candidates.append(line)

        # --- name ---
        if labelled.get("name"):
            result.customer_name = labelled["name"][0]
            result.confidence["name"] = FieldConfidence.EXACT
        elif candidates and not (
            # A quantity label implies the remaining line is what it counts.
            labelled.get("quantity")
            and not labelled.get("product")
            and len(candidates) == 1
            and not product_lines
        ):
            first = candidates[0]
            words = first.split()
            asks = any(word.casefold().strip(_EDGE_PUNCTUATION) in _INTENT_WORDS for word in words)
            if (
                1 <= len(words) <= 4
                and not any(char.isdigit() for char in first)
                and not asks
                and "?" not in first
            ):
                result.customer_name = first
                # Positional heuristic: usually right, which is exactly MEDIUM.
                result.confidence["name"] = FieldConfidence.MEDIUM
                ordered.remove(first)
            else:
                result.confidence["name"] = FieldConfidence.NONE
        else:
            result.confidence["name"] = FieldConfidence.NONE

        # --- items ---
        sources: list[tuple[str, bool]] = [(value, True) for value in labelled.get("product", [])]
        sources.extend((line, False) for line in ordered)

        shared_quantity: int | None = None
        if labelled.get("quantity"):
            match = re.search(r"\d{1,3}", labelled["quantity"][0])
            if match:
                shared_quantity = int(match.group())

        items: list[ParsedItem] = list(literal)
        item_lines: dict[str, ParsedItem] = {}
        saw_labelled = bool(literal)
        #: Size or quantity said before the product it belongs to.
        pending: ParsedItem | None = None
        for raw_line, was_labelled in sources:
            item = self._parse_item_line(raw_line)
            # "Total bill 1200/-" is the amount, which is read on its own.
            if item is None or is_delivery_name(item.name) or is_payment_name(item.name):
                continue
            if not item.name:
                # "XL দুইটা" on its own line describes the product before it.
                if len(items) > len(literal):
                    self._merge_attributes(items[-1], item)
                elif pending is None:
                    pending = item
                else:
                    self._merge_attributes(pending, item)
                continue
            if pending is not None:
                self._merge_attributes(item, pending)
                pending = None
            if item.quantity == 1 and shared_quantity:
                item.quantity = shared_quantity
            items.append(item)
            if not was_labelled:
                item_lines[raw_line] = item
            saw_labelled = saw_labelled or was_labelled

        if not items:
            result.confidence["items"] = FieldConfidence.NONE
            result.warnings.append("No product line recognised")
            return item_lines

        result.items = items
        if saw_labelled:
            result.confidence["items"] = FieldConfidence.EXACT
        else:
            # Identified by elimination rather than by a label, so it remains a
            # judgement about which line was the product.
            result.confidence["items"] = (
                FieldConfidence.MEDIUM if len(items) == 1 else FieldConfidence.LOW
            )
        return item_lines

    @staticmethod
    def _merge_attributes(item: ParsedItem, extra: ParsedItem) -> None:
        """Fold an attributes-only line into the product it describes."""
        item.size = item.size or extra.size
        item.color = item.color or extra.color
        if extra.quantity != 1 and item.quantity == 1:
            item.quantity = extra.quantity

    def _parse_item_line(self, line: str) -> ParsedItem | None:
        """Pull quantity, size and colour out of a product line.

        Each recognised attribute is removed from the working string as it is
        consumed, so the product name is what remains rather than the whole line
        with the price still glued to the end.

        A line that carries only attributes ("XL দুইটা") comes back with an empty
        name; the caller attaches it to the product it describes.
        """
        working = line.strip(" ,.-")
        if not working:
            return None

        # A price said to be for one piece leaves the line first, so its number
        # is neither a count nor part of the name.
        working, unit = take_unit_price(working)

        quantity = 1
        counted = False
        words: list[str] = []
        for word in working.split():
            value = _QUANTITY_WORDS.get(word.casefold().strip(_EDGE_PUNCTUATION))
            if value is not None and not counted:
                quantity, counted = value, True
            elif value is None:
                words.append(word)
        working = " ".join(words)

        counts = [m for m in _QUANTITY_RE.finditer(working) if not self._is_dimension(working, m)]
        if counts:
            raw = next((found for found in counts[0].groups() if found), None)
            if raw and raw.isdigit():
                parsed = int(raw)
                if 1 <= parsed <= 999:
                    quantity, counted = parsed, True
            for match in reversed(counts):
                working = f"{working[: match.start()]} {working[match.end() :]}"
        if not counted and unit is not None and unit.quantity is not None:
            quantity, counted = unit.quantity, True

        size: str | None = None
        size_match = _SIZE_RE.search(working)
        if size_match is not None:
            size = size_match.group(1).upper()
            working = working[: size_match.start()] + " " + working[size_match.end() :]
            # "M সাইজ": the word "size" after the size is not part of the name.
            working = re.sub(r"(?i)(?:^|\s)(?:size|সাইজ)(?=$|\s)", " ", working)

        color: str | None = None
        for candidate in _COLORS:
            if re.search(rf"(?:^|\s){re.escape(candidate)}(?=$|\s)", working, re.IGNORECASE):
                color = candidate.title() if candidate.isascii() else candidate
                break

        # A price on the product line is the unit price only when one piece is
        # ordered; "2 pcs 2450" could be either, so it is left for the seller.
        # A number that is a measure or part of a model name is not money and
        # stays in the name ("Perfume 100 ml", "iPhone 15 cover").
        # So does a dimension ("90 x 100").
        masked = working
        for pattern in (_MEASUREMENT_RE, _DIMENSION_RE):
            masked = pattern.sub(lambda m: "x" * len(m.group()), masked)
        spans = money_spans(masked)
        if unit is not None:
            unit_price: int | None = unit.paisa
        else:
            unit_price = spans[0][2] if len(spans) == 1 and quantity == 1 else None

        # Strip a trailing price so it does not become part of the name.
        for start, end, _ in reversed(spans):
            working = f"{working[:start]} {working[end:]}"
        name = " ".join(self._product_words(working)).strip(" ,.-?!।@=+×")

        # A line that reduced to nothing but a size or a colour is not a
        # product of its own, but it still says something about one.
        if not name or len(name) < 2 or name.lower() in _SIZES or name.lower() in _COLORS:
            if size or counted or (color and name.lower() in _COLORS):
                return ParsedItem(name="", quantity=quantity, size=size, color=color)
            return None

        return ParsedItem(
            name=name, quantity=quantity, size=size, color=color, unit_price_paisa=unit_price
        )

    @staticmethod
    def _is_dimension(line: str, match: re.Match[str]) -> bool:
        """The "x 100" of "90 x 100": a size of the product, not a count."""
        if match.group("qty3") is None:
            return False
        before = re.search(r"(?<![\d.])(\d+)\s*$", line[: match.start()])
        return before is not None and (int(match.group("qty3")) > 20 or int(before.group(1)) < 20)

    @staticmethod
    def _product_words(text: str) -> list[str]:
        """The words of a product line without what the customer asked with it."""
        kept: list[str] = []
        for word in text.split():
            folded = word.casefold().strip(_EDGE_PUNCTUATION)
            if not folded or folded in _FILLER_WORDS:
                continue
            for suffix in _DEFINITE_SUFFIXES:
                if word.endswith(suffix) and len(word) - len(suffix) >= 3:
                    word = word[: -len(suffix)]
                    break
            kept.append(word.strip(_EDGE_PUNCTUATION))
        return [word for word in kept if word]

    # ---------------------------------------------------------------- notes --

    def _extract_notes(self, labelled: dict[str, list[str]], result: ParsedOrder) -> None:
        if labelled.get("note"):
            result.notes = " ".join(labelled["note"])
