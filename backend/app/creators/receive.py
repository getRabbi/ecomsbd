"""Where a creator receives money (V5 spec §3.13, §5.3.1, WP-M4.5).

Asked at the first earning, not at onboarding. Stored encrypted
(``receive_method_enc``, vault context ``market_receive:{tenant}``) with a kind
and a masked label for screens. Who sees the full method (§3.13):

* the creator (their own);
* in DIRECT mode, a seller on **that seller's own statements** (they need it
  to pay); never anywhere else;
* the payment rail in ESCROW (the payout destination). Never logged.

A method that replaces another one is told to the creator and cannot be withdrawn to for
some hours (``app.market_ledger.withdrawals``), so someone who took over the account cannot
empty it at once. Each withdrawal keeps its own copy (:func:`seal_destination`): a later
change never moves money that is already on its way.

A name on a bKash or Nagad account is optional here (older phone apps do not send it).
The name alone is no other place for the money: nothing waits and nobody is told.
"""

from __future__ import annotations

import json
import re
import unicodedata
import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import NotFoundError, ValidationError
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant

__all__ = [
    "RECEIVE_KINDS",
    "open_destination",
    "read_receive_method",
    "same_name",
    "seal_destination",
    "set_receive_method",
]

RECEIVE_KINDS = ("BKASH", "NAGAD", "BANK")
_ACCOUNT = re.compile(r"^[0-9]{6,20}$")


def _invalid(field: str, en: str, bn: str) -> ValidationError:
    return ValidationError(en, details={"field": field, "reason": "format"}, message_bn=bn)


def _context(tenant_id: uuid.UUID) -> str:
    return f"market_receive:{tenant_id}"


def _payout_context(tenant_id: uuid.UUID) -> str:
    return f"market_payout:{tenant_id}"


def seal_destination(settings: Settings, creator: uuid.UUID, method: dict[str, str]) -> str:
    """The method as one withdrawal keeps it, encrypted."""
    from app.core.security import CredentialVault

    return CredentialVault(settings).encrypt(json.dumps(method), context=_payout_context(creator))


def open_destination(settings: Settings, creator: uuid.UUID, sealed: str) -> dict[str, str]:
    """The full method of one withdrawal. Callers decide who may see it, and log that they did."""
    from app.core.security import CredentialVault

    raw = CredentialVault(settings).decrypt(sealed, context=_payout_context(creator))
    return {str(k): str(v) for k, v in json.loads(raw).items() if v}


def same_name(one: str | None, other: str | None) -> bool:
    """Two names of one person, as written on an account and on a profile: capitals, spaces
    and dots do not count. A person decides about the rest."""

    def plain(name: str | None) -> str:
        text = unicodedata.normalize("NFKC", name or "").casefold()
        return "".join(ch for ch in text if not ch.isspace() and ch != ".")

    return bool(plain(one)) and plain(one) == plain(other)


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _place(method: dict[str, str]) -> dict[str, str]:
    """Where the money goes, without the name on the account."""
    return {k: v for k, v in method.items() if v and k != "account_name"}


async def set_receive_method(
    db: AsyncSession, settings: Settings, creator_tenant_id: uuid.UUID, payload: dict[str, Any]
) -> CreatorProfile:
    from app.common.phone import try_normalize_bd_phone
    from app.core.security import CredentialVault

    profile = await db.scalar(
        sa.select(CreatorProfile).where(CreatorProfile.tenant_id == creator_tenant_id)
    )
    if profile is None:
        raise NotFoundError("Creator profile not found")
    kind = str(payload.get("kind") or "").upper()
    if kind not in RECEIVE_KINDS:
        raise _invalid("kind", "Choose bKash, Nagad or bank", "বিকাশ, নগদ বা ব্যাংক বেছে নিন")
    if kind in ("BKASH", "NAGAD"):
        number = try_normalize_bd_phone(str(payload.get("number") or ""))
        if number is None:
            raise _invalid("number", "Use a Bangladeshi mobile number", "বাংলাদেশি মোবাইল নম্বর দিন")
        data = {
            "kind": kind,
            "number": number.national,
            "account_name": _clean(payload.get("account_name"), 80),
        }
        masked = f"{kind.title()} {number.masked}"
    else:
        account = re.sub(r"[\s\-]", "", str(payload.get("account_number") or ""))
        bank = _clean(payload.get("bank_name"), 80)
        name = _clean(payload.get("account_name"), 80)
        if not _ACCOUNT.match(account):
            raise _invalid("account_number", "Enter the account number", "অ্যাকাউন্ট নম্বর দিন")
        if not bank or not name:
            raise _invalid(
                "bank_name", "Enter the bank and the account name", "ব্যাংক ও অ্যাকাউন্টের নাম দিন"
            )
        data = {
            "kind": kind,
            "bank_name": bank,
            "account_name": name,
            "account_number": account,
            "branch": _clean(payload.get("branch"), 80),
        }
        masked = f"{bank[:24]} ••{account[-4:]}"
    before = await read_receive_method(db, settings, creator_tenant_id)
    same_place = before is not None and _place(before) == _place(data)
    if before is not None and same_place and not data["account_name"]:
        data["account_name"] = before.get("account_name", "")
    if before == {k: v for k, v in data.items() if v}:
        return profile  # The same method again: nothing changed, nothing waits.
    profile.receive_method_enc = CredentialVault(settings).encrypt(
        json.dumps(data), context=_context(creator_tenant_id)
    )
    profile.receive_method_kind = kind
    profile.receive_method_masked = masked[:40]
    if before is not None and not same_place:
        from app.market_ledger.modes import money_event

        profile.receive_method_changed_at = utc_now()
        await money_event(
            db,
            "RECEIVE_METHOD_CHANGED",
            seller_tenant_id=None,
            creator_tenant_id=creator_tenant_id,
            method=profile.receive_method_masked,
            changed_at=profile.receive_method_changed_at.isoformat(),
        )
    await db.flush()
    return profile


async def read_receive_method(
    db: AsyncSession, settings: Settings, creator_tenant_id: uuid.UUID
) -> dict[str, str] | None:
    """The full method (decrypted). Callers decide who may see it (§3.13)."""
    from app.core.security import CredentialVault

    with allow_cross_tenant("market: a creator's receive method (statement or payout)"):
        encrypted = await db.scalar(
            sa.select(CreatorProfile.receive_method_enc).where(
                CreatorProfile.tenant_id == creator_tenant_id
            )
        )
    if not encrypted:
        return None
    raw = CredentialVault(settings).decrypt(encrypted, context=_context(creator_tenant_id))
    data = json.loads(raw)
    return {str(k): str(v) for k, v in data.items() if v}
