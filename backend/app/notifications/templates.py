"""Seller-facing wording for smart alerts, in English and Bangla.

A V2.2 alert stores its *facts* — kind plus parameters — and is worded when it
is read or pushed, in the reader's language. The English rendering is also
written to ``title``/``body`` at creation, so support, the audit trail and any
client older than this module read the same sentence.

Only numbers the detector measured appear here. No template predicts, scores
or characterises a business; each one states a count, an amount and a window.
Provider and technical terms (COD, RTO, Pathao, Steadfast) stay in English in
both languages, as they do on the mobile app and the web dashboard.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

from app.common.money import format_bdt
from app.notifications import hire_templates, review_templates
from app.notifications.models import NotificationKind

__all__ = ["day_text", "normalize_locale", "render"]

Params = Mapping[str, Any]


def normalize_locale(locale: str | None) -> str:
    """``bn``, ``bn-BD``, ``bn_BD`` → ``bn``; anything else → ``en``."""
    if locale and locale.strip().lower().replace("_", "-").split("-")[0] == "bn":
        return "bn"
    return "en"


_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
#: An amount after ৳, or a number before the word it counts. An order number, a phone and a
#: date keep the digits they are written with.
_COUNTED = re.compile(
    r"৳[\d,.]*\d"
    r"|(?<![A-Za-z0-9#.,-])\d[\d,.]*(?=\s?(?:টি|টা|জন|দিন|বার|ঘণ্টা|মিনিট|%|-এ|এসএমএস|কল))"
)


def _bangla_numbers(text: str) -> str:
    return _COUNTED.sub(lambda found: found[0].translate(_BN_DIGITS), text)


def render(
    kind: NotificationKind | str, params: Params, locale: str | None
) -> tuple[str, str] | None:
    """``(title, body)`` for a structured alert, or ``None`` when the row has
    no template (a pre-V2.2 notification, whose stored text is used as is)."""
    try:
        kind = NotificationKind(str(kind))
    except ValueError:
        return None
    renderer = _RENDERERS.get(kind)
    if renderer is None or not params:
        return None
    language = normalize_locale(locale)
    try:
        title, body = renderer(params, language)
    except (KeyError, TypeError, ValueError):
        # A row written by a newer build with parameters this one does not
        # know. Its stored English is still correct.
        return None
    if language == "bn":
        return _bangla_numbers(title), _bangla_numbers(body)
    return title, body


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

_PROVIDERS = {"steadfast": "Steadfast", "pathao": "Pathao", "redx": "RedX", "manual": "Manual"}


def _provider(value: object) -> str:
    text = str(value or "")
    return _PROVIDERS.get(text.lower(), text.title())


def _money(paisa: int | str | None) -> str:
    return format_bdt(int(paisa or 0))


def _pct(bps: int | str | None) -> str:
    text = f"{int(bps or 0) / 100:.1f}"
    return text[:-2] if text.endswith(".0") else text


def _n(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


_CASE_LABEL = {
    "MISSING_COD": ("missing COD", "COD পাওয়া যায়নি"),
    "UNDERPAID": ("paid short", "কম টাকা এসেছে"),
    "OVERPAID": ("paid extra", "বেশি টাকা এসেছে"),
    "CHARGE_MISMATCH": ("charge mismatch", "চার্জ মেলেনি"),
    "RETURN_CHARGE_MISMATCH": ("return charge mismatch", "রিটার্ন চার্জ মেলেনি"),
    "UNKNOWN_DEDUCTION": ("unexplained deduction", "অজানা কর্তন"),
    "DUPLICATE_PAYOUT_LINE": ("duplicate payout line", "ডুপ্লিকেট পেআউট লাইন"),
    "UNMAPPABLE_PAYOUT": ("unmatched payout line", "মেলানো যায়নি এমন পেআউট লাইন"),
}

_STATUS_LABEL = {
    "BOOKED": ("booked, not picked up", "বুক হয়েছে, পিকআপ হয়নি"),
    "PICKED_UP": ("picked up", "পিকআপ হয়েছে"),
    "IN_TRANSIT": ("in transit", "পথে আছে"),
    "OUT_FOR_DELIVERY": ("out for delivery", "ডেলিভারির জন্য বের হয়েছে"),
    "RETURN_REQUESTED": ("return requested", "রিটার্ন অনুরোধ করা হয়েছে"),
    "RETURNING": ("returning", "ফেরত আসছে"),
}

_TEMPLATE_LABEL = {
    "ORDERS": ("order", "অর্ডার"),
    "PRODUCTS": ("product", "পণ্য"),
    "PAYOUT_STATEMENT": ("payout statement", "পেআউট স্টেটমেন্ট"),
}


def _breakdown(
    counts: Mapping[str, int], labels: Mapping[str, tuple[str, str]], locale: str
) -> str:
    index = 0 if locale == "en" else 1
    parts = [
        (f"{count} {labels[key][index]}" if locale == "en" else f"{labels[key][index]} {count}টি")
        for key, count in sorted(counts.items(), key=lambda item: (-int(item[1]), item[0]))
        if int(count) > 0 and key in labels
    ]
    return ", ".join(parts)


# --------------------------------------------------------------------------- #
# One renderer per kind
# --------------------------------------------------------------------------- #


def _payout_overdue(p: Params, locale: str) -> tuple[str, str]:
    provider, amount, count, days = (
        _provider(p["provider"]),
        _money(p["amount_paisa"]),
        int(p["count"]),
        int(p["days"]),
    )
    manual = str(p["provider"]).lower() == "manual"
    if locale == "bn":
        return (
            f"{amount} COD বকেয়া" if manual else f"{provider}: {amount} বকেয়া",
            f"ডেলিভারি হওয়া {count}টি পার্সেলের টাকা {days} দিনের বেশি সময় ধরে আসেনি।",
        )
    return (
        f"{amount} COD overdue" if manual else f"{provider}: {amount} overdue",
        f"{_n(count, 'delivered parcel has', 'delivered parcels have')} been unpaid "
        f"for more than {days} days.",
    )


def _reconciliation(p: Params, locale: str) -> tuple[str, str]:
    count, amount = int(p["count"]), int(p.get("amount_paisa") or 0)
    parts = _breakdown(p.get("by_kind") or {}, _CASE_LABEL, locale)
    if locale == "bn":
        body = f"{parts}।" if parts else ""
        if amount:
            body = f"{body} মোট {_money(amount)} নিয়ে প্রশ্ন।".strip()
        return f"{count}টি সেটেলমেন্ট অমিল দেখতে হবে", body
    body = f"{parts[:1].upper()}{parts[1:]}." if parts else ""
    if amount:
        body = f"{body} {_money(amount)} in question.".strip()
    return f"{_n(count, 'settlement discrepancy', 'settlement discrepancies')} to check", body


def _courier_stuck(p: Params, locale: str) -> tuple[str, str]:
    count, oldest, cod = int(p["count"]), int(p["oldest_days"]), int(p.get("cod_paisa") or 0)
    parts = _breakdown(p.get("by_status") or {}, _STATUS_LABEL, locale)
    if locale == "bn":
        body = (
            f"অনেক দিন কুরিয়ারের কোনো আপডেট নেই: {parts}। সবচেয়ে পুরনোটি {oldest} দিন ধরে একই অবস্থায়।"
        )
        if cod:
            body += f" এগুলোতে {_money(cod)} COD।"
        return f"{count}টি পার্সেল কুরিয়ারে আটকে আছে", body
    body = f"No courier update for days: {parts}. The oldest has not moved in {oldest} days."
    if cod:
        body += f" {_money(cod)} COD on them."
    return f"{_n(count, 'parcel', 'parcels')} not moving at the courier", body


def _high_rto(p: Params, locale: str) -> tuple[str, str]:
    rto, completed, days, rate = int(p["rto"]), int(p["completed"]), int(p["days"]), p["rate_bps"]
    previous = p.get("prev_completed")
    if locale == "bn":
        body = f"গত {days} দিনে সম্পন্ন {completed}টি পার্সেলের {rto}টি RTO হয়েছে।"
        if previous:
            body += (
                f" তার আগের {days} দিনে: {int(previous)}টির {int(p['prev_rto'])}টি "
                f"({_pct(p['prev_rate_bps'])}%)।"
            )
        return f"গত {days} দিনে RTO {_pct(rate)}%", body
    body = f"{rto} of {completed} completed parcels were RTO in the last {days} days."
    if previous:
        body += (
            f" The {days} days before: {int(p['prev_rto'])} of {int(previous)} "
            f"({_pct(p['prev_rate_bps'])}%)."
        )
    return f"RTO {_pct(rate)}% in the last {days} days", body


def _low_stock(p: Params, locale: str) -> tuple[str, str]:
    count = int(p["count"])
    names = [str(name) for name in p.get("names") or []]
    single = p.get("single")
    more = count - len(names)
    if single and count == 1:
        name, stock, threshold = single["name"], int(single["stock"]), int(single["threshold"])
        if locale == "bn":
            return (
                f"{name}: আর {stock}টি আছে",
                f"স্টক আপনার সতর্কতা সীমা {threshold}-এ বা তার নিচে নেমেছে।",
            )
        return f"{name}: {stock} left", f"Stock is at or below your alert level of {threshold}."
    if locale == "bn":
        tail = f" ও আরও {more}টি" if more > 0 else ""
        return f"{count}টি পণ্যের স্টক কম", f"{', '.join(names)}{tail}।"
    tail = f" and {more} more" if more > 0 else ""
    return (
        f"{count} products at or below their low-stock level",
        f"{', '.join(names)}{tail}.",
    )


def _negative_margin(p: Params, locale: str) -> tuple[str, str]:
    count, loss, days = int(p["count"]), _money(p["loss_paisa"]), int(p["days"])
    if locale == "bn":
        return (
            f"ডেলিভারি হওয়া {count}টি পার্সেলে লোকসান",
            f"গত {days} দিনে সব খরচ জানা থাকা এই পার্সেলগুলোতে মোট {loss} লোকসান হয়েছে।",
        )
    return (
        f"{_n(count, 'delivered parcel', 'delivered parcels')} made a loss",
        f"With every cost recorded, they lost {loss} in total over the last {days} days.",
    )


def _import_failure(p: Params, locale: str) -> tuple[str, str]:
    index = 0 if locale == "en" else 1
    template = _TEMPLATE_LABEL.get(str(p.get("template")), ("import", "ইমপোর্ট"))[index]
    file = str(p.get("file") or "")
    if p["reason"] == "REJECTED_ROWS":
        rejected, created, rows = int(p["rejected"]), int(p["created"]), int(p["row_count"])
        if locale == "bn":
            return (
                f"ইমপোর্ট শেষ, {rejected}টি সারি বাদ পড়েছে",
                f"{file} থেকে {rows}টির মধ্যে {created}টি {template} সারি ইমপোর্ট হয়েছে। "
                "বাকিগুলো কেন বাদ পড়েছে দেখতে ইমপোর্টটি খুলুন।",
            )
        return (
            f"Import finished with {_n(rejected, 'rejected row', 'rejected rows')}",
            f"{created} of {rows} {template} rows from {file} were imported. "
            "Open the import to see why the others were rejected.",
        )
    if locale == "bn":
        return (
            "ইমপোর্ট শেষ হয়নি",
            f"{file} থেকে {template} ইমপোর্ট মাঝপথে থেমে গেছে। যেসব সারি তৈরি হয়েছে সেগুলো "
            "নিরাপদ; বাকিগুলো চালাতে ইমপোর্টটি খুলুন।",
        )
    return (
        "Import did not finish",
        f"The {template} import from {file} stopped before finishing. Rows already "
        "created are safe; open it to run the rest.",
    )


def _courier_account(p: Params, locale: str) -> tuple[str, str]:
    provider = _provider(p["provider"])
    if locale == "bn":
        return (
            f"{provider} অ্যাকাউন্ট আবার সংযুক্ত করতে হবে",
            f"{provider} সংরক্ষিত ক্রেডেনশিয়াল বারবার প্রত্যাখ্যান করেছে। আবার দেওয়া না "
            "পর্যন্ত এই অ্যাকাউন্ট দিয়ে বুকিং হবে না।",
        )
    return (
        f"{provider} account needs reconnecting",
        f"{provider} has repeatedly rejected the saved credentials. Booking through this "
        "account will not work until they are entered again.",
    )


def _courier_create_not_permitted(p: Params, locale: str) -> tuple[str, str]:
    provider = _provider(p["provider"])
    if locale == "bn":
        return (
            f"{provider} পার্সেল তৈরি করতে দিচ্ছে না",
            f"আপনার API key {provider} গ্রহণ করে, কিন্তু পার্সেল তৈরি করতে দেয়নি। {provider} "
            "মার্চেন্ট প্যানেলে API দিয়ে অর্ডার তৈরির অনুমতি দেখুন, তারপর কুরিয়ার পেজে "
            '"আবার যাচাই করুন" চাপুন। কিছুই বুক হয়নি।',
        )
    return (
        f"{provider} won't let ecomsbd create parcels",
        f"{provider} accepts your API key but refused to create a parcel. Check API order "
        f"creation in your {provider} merchant panel, then press Check again under "
        "Couriers. Nothing was booked.",
    )


def _returned_not_restocked(p: Params, locale: str) -> tuple[str, str]:
    count = int(p["count"])
    if locale == "bn":
        return "রিটার্ন স্টকে ফেরেনি", f"ফেরত আসা {count}টি পার্সেলের পণ্য স্টকে যোগ হয়নি।"
    return (
        "Returns not back in stock",
        f"{_n(count, 'returned parcel', 'returned parcels')} came back but "
        f"{'its items were' if count == 1 else 'their items were'} never added to stock.",
    )


def _weekly_summary(p: Params, locale: str) -> tuple[str, str]:
    profit = _money(p["contribution_profit_paisa"])
    delivered, returned = int(p["delivered_count"]), int(p["return_count"])
    cod = _money(p["cod_outstanding_paisa"])
    # V5 WP-M6.2: one line on creators when they sold something that week.
    creators = p.get("creators") if isinstance(p.get("creators"), dict) else None
    if locale == "bn":
        extra = (
            f" ক্রিয়েটর: {int(creators['delivered_orders'])}টি ডেলিভারি, "
            f"খরচ {_money(creators['commission_cost_paisa'])}।"
            if creators
            else ""
        )
        return (
            f"আপনার সপ্তাহ: {profit} লাভ",
            f"{delivered}টি ডেলিভারি, {returned}টি ফেরত। {cod} এখনো কুরিয়ারের কাছে।{extra}",
        )
    extra = (
        f" Creators: {int(creators['delivered_orders'])} delivered for "
        f"{_money(creators['commission_cost_paisa'])}."
        if creators
        else ""
    )
    return (
        f"Your week: {profit} profit",
        f"{delivered} delivered, {returned} came back. {cod} still with couriers.{extra}",
    )


def _follow_up_due(p: Params, locale: str) -> tuple[str, str]:
    count = int(p["count"])
    if locale == "bn":
        return "ফলো-আপের সময় হয়েছে", f"{count}টি ফলো-আপ বাকি আছে। কাস্টমার তালিকা দেখুন।"
    return "Customer follow-ups due", f"{count} follow-ups are due. Open your customer list."


def _po_overdue(p: Params, locale: str) -> tuple[str, str]:
    count, numbers = int(p["count"]), ", ".join(str(n) for n in p.get("numbers") or [])
    if locale == "bn":
        return (
            f"{count}টি ক্রয় আদেশের মাল আসেনি",
            f"প্রত্যাশিত তারিখ পেরিয়ে গেছে: {numbers}। সরবরাহকারীর সঙ্গে যোগাযোগ করুন।",
        )
    return (
        f"{_n(count, 'purchase order is', 'purchase orders are')} late",
        f"Past the expected date: {numbers}. Check with the supplier.",
    )


def _stockout_predicted(p: Params, locale: str) -> tuple[str, str]:
    count, names = int(p["count"]), ", ".join(str(n) for n in p.get("names") or [])
    if locale == "bn":
        return (
            f"{count}টি পণ্য শেষ হয়ে যেতে পারে",
            f"আবার অর্ডার করলেও সময়মতো আসার আগে ফুরিয়ে যাবে বলে পূর্বাভাস: {names}।",
        )
    return (
        f"{_n(count, 'item is', 'items are')} likely to run out",
        f"Forecast to sell out before a new order could arrive: {names}. Review reorders.",
    )


def _partial_pending(p: Params, locale: str) -> tuple[str, str]:
    count, days = int(p["count"]), int(p["days"])
    numbers = ", ".join(str(n) for n in p.get("numbers") or [])
    if locale == "bn":
        return (
            f"{count}টি ক্রয় আদেশের বাকি মাল আসেনি",
            f"আংশিক মাল আসার {days} দিন পরও বাকি আছে: {numbers}।",
        )
    return (
        f"{_n(count, 'purchase order is', 'purchase orders are')} partly received",
        f"The rest is still outstanding {days}+ days after the first delivery: {numbers}.",
    )


def _supplier_overdue(p: Params, locale: str) -> tuple[str, str]:
    count, amount = int(p["count"]), _money(p["amount_paisa"])
    if locale == "bn":
        return (
            f"সরবরাহকারীর {amount} পরিশোধ বাকি",
            f"{count}টি ক্রয় আদেশের পরিশোধের তারিখ পেরিয়ে গেছে।",
        )
    return (
        f"{amount} due to suppliers",
        f"{_n(count, 'purchase order is', 'purchase orders are')} past the payment due date.",
    )


_CHANNELS = {"MESSENGER": "Messenger", "WHATSAPP": "WhatsApp"}


def _chat_order_ready(p: Params, locale: str) -> tuple[str, str]:
    # No customer name or product: a push is shown on a lock screen.
    channel = _CHANNELS.get(str(p["provider"]), "Chat")
    if locale == "bn":
        return (
            f"{channel} থেকে নতুন অর্ডার পাওয়া গেছে",
            "ইনবক্সে দেখে নিশ্চিত করুন।",
        )
    return f"New order from {channel}", "Review it in the Inbox and confirm."


def _device_needs_attention(p: Params, locale: str) -> tuple[str, str]:
    if str(p.get("platform")) == "extension":
        if locale == "bn":
            return (
                "ব্রাউজার এক্সটেনশন থেকে সাড়া নেই",
                "এক দিনের বেশি সময় ধরে লিংক করা এক্সটেনশন থেকে কোনো সাড়া আসেনি। "
                "ব্রাউজারে এক্সটেনশনটি চালু আছে কিনা দেখুন।",
            )
        return (
            "A linked browser extension went quiet",
            "The linked extension has not checked in for over a day. Check that it is "
            "still installed and switched on.",
        )
    if locale == "bn":
        return (
            "লিংক করা ফোন থেকে সাড়া নেই",
            "এক দিনের বেশি সময় ধরে লিংক করা একটি ফোন থেকে কোনো সাড়া আসেনি। ফোনে অ্যাপটি "
            "খুলে নোটিফিকেশন অ্যাক্সেস চালু আছে কিনা দেখুন।",
        )
    return (
        "A linked phone went quiet",
        "A linked phone has not checked in for over a day, so new orders are not being "
        "detected on it. Open the app on that phone and check notification access.",
    )


#: (en, bn) per reason. No customer name, phone or amount: a push is shown on
#: a lock screen.
_CONFIRMATION_REASONS: dict[str, tuple[tuple[str, str], tuple[str, str]]] = {
    "REVIEW_NEEDED": (
        (
            "An order needs your confirmation",
            "We could not confirm this order with the customer. Call them, then mark it "
            "confirmed or cancelled.",
        ),
        (
            "একটি অর্ডার আপনার নিশ্চিত করা দরকার",
            "কাস্টমারের সাথে অর্ডারটি নিশ্চিত করা যায়নি। কাস্টমারকে কল করে অর্ডারটি নিশ্চিত বা বাতিল করুন।",
        ),
    ),
    "ORDER_CHANGED": (
        (
            "Customer answered, but the order changed",
            "The order was edited after we asked the customer, so their answer was not "
            "applied. Check the order and confirm it yourself.",
        ),
        (
            "কাস্টমার উত্তর দিয়েছেন, কিন্তু অর্ডার বদলেছে",
            "কাস্টমারকে জিজ্ঞেস করার পর অর্ডারটি এডিট হয়েছে, তাই উত্তরটি প্রয়োগ করা হয়নি। "
            "অর্ডারটি দেখে নিজে নিশ্চিত করুন।",
        ),
    ),
    "ORDER_NOT_DRAFT": (
        (
            "Customer answered after the order moved on",
            "The order was already confirmed or cancelled when the customer answered, so "
            "their answer was not applied. Check the order.",
        ),
        (
            "অর্ডার এগিয়ে যাওয়ার পর কাস্টমার উত্তর দিয়েছেন",
            "কাস্টমার উত্তর দেওয়ার আগেই অর্ডারটি নিশ্চিত বা বাতিল হয়ে গিয়েছিল, তাই "
            "উত্তরটি প্রয়োগ করা হয়নি। অর্ডারটি দেখে নিন।",
        ),
    ),
}


def _confirmation_needs_attention(p: Params, locale: str) -> tuple[str, str]:
    en, bn = _CONFIRMATION_REASONS.get(str(p.get("reason")), _CONFIRMATION_REASONS["REVIEW_NEEDED"])
    return bn if locale == "bn" else en


def _chat_callback_requested(_p: Params, locale: str) -> tuple[str, str]:
    """No name or number: a push is shown on a lock screen."""
    if locale == "bn":
        return (
            "কাস্টমার দোকানের সাথে কথা বলতে চান",
            "কনফার্মেশন কলে কাস্টমার ৩ চেপেছেন। কল তালিকা খুলে কাস্টমারকে কল করুন।",
        )
    return (
        "A customer wants to talk to the shop",
        "On the confirmation call the customer pressed 3. Open the call queue and call them.",
    )


def _inbound_call_routed(_p: Params, locale: str) -> tuple[str, str]:
    """No name or number: a push is shown on a lock screen."""
    if locale == "bn":
        return (
            "কাস্টমারের কল আপনার নম্বরে পাঠানো হলো",
            "একজন কাস্টমার ecomsbd-এর নম্বরে কল করেছিলেন; তাঁর খোলা অর্ডার আপনার শপে, "
            "তাই কলটি আপনার কাস্টমার যোগাযোগ নম্বরে পাঠানো হয়েছে।",
        )
    return (
        "A customer's call was sent to your number",
        "A customer called the ecomsbd number; their open order is with your shop, "
        "so the call went to your customer contact number.",
    )


def _seller_feedback(p: Params, locale: str) -> tuple[str, str]:
    """Only the operator's own shop gets it: the shop and an excerpt are fine."""
    shop = str(p.get("shop") or "").strip() or "?"
    excerpt = str(p.get("excerpt") or "").strip()
    reference = str(p.get("reference") or "").strip()
    if locale == "bn":
        return (f"নতুন ফিডব্যাক: {shop}", f"{reference} · {excerpt}")
    return (f"New feedback: {shop}", f"{reference} · {excerpt}")


def _support_reply(p: Params, locale: str) -> tuple[str, str]:
    """The answer itself, as support wrote it."""
    reference = str(p.get("reference") or "").strip()
    text = str(p.get("text") or "").strip()
    if locale == "bn":
        return (f"ecomsbd সাপোর্টের উত্তর ({reference})", text)
    return (f"ecomsbd support answered ({reference})", text)


def _staff_alert(p: Params, locale: str) -> tuple[str, str]:
    """Only the operator's own shop gets it."""
    shop = str(p.get("shop") or "").strip() or "?"
    what = str(p.get("what") or "").strip()
    if str(p.get("kind")) == "PAYMENT":
        if locale == "bn":
            return (f"নতুন পেমেন্ট যাচাই করুন: {shop}", what)
        return (f"New payment to check: {shop}", what)
    if str(p.get("kind")) == "HIRE_HELD":
        if locale == "bn":
            return (f"হায়ারের পেমেন্ট আটকে আছে: {shop}", what)
        return (f"A hire's payment waits: {shop}", what)
    if str(p.get("kind")) == "ONLINE_PAYMENT":
        if locale == "bn":
            return (f"অনলাইন পেমেন্ট দেখুন: {shop}", what)
        return (f"Online payment to look at: {shop}", what)
    if str(p.get("kind")) == "BALANCE_CLOSING":
        if locale == "bn":
            return (f"শপ বন্ধ হচ্ছে, ব্যালেন্সে টাকা আছে: {shop}", what)
        return (f"A shop with a balance is closing: {shop}", what)
    if str(p.get("kind")) == "ONLINE_STRANDED":
        if locale == "bn":
            return ("অনলাইন পেমেন্ট যাচাই করা যাচ্ছে না", what)
        return ("Online payments cannot be checked", what)
    if locale == "bn":
        return (f"ভেরিফিকেশনের নতুন অনুরোধ: {shop}", "অ্যাডমিন প্যানেল খুলে দেখুন।")
    return (f"New account to verify: {shop}", "Open the staff panel.")


def _voice_provider_balance_low(p: Params, locale: str) -> tuple[str, str]:
    """Only the operator's own shop gets it."""
    provider = str(p.get("provider") or "").strip() or "AwajDigital"
    fallback = str(p.get("fallback") or "").strip()
    if locale == "bn":
        then = f"কলগুলো এখন {fallback} দিয়ে যাচ্ছে।" if fallback else "কলগুলো বিক্রেতার কাছে যাচ্ছে।"
        return (f"{provider} রিচার্জ করুন", f"ব্যালেন্স কম, তাই {provider} কল নেয়নি। {then}")
    then = f"Calls go through {fallback} meanwhile." if fallback else "Calls go to the sellers."
    return (f"Top up {provider}", f"{provider} refused a call for low balance. {then}")


def _tts_quota_exceeded(p: Params, locale: str) -> tuple[str, str]:
    """Only the operator's own shop gets it."""
    provider = str(p.get("provider") or "").strip() or "TTS"
    if locale == "bn":
        return (
            f"{provider} টেক্সট-টু-স্পিচের কোটা শেষ",
            f"{provider} নতুন রেকর্ডিং বানায়নি। নিজের ইন্ট্রো নেই এমন দোকানে এখন দোকানের নাম ছাড়া "
            "সাধারণ ইন্ট্রো বাজছে।",
        )
    return (
        f"{provider} text-to-speech quota reached",
        f"{provider} refused a new recording. Shops without their own intro play the generic "
        "one (no shop name) meanwhile.",
    )


def _plan_name(p: Params, locale: str) -> str:
    """The Pricing Book's name for the plan. Notices stored before the names were kept
    carry only the code, so they take the seeded name; a code is never shown."""
    from app.pricing.seed import PLANS

    named = PLANS.get(str(p.get("plan") or ""), {})
    return str(p.get(f"plan_{locale}") or p.get("plan_en") or named.get(f"name_{locale}") or "")


def _billing_payment_reviewed(p: Params, locale: str) -> tuple[str, str]:
    """No TrxID, number or rejection text: a push is shown on a lock screen."""
    plan = _plan_name(p, locale)
    until = str(p.get("valid_until") or "")
    pack = p.get(f"pack_{locale}") or p.get("pack_en")
    amount = f"৳{int(p.get('amount_paisa') or 0) / 100:,.0f}"
    if str(p.get("purpose")) == "BALANCE" and str(p.get("state")) == "APPROVED":
        if locale == "bn":
            return "ব্যালেন্সে টাকা যোগ হয়েছে", f"{amount} আপনার শপের ব্যালেন্সে যোগ হয়েছে।"
        return "Money added to your balance", f"{amount} is in your shop's balance."
    if str(p.get("method")) == "BALANCE":
        if locale == "bn":
            return (
                f"{plan} প্ল্যান নবায়ন হয়েছে",
                f"ব্যালেন্স থেকে {amount} নেওয়া হয়েছে। মেয়াদ {until} পর্যন্ত।",
            )
        return (
            f"Your {plan} plan was renewed",
            f"{amount} came from your balance. It runs to {until}.",
        )
    if pack and str(p.get("state")) == "APPROVED":
        if locale == "bn":
            return "পেমেন্ট গ্রহণ করা হয়েছে", f"{pack} যোগ হয়েছে, {until} পর্যন্ত চলবে।"
        return "Payment approved", f"{pack} added. Use them by {until}."
    if str(p.get("state")) == "APPROVED":
        if locale == "bn":
            return (
                "পেমেন্ট গ্রহণ করা হয়েছে",
                f"আপনার {plan} প্ল্যান চালু হয়েছে, মেয়াদ {until} পর্যন্ত।",
            )
        return "Payment approved", f"Your {plan} plan is active until {until}."
    if locale == "bn":
        return (
            "পেমেন্ট যাচাই করা যায়নি",
            "আপনার বিকাশ/নগদ পেমেন্টটি গ্রহণ করা যায়নি। কারণ দেখতে বিলিং খুলুন।",
        )
    return (
        "Payment not approved",
        "We could not accept your bKash/Nagad payment. Open Billing to see why.",
    )


def _ad_bonus(p: Params, locale: str) -> tuple[str, str]:
    sms, calls = int(p["sms"]), int(p["calls"])
    if locale == "bn":
        gifts = [f"+{n:,} {unit}" for n, unit in ((sms, "এসএমএস"), (calls, "কল")) if n]
        return (
            f"আপনার বিজ্ঞাপন থেকে পেলেন {' ও '.join(gifts)}",
            "গত মাসের ক্রিয়েটর ডিলের জন্য, এই মাসে ব্যবহার করুন।",
        )
    gifts = [f"+{n:,} {unit}" for n, unit in ((sms, "SMS"), (calls, "calls")) if n]
    return (
        f"Your ads earned you {' and '.join(gifts)}",
        "For last month's creator deals. Use them this month.",
    )


def _credits_low(p: Params, locale: str) -> tuple[str, str]:
    """``kind`` SMS or CALLS; ``level`` 0 (used up) or the warning share (20)."""
    sms, gone, bn = str(p["kind"]) == "SMS", int(p["level"]) == 0, locale == "bn"
    if bn:
        what = "এসএমএস" if sms else "কল"
        if gone:
            then = (
                "ক্যাম্পেইন থেমে আছে, টপ-আপ করলে আবার চলবে।"
                if sms
                else "অটো-কল এখন হাতে কনফার্ম করার তালিকায় যাবে।"
            )
            return f"এই মাসের {what} শেষ", f"{then} টপ-আপ করুন।"
        return f"{what} প্রায় শেষ", f"এই মাসের {p['level']}% বা তার কম বাকি। টপ-আপ করুন।"
    what = "SMS" if sms else "calls"
    if gone:
        then = (
            "Campaigns are paused until you top up."
            if sms
            else "Auto-calls now go to your manual confirmation list."
        )
        return f"Out of {what} this month", f"{then} Top up to continue."
    return f"{what.capitalize() if not sms else what} running low", (
        f"{p['level']}% or less of this month's {what} is left. Top up to keep going."
    )


def _auto_renewal(p: Params, name: str, day: str, *, bn: bool) -> tuple[str, str]:
    """A plan that renews from the balance: ``AUTO_RENEW`` (in 3 days), ``AUTO_SHORT`` (in 3 days,
    but money is missing), ``AUTO_FAILED`` (money was missing) and ``AUTO_CONFIRM`` (the plan or
    its price is not what the owner agreed to)."""
    event = str(p["event"])
    price, short = (
        f"৳{int(p.get(key) or 0) / 100:,.0f}" for key in ("amount_paisa", "short_paisa")
    )
    if event == "AUTO_RENEW":
        if bn:
            return (
                f"{name} প্ল্যান {day} নবায়ন হবে",
                f"ব্যালেন্স থেকে {price} নেওয়া হবে। না চাইলে আগে বন্ধ করুন।",
            )
        return (
            f"Your {name} plan renews on {day}",
            f"{price} will come from your balance. Turn it off before then if you do not want it.",
        )
    if event == "AUTO_SHORT":
        if bn:
            return (
                f"ব্যালেন্সে {short} কম আছে",
                f"{name} প্ল্যান {day} নবায়ন হতে {price} লাগবে। তার আগে টাকা যোগ করুন।",
            )
        return (
            f"Your balance is {short} short",
            f"Your {name} plan renews on {day} for {price}. Add money before then.",
        )
    if event == "AUTO_FAILED":
        if bn:
            return (
                f"{name} প্ল্যান নবায়ন হয়নি",
                f"ব্যালেন্সে {short} কম। {day}-এর মধ্যে যোগ করলে নিজে থেকেই নবায়ন হবে।",
            )
        return (
            f"Your {name} plan was not renewed",
            f"Your balance is {short} short. Add it by {day} and the plan renews by itself.",
        )
    if bn:
        return (
            f"{name} প্ল্যানের নবায়ন নিশ্চিত করুন",
            f"প্ল্যান বা দাম বদলেছে। {day}-এর মধ্যে আবার নিশ্চিত করুন, নইলে টাকা নেওয়া হবে না।",
        )
    return (
        f"Confirm the renewal of your {name} plan",
        f"The plan or its price has changed. Confirm again by {day}. Nothing is taken without your yes.",
    )


def _plan_update(p: Params, locale: str) -> tuple[str, str]:
    """``event`` RENEW_DUE (ends in 3 days), LOWERED (staff moved the shop to the plan named) or
    ENDED (back on Free); ``name_en``/``name_bn``."""
    bn, event = locale == "bn", str(p["event"])
    name = str(p["name_bn" if bn else "name_en"])
    day = day_text(str(p["date"]), "bn" if bn else "en") if p.get("date") else ""
    if event == "RENEW_DUE":
        if bn:
            return f"{name} প্ল্যান {day} শেষ হবে", "চালু রাখতে আবার পেমেন্ট করুন। ৩ দিন বাড়তি সময় থাকবে।"
        return (
            f"Your {name} plan ends on {day}",
            "Pay again to keep it. You have 3 extra days after that.",
        )
    if event.startswith("AUTO_"):
        return _auto_renewal(p, name, day, bn=bn)
    if event == "LOWERED":
        if bn:
            return (
                f"আপনি এখন {name} প্ল্যানে",
                "ecomsbd সাপোর্ট আপনার প্ল্যান বদলেছে। শেষ হওয়ার তারিখ আগেরটাই আছে।",
            )
        return (
            f"You are on the {name} plan now",
            "ecomsbd support changed your plan. The end date is the same.",
        )
    if event == "TRIAL_ENDED":
        if bn:
            return f"{name} ট্রায়াল শেষ", "আপনি এখন ফ্রি প্ল্যানে। চালিয়ে যেতে প্ল্যান নিন।"
        return f"Your {name} trial ended", "You are on Free now. Subscribe to keep the lower fee."
    if bn:
        return f"{name} প্ল্যান শেষ", "আপনি এখন ফ্রি প্ল্যানে। আপনার সব তথ্য আগের মতোই আছে।"
    return f"Your {name} plan ended", "You are on Free now. All your data stays as it was."


def _promotion_update(p: Params, locale: str) -> tuple[str, str]:
    """``REWARD`` for a seller; ``EXHAUSTED`` and ``HELD`` for the operator."""
    event, bn = str(p["event"]), locale == "bn"
    name = str(p["name_bn" if bn else "name_en"])
    if event == "REWARD":
        cap = f"৳{int(p['cap_paisa']) / 100:,.0f}"
        if bn:
            return (
                "একটি ডিলে ফি ছাড় পেলেন",
                f"আমন্ত্রণের পুরস্কার: পরের একটি ডিলে ecomsbd ফি নেই, {cap} পর্যন্ত।",
            )
        return (
            "You earned a deal free of the fee",
            f"Your invite reward: no ecomsbd fee on your next deal, up to {cap}.",
        )
    if event == "HELD":
        if bn:
            return f"পর্যালোচনা দরকার: {name}", "একটি ছাড় আটকে রাখা হয়েছে। অ্যাডমিনে দেখুন।"
        return f"To review: {name}", "A discount is on hold. Decide it in the admin console."
    if bn:
        return f"অফারের সীমা শেষ: {name}", "বাজেট বা ব্যবহারের সীমা শেষ, তাই অফারটি থেমে গেছে।"
    return f"Offer used up: {name}", "Its budget or number of uses ran out, so it has stopped."


_MONTHS = {
    "en": "January February March April May June July August September October November December",
    "bn": "জানুয়ারি ফেব্রুয়ারি মার্চ এপ্রিল মে জুন জুলাই আগস্ট সেপ্টেম্বর অক্টোবর নভেম্বর ডিসেম্বর",
}


def day_text(iso: str, locale: str) -> str:
    """``2027-02-01`` as ``1 February 2027``."""
    year, month, day = (int(part) for part in iso.split("-"))
    text = f"{day} {_MONTHS[locale].split()[month - 1]} {year}"
    return text.translate(_BN_DIGITS) if locale == "bn" else text


def _pricing_changed(p: Params, locale: str) -> tuple[str, str]:
    """``date`` is empty once the new prices are in force; ``sms`` and ``calls`` are the free
    month, sent only when that is what changes."""
    old, new = (f"{int(p[key]) / 100:g}%" for key in ("old_fee_bps", "new_fee_bps"))
    bn = locale == "bn"
    day = day_text(str(p["date"]), "bn" if bn else "en") if p.get("date") else None
    creator = bool(p.get("creator"))
    # Older stored notices have no withdrawal fee.
    payout_old, payout_new = (int(p.get(f"{w}_payout_fee_bps") or 0) for w in ("old", "new"))
    payout = creator and payout_old != payout_new
    text = []
    if bn:
        title = f"{day} থেকে নতুন দাম" if day else "ecomsbd-এর দাম বদলেছে"
        if old != new:
            whose = "ক্রিয়েটর ফি" if creator else "ecomsbd ফি"
            vat = "" if creator else ", ভ্যাট সহ"
            text.append(f"{whose} {old} থেকে {new}{vat}। আগের ডিলের ফি বদলাবে না।")
        if payout:
            start = f"{day} থেকে " if day else ""
            kept = f"{payout_new / 100:g}% ফি কাটা হবে, ভ্যাট সহ" if payout_new else "কোনো ফি নেই"
            text.append(
                f"{start}ecomsbd ব্যালেন্স থেকে টাকা তুললে {kept}। দোকান সরাসরি টাকা দিলে কোনো ফি নেই।"
            )
        if p.get("sms") is not None and not creator:
            text.append(
                f"প্রতি মাসে {p['sms']}টি এসএমএস আর {p['calls']}টি কল ফ্রি। ক্রিয়েটর ডিল করলে আরও পাবেন।"
            )
        if p.get("plans") and not creator:
            parts = [
                f"{x['name_bn']} (৳{x['price_paisa'] // 100:,}) নিলে {'ফি ' if not i and old != new else ''}"
                f"{x['fee_bps'] / 100:g}%"
                for i, x in enumerate(p["plans"])
            ]
            # Name the fee: alone, "গ্রোথ নিলে ৭%" does not say what is 7 %.
            lead = "" if old != new else f"প্ল্যানে ecomsbd ফি {old} থেকে কমে: "
            text.append(lead + ", ".join(parts) + "। ওয়ার্কস্টেশন সবার জন্য ফ্রি থাকবে।")
        # Bangla digits all through, not only in the plans line.
        body = " ".join(text).translate(_BN_DIGITS)
        return title, body or "ফ্রি সীমা বা প্যাকের দাম বদলেছে। বিস্তারিত দেখতে খুলুন।"
    title = f"New prices from {day}" if day else "ecomsbd prices have changed"
    if old != new:
        whose = "The creator fee" if creator else "The ecomsbd fee"
        verb = "goes" if day else "went"
        vat = "" if creator else ", VAT included"
        text.append(
            f"{whose} {verb} from {old} to {new}{vat}. Deals you already have keep their fee."
        )
    if payout:
        start = f"From {day}, ecomsbd" if day else "ecomsbd now"
        kept = (
            f"keeps {payout_new / 100:g}% of each withdrawal, VAT included"
            if payout_new
            else "keeps nothing of a withdrawal"
        )
        text.append(f"{start} {kept}. Nothing is taken when a shop pays you directly.")
    if p.get("sms") is not None and not creator:
        text.append(
            f"Every month has {p['sms']} free SMS and {p['calls']} free calls. "
            "Creator deals give you more."
        )
    if p.get("plans") and not creator:
        # "Growth (৳499) brings the fee to 7%, Pro (৳1,499) to 5%." When the fee itself does
        # not change, a lead sentence names it, so the plans line never starts with "it".
        verb = "brings the fee to" if old != new else "to"
        parts = [
            f"{x['name_en']} (৳{x['price_paisa'] // 100:,}) {verb if not i else 'to'} "
            f"{x['fee_bps'] / 100:g}%"
            for i, x in enumerate(p["plans"])
        ]
        lead = "" if old != new else f"Plans lower the ecomsbd fee from {old}: "
        text.append(lead + ", ".join(parts) + ". The workstation stays free.")
    return title, " ".join(text) or "Free limits or pack prices changed. Open to see them."


def _automation(p: Params, locale: str) -> tuple[str, str]:
    return str(p[f"title_{locale}"]), str(p[f"text_{locale}"])


_MARKET_EN: dict[str, tuple[str, str]] = {
    "APPLICATION_RECEIVED": ("New creator application", "{who} wants to promote {deal}."),
    "APPLICATION_DECLINED": (
        "Application not accepted",
        "{who} did not accept your application for {deal}.",
    ),
    "INVITE_RECEIVED": ("{who} invited you", "Promote {deal} and earn on every delivered order."),
    "INVITE_DECLINED": ("Invite declined", "{who} declined your invite for {deal}."),
    "STARTED": ("New deal started", "{who} and you started {deal}. The link and code are ready."),
    "PAUSED": ("Deal paused", "{who} paused {deal}."),
    "RESUMED": ("Deal resumed", "{who} resumed {deal}."),
    "ENDED": ("Deal ended", "{who} ended {deal}."),
    "LISTING_PAUSED": (
        "Deal paused for now",
        "New clicks on your link do not count until {deal} from {who} is back.",
    ),
    "LISTING_LIVE": (
        "Deal is live again",
        "Clicks on your link count again: {deal} from {who}.",
    ),
    "TAKEN_DOWN": (
        "Your deal was taken down",
        "{who} took {deal} down. Open your deals to read why.",
    ),
    "TERMS_UPDATED": ("Better terms", "The terms of {deal} changed in your favour."),
    "TERMS_PENDING": (
        "Terms change coming",
        "The terms of {deal} will change. Open the deal to see what changes and from which day.",
    ),
    "TERMS_REDUCED": (
        "Terms changed",
        "The terms of {deal} changed. Open the deal to see what you earn now.",
    ),
    "TERMS_ACCEPTED": ("New terms accepted", "{who} accepted the new terms of {deal}."),
    "SAMPLE_REQUESTED": ("Sample requested", "{who} asked for a free sample of {deal}."),
    "SAMPLE_APPROVED": ("Sample approved", "{who} is sending you a sample of {deal}."),
    "SAMPLE_DECLINED": ("Sample declined", "{who} declined your sample request for {deal}."),
    "FIRST_CLICK": ("First click on your link", "Someone opened your {deal} link. Keep sharing!"),
    "CLAIM_SUBMITTED": (
        "Order claimed by a creator",
        "{who} says an order of {deal} came from them. Check it.",
    ),
    "CLAIM_APPROVED": ("Claim approved", "{who} approved your claim for {deal}."),
    "CLAIM_DECLINED": ("Claim declined", "{who} declined your claim for {deal}."),
    "ATTRIBUTED": (
        "New order from your link",
        "An order of {deal} counts for you. Commission comes on delivery.",
    ),
    "EARNED": (
        "{amount} earned 🎉",
        "The {deal} order was delivered. Released on {date} after the return hold.",
    ),
    "RELEASABLE": (
        "{amount} released",
        "The return hold on your {deal} sale is over: the money is due to you.",
    ),
    "VOIDED": (
        "No commission on an order",
        "An order of {deal} was cancelled or returned, so it earns no commission.",
    ),
    "CLAWBACK": (
        "A sale came back",
        "An order of {deal} was returned after release; {amount} comes off your next money.",
    ),
    "FIRST_SALE": (
        "First delivered sale via a creator",
        "{who} sold {deal}: the first delivered order on this deal.",
    ),
    "PARTIAL_ITEMS_UNKNOWN": (
        "Say which items were delivered",
        "A partly delivered {deal} order needs its item counts before the creator's commission.",
    ),
    # WP-M4: statements, fee invoices, wallet, payouts, disputes
    "STATEMENT_DUE": (
        "Creator statement: pay {amount}",
        "Pay {who} {amount} by {date}, then tap Mark paid.",
    ),
    "STATEMENT_READY": (
        "Weekly statement: {amount} due to you",
        "{who} pays you {amount} by {date}. Tap Received when it arrives.",
    ),
    "STATEMENT_PAID_MARKED": (
        "{who} says {amount} is paid",
        "Check your account and tap Received (or Not received).",
    ),
    "STATEMENT_SETTLED": ("Payment confirmed", "{who} confirmed receiving {amount}."),
    "STATEMENT_AUTO_CONFIRMED": (
        "Statement settled",
        "The {amount} statement from {who} was confirmed after 7 days.",
    ),
    "STATEMENT_OVERDUE": (
        "Creator payment overdue",
        "Pay {who} {amount}: your deals take no new creators until it is paid.",
    ),
    "STATEMENT_LATE": (
        "{who} is late with {amount}",
        "The payment is overdue. Open the statement if you were not paid.",
    ),
    "FEE_INVOICE": (
        "Marketplace fee: {amount}",
        "Pay by {date} with a bKash/Nagad TrxID in Creators → Money.",
    ),
    "FEE_OVERDUE": (
        "Marketplace fee overdue",
        "Your deals take no new creators until the {amount} fee is paid.",
    ),
    "FEE_PAID": ("Fee payment approved", "Your {amount} marketplace fee is paid. Thank you!"),
    "DEPOSIT_RECEIVED": ("{amount} added to your wallet", "Creator commissions are paid from it."),
    "FUNDING_LOW": (
        "Add money to your creator wallet",
        "Your deals are paused until the wallet covers creator commissions.",
    ),
    "FUNDING_PENDING": (
        "Seller funding pending",
        "{who} has to add money before your {amount} can be released.",
    ),
    "PAYOUT_PAID": ("{amount} sent to you", "Your withdrawal is on its way."),
    "PAYOUT_FAILED": (
        "Withdrawal failed",
        "{amount} is back in your balance. Check your receive method and try again.",
    ),
    "DISPUTE_OPENED": ("New dispute", "{who} opened a dispute. Answer within 72 hours."),
    "DISPUTE_RESPONDED": ("Dispute answered", "{who} answered your dispute."),
    "DISPUTE_MESSAGE": ("New note on a dispute", "{who} added a note to the dispute."),
    "DISPUTE_EVIDENCE": ("New evidence on a dispute", "{who} added a picture to the dispute."),
    "DISPUTE_ESCALATED": (
        "Dispute sent to ecomsbd",
        "Our team now reviews the dispute with {who}. The money involved stays on hold.",
    ),
    "DISPUTE_RESOLVED": (
        "Dispute decided",
        "The dispute with {who} is decided. Open it to read why.",
    ),
    "DISPUTE_WITHDRAWN": ("Dispute withdrawn", "{who} withdrew the dispute."),
    # WP-M6.1
    "LEVEL_UP": (
        "Level up: Level {level}",
        "Your delivered orders moved you up. See what Level {level} unlocks in the Studio.",
    ),
    # WP-M6.4 sponsored posts (no amounts: the deal chat shows them)
    "SPONSOR_ACCEPTED": (
        "Sponsored post accepted",
        "{who} accepted your sponsored offer for {deal}. The post comes within the agreed days.",
    ),
    "SPONSOR_DECLINED": (
        "Sponsored offer declined",
        "{who} declined your sponsored offer for {deal}. The money is back in your wallet.",
    ),
    "SPONSOR_WITHDRAWN": (
        "Sponsored offer withdrawn",
        "{who} took back the sponsored offer for {deal}.",
    ),
    "SPONSOR_EXPIRED": (
        "Sponsored offer expired",
        "Nobody answered your sponsored offer for {deal}. The money is back in your wallet.",
    ),
    "SPONSOR_POST_SUBMITTED": (
        "A post to check",
        "{who} posted for {deal}. Approve it or ask for changes within 3 days.",
    ),
    "SPONSOR_CHANGES_REQUESTED": (
        "Changes asked",
        "{who} asked for changes to your {deal} post. Open the chat to read them.",
    ),
    "SPONSOR_CANCELLED": (
        "Sponsored post given up",
        "{who} will not post for {deal}. The money is back in your wallet.",
    ),
    "SPONSOR_RELEASED": (
        "Sponsored fee released 🎉",
        "The fee for your {deal} post is in your balance.",
    ),
    "SPONSOR_AUTO_APPROVED": (
        "Post approved automatically",
        "The {deal} post by {who} waited 3 days without an answer, so its fee was paid.",
    ),
    "SPONSOR_REFUNDED": (
        "Sponsored post ended",
        "There is no approved post for {deal}: the fee went back to the seller's wallet.",
    ),
}
_MARKET_BN: dict[str, tuple[str, str]] = {
    "APPLICATION_RECEIVED": ("নতুন ক্রিয়েটর আবেদন", "{who} {deal} প্রচার করতে চান।"),
    "APPLICATION_DECLINED": ("আবেদন গ্রহণ হয়নি", "{who} {deal}-এর জন্য আপনার আবেদন গ্রহণ করেননি।"),
    "INVITE_RECEIVED": (
        "{who} আপনাকে আমন্ত্রণ জানিয়েছে",
        "{deal} প্রচার করুন, প্রতিটি ডেলিভারি হওয়া অর্ডারে আয় করুন।",
    ),
    "INVITE_DECLINED": ("আমন্ত্রণ ফিরিয়ে দিয়েছেন", "{who} {deal}-এর আমন্ত্রণ নেননি।"),
    "STARTED": ("নতুন ডিল শুরু", "{who} ও আপনার {deal} ডিল শুরু হয়েছে। লিংক ও কোড তৈরি।"),
    "PAUSED": ("ডিল থামানো হয়েছে", "{who} {deal} থামিয়েছেন।"),
    "RESUMED": ("ডিল আবার চালু", "{who} {deal} আবার চালু করেছেন।"),
    "ENDED": ("ডিল শেষ", "{who} {deal} শেষ করেছেন।"),
    "LISTING_PAUSED": (
        "ডিল আপাতত থামানো",
        "আপনার লিংকের নতুন ক্লিক এখন গোনা হবে না: {who}-এর {deal} থামানো আছে।",
    ),
    "LISTING_LIVE": (
        "ডিল আবার চালু",
        "আপনার লিংকের ক্লিক আবার গোনা হচ্ছে: {who}-এর {deal}।",
    ),
    "TAKEN_DOWN": (
        "আপনার ডিল নামানো হয়েছে",
        "{who} {deal} নামিয়ে দিয়েছে। কারণ দেখতে আপনার ডিলগুলো খুলুন।",
    ),
    "TERMS_UPDATED": ("আরও ভালো শর্ত", "{deal}-এর শর্ত আপনার পক্ষে বদলেছে।"),
    "TERMS_PENDING": (
        "শর্ত বদলাচ্ছে",
        "{deal}-এর শর্ত বদলাবে। কী বদলাবে আর কবে থেকে, ডিল খুলে দেখুন।",
    ),
    "TERMS_REDUCED": ("শর্ত বদলেছে", "{deal}-এর শর্ত বদলেছে। এখন কত আয় হবে, ডিল খুলে দেখুন।"),
    "TERMS_ACCEPTED": ("নতুন শর্ত মেনে নিয়েছেন", "{who} {deal}-এর নতুন শর্ত মেনে নিয়েছেন।"),
    "SAMPLE_REQUESTED": ("স্যাম্পল চাওয়া হয়েছে", "{who} {deal}-এর একটি ফ্রি স্যাম্পল চেয়েছেন।"),
    "SAMPLE_APPROVED": ("স্যাম্পল অনুমোদিত", "{who} আপনাকে {deal}-এর স্যাম্পল পাঠাচ্ছেন।"),
    "SAMPLE_DECLINED": ("স্যাম্পল দেওয়া হচ্ছে না", "{who} {deal}-এর স্যাম্পল অনুরোধ নেননি।"),
    "FIRST_CLICK": ("আপনার লিংকে প্রথম ক্লিক", "কেউ আপনার {deal} লিংক খুলেছেন। শেয়ার করতে থাকুন!"),
    "CLAIM_SUBMITTED": (
        "ক্রিয়েটর অর্ডার দাবি করেছেন",
        "{who} বলছেন {deal}-এর একটি অর্ডার তাঁর থেকে এসেছে। দেখে নিন।",
    ),
    "CLAIM_APPROVED": ("দাবি অনুমোদিত", "{who} {deal}-এর জন্য আপনার দাবি অনুমোদন করেছেন।"),
    "CLAIM_DECLINED": ("দাবি গ্রহণ হয়নি", "{who} {deal}-এর জন্য আপনার দাবি নেননি।"),
    "ATTRIBUTED": ("আপনার লিংক থেকে নতুন অর্ডার", "{deal}-এর একটি অর্ডার আপনার নামে। ডেলিভারি হলে কমিশন।"),
    "EARNED": (
        "{amount} আয় হয়েছে 🎉",
        "{deal}-এর অর্ডার ডেলিভারি হয়েছে। রিটার্ন সুরক্ষার পর {date} তারিখে release হবে।",
    ),
    "RELEASABLE": ("{amount} release হয়েছে", "আপনার {deal} বিক্রির হোল্ড শেষ: টাকা এখন আপনার পাওনা।"),
    "VOIDED": ("একটি অর্ডারে কমিশন নেই", "{deal}-এর একটি অর্ডার বাতিল বা ফেরত হয়েছে, তাই কমিশন নেই।"),
    "CLAWBACK": (
        "একটি বিক্রি ফেরত এসেছে",
        "release-এর পর {deal}-এর অর্ডার ফেরত এসেছে; পরের টাকা থেকে {amount} কাটা হবে।",
    ),
    "FIRST_SALE": (
        "ক্রিয়েটরের মাধ্যমে প্রথম ডেলিভারি",
        "{who} {deal} বিক্রি করেছেন: এই ডিলের প্রথম ডেলিভারি হওয়া অর্ডার।",
    ),
    "PARTIAL_ITEMS_UNKNOWN": (
        "কোন পণ্য ডেলিভারি হয়েছে জানান",
        "{deal}-এর আংশিক ডেলিভারি হওয়া অর্ডারে ক্রিয়েটরের কমিশনের আগে পণ্যের সংখ্যা লাগবে।",
    ),
    "STATEMENT_DUE": (
        "ক্রিয়েটর স্টেটমেন্ট: {amount} দিন",
        "{date}-এর মধ্যে {who}-কে {amount} দিন, তারপর 'পেমেন্ট দিয়েছি' চাপুন।",
    ),
    "STATEMENT_READY": (
        "সাপ্তাহিক স্টেটমেন্ট: আপনার পাওনা {amount}",
        "{who} {date}-এর মধ্যে আপনাকে {amount} দেবেন। টাকা পেলে 'পেয়েছি' চাপুন।",
    ),
    "STATEMENT_PAID_MARKED": (
        "{who} বলছেন {amount} দেওয়া হয়েছে",
        "আপনার অ্যাকাউন্ট দেখে 'পেয়েছি' (বা 'পাইনি') চাপুন।",
    ),
    "STATEMENT_SETTLED": ("পেমেন্ট নিশ্চিত", "{who} {amount} পাওয়া নিশ্চিত করেছেন।"),
    "STATEMENT_AUTO_CONFIRMED": (
        "স্টেটমেন্ট মিটে গেছে",
        "{who}-এর {amount} স্টেটমেন্ট ৭ দিন পর নিজে থেকে নিশ্চিত হয়েছে।",
    ),
    "STATEMENT_OVERDUE": (
        "ক্রিয়েটরের পেমেন্ট বাকি",
        "{who}-কে {amount} দিন: না দেওয়া পর্যন্ত আপনার ডিলে নতুন ক্রিয়েটর যোগ হবে না।",
    ),
    "STATEMENT_LATE": (
        "{who}-এর {amount} দেরি হচ্ছে",
        "পেমেন্টের সময় পার হয়েছে। টাকা না পেলে স্টেটমেন্ট খুলে জানান।",
    ),
    "FEE_INVOICE": (
        "মার্কেটপ্লেস ফি: {amount}",
        "{date}-এর মধ্যে Creators → Money থেকে বিকাশ/নগদ TrxID দিয়ে পরিশোধ করুন।",
    ),
    "FEE_OVERDUE": (
        "মার্কেটপ্লেস ফি বাকি",
        "{amount} ফি না দেওয়া পর্যন্ত আপনার ডিলে নতুন ক্রিয়েটর যোগ হবে না।",
    ),
    "FEE_PAID": ("ফি পেমেন্ট অনুমোদিত", "আপনার {amount} মার্কেটপ্লেস ফি পরিশোধ হয়েছে। ধন্যবাদ!"),
    "DEPOSIT_RECEIVED": ("ওয়ালেটে {amount} যোগ হয়েছে", "এখান থেকে ক্রিয়েটরদের কমিশন দেওয়া হবে।"),
    "FUNDING_LOW": (
        "ক্রিয়েটর ওয়ালেটে টাকা যোগ করুন",
        "ওয়ালেটে কমিশনের টাকা না থাকা পর্যন্ত আপনার ডিলগুলো থামানো আছে।",
    ),
    "FUNDING_PENDING": (
        "সেলারের টাকা যোগ হওয়া বাকি",
        "আপনার {amount} release হওয়ার আগে {who}-কে ওয়ালেটে টাকা যোগ করতে হবে।",
    ),
    "PAYOUT_PAID": ("{amount} পাঠানো হয়েছে", "আপনার উত্তোলনের টাকা পথে আছে।"),
    "PAYOUT_FAILED": (
        "উত্তোলন হয়নি",
        "{amount} আবার আপনার ব্যালেন্সে ফিরেছে। টাকা নেওয়ার নম্বর দেখে আবার চেষ্টা করুন।",
    ),
    "DISPUTE_OPENED": ("নতুন অভিযোগ", "{who} একটি অভিযোগ করেছেন। ৭২ ঘণ্টার মধ্যে উত্তর দিন।"),
    "DISPUTE_RESPONDED": ("অভিযোগের উত্তর এসেছে", "{who} আপনার অভিযোগের উত্তর দিয়েছেন।"),
    "DISPUTE_MESSAGE": ("অভিযোগে নতুন মন্তব্য", "{who} অভিযোগে একটি মন্তব্য যোগ করেছেন।"),
    "DISPUTE_EVIDENCE": ("অভিযোগে নতুন প্রমাণ", "{who} অভিযোগে একটি ছবি যোগ করেছেন।"),
    "DISPUTE_ESCALATED": (
        "অভিযোগ ecomsbd দেখছে",
        "{who}-এর সাথে অভিযোগটি এখন আমাদের টিম দেখছে। সংশ্লিষ্ট টাকা আটকে থাকবে।",
    ),
    "DISPUTE_RESOLVED": ("অভিযোগের সিদ্ধান্ত", "{who}-এর সাথে অভিযোগের সিদ্ধান্ত হয়েছে। কারণ দেখতে খুলুন।"),
    "DISPUTE_WITHDRAWN": ("অভিযোগ তুলে নেওয়া হয়েছে", "{who} অভিযোগটি তুলে নিয়েছেন।"),
    "LEVEL_UP": (
        "লেভেল আপ: লেভেল {level}",
        "ডেলিভারি হওয়া অর্ডারে আপনি নতুন লেভেলে উঠেছেন। লেভেল {level}-এ কী খুলল, স্টুডিওতে দেখুন।",
    ),
    "SPONSOR_ACCEPTED": (
        "স্পন্সরড পোস্ট গ্রহণ করেছেন",
        "{who} {deal}-এর স্পন্সরড অফার নিয়েছেন। নির্ধারিত দিনের মধ্যে পোস্ট আসবে।",
    ),
    "SPONSOR_DECLINED": (
        "স্পন্সরড অফার নেননি",
        "{who} {deal}-এর স্পন্সরড অফার নেননি। টাকা আপনার ওয়ালেটে ফিরে এসেছে।",
    ),
    "SPONSOR_WITHDRAWN": (
        "স্পন্সরড অফার তুলে নেওয়া হয়েছে",
        "{who} {deal}-এর স্পন্সরড অফার তুলে নিয়েছেন।",
    ),
    "SPONSOR_EXPIRED": (
        "স্পন্সরড অফারের সময় শেষ",
        "{deal}-এর স্পন্সরড অফারের কেউ উত্তর দেননি। টাকা আপনার ওয়ালেটে ফিরে এসেছে।",
    ),
    "SPONSOR_POST_SUBMITTED": (
        "একটি পোস্ট দেখে নিন",
        "{who} {deal} নিয়ে পোস্ট করেছেন। ৩ দিনের মধ্যে অনুমোদন দিন বা পরিবর্তন চান।",
    ),
    "SPONSOR_CHANGES_REQUESTED": (
        "পরিবর্তন চাওয়া হয়েছে",
        "{who} আপনার {deal} পোস্টে পরিবর্তন চেয়েছেন। চ্যাট খুলে দেখুন।",
    ),
    "SPONSOR_CANCELLED": (
        "স্পন্সরড পোস্ট বাতিল",
        "{who} {deal} নিয়ে পোস্ট করবেন না। টাকা আপনার ওয়ালেটে ফিরে এসেছে।",
    ),
    "SPONSOR_RELEASED": (
        "স্পন্সরড ফি release হয়েছে 🎉",
        "আপনার {deal} পোস্টের ফি এখন আপনার ব্যালেন্সে।",
    ),
    "SPONSOR_AUTO_APPROVED": (
        "পোস্ট নিজে থেকে অনুমোদিত",
        "{who}-এর {deal} পোস্ট ৩ দিন উত্তর ছাড়া ছিল, তাই ফি দেওয়া হয়েছে।",
    ),
    "SPONSOR_REFUNDED": (
        "স্পন্সরড পোস্ট শেষ",
        "{deal}-এর কোনো অনুমোদিত পোস্ট নেই: ফি বিক্রেতার ওয়ালেটে ফিরে গেছে।",
    ),
}


def _review_update(p: Params, locale: str, job: str) -> tuple[str, str] | None:
    """The review events of a deal or a hire (``app.reviews.notify``)."""
    table = review_templates.BN if locale == "bn" else review_templates.EN
    words = table.get(str(p.get("event") or ""))
    if words is None:
        return None
    days = str(p.get("days") or "")
    values = {
        "who": str(p.get("who") or "").strip() or ("একজন" if locale == "bn" else "Someone"),
        "job": job,
        "days": days.translate(_BN_DIGITS) if locale == "bn" else days,
    }
    return words[0].format(**values), words[1].format(**values)


def _market_deal_update(p: Params, locale: str) -> tuple[str, str]:
    """Names of the deal and the other workspace only: no amounts, no customers."""
    table = _MARKET_BN if locale == "bn" else _MARKET_EN
    event = str(p.get("event") or "")
    title, body = table.get(event, table["STARTED"])
    who = str(p.get("who") or "").strip() or ("একজন" if locale == "bn" else "Someone")
    deal = str((p.get("deal_bn") if locale == "bn" else None) or p.get("deal") or "").strip()
    deal = deal or ("ডিলটি" if locale == "bn" else "the deal")
    if (review := _review_update(p, locale, deal)) is not None:
        return review
    amount = format_bdt(int(p.get("amount_paisa") or 0)) if p.get("amount_paisa") else ""
    values = {
        "who": who,
        "deal": deal,
        "amount": amount,
        "date": str(p.get("date") or ""),
        "level": str(p.get("level") or ""),
    }
    return title.format(**values), body.format(**values)


def _hire_update(p: Params, locale: str) -> tuple[str, str]:
    """The other side's name and the job's title only."""
    table = hire_templates.BN if locale == "bn" else hire_templates.EN
    job = str(p.get("job") or "").strip() or ("কাজটি" if locale == "bn" else "The job")
    if (review := _review_update(p, locale, job)) is not None:
        return review
    event = str(p.get("event") or "HIRE_OFFERED")
    title, body = table[event]
    if event == "HIRE_SETTLED" and p.get("review"):
        body = review_templates.HIRE_SETTLED["bn" if locale == "bn" else "en"]
    values = {
        "who": str(p.get("who") or "").strip() or ("একজন" if locale == "bn" else "Someone"),
        "job": job,
    }
    return title.format(**values), body.format(**values)


def _market_message(p: Params, locale: str) -> tuple[str, str]:
    """Never the message text: a push is shown on a lock screen."""
    who = str(p.get("who") or "").strip() or ("একজন" if locale == "bn" else "Someone")
    deal = str((p.get("deal_bn") if locale == "bn" else None) or p.get("deal") or "").strip()
    kind = str(p.get("kind") or "")
    offer = kind == "OFFER"
    sponsored = kind == "SPONSORED"
    if locale == "bn":
        if sponsored:
            title = f"{who}-এর স্পন্সরড পোস্টের অফার"
        else:
            title = f"{who}-এর নতুন অফার" if offer else f"{who}-এর নতুন মেসেজ"
        return title, (f"{deal} নিয়ে" if deal else "ডিল চ্যাট") + " — খুলে দেখুন।"
    if sponsored:
        title = f"Sponsored post offer from {who}"
    else:
        title = f"New offer from {who}" if offer else f"New message from {who}"
    return title, (f"About {deal}" if deal else "Deal chat") + " — open to read."


def _market_new_match(p: Params, locale: str) -> tuple[str, str]:
    """A deal for this creator: its name and the commission per delivered order."""
    deal = str((p.get("deal_bn") if locale == "bn" else None) or p.get("deal") or "").strip()
    amount = format_bdt(int(p.get("per_order_paisa") or 0)) if p.get("per_order_paisa") else ""
    reason = str((p.get("reason_bn") if locale == "bn" else p.get("reason")) or "").strip()
    if locale == "bn":
        title = f"নতুন ডিল: {deal}" if deal else "আপনার জন্য নতুন ডিল"
        body = f"প্রতি ডেলিভারিতে {amount} কমিশন।" if amount else "আপনার অডিয়েন্সের সাথে মেলে।"
    else:
        title = f"New deal: {deal}" if deal else "A new deal for you"
        body = f"{amount} commission per delivered order." if amount else "It fits your audience."
    return title, f"{reason} · {body}" if reason else body


def _market_digest(p: Params, locale: str) -> tuple[str, str]:
    """Creator: how many new matches and the first deal. Seller: the to-do counts."""
    if str(p.get("side") or "") == "SELLER":
        apps, samples, due = (int(p.get(k) or 0) for k in ("applications", "samples", "statements"))
        new = int(p.get("new_matches") or 0)
        if locale == "bn":
            parts = [
                f"{apps}টি আবেদন" if apps else "",
                f"{samples}টি স্যাম্পল অনুরোধ" if samples else "",
                f"{due}টি স্টেটমেন্ট" if due else "",
            ]
            match_bn = f"{new} জন নতুন ক্রিয়েটর আপনার ডিলের সাথে মেলে।" if new else ""
            if not any((apps, samples, due)):
                return "নতুন ক্রিয়েটর", match_bn
            body = ", ".join(x for x in parts if x) + " অপেক্ষা করছে।"
            return "আজকের ক্রিয়েটর কাজ", (body + " " + match_bn).strip()
        parts = [
            f"{apps} application{'s' if apps != 1 else ''}" if apps else "",
            f"{samples} sample request{'s' if samples != 1 else ''}" if samples else "",
            f"{due} statement{'s' if due != 1 else ''}" if due else "",
        ]
        match = (
            f"{new} new creator{'s' if new != 1 else ''} match{'es' if new == 1 else ''} your deals."
            if new
            else ""
        )
        if not any((apps, samples, due)):
            return "New creators for you", match
        body = ", ".join(x for x in parts if x) + " waiting."
        return "Your creator to-dos", (body + " " + match).strip()
    count = int(p.get("count") or 0)
    first = str((p.get("first_bn") if locale == "bn" else None) or p.get("first") or "").strip()
    if locale == "bn":
        return f"আপনার জন্য {count}টি নতুন ডিল", (f"{first} সহ — " if first else "") + "খুলে দেখুন।"
    deals = "deal" if count == 1 else "deals"
    return f"{count} new {deals} for you", (
        f"Including {first} — " if first else ""
    ) + "open to see."


_RENDERERS: dict[NotificationKind, Callable[[Params, str], tuple[str, str]]] = {
    NotificationKind.MARKET_DEAL_UPDATE: _market_deal_update,
    NotificationKind.HIRE_UPDATE: _hire_update,
    NotificationKind.MARKET_NEW_MATCH: _market_new_match,
    NotificationKind.MARKET_DIGEST: _market_digest,
    NotificationKind.MARKET_MESSAGE: _market_message,
    NotificationKind.AUTOMATION: _automation,
    NotificationKind.CHAT_ORDER_READY: _chat_order_ready,
    NotificationKind.DEVICE_NEEDS_ATTENTION: _device_needs_attention,
    NotificationKind.CONFIRMATION_NEEDS_ATTENTION: _confirmation_needs_attention,
    NotificationKind.CHAT_CALLBACK_REQUESTED: _chat_callback_requested,
    NotificationKind.INBOUND_CALL_ROUTED: _inbound_call_routed,
    NotificationKind.SELLER_FEEDBACK: _seller_feedback,
    NotificationKind.SUPPORT_REPLY: _support_reply,
    NotificationKind.STAFF_ALERT: _staff_alert,
    NotificationKind.VOICE_PROVIDER_BALANCE_LOW: _voice_provider_balance_low,
    NotificationKind.TTS_QUOTA_EXCEEDED: _tts_quota_exceeded,
    NotificationKind.BILLING_PAYMENT_REVIEWED: _billing_payment_reviewed,
    NotificationKind.PRICING_CHANGED: _pricing_changed,
    NotificationKind.AD_BONUS: _ad_bonus,
    NotificationKind.PROMOTION_UPDATE: _promotion_update,
    NotificationKind.CREDITS_LOW: _credits_low,
    NotificationKind.PLAN_UPDATE: _plan_update,
    NotificationKind.FOLLOW_UP_DUE: _follow_up_due,
    NotificationKind.PAYOUT_OVERDUE: _payout_overdue,
    NotificationKind.RECONCILIATION_DISCREPANCY: _reconciliation,
    NotificationKind.COURIER_STATUS_STUCK: _courier_stuck,
    NotificationKind.HIGH_RTO: _high_rto,
    NotificationKind.LOW_STOCK: _low_stock,
    NotificationKind.NEGATIVE_MARGIN: _negative_margin,
    NotificationKind.IMPORT_FAILURE: _import_failure,
    NotificationKind.COURIER_ACCOUNT_PROBLEM: _courier_account,
    NotificationKind.COURIER_CREATE_NOT_PERMITTED: _courier_create_not_permitted,
    NotificationKind.RETURNED_NOT_RESTOCKED: _returned_not_restocked,
    NotificationKind.WEEKLY_SUMMARY: _weekly_summary,
    NotificationKind.PURCHASE_ORDER_OVERDUE: _po_overdue,
    NotificationKind.PARTIAL_RECEIPT_PENDING: _partial_pending,
    NotificationKind.SUPPLIER_PAYMENT_OVERDUE: _supplier_overdue,
    NotificationKind.STOCKOUT_PREDICTED: _stockout_predicted,
}
