"""A courier that accepts the API key but will not create parcels.

Launch run 18: Steadfast answered ``create_order`` with 401 while
``get_balance`` with the same key answered 200. The key works, so "reconnect"
is the wrong fix; the seller has to allow order creation through the API in the
courier's own merchant panel.

The account keeps its credentials and its ``CONNECTED`` status. What it gains
is a **reason**, ``CREATE_NOT_PERMITTED``, kept in ``metadata_json`` (non-secret
and never passed to an adapter as anything but ignored config), so no schema
change is needed. The reason drives everything the seller sees: the Couriers
banner, the alert, Home, the order screen.

Lifecycle:

*   a create refused with a key that still reads → :func:`mark_create_refused`.
    New bookings with that courier are refused before anything is sent, so
    nothing loops against a courier that will say no.
*   the seller reconnects or presses **Check again** and the key reads →
    :func:`mark_rechecked`. One booking may go out again; the reason stays.
*   a booking for that account succeeds → :func:`clear_reason`. A refusal
    after a re-check blocks again.

Automations (Autopilot and the "confirmed → book" recipe) treat the account as
not healthy for as long as the reason is set, re-checked or not: they leave the
order for the seller.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from app.couriers.capabilities import load_manifest

if TYPE_CHECKING:
    from app.couriers.models import CourierAccount

__all__ = [
    "AccountReason",
    "account_copy",
    "clear_reason",
    "courier_name",
    "is_create_blocked",
    "mark_create_refused",
    "mark_rechecked",
    "panel_hint",
    "reason_of",
    "reason_view",
]


class AccountReason(StrEnum):
    """Why a connected account still cannot do its job."""

    #: The courier accepts the key and refuses to create parcels with it.
    CREATE_NOT_PERMITTED = "CREATE_NOT_PERMITTED"


_REASON = "status_reason"
_SINCE = "status_reason_since"
_LAST = "status_reason_last_at"
_RECHECKED = "status_reason_rechecked_at"
_ORDER = "status_reason_order_id"
_KEYS = (_REASON, _SINCE, _LAST, _RECHECKED, _ORDER)


def courier_name(provider: str) -> str:
    manifest = load_manifest(provider)
    return manifest.display_name if manifest is not None else provider.title()


def _meta(account: CourierAccount) -> dict[str, Any]:
    return dict(account.metadata_json or {})


def _when(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def reason_of(account: CourierAccount) -> str | None:
    value = (account.metadata_json or {}).get(_REASON)
    return str(value) if value else None


def is_create_blocked(account: CourierAccount) -> bool:
    """Whether a new booking with this account must wait for the seller.

    True while the reason is set and the seller has not re-checked the key
    since the latest refusal.
    """
    if reason_of(account) != AccountReason.CREATE_NOT_PERMITTED:
        return False
    meta = account.metadata_json or {}
    rechecked = _when(meta.get(_RECHECKED))
    last = _when(meta.get(_LAST))
    return rechecked is None or (last is not None and rechecked < last)


def mark_create_refused(
    account: CourierAccount, *, now: datetime, order_id: uuid.UUID | None = None
) -> bool:
    """Record a refusal. Returns whether the account newly entered the state."""
    meta = _meta(account)
    entered = meta.get(_REASON) != AccountReason.CREATE_NOT_PERMITTED
    meta[_REASON] = str(AccountReason.CREATE_NOT_PERMITTED)
    if entered or not meta.get(_SINCE):
        meta[_SINCE] = now.isoformat()
    meta[_LAST] = now.isoformat()
    meta.pop(_RECHECKED, None)
    if order_id is not None:
        meta[_ORDER] = str(order_id)
    # A new dict, so the JSON column is seen as changed.
    account.metadata_json = meta
    return entered


def mark_rechecked(account: CourierAccount, *, now: datetime) -> bool:
    """The key read fine after a refusal: let one booking go out again."""
    if reason_of(account) is None:
        return False
    meta = _meta(account)
    meta[_RECHECKED] = now.isoformat()
    account.metadata_json = meta
    return True


def clear_reason(account: CourierAccount) -> bool:
    """A booking went through. Returns whether there was a reason to clear."""
    meta = _meta(account)
    if not meta.get(_REASON):
        return False
    for key in _KEYS:
        meta.pop(key, None)
    account.metadata_json = meta
    return True


# --------------------------------------------------------------------- copy --


def account_copy(provider: str) -> tuple[str, str]:
    """(English, Bangla): what the seller reads wherever the state is shown."""
    name = courier_name(provider)
    return (
        f"{name} accepts your API key but refused to create a parcel for this account. "
        f"In your {name} merchant panel, check that this account may create orders "
        f"through the API (or ask {name} support), then press Check again. "
        "Nothing was booked.",
        f"আপনার API key {name} গ্রহণ করে, কিন্তু এই অ্যাকাউন্টে পার্সেল তৈরি করতে দেয়নি। "
        f"আপনার {name} মার্চেন্ট প্যানেলে দেখুন এই অ্যাকাউন্ট API দিয়ে অর্ডার তৈরি করতে "
        f'পারে কিনা (বা {name} সাপোর্টে জিজ্ঞেস করুন), তারপর "আবার যাচাই করুন" চাপুন। '
        "কিছুই বুক হয়নি।",
    )


#: Where each courier keeps its API settings, in the words of its own panel
#: (the same places the connect form's help points at).
_PANEL_HINTS: dict[str, tuple[str, str]] = {
    "steadfast": (
        "In Steadfast: open the API page of your merchant panel, where your API key "
        "and secret key are, and check that order creation through the API is allowed.",
        "Steadfast-এ: মার্চেন্ট প্যানেলের API পেজ খুলুন, যেখানে আপনার API key ও secret "
        "key আছে, এবং দেখুন API দিয়ে অর্ডার তৈরির অনুমতি আছে কিনা।",
    ),
    "pathao": (
        "In Pathao: merchant panel → Developer API. Check that this client may create orders.",
        "Pathao-তে: মার্চেন্ট প্যানেল → Developer API। দেখুন এই client দিয়ে অর্ডার তৈরি করা যায় কিনা।",
    ),
    "redx": (
        "In RedX: merchant panel → Developer API → Token. Check that the production token "
        "may create parcels.",
        "RedX-এ: মার্চেন্ট প্যানেল → Developer API → Token। দেখুন production token দিয়ে "
        "পার্সেল তৈরি করা যায় কিনা।",
    ),
    "carrybee": (
        "In Carrybee: merchant panel → Developer → API Credentials. Check that these "
        "credentials may create orders.",
        "Carrybee-তে: মার্চেন্ট প্যানেল → Developer → API Credentials। দেখুন এই "
        "credentials দিয়ে অর্ডার তৈরি করা যায় কিনা।",
    ),
}


def panel_hint(provider: str) -> tuple[str, str]:
    """(English, Bangla): one line on where the API setting is in that panel."""
    hint = _PANEL_HINTS.get(provider.strip().lower())
    if hint is not None:
        return hint
    name = courier_name(provider)
    return (
        f"In {name}: open the API settings of your merchant panel and check that order "
        "creation through the API is allowed.",
        f"{name}-এ: মার্চেন্ট প্যানেলের API সেটিংস খুলুন এবং দেখুন API দিয়ে অর্ডার তৈরির অনুমতি আছে কিনা।",
    )


def reason_view(account: CourierAccount) -> dict[str, Any]:
    """The account's reason, as every client renders it (no secret, no provider body)."""
    reason = reason_of(account)
    if reason is None:
        return {
            "status_reason": None,
            "status_reason_since": None,
            "book_again_allowed": True,
            "status_reason_message": None,
            "status_reason_message_bn": None,
            "panel_hint": None,
            "panel_hint_bn": None,
        }
    meta = account.metadata_json or {}
    message, message_bn = account_copy(account.provider)
    hint, hint_bn = panel_hint(account.provider)
    return {
        "status_reason": reason,
        "status_reason_since": meta.get(_SINCE),
        "book_again_allowed": not is_create_blocked(account),
        "status_reason_message": message,
        "status_reason_message_bn": message_bn,
        "panel_hint": hint,
        "panel_hint_bn": hint_bn,
    }
