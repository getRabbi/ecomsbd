"""Proving a phone once, to unlock the offers that are one per person (decision D3).

The code goes out through ecomsbd's own SMS gateway and is not taken from the shop's SMS.
Only the keyed hash of the number and its last two digits are stored.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import RateLimiter
from app.common.phone import normalize_bd_phone
from app.core.clock import ensure_utc, utc_now
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode, NotFoundError
from app.core.security import SecretHasher, generate_numeric_code
from app.promotions.models import PromotionPhone
from app.promotions.people import person_key

__all__ = ["PhoneChallenge", "start", "verify"]

SENDS_PER_PHONE_DAY = 3
SENDS_PER_IP_DAY = 10
CODE_LENGTH = 6
CODE_TTL = timedelta(minutes=5)
MAX_ATTEMPTS = 5
_DAY = 86_400


@dataclass(frozen=True, slots=True)
class PhoneChallenge:
    id: uuid.UUID
    last2: str
    expires_in_seconds: int
    #: Only outside production, when the settings allow it.
    debug_code: str | None


async def start(
    db: AsyncSession,
    settings: Settings,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    phone: str,
    client_ip: str | None,
    limiter: RateLimiter | None = None,
) -> PhoneChallenge:
    """Text a code to ``phone``."""
    from app.confirmations.links import current_sms_transport
    from app.notifications.transport import SmsMessage

    number = normalize_bd_phone(phone)
    key = person_key(settings, number.e164)
    if key is None:
        raise AppError("Phone checks are not set up", code=ErrorCode.FEATURE_DISABLED)
    hasher = SecretHasher(settings)
    limiter = limiter or RateLimiter()
    for scope, identity, limit in (
        ("promo-phone", key, SENDS_PER_PHONE_DAY),
        ("promo-phone-ip", hasher.ip_hash(client_ip) or "unknown", SENDS_PER_IP_DAY),
    ):
        used = await limiter.hit(scope, identity, limit=limit, window_seconds=_DAY)
        if not used.allowed:
            raise AppError(
                code=ErrorCode.OTP_RATE_LIMITED,
                details={"retry_after_seconds": used.retry_after_seconds},
            )
    await db.execute(
        sa.delete(PromotionPhone).where(
            PromotionPhone.tenant_id == tenant_id, PromotionPhone.verified_at.is_(None)
        )
    )
    code = generate_numeric_code(CODE_LENGTH)
    row = PromotionPhone(
        tenant_id=tenant_id,
        user_id=user_id,
        person_key=key,
        last2=number.e164[-2:],
        code_hash="",
        code_expires_at=utc_now() + CODE_TTL,
        attempts=0,
    )
    db.add(row)
    await db.flush()
    row.code_hash = hasher.otp_hash(code, challenge_id=row.id)
    await db.flush()
    sent = await (await current_sms_transport(db)).send(
        SmsMessage(
            phone_e164=number.e164,
            body=f"{code} is your ecomsbd code. It works for 5 minutes. Do not share it.",
            idempotency_key=f"promo-phone:{row.id}",
        )
    )
    debug = code if settings.expose_otp_debug_code else None
    # No answer from the gateway proves nothing: the text may well arrive.
    if not sent.delivered and str(sent.outcome) not in ("DUPLICATE", "UNKNOWN") and not debug:
        raise AppError(code=ErrorCode.OTP_DELIVERY_FAILED)
    return PhoneChallenge(row.id, row.last2, int(CODE_TTL.total_seconds()), debug)


async def verify(
    db: AsyncSession,
    settings: Settings,
    *,
    tenant_id: uuid.UUID,
    challenge_id: uuid.UUID,
    code: str,
) -> PromotionPhone:
    """Check the code. A wrong one is counted even though the request fails."""
    row = await db.scalar(
        sa.select(PromotionPhone)
        .where(PromotionPhone.id == challenge_id, PromotionPhone.tenant_id == tenant_id)
        .with_for_update()
    )
    if row is None:
        raise NotFoundError("Ask for a new code")
    if row.verified_at is not None:
        return row
    if ensure_utc(row.code_expires_at) <= utc_now():
        raise AppError(code=ErrorCode.OTP_EXPIRED)
    if row.attempts >= MAX_ATTEMPTS:
        raise AppError(code=ErrorCode.OTP_MAX_ATTEMPTS)
    row.attempts += 1
    if not SecretHasher(settings).verify_otp(
        code.strip(), challenge_id=row.id, expected_hash=row.code_hash
    ):
        left = MAX_ATTEMPTS - row.attempts
        await db.commit()
        raise AppError(code=ErrorCode.OTP_INVALID, details={"attempts_left": left})
    row.verified_at = utc_now()
    await db.flush()
    return row
