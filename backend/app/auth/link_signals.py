"""Signals that two accounts may be the same people (fees program, decision D4).

On every sign-in and every money action the caller's network (IPv4 /24, IPv6 /56) and
the phone app's installation id are kept as keyed hashes, never as themselves, for
``KEEP_DAYS`` days. Promotions (P4) compare them between a shop and a creator.

The hash key changes every year: it is derived from ``LINK_SIGNAL_PEPPER`` and the year,
so the same network cannot be followed from one year into the next. In the first
``COMPARE_DAYS`` days of a year last year's hash is written too; without it, a seller
seen in December and a creator seen in January would never match.

Without the pepper nothing is recorded.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import LinkSignal, LinkSignalKind
from app.core.clock import utc_now
from app.core.config import get_settings
from app.core.context import current_context
from app.core.ids import uuid7
from app.core.logging import get_logger

__all__ = [
    "COMPARE_DAYS",
    "INSTALL_ID_HEADER",
    "KEEP_DAYS",
    "MONEY_ACTIONS",
    "SIGN_IN",
    "clean_install_id",
    "link_signals_prune",
    "money_action",
    "network_of",
    "record",
    "signal_hash",
]

log = get_logger(__name__)

KEEP_DAYS = 90
#: How far back P4 looks for a shared signal.
COMPARE_DAYS = 30
SIGN_IN = "SIGN_IN"
INSTALL_ID_HEADER = "x-install-id"

#: The requests that agree on, move or direct money. A new money route is added here.
MONEY_ACTIONS: dict[tuple[str, str], str] = {
    ("POST", "/v1/billing/play/verify"): "PLAN_PAY",
    ("POST", "/v1/billing/web/checkout"): "PLAN_PAY",
    ("POST", "/v1/billing/web/confirm"): "PLAN_PAY",
    ("POST", "/v1/billing/manual-payments"): "PLAN_PAY",
    ("POST", "/v1/billing/packs/pay"): "PACK_PAY",
    ("POST", "/v1/billing/packs/play-verify"): "PACK_PAY",
    ("POST", "/v1/referrals/apply"): "REFERRAL_APPLY",
    ("POST", "/v1/promotions/code/apply"): "CODE_APPLY",
    ("POST", "/v1/promotions/phone/verify"): "PHONE_VERIFY",
    ("POST", "/v1/market/listings/{id}/take"): "DEAL_AGREE",
    ("POST", "/v1/market/applications/{id}/approve"): "DEAL_AGREE",
    ("POST", "/v1/market/invites/{id}/accept"): "DEAL_AGREE",
    ("POST", "/v1/market/contracts/{id}/accept-terms"): "DEAL_AGREE",
    ("POST", "/v1/market/messages/{id}/offer/accept"): "DEAL_AGREE",
    ("POST", "/v1/market/threads/{id}/sponsored-offers"): "SPONSOR_OFFER",
    ("POST", "/v1/market/sponsorships/{id}/accept"): "SPONSOR_ACCEPT",
    ("POST", "/v1/market/sponsorships/{id}/approve"): "SPONSOR_RELEASE",
    ("POST", "/v1/market/statements/{id}/mark-paid"): "STATEMENT_PAID",
    ("POST", "/v1/market/statements/{id}/received"): "STATEMENT_RECEIVED",
    ("POST", "/v1/market/fee-invoices/{id}/pay"): "FEE_PAY",
    ("POST", "/v1/market/deposits"): "WALLET_DEPOSIT",
    ("POST", "/v1/market/wallet/refunds"): "WALLET_REFUND",
    ("PUT", "/v1/market/creator/receive-method"): "RECEIVE_METHOD",
    ("POST", "/v1/market/payout-requests"): "PAYOUT_REQUEST",
    ("POST", "/v1/hires"): "HIRE_OFFER",
    ("POST", "/v1/hires/{id}/fund"): "HIRE_FUND",
    ("POST", "/v1/hires/{id}/accept"): "HIRE_ACCEPT",
    ("POST", "/v1/hires/{id}/deliverables/{id}/confirm"): "HIRE_CONFIRM",
    ("POST", "/v1/hires/{id}/milestones/{id}/paid"): "HIRE_PAID",
    ("POST", "/v1/hires/{id}/milestones/{id}/received"): "HIRE_RECEIVED",
    ("POST", "/v1/hire/bids/{id}/accept"): "HIRE_AGREE",
    ("POST", "/v1/opportunities/{id}/bids"): "HIRE_BID",
    ("POST", "/v1/opportunities/{id}/join"): "HIRE_AGREE",
}

_EXACT = {key: name for key, name in MONEY_ACTIONS.items() if "{" not in key[1]}
_PATTERNS = [
    (method, re.compile(path.replace("{id}", "[^/]+")), name)
    for (method, path), name in MONEY_ACTIONS.items()
    if "{" in path
]
_INSTALL_ID = re.compile(r"[A-Za-z0-9._:-]{8,128}")


def money_action(method: str, path: str) -> str | None:
    """The name of the money action this request asks for, or ``None``."""
    if method not in ("POST", "PUT"):
        return None
    path = path.rstrip("/")
    exact = _EXACT.get((method, path))
    if exact is not None:
        return exact
    for wanted, pattern, name in _PATTERNS:
        if wanted == method and pattern.fullmatch(path):
            return name
    return None


def clean_install_id(value: str | None) -> str | None:
    """The app's installation id from its header, or ``None`` when it is not one."""
    value = (value or "").strip()
    return value if _INSTALL_ID.fullmatch(value) else None


def network_of(ip: str | None) -> str | None:
    """The network an address belongs to: IPv4 /24, IPv6 /56 (one subscriber's range)."""
    try:
        address = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    prefix = 24 if address.version == 4 else 56
    return str(ipaddress.ip_network((address, prefix), strict=False))


def signal_hash(pepper: str, year: int, kind: str, value: str) -> str:
    key = hmac.new(pepper.encode(), f"link-signal.v1.{year}".encode(), hashlib.sha256).digest()
    return hmac.new(key, f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()


async def record(
    db: AsyncSession, user_id: uuid.UUID, action: str, *, now: datetime | None = None
) -> int:
    """Note where this request comes from; how many signals were written.

    One statement, in the caller's transaction: an action that fails leaves nothing.
    """
    pepper = get_settings().link_signal_pepper
    if pepper is None:
        return 0
    context = current_context()
    seen = {
        LinkSignalKind.NETWORK: network_of(context.client_ip),
        LinkSignalKind.DEVICE: context.install_id,
    }
    now = now or utc_now()
    years = sorted({now.year, (now - timedelta(days=COMPARE_DAYS)).year})
    rows = [
        {
            "id": uuid7(),
            "user_id": user_id,
            "kind": str(kind),
            "value_hash": signal_hash(pepper.get_secret_value(), year, kind, value),
            "last_action": action,
            "first_seen_at": now,
            "last_seen_at": now,
        }
        for kind, value in seen.items()
        if value is not None
        for year in years
    ]
    if not rows:
        return 0
    dialect: Any = postgresql if db.get_bind().dialect.name == "postgresql" else sqlite
    insert = dialect.insert(LinkSignal).values(rows)
    await db.execute(
        insert.on_conflict_do_update(
            index_elements=["user_id", "kind", "value_hash"],
            set_={
                "last_seen_at": insert.excluded.last_seen_at,
                "last_action": insert.excluded.last_action,
            },
        )
    )
    return len(rows)


async def link_signals_prune(ctx: dict[str, Any] | None = None) -> int:
    """Nightly: signals last seen more than ``KEEP_DAYS`` days ago are deleted."""
    from app.db.session import system_session

    async with system_session("auth: link signals past retention") as db:
        result = await db.execute(
            sa.delete(LinkSignal).where(
                LinkSignal.last_seen_at < utc_now() - timedelta(days=KEEP_DAYS)
            )
        )
    removed = int(getattr(result, "rowcount", 0) or 0)
    log.info("link signals pruned", extra={"removed": removed})
    return removed
