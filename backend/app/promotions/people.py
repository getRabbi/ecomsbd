"""Who is behind a shop: the one-person rule and the links between a shop and a creator.

``person_key`` is ``HMAC(PROMO_PHONE_PEPPER, phone)``: the same for every shop one phone
proves, and useless to anybody who reads the table. Without the pepper nobody can prove a
phone, so the offers that need one are closed.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.auth.identities import AuthIdentity
from app.auth.link_signals import COMPARE_DAYS
from app.auth.models import LinkSignal, LinkSignalKind
from app.billing.models import BillingPaymentSubmission, ManualPaymentState
from app.common.phone import try_normalize_bd_phone
from app.core.config import Settings
from app.promotions.models import PromotionPhone
from app.tenants.models import TenantUser
from app.tenants.roles import TenantRole
from app.users.models import User

__all__ = ["links", "person_key", "proved_phone", "proved_phones", "same_person_shops"]


def person_key(settings: Settings, phone: str | None) -> str | None:
    pepper = settings.promo_phone_pepper
    number = try_normalize_bd_phone(phone)
    if pepper is None or number is None:
        return None
    message = f"promo-phone.v1:{number.e164}".encode()
    return hmac.new(pepper.get_secret_value().encode(), message, hashlib.sha256).hexdigest()


def proved_phones(tenant_id: uuid.UUID) -> sa.Select[tuple[PromotionPhone]]:
    """The phones this shop proved, the last one first."""
    return (
        sa.select(PromotionPhone)
        .where(PromotionPhone.tenant_id == tenant_id, PromotionPhone.verified_at.is_not(None))
        .order_by(PromotionPhone.verified_at.desc())
    )


async def proved_phone(db: AsyncSession, tenant_id: uuid.UUID) -> PromotionPhone | None:
    """The phone this shop proved last."""
    row: PromotionPhone | None = await db.scalar(proved_phones(tenant_id).limit(1))
    return row


async def _members(db: AsyncSession, tenant_id: uuid.UUID) -> set[uuid.UUID]:
    stmt = sa.select(TenantUser.user_id).where(
        TenantUser.tenant_id == tenant_id, TenantUser.is_active.is_(True)
    )
    return set((await db.scalars(stmt)).all())


async def _signals(
    db: AsyncSession, users: set[uuid.UUID], kinds: tuple[str, ...], now: datetime
) -> set[tuple[str, str]]:
    rows = await db.execute(
        sa.select(LinkSignal.kind, LinkSignal.value_hash).where(
            LinkSignal.user_id.in_(users),
            LinkSignal.kind.in_(kinds),
            LinkSignal.last_seen_at >= now - timedelta(days=COMPARE_DAYS),
        )
    )
    return {(row.kind, row.value_hash) for row in rows}


def _mailbox(email: str) -> str:
    """One mailbox has many spellings: ``+tag`` everywhere, dots at Gmail."""
    name, _, domain = email.strip().lower().partition("@")
    name = name.split("+", 1)[0]
    if domain in ("gmail.com", "googlemail.com"):
        name, domain = name.replace(".", ""), "gmail.com"
    return f"{name}@{domain}"


async def _emails(db: AsyncSession, users: set[uuid.UUID]) -> set[str]:
    rows = await db.scalars(
        sa.select(AuthIdentity.normalized_email).where(
            AuthIdentity.user_id.in_(users),
            AuthIdentity.email_verified.is_(True),
            AuthIdentity.normalized_email.is_not(None),
        )
    )
    return {_mailbox(email) for email in rows if email}


async def _phones(
    db: AsyncSession, settings: Settings, tenant_id: uuid.UUID, users: set[uuid.UUID]
) -> set[str]:
    """Keyed hashes of every number this side is known by. A sign-in phone is hashed with
    another key than the rest, so it is only ever compared with another sign-in phone."""
    from app.creators.receive import read_receive_method

    queries: tuple[sa.Select[Any], ...] = (
        sa.select(PromotionPhone.person_key).where(
            PromotionPhone.tenant_id == tenant_id, PromotionPhone.verified_at.is_not(None)
        ),
        sa.select(BillingPaymentSubmission.payer_key).where(
            BillingPaymentSubmission.tenant_id == tenant_id,
            BillingPaymentSubmission.state == ManualPaymentState.APPROVED,
        ),
        sa.select(User.phone_search_hmac).where(User.id.in_(users)),
    )
    found = {key for query in queries for key in await db.scalars(query) if key}
    method = await read_receive_method(db, settings, tenant_id)
    payout = person_key(settings, (method or {}).get("number"))
    return found | {payout} if payout else found


async def links(
    db: AsyncSession,
    settings: Settings,
    first: uuid.UUID,
    second: uuid.UUID,
    *,
    now: datetime,
    network: bool = True,
) -> list[str]:
    """What two workspaces share: OWNER, PHONE, EMAIL, DEVICE, NETWORK. Empty = unlinked.

    Runs under ``allow_cross_tenant``. ``network=False`` leaves out the weakest signal (a
    market or an office shares one network), for shops that invite each other.
    """
    one, two = await _members(db, first), await _members(db, second)
    found = []
    if one & two:
        found.append("OWNER")
    if await _phones(db, settings, first, one) & await _phones(db, settings, second, two):
        found.append("PHONE")
    if await _emails(db, one) & await _emails(db, two):
        found.append("EMAIL")
    kinds = (str(LinkSignalKind.DEVICE), str(LinkSignalKind.NETWORK))
    shared = await _signals(db, one, kinds, now) & await _signals(db, two, kinds, now)
    for kind in kinds:
        if any(k == kind for k, _ in shared) and (network or kind != LinkSignalKind.NETWORK):
            found.append(kind)
    return found


async def same_person_shops(
    db: AsyncSession, tenant_id: uuid.UUID, key: str | None, *, now: datetime
) -> set[uuid.UUID]:
    """This shop and every other one the same person runs: the same proved phone, the same
    owner, or an owner on the same phone app."""
    device, owner = str(LinkSignalKind.DEVICE), str(TenantRole.OWNER)
    me, theirs = aliased(TenantUser), aliased(LinkSignal)
    owners = sa.select(me.user_id).where(
        me.tenant_id == tenant_id, me.is_active.is_(True), me.role == owner
    )
    phones = sa.select(theirs.value_hash).where(
        theirs.user_id.in_(owners),
        theirs.kind == device,
        theirs.last_seen_at >= now - timedelta(days=COMPARE_DAYS),
    )
    same_app = sa.select(LinkSignal.user_id).where(
        LinkSignal.kind == device, LinkSignal.value_hash.in_(phones)
    )
    found = sa.select(TenantUser.tenant_id).where(
        TenantUser.role == owner,
        sa.or_(TenantUser.user_id.in_(owners), TenantUser.user_id.in_(same_app)),
    )
    if key is None:
        return {tenant_id, *await db.scalars(found)}
    # One read. Under ``allow_cross_tenant``, as a union gets no shop filter of its own.
    proved = sa.select(PromotionPhone.tenant_id).where(
        PromotionPhone.person_key == key, PromotionPhone.verified_at.is_not(None)
    )
    return {tenant_id, *await db.scalars(found.union(proved))}
