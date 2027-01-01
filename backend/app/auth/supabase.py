"""Supabase seller credentials; internal identities and shop routing stay in FastAPI."""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any

import httpx
import jwt
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from app.auth import link_signals
from app.auth.identities import AuthIdentity, AuthProvider, normalize_email
from app.auth.models import AuthSession
from app.auth.service import OPEN_MEMBERSHIP, TenantSummary, summary_of
from app.core.clock import utc_now
from app.core.config import Settings, get_settings
from app.core.context import current_context
from app.core.errors import AuthenticationError, ConflictError, ErrorCode
from app.core.logging import get_logger
from app.core.perf import QUIET
from app.db.tenancy import allow_cross_tenant
from app.tenants.models import Tenant, TenantUser
from app.users.models import User

log = get_logger(__name__)

MAX_TOKEN_LENGTH = 16384


def invalid_token() -> AuthenticationError:
    return AuthenticationError("Invalid Supabase session", code=ErrorCode.INVALID_TOKEN)


def provider_unavailable() -> AuthenticationError:
    """The key set could not be read: the request fails, the token is not judged."""
    return AuthenticationError(
        "Authentication provider unavailable",
        code=ErrorCode.SERVICE_UNAVAILABLE,
        http_status=503,
    )


def update_the_app() -> AuthenticationError:
    """The caller signed in on the previous project and has no account with us yet."""
    return AuthenticationError(
        "This app version signs in on the previous project",
        code=ErrorCode.UNSUPPORTED_APP_VERSION,
    )


@dataclass(frozen=True)
class SupabaseClaims:
    subject: uuid.UUID
    session_id: uuid.UUID
    expires_at: datetime
    #: Issued by ``SUPABASE_LEGACY_URL``: opens an existing account, never a new one.
    legacy: bool = False


def _claimed_issuer(token: str) -> object:
    """The ``iss`` a token claims. It only picks which keys the token is checked with."""
    if len(token) > MAX_TOKEN_LENGTH:
        return None
    try:
        return jwt.decode(token, options={"verify_signature": False}).get("iss")
    except (jwt.PyJWTError, ValueError, TypeError):
        return None


class SigningKeys:
    """Bounded JWKS cache, single-flight refresh, rotation, and no stale-on-error use."""

    def __init__(self, keys_url: str) -> None:
        self._keys_url = keys_url
        self._keys: list[dict[str, Any]] = []
        self._fetched = -float("inf")
        self._attempted = -float("inf")
        self._lock = asyncio.Lock()

    async def _fetch_keys(self, *, force: bool = False) -> list[dict[str, Any]]:
        async with self._lock:
            now = time.monotonic()
            if not force and now - self._fetched < 600:
                return self._keys
            if now - self._attempted < 30:
                if now - self._fetched < 600:
                    return self._keys
                # A fetch failed moments ago and no fresh key set is held: the
                # provider is unreachable, which says nothing about this token.
                # INVALID_TOKEN here made clients discard sessions that were fine.
                raise provider_unavailable()
            self._attempted = now
            try:
                async with httpx.AsyncClient(timeout=5) as client:
                    response = await client.get(self._keys_url)
                    response.raise_for_status()
                    keys = response.json()["keys"]
                    if not isinstance(keys, list) or len(keys) > 20:
                        raise ValueError("Invalid key set")
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                raise provider_unavailable() from exc
            self._keys, self._fetched = keys, now
            return keys

    async def signing_key(self, token: str, algorithms: tuple[str, ...]) -> tuple[str, Any]:
        """The algorithm and public key a token says it is signed with, or ``ValueError``."""
        if len(token) > MAX_TOKEN_LENGTH:
            raise ValueError("Oversize token")
        header = jwt.get_unverified_header(token)
        algorithm, kid = header.get("alg"), header.get("kid")
        if algorithm not in algorithms or not isinstance(kid, str) or not kid:
            raise ValueError("Unsupported signing key")
        entry = None
        for force in (False, True):
            keys = await self._fetch_keys(force=force)
            entry = next((k for k in keys if k.get("kid") == kid), None)
            if entry is not None:
                break
        if entry is None or entry.get("alg") != algorithm or entry.get("use", "sig") != "sig":
            raise ValueError("Unknown signing key")
        return algorithm, jwt.PyJWK(entry).key


class SupabaseVerifier(SigningKeys):
    """The seller's session token.

    ``legacy`` is a second verifier with its own issuer and key cache, for phone apps
    that still sign in on the previous project (docs/runbooks/SUPABASE_MOVE.md). It is
    read when such a token arrives, never at start-up, so its outage stays its own.
    """

    def __init__(self, settings: Settings, *, url: str | None = None) -> None:
        self.settings = settings
        self.issuer = (url or settings.supabase_url or "").rstrip("/") + "/auth/v1"
        super().__init__(self.issuer + "/.well-known/jwks.json")
        self.legacy: SupabaseVerifier | None = None
        if url is None and settings.supabase_legacy_url:
            self.legacy = SupabaseVerifier(settings, url=settings.supabase_legacy_url)

    async def warm_up(self) -> None:
        """Read the signing keys before the first token asks for them."""
        await self._fetch_keys()

    async def verify(self, token: str) -> SupabaseClaims:
        if self.legacy is not None and _claimed_issuer(token) == self.legacy.issuer:
            return replace(await self.legacy.verify(token), legacy=True)
        try:
            algorithm, key = await self.signing_key(token, ("ES256", "RS256"))
            claims = jwt.decode(
                token,
                key,
                algorithms=[algorithm],
                issuer=self.issuer,
                audience="authenticated",
                options={"require": ["exp", "iat", "sub", "iss", "aud", "session_id", "role"]},
            )
            if claims["role"] != "authenticated" or claims.get("is_anonymous", False):
                raise ValueError("Not a seller session")
            # SMS/phone sessions are never a supported seller credential.
            if any(m.get("method") in ("sms", "phone") for m in claims.get("amr", [])):
                raise ValueError("Phone login disabled")
            if claims.get("app_metadata", {}).get("provider") == "phone":
                raise ValueError("Phone login disabled")
            return SupabaseClaims(
                uuid.UUID(claims["sub"]),
                uuid.UUID(claims["session_id"]),
                datetime.fromtimestamp(claims["exp"], UTC),
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("Access token expired", code=ErrorCode.TOKEN_EXPIRED) from exc
        except (
            jwt.PyJWTError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OverflowError,
        ) as exc:
            raise invalid_token() from exc

    async def verified_email(self, token: str, claims: SupabaseClaims) -> str:
        """Read server-owned confirmation state; user_metadata is user-editable."""
        key = self.settings.supabase_anon_key
        if not key:
            raise invalid_token()
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.get(
                    self.issuer + "/user",
                    headers={"apikey": key.get_secret_value(), "Authorization": f"Bearer {token}"},
                )
                response.raise_for_status()
                user = response.json()
            if (
                user.get("id") != str(claims.subject)
                or not user.get("email_confirmed_at")
                or not user.get("email")
                or user.get("is_anonymous")
            ):
                raise invalid_token()
            return normalize_email(user["email"])
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise invalid_token() from exc


async def resolve_user(
    db: AsyncSession,
    verifier: SupabaseVerifier,
    token: str,
    claims: SupabaseClaims,
) -> User:
    """Unique constraints arbitrate concurrent first logins, including all new user writes."""
    query = sa.select(AuthIdentity).where(
        AuthIdentity.provider == AuthProvider.SUPABASE,
        AuthIdentity.provider_subject == str(claims.subject),
    )
    identity = (await db.execute(query)).scalar_one_or_none()
    if identity is None and claims.legacy:
        note_legacy_sign_in(claims, accepted=False)
        raise update_the_app()
    if identity is None:
        email = await verifier.verified_email(token, claims)
        try:
            async with db.begin_nested():
                candidates = (
                    (
                        await db.execute(
                            sa.select(AuthIdentity)
                            .where(
                                AuthIdentity.normalized_email == email,
                            )
                            .with_for_update()
                        )
                    )
                    .scalars()
                    .all()
                )
                owners = {row.user_id for row in candidates}
                if candidates:
                    # Both sides verified, exactly one owner, and no prior Supabase binding.
                    if len(owners) != 1 or not all(row.email_verified for row in candidates):
                        raise ConflictError("Account ownership needs support verification")
                    user = (
                        await db.execute(
                            sa.select(User)
                            .where(
                                User.id == next(iter(owners)),
                            )
                            .with_for_update()
                        )
                    ).scalar_one()
                    prior = (
                        await db.execute(
                            sa.select(AuthIdentity).where(
                                AuthIdentity.user_id == user.id,
                                AuthIdentity.provider == AuthProvider.SUPABASE,
                            )
                        )
                    ).scalar_one_or_none()
                    if prior is not None:
                        if prior.provider_subject != str(claims.subject):
                            raise ConflictError("Account already has a different identity")
                        identity = prior
                else:
                    user = User()
                    db.add(user)
                    await db.flush()
                if identity is None:
                    identity = AuthIdentity(
                        user_id=user.id,
                        provider=AuthProvider.SUPABASE,
                        provider_subject=str(claims.subject),
                        normalized_email=email,
                        email_verified=True,
                    )
                    db.add(identity)
                    await db.flush()
        except IntegrityError:
            identity = (await db.execute(query)).scalar_one_or_none()
            if identity is None:
                raise ConflictError("Account ownership needs support verification") from None
    resolved_user = await db.get(User, identity.user_id)
    if resolved_user is None or not resolved_user.is_active:
        raise AuthenticationError("Account is not active", code=ErrorCode.SESSION_REVOKED)
    return resolved_user


#: Legacy sessions already counted today by this process, and the day they belong to.
_legacy_counted: set[uuid.UUID] = set()
_legacy_day: date | None = None


def note_legacy_sign_in(claims: SupabaseClaims, *, accepted: bool) -> None:
    """One line per legacy session a day: when these stop, the bridge can go.

    Carries the app version and nothing about the person.
    """
    global _legacy_day
    today = utc_now().date()
    if today != _legacy_day:
        _legacy_counted.clear()
        _legacy_day = today
    if claims.session_id in _legacy_counted:
        return
    _legacy_counted.add(claims.session_id)
    log.info(
        "legacy sign-in",
        extra={
            "metric": "legacy_sign_in",
            "count": 1,
            "accepted": accepted,
            "app_version": current_context().app_version or "unknown",
        },
    )


async def known_caller(
    db: AsyncSession, claims: SupabaseClaims
) -> tuple[User, AuthSession | None, list[TenantSummary]] | None:
    """A returning person's user, session and workspaces in one read; ``None`` = first
    sign-in, or an account that may not sign in (``resolve_user`` says why)."""
    with allow_cross_tenant("login: resolve tenant memberships for authenticated user"):
        found = (
            await db.execute(
                sa.select(User, AuthSession, TenantUser, Tenant)
                .join(AuthIdentity, AuthIdentity.user_id == User.id)
                .outerjoin(AuthSession, AuthSession.id == claims.session_id)
                .outerjoin(TenantUser, TenantUser.user_id == User.id)
                .outerjoin(Tenant, sa.and_(Tenant.id == TenantUser.tenant_id, *OPEN_MEMBERSHIP))
                .where(
                    AuthIdentity.provider == AuthProvider.SUPABASE,
                    AuthIdentity.provider_subject == str(claims.subject),
                )
                .order_by(Tenant.created_at)
            )
        ).all()
    if not found or not found[0][0].is_active:
        return None
    workspaces = [summary_of(member, tenant) for _, _, member, tenant in found if tenant]
    return found[0][0], found[0][1], workspaces


async def resolve_session(
    db: AsyncSession,
    claims: SupabaseClaims,
    user: User,
    row: AuthSession | None = None,
    *,
    tenant_id: uuid.UUID | None = None,
) -> AuthSession:
    """Only routing/revocation metadata; this row never issues or stores a credential.

    ``row`` is the session when it was read already; without one it is made here, open in
    ``tenant_id``, in one statement: each one more is a long round trip the person waits for.
    """
    if row is None:
        dialect: Any = postgresql if db.get_bind().dialect.name == "postgresql" else sqlite
        row = await db.scalar(
            dialect.insert(AuthSession)
            .values(
                id=claims.session_id,
                user_id=user.id,
                tenant_id=tenant_id,
                expires_at=claims.expires_at,
            )
            .on_conflict_do_nothing(index_elements=["id"])
            .returning(AuthSession),
            # Nothing kept can be about a session that did not exist.
            execution_options={QUIET: True},
        )
        if row is not None:
            await link_signals.record(db, user.id, link_signals.SIGN_IN)
        else:
            row = await db.get(AuthSession, claims.session_id)
    if row is None or row.user_id != user.id or row.is_revoked:
        raise AuthenticationError("Session revoked", code=ErrorCode.SESSION_REVOKED)
    return row


#: P1: ``last_seen_at`` is written at most this often per session. It feeds the
#: "signed-in devices" list, which never needed per-request precision.
TOUCH_EVERY_SECONDS = 300
#: The write waits this long, so it never takes a connection the page is waiting for.
TOUCH_DELAY_SECONDS = 3.0

_touches: set[asyncio.Task[None]] = set()


def touch_session(row: AuthSession, claims: SupabaseClaims) -> None:
    """Keep ``expires_at``/``last_seen_at`` current without a write per request.

    Before P1 every request flushed an UPDATE of the session row, so the dozen
    calls of one page load each waited on the same row and paid a round trip.
    Now: one quiet UPDATE when the token outlives the row or the last touch is
    older than five minutes. Quiet = it does not clear the read caches
    (``app.core.perf``), since nothing cached depends on these two columns.

    The write is not part of the request. The reads of one page load arrive together
    with the same stale row; each used to update it inside its own transaction, and the
    database lets one transaction at a time change a row, so the first page after a
    pause ran them one after the other (~6 s). Now the first one notes it in the cache,
    where the others see it, and one short write follows.
    """
    from app.auth import principal_cache

    now = utc_now()
    expires = max(row.expires_at, claims.expires_at)
    stale = row.last_seen_at is None or (now - row.last_seen_at).total_seconds() >= (
        TOUCH_EVERY_SECONDS
    )
    if expires == row.expires_at and not stale:
        return
    values = {"expires_at": expires, "last_seen_at": now}
    for key, value in values.items():
        set_committed_value(row, key, value)
    principal_cache.note_touch(row.id, values)
    task = asyncio.get_running_loop().create_task(_write_touch(row.id, values))
    _touches.add(task)
    task.add_done_callback(_touches.discard)


async def _write_touch(session_id: uuid.UUID, values: dict[str, datetime]) -> None:
    from app.db.session import system_session

    await asyncio.sleep(TOUCH_DELAY_SECONDS)
    try:
        async with system_session("sign-in: session last seen") as db:
            await db.execute(
                sa.update(AuthSession)
                .where(AuthSession.id == session_id)
                .values(**values)
                .execution_options(**{QUIET: True, "synchronize_session": False})
            )
    except Exception as exc:
        # Nothing is lost: the row is still stale, so a later request writes it.
        log.warning("session last seen was not saved", extra={"error_type": type(exc).__name__})


async def delete_auth_identity(subject: str, settings: Settings) -> None:
    """Called by the retryable business deletion job, only for a user's final shop.

    While the bridge is on, the account goes from both projects: the copy left in the
    previous one could still sign in. 404 = already gone, so a retry is safe.
    """
    projects = [("SUPABASE", settings.supabase_url, settings.supabase_service_role_key)]
    if settings.supabase_legacy_url:
        legacy_key = settings.supabase_legacy_service_role_key
        projects.append(("SUPABASE_LEGACY", settings.supabase_legacy_url, legacy_key))
    targets = []
    for name, url, key in projects:
        if not key or not key.get_secret_value():
            raise RuntimeError(f"{name}_SERVICE_ROLE_KEY is required for account deletion")
        path = f"/auth/v1/admin/users/{uuid.UUID(subject)}"
        targets.append(((url or "").rstrip("/") + path, _admin_headers(key.get_secret_value())))
    async with httpx.AsyncClient(timeout=10) as client:
        for address, headers in targets:
            response = await client.delete(address, headers=headers)
            if response.status_code not in (200, 204, 404):
                # Do not retain provider response bodies or secrets in job errors.
                raise RuntimeError("Supabase account deletion failed; retry required")


async def legacy_keep_awake(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Hourly (worker cron): one small read in the previous project while the bridge is on.

    A Free plan project with almost no database traffic is paused after about a week, and
    installed phone apps could then not sign in. The health and key addresses never reach
    its database; listing one account does. The answer is dropped, never logged. Stops by
    itself when the ``SUPABASE_LEGACY_*`` values are emptied.
    """
    settings = get_settings()
    url, key = settings.supabase_legacy_url, settings.supabase_legacy_service_role_key
    if not url or not key or not key.get_secret_value():
        return {"state": "NOT_CONFIGURED"}
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                url.rstrip("/") + "/auth/v1/admin/users",
                params={"page": 1, "per_page": 1},
                headers=_admin_headers(key.get_secret_value()),
            )
        failure = None if response.status_code == 200 else f"http {response.status_code}"
    except httpx.HTTPError as exc:
        failure = type(exc).__name__
    if failure:
        log.error("previous Supabase project did not answer", extra={"failure": failure})
        return {"state": "FAILED", "failure": failure}
    log.info("previous Supabase project is awake", extra={"metric": "legacy_keep_awake"})
    return {"state": "OK"}


def _admin_headers(secret: str) -> dict[str, str]:
    """``sb_secret_...`` keys are not JWTs: Supabase refuses them as a Bearer token."""
    headers = {"apikey": secret}
    if secret.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {secret}"
    return headers
