"""Platform admin authentication.

Master spec section 44: *"Admin access must be independently authorized."*

The normal way in is by **e-mail**: the login in front of the panel
(``app.admin.access``) proves the address, and the live ``platform_admins`` row
with that address says who it is and what they may do. Nobody types a token.

An admin may also present ``X-Admin-Token``. That token is never a seller access
token and never grants seller access: the two identities do not overlap, so a
stolen app session is worth nothing here and a stolen admin token cannot post an
order. Two sources:

1.  **A ``platform_admins`` row**, matched by keyed hash: issued individually,
    with a role, and revocable.
2.  **A bootstrap token from configuration**, for the first operator on a fresh
    deployment and for emergencies. It maps to a ``SUPERADMIN`` labelled
    ``bootstrap:<n>`` so every audit entry says plainly that the shared
    credential was used.

With ``ADMIN_ACCESS_REQUIRED`` on, a token opens nothing unless the request also
passed the login. Refusals are counted per caller and audited at most once a
minute, so a stranger can neither keep guessing nor fill the audit log.

With nothing configured — which is the shipped default — there is no admin
access at all. That is the correct posture: an ops console that is reachable
before anyone has provisioned access is a vulnerability, not a convenience.
"""

from __future__ import annotations

import hmac
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import NoReturn

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.access import AccessIdentity, verify_access
from app.admin.models import (
    AdminPermission,
    PlatformAdmin,
    PlatformAdminRole,
    admin_permissions_for,
)
from app.common.audit import AuditAction, record_audit
from app.common.cache import RateLimiter, get_cache
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.context import current_context
from app.core.errors import (
    AppError,
    AuthenticationError,
    ErrorCode,
    ForbiddenError,
    RateLimitedError,
)
from app.core.security import SecretHasher

__all__ = ["ADMIN_TOKEN_HEADER", "AdminPrincipal", "authenticate_admin", "record_sign_in"]

ADMIN_TOKEN_HEADER = "x-admin-token"

#: Refusals of one caller before every further try is turned away unread.
WRONG_TRIES = 10
WRONG_TRIES_WINDOW_SECONDS = 15 * 60
#: One audit row for the refusals of one caller in this time.
DENIED_AUDIT_SECONDS = 60
#: ``last_used_at`` is written at most this often: a write costs a round trip.
LAST_USED_EVERY = timedelta(minutes=1)


@dataclass(frozen=True, slots=True)
class AdminPrincipal:
    """An authenticated operator."""

    admin_id: uuid.UUID | None
    label: str
    role: PlatformAdminRole
    #: True when authenticated from a shared configuration token rather than a
    #: provisioned row. Surfaced in audit context so a review can tell them apart.
    is_bootstrap: bool = False
    #: True when the login in front of the panel named this person.
    by_email: bool = False

    @property
    def permissions(self) -> frozenset[AdminPermission]:
        return admin_permissions_for(self.role)

    def can(self, permission: AdminPermission) -> bool:
        return permission in self.permissions

    def require(self, permission: AdminPermission) -> None:
        if not self.can(permission):
            raise ForbiddenError(
                f"The {self.role} admin role does not allow {permission}",
                details={"required": str(permission), "role": str(self.role)},
            )


async def authenticate_admin(
    token: str | None,
    *,
    session: AsyncSession,
    settings: Settings,
    hasher: SecretHasher,
    access_token: str | None = None,
) -> AdminPrincipal:
    """Resolve an admin from the login in front of the panel or a token, or refuse."""
    tries = _Tries(session, hasher)
    try:
        access = await verify_access(access_token, settings)
    except AuthenticationError as refusal:
        if refusal.code is not ErrorCode.SERVICE_UNAVAILABLE:
            await tries.turn_away_after_too_many()
            await tries.refuse(refusal, "bad_login")
        raise
    if access is not None:
        # Known by a checked login: a stranger's wrong tries cannot lock this person out,
        # whatever address the panel's requests arrive from.
        tries.who = "login:" + hasher.token_hash(access.email or access.subject)
    elif settings.admin_access_required:
        no_login = AuthenticationError("Sign in to the staff panel", code=ErrorCode.UNAUTHENTICATED)
        if token:
            await tries.turn_away_after_too_many()
            await tries.refuse(no_login, "token_without_login")
        raise no_login

    if token:
        await tries.turn_away_after_too_many()
        return await _by_token(token, tries, settings)
    if access is not None and access.email is not None:
        await tries.turn_away_after_too_many()
        return await _by_email(access, tries)
    raise AuthenticationError(
        "Platform administration requires an admin token",
        code=ErrorCode.UNAUTHENTICATED,
    )


class _Tries:
    """The refusals of one caller: counted, and audited at most once a minute."""

    def __init__(self, session: AsyncSession, hasher: SecretHasher) -> None:
        self.session = session
        self.hasher = hasher
        self.ip_hash = hasher.ip_hash(current_context().client_ip)
        self.who = f"ip:{self.ip_hash}"

    async def turn_away_after_too_many(self) -> None:
        wrong = await RateLimiter().peek(
            "admin-wrong", self.who, limit=WRONG_TRIES, window_seconds=WRONG_TRIES_WINDOW_SECONDS
        )
        if wrong.exceeded:
            raise RateLimitedError(
                "Too many wrong tries. Wait and try again.",
                retry_after_seconds=wrong.retry_after_seconds,
            )

    async def refuse(
        self, refusal: AppError, reason: str, row: PlatformAdmin | None = None
    ) -> NoReturn:
        await RateLimiter().hit(
            "admin-wrong", self.who, limit=WRONG_TRIES, window_seconds=WRONG_TRIES_WINDOW_SECONDS
        )
        if await get_cache().set_if_absent(
            f"admin-denied:{self.who}", "1", ttl_seconds=DENIED_AUDIT_SECONDS
        ):
            await record_audit(
                self.session,
                AuditAction.ADMIN_ACCESS_DENIED,
                entity_type="platform_admin",
                entity_id=row.id if row else None,
                context={"reason": reason},
                client_ip_hash=self.ip_hash,
            )
            # Committed before the refusal is raised. The session rolls back on an
            # exception, and a stream of rejected admin tokens is exactly the
            # signal that must not be the thing that disappears.
            await self.session.commit()
        raise refusal


async def _by_token(token: str, tries: _Tries, settings: Settings) -> AdminPrincipal:
    for index, configured in enumerate(settings.admin_api_tokens):
        # Constant-time, and over every configured token rather than breaking
        # on the first match, so response timing does not reveal which one hit.
        if hmac.compare_digest(token.encode(), configured.encode()):
            return AdminPrincipal(
                admin_id=None,
                label=f"bootstrap:{index}",
                role=PlatformAdminRole.SUPERADMIN,
                is_bootstrap=True,
            )

    row = await tries.session.scalar(
        sa.select(PlatformAdmin).where(PlatformAdmin.token_hash == tries.hasher.token_hash(token))
    )
    if row is None or not row.is_usable():
        await tries.refuse(
            AuthenticationError("This admin token is not valid", code=ErrorCode.INVALID_TOKEN),
            "revoked_or_expired" if row else "unknown_token",
            row,
        )
    _touch(row)
    return AdminPrincipal(admin_id=row.id, label=row.label, role=PlatformAdminRole(row.role))


async def _by_email(access: AccessIdentity, tries: _Tries) -> AdminPrincipal:
    row = await tries.session.scalar(
        sa.select(PlatformAdmin).where(
            PlatformAdmin.email == access.email, PlatformAdmin.revoked_at.is_(None)
        )
    )
    if row is None or not row.is_usable():
        await tries.refuse(
            ForbiddenError("This e-mail address has no access to the staff panel"),
            "expired_person" if row else "unknown_person",
            row,
        )
    principal = AdminPrincipal(
        admin_id=row.id, label=row.label, role=PlatformAdminRole(row.role), by_email=True
    )
    # A login issued after the last visit is a new sign-in; the same one again is a page view.
    if row.last_used_at is None or access.issued_at > row.last_used_at:
        await record_sign_in(tries.session, principal, tries.hasher)
        row.last_used_at = utc_now()
    else:
        _touch(row)
    return principal


def _touch(row: PlatformAdmin) -> None:
    now = utc_now()
    if row.last_used_at is None or now - row.last_used_at >= LAST_USED_EVERY:
        row.last_used_at = now


async def record_sign_in(
    session: AsyncSession, admin: AdminPrincipal, hasher: SecretHasher
) -> None:
    await record_audit(
        session,
        AuditAction.ADMIN_AUTHENTICATED,
        entity_type="platform_admin",
        entity_id=admin.admin_id,
        context={
            "admin": admin.label,
            "role": str(admin.role),
            "way": "email" if admin.by_email else "key",
        },
        client_ip_hash=hasher.ip_hash(current_context().client_ip),
    )
