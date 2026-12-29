"""TikTok accounts of a creator workspace: which app serves whom, live tokens, several
accounts at once, choosing videos, and leaving.

**Two apps.** A workspace marked as test (``tenants.is_test``) connects through the Sandbox
app or not at all; every other workspace connects through the production app, and only when
``TIKTOK_MODE=production``. Missing keys never send a workspace to the other app. A connection belongs to the app it was made through:
its tokens are refreshed and revoked with that app's keys, and it stops being used when the
workspace moves to the other app. Numbers read through the Sandbox app are level ``T2``:
the test workspace sees them, and no settlement, "verified" label or public page uses them.

**Tokens.** TikTok's access tokens are short and every refresh replaces the refresh token.
So a refresh is saved at once in its own transaction, one at a time per connection, and an
outage never ends a connection, however long it lasts: only TikTok saying that the grant is
over does, or the end of the refresh token's own life. While the flag is off for a workspace,
or it belongs to the other app, its tokens are left alone and are renewed when it is back.

**Videos are chosen, not collected.** Nothing from the account is stored until the creator
picks a video (or hands it in for a paid job). Pictures are TikTok's own links.

**Leaving** revokes the grant at TikTok and deletes the account, its videos and their
readings here. What a paid job was settled on (``metric_snapshots``) stays with the job.
"""

from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable, Collection, Sequence
from datetime import datetime, timedelta
from typing import Any

import httpx
import sqlalchemy as sa
from cryptography.exceptions import InvalidTag
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import RateLimiter
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.logging import get_logger
from app.db.session import system_session
from app.social import oauth
from app.social.connected import (
    TikTokAdapter,
    TokenExpiredError,
    expand_tiktok_url,
    parse_tiktok_url,
)
from app.social.models import (
    ConnectionEnvironment,
    ConnectionStatus,
    SocialChannel,
    SocialConnection,
)
from app.social.port import (
    SANDBOX_LEVEL,
    ChannelStats,
    Connection,
    ContentNotFoundError,
    ContentRef,
    NotOwnVideoError,
    PlatformUnavailableError,
    SocialError,
    StatsReading,
    get_manifest,
)
from app.social.tokens import TokenCipher, token_context

__all__ = [
    "PLATFORM",
    "REFRESH_AHEAD",
    "TikTokAccounts",
    "apply_profile",
    "available",
    "connection_state",
    "disconnect",
    "environment_for",
    "http_client",
    "is_configured",
    "live_connection",
    "missing_scopes",
    "open_accounts",
    "refresh_lock",
    "refresh_row",
    "revoke_at_tiktok",
    "serving",
]

log = get_logger(__name__)

PLATFORM = "tiktok"
#: A token this close to its end is renewed before it is used.
_FRESH_FOR = timedelta(minutes=5)
#: The hourly job renews what ends before its next two runs.
REFRESH_AHEAD = timedelta(hours=2)
_LOCK_SECONDS = 45


def http_client() -> httpx.AsyncClient:
    """The client for TikTok calls (tests replace it with recorded answers)."""
    from app.social import connections

    return connections._http_client()


# ------------------------------------------------------------- which app ---


def _has_keys(settings: Settings, environment: str) -> bool:
    if environment == ConnectionEnvironment.SANDBOX:
        return (
            settings.tiktok_sandbox_client_key is not None
            and settings.tiktok_sandbox_client_secret is not None
        )
    return settings.tiktok_client_key is not None and settings.tiktok_client_secret is not None


def is_configured(settings: Settings) -> bool:
    """Whether any workspace could connect at all (jobs stop early when none can)."""
    return _has_keys(settings, ConnectionEnvironment.SANDBOX) or (
        settings.tiktok_mode == "production" and _has_keys(settings, "PRODUCTION")
    )


def _app_of(settings: Settings, *, is_test: bool) -> str | None:
    """A test workspace has the Sandbox app or none: never the production app instead."""
    if is_test:
        sandbox = ConnectionEnvironment.SANDBOX
        return sandbox if _has_keys(settings, sandbox) else None
    production = ConnectionEnvironment.PRODUCTION
    open_ = settings.tiktok_mode == "production" and _has_keys(settings, production)
    return production if open_ else None


async def environment_for(db: AsyncSession, settings: Settings, tenant_id: uuid.UUID) -> str | None:
    """The app this workspace connects through, or ``None``: TikTok is not open for it."""
    from app.tenants.models import Tenant

    is_test = await db.scalar(sa.select(Tenant.is_test).where(Tenant.id == tenant_id))
    return None if is_test is None else _app_of(settings, is_test=is_test)


async def serving(
    db: AsyncSession, settings: Settings, tenant_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """The app that serves each of these workspaces now. One TikTok is off or closed for is
    left out. For jobs: two reads for all of them."""
    from app.tenants.models import Tenant

    if not tenant_ids:
        return {}
    flag = FlagKey(get_manifest(PLATFORM).flag)
    on = await FeatureFlagService(db).enabled_for(flag, tenant_ids)
    rows = await db.execute(sa.select(Tenant.id, Tenant.is_test).where(Tenant.id.in_(on)))
    apps = {tenant_id: _app_of(settings, is_test=is_test) for tenant_id, is_test in rows.tuples()}
    return {tenant_id: app for tenant_id, app in apps.items() if app is not None}


async def available(
    db: AsyncSession, settings: Settings, tenant_id: uuid.UUID
) -> tuple[str | None, str | None]:
    """``(environment, None)`` or ``(None, why not)``."""
    manifest = get_manifest(PLATFORM)
    if not await FeatureFlagService(db).is_enabled(FlagKey(manifest.flag), tenant_id=tenant_id):
        return None, "FLAG_OFF"
    environment = await environment_for(db, settings, tenant_id)
    if environment is None:
        return None, manifest.blocked_code
    if settings.social_token_enc_key is None:
        return None, "SOCIAL_TOKEN_ENC_KEY_REQUIRED"
    return environment, None


def missing_scopes(scopes: Sequence[str] | None) -> list[str]:
    """What the creator left unticked on TikTok's page."""
    return [s for s in oauth.TIKTOK_SCOPES if s not in (scopes or ())]


# ---------------------------------------------------------------- tokens ---


def _context(row: SocialConnection, kind: str) -> str:
    return token_context(row.tenant_id, row.platform, row.external_account_id, kind)


def _decrypt(row: SocialConnection, sealed: str, kind: str, settings: Settings) -> str:
    """A stored token. One we cannot read (the key was changed) is this account's trouble
    only: a job goes on with the others, and putting the key back repairs it."""
    try:
        return TokenCipher(settings).decrypt(sealed, context=_context(row, kind))
    except (InvalidTag, ValueError) as exc:
        raise PlatformUnavailableError(
            "stored token cannot be read", reason="TOKEN_UNREADABLE"
        ) from exc


def _open(row: SocialConnection, settings: Settings) -> Connection:
    if row.status != ConnectionStatus.LIVE or not row.token_enc:
        raise PlatformUnavailableError("connection not live", reason="CONNECTION_NOT_LIVE")
    token = _decrypt(row, row.token_enc, "access", settings)
    return Connection(
        row.platform,
        row.external_account_id,
        token,
        tuple(row.scopes or ()),
        row.environment,
    )


async def refresh_row(
    db: AsyncSession, row: SocialConnection, settings: Settings, client: httpx.AsyncClient
) -> str:
    """Renew one connection's tokens: ``REFRESHED``; ``EXPIRED`` (ran out) or ``REFUSED``
    (TikTok ended it), when the creator must connect again; or ``RETRY`` (nothing changed).
    The caller commits at once: TikTok has already stopped accepting the old refresh token."""
    from app.social.connections import ConnectionService

    now = utc_now()
    service = ConnectionService(db, settings)
    over = row.refresh_expires_at is not None and row.refresh_expires_at <= now
    if not row.refresh_token_enc or over:
        await service.mark_expired(row, "REFRESH_EXPIRED")
        return "EXPIRED"
    cipher = TokenCipher(settings)
    try:
        account = await oauth.refresh_grant(
            row.platform,
            _decrypt(row, row.refresh_token_enc, "refresh", settings),
            settings,
            client,
            row.environment,
        )
    except oauth.GrantRefusedError as exc:
        await service.mark_expired(row, str(exc.reason or exc.code))
        return "REFUSED"
    except SocialError as exc:
        # An outage, a limit, our own keys: the creator's permission still stands.
        reason = str(getattr(exc, "reason", None) or exc.code)[:40]
        row.last_error = reason
        log.warning("tiktok: token refresh failed, will retry", extra={"reason": reason})
        await db.flush()
        return "RETRY"
    row.token_enc = cipher.encrypt(account.access_token, context=_context(row, "access"))
    if account.refresh_token:
        row.refresh_token_enc = cipher.encrypt(
            account.refresh_token, context=_context(row, "refresh")
        )
    # No lifetime in the answer: short enough to be renewed again soon.
    row.expires_at = now + timedelta(seconds=account.expires_in or 3_600)
    if account.refresh_expires_in:
        row.refresh_expires_at = now + timedelta(seconds=account.refresh_expires_in)
    row.last_refreshed_at = now
    row.last_error = None
    await db.flush()
    return "REFRESHED"


def refresh_lock(connection_id: uuid.UUID) -> str:
    """One renewal at a time: a second one would use a refresh token TikTok just replaced."""
    return f"social:tiktok:refresh:{connection_id}"


def _ending(row: SocialConnection, within: timedelta) -> bool:
    return row.expires_at is not None and row.expires_at <= utc_now() + within


async def live_connection(
    settings: Settings, connection_id: uuid.UUID, *, failed_token: str | None = None
) -> Connection:
    """A connection whose token works now, renewed first when it is ending or when TikTok
    just refused ``failed_token``. Its own transaction, one renewal at a time."""
    lock = refresh_lock(connection_id)
    for attempt in range(6):
        async with (
            RateLimiter().lock(lock, ttl_seconds=_LOCK_SECONDS) as mine,
            system_session("tiktok: a live token") as db,
        ):
            row = await db.get(SocialConnection, connection_id)
            if row is None:
                raise PlatformUnavailableError("no connection", reason="CONNECTION_NOT_LIVE")
            found = _open(row, settings)
            if found.access_token != failed_token and not _ending(row, _FRESH_FOR):
                return found
            if mine:
                client = http_client()
                try:
                    outcome = await refresh_row(db, row, settings, client)
                finally:
                    await client.aclose()
                if outcome == "REFRESHED":
                    found = _open(row, settings)
                await db.commit()
                if outcome == "REFRESHED":
                    return found
                if outcome != "RETRY":
                    raise TokenExpiredError("tiktok token no longer valid")
                raise PlatformUnavailableError("tiktok token not renewed", reason="NETWORK")
        # Someone else is renewing it: use what they get.
        await asyncio.sleep(0.5 * (attempt + 1))
    raise PlatformUnavailableError("tiktok token is being renewed", reason="NETWORK")


# -------------------------------------------------------------- accounts ---


class TikTokAccounts:
    """Every live TikTok account of one workspace, behind the platform port: a link is looked
    for on each account, a video is read with the token of the account it belongs to."""

    code = PLATFORM

    def __init__(
        self,
        settings: Settings,
        connections: Sequence[tuple[uuid.UUID, str | None, Connection]],
        http: httpx.AsyncClient,
    ) -> None:
        self.manifest = get_manifest(PLATFORM)
        self.settings = settings
        self._http = http
        #: account id → (connection row id, @handle, connection)
        self._by_account = {c.external_account_id: (i, h, c) for i, h, c in connections}

    @property
    def level(self) -> str:
        environments = {c.environment for _, _, c in self._by_account.values()}
        sandbox = ConnectionEnvironment.SANDBOX in environments
        return SANDBOX_LEVEL if sandbox else self.manifest.level

    async def call[T](self, account: str, work: Callable[[TikTokAdapter], Awaitable[T]]) -> T:
        """``work`` with this account's adapter; a refused token is renewed once."""
        found = self._by_account.get(account)
        if found is None:
            raise PlatformUnavailableError("account not connected", reason="NOT_CONNECTED")
        connection_id, handle, connection = found
        try:
            return await work(TikTokAdapter(connection, http=self._http))
        except TokenExpiredError:
            connection = await live_connection(
                self.settings, connection_id, failed_token=connection.access_token
            )
            self._by_account[account] = (connection_id, handle, connection)
            return await work(TikTokAdapter(connection, http=self._http))

    async def resolve(self, url: str) -> ContentRef:
        full = await expand_tiktok_url(url, self._http)
        parse_tiktok_url(full)  # refuse a wrong link before asking TikTok anything
        name = full.split("tiktok.com/", 1)[-1].split("/", 1)[0].removeprefix("@").lower()
        accounts = sorted(
            self._by_account, key=lambda a: (self._by_account[a][1] or "").lower() != name
        )
        for account in accounts:
            try:
                return await self.call(account, lambda adapter: adapter.resolve(full))
            except ContentNotFoundError:
                continue
        raise NotOwnVideoError("this video is not on a TikTok account you connected")

    async def read_stats(
        self, refs: list[ContentRef], *, purpose: str = "snapshots"
    ) -> list[StatsReading]:
        """A reading for every video TikTok answered about. A video whose account did not
        answer is left out: "no answer" must never look like "removed"."""
        groups: dict[str, list[ContentRef]] = defaultdict(list)
        only = next(iter(self._by_account)) if len(self._by_account) == 1 else None
        for ref in refs:
            groups[ref.channel_id or only or ""].append(ref)
        out: list[StatsReading] = []
        failure: SocialError | None = None
        for account in groups:
            mine = groups[account]

            async def read(
                adapter: TikTokAdapter, refs: list[ContentRef] = mine
            ) -> list[StatsReading]:
                return await adapter.read_stats(refs)

            try:
                out += await self.call(account, read)
            except SocialError as exc:
                failure = exc
        if failure is not None and not out:
            raise failure
        return out

    async def channel_profile(self, conn: Connection | None, channel_id: str) -> ChannelStats:
        return await self.call(channel_id, lambda a: a.channel_profile(None, channel_id))

    async def recent_items(
        self, conn: Connection | None, channel_id: str, limit: int
    ) -> list[ContentRef]:
        return await self.call(channel_id, lambda a: a.recent_items(None, channel_id, limit))

    async def aclose(self) -> None:
        await self._http.aclose()


async def open_accounts(
    db: AsyncSession,
    settings: Settings,
    tenant_id: uuid.UUID,
    *,
    connection_id: uuid.UUID | None = None,
) -> TikTokAccounts:
    """The workspace's live accounts (or one of them), with tokens that work now."""
    environment, why = await available(db, settings, tenant_id)
    if environment is None:
        raise PlatformUnavailableError("tiktok is not open", reason=why)
    where = [
        SocialConnection.tenant_id == tenant_id,
        SocialConnection.platform == PLATFORM,
        SocialConnection.status == ConnectionStatus.LIVE,
        SocialConnection.environment == environment,
    ]
    if connection_id is not None:
        where.append(SocialConnection.id == connection_id)
    rows = (
        await db.execute(
            sa.select(SocialConnection, SocialChannel.handle)
            .outerjoin(
                SocialChannel,
                sa.and_(
                    SocialChannel.connection_id == SocialConnection.id,
                    SocialChannel.tenant_id == tenant_id,
                ),
            )
            .where(*where)
            .order_by(SocialConnection.created_at)
        )
    ).tuples()
    found: list[tuple[uuid.UUID, str | None, Connection]] = []
    failure: SocialError | None = None
    for row, handle in rows.all():
        try:
            connection = (
                await live_connection(settings, row.id)
                if _ending(row, _FRESH_FOR)
                else _open(row, settings)
            )
        except SocialError as exc:
            failure = exc
            continue
        found.append((row.id, handle, connection))
    if not found:
        raise failure or PlatformUnavailableError("no tiktok account", reason="NOT_CONNECTED")
    return TikTokAccounts(settings, found, http_client())


# --------------------------------------------------------------- profile ---


def apply_profile(channel: SocialChannel, stats: ChannelStats, now: datetime) -> None:
    """What the account says about itself now. A field the creator no longer allows goes."""
    channel.title = (stats.title or "")[:200] or None
    channel.handle = (stats.handle or "")[:100] or None
    channel.bio = (stats.description or "")[:300] or None
    picture = stats.thumbnail_url
    channel.thumbnail_url = picture if picture and len(picture) <= 1000 else None
    channel.is_verified = stats.is_verified
    channel.followers = stats.followers
    channel.following = stats.following
    channel.likes_total = stats.likes_total
    channel.video_count = stats.video_count
    if stats.profile_url and len(stats.profile_url) <= 300:
        channel.url = stats.profile_url
    channel.stats_read_at = now


# --------------------------------------------------------------- leaving ---


async def revoke_at_tiktok(row: SocialConnection, settings: Settings) -> bool:
    """Take ecomsbd off the creator's connected apps. ``False``: TikTok did not confirm it;
    the tokens are deleted here all the same and end by themselves."""
    if not row.token_enc:
        return False
    client = http_client()
    try:
        connection = _open(row, settings)
        await oauth.revoke_grant(connection.access_token, settings, client, row.environment)
        return True
    except Exception as exc:  # leaving must never depend on TikTok answering
        log.warning("tiktok: revoke not confirmed", extra={"error": type(exc).__name__})
        return False
    finally:
        await client.aclose()


async def disconnect(db: AsyncSession, settings: Settings, row: SocialConnection) -> bool:
    """Revoke at TikTok, then delete the account, its videos and their readings."""
    from app.creator_profiles.models import PortfolioItem
    from app.metrics.models import VideoReading

    revoked = await revoke_at_tiktok(row, settings)
    tenant_id = row.tenant_id
    channels = (
        await db.scalars(
            sa.select(SocialChannel.id).where(
                SocialChannel.tenant_id == tenant_id,
                SocialChannel.platform == PLATFORM,
                SocialChannel.channel_id == row.external_account_id,
            )
        )
    ).all()
    items = sa.select(PortfolioItem.id).where(
        PortfolioItem.tenant_id == tenant_id,
        PortfolioItem.platform == PLATFORM,
        PortfolioItem.channel_row_id.in_(channels),
    )
    await db.execute(
        sa.delete(VideoReading).where(
            VideoReading.tenant_id == tenant_id, VideoReading.item_id.in_(items)
        )
    )
    for model, ids in (
        (PortfolioItem, items),
        (SocialChannel, channels),
        (SocialConnection, [row.id]),
    ):
        await db.execute(
            sa.delete(model)
            .where(model.tenant_id == tenant_id, model.id.in_(ids))
            .execution_options(synchronize_session=False)
        )
    await enqueue(
        db,
        OutboxTopic.MARKET_PUBLIC_PROFILE_CHANGED,
        {"kind": "CREATOR", "tenant_id": str(tenant_id)},
        tenant_id=tenant_id,
    )
    await db.flush()
    log.info("tiktok: account disconnected", extra={"revoked_at_tiktok": revoked})
    return revoked


def connection_state(row: SocialConnection) -> dict[str, Any]:
    """How a connection is doing, for its owner. No token, ever."""
    return {
        "id": row.id,
        "status": row.status,
        "sandbox": row.environment == ConnectionEnvironment.SANDBOX,
        "scopes": list(row.scopes or []),
        "missing_scopes": missing_scopes(row.scopes),
        "last_synced_at": row.last_synced_at,
        "last_error": row.last_error,
        "connected_at": row.created_at,
    }
