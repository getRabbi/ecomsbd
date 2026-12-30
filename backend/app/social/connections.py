"""Creators' OAuth connections (V6 WP-H1.2, spec §6.4–6.5, §2.10.11).

``start`` checks the platform flag, the app credentials and the token key, and
returns the platform's consent URL with a one-use ``state``. ``connect`` (called by the
signed-in Studio with the callback's ticket, :func:`app.social.oauth.take_ticket`)
exchanges the code, stores every account the grant covers with encrypted tokens, and marks
the matching channel ``VERIFIED`` at L2 (ownership by OAuth). YouTube keeps no token: the
login proves the channel (L1) and the public API reads it. ``revoke`` ends the grant at the
platform where it has a call for that and deletes the account's data here
(:mod:`app.social.leaving`).
``refresh_due`` (job ``social_token_refresh``, hourly) refreshes TikTok tokens that
expire within two hours and Instagram tokens that expire within ten days, each saved at
once, and marks a connection ``EXPIRED`` when its
time ran out or the platform ended the grant. An outage only means "again in an hour". A workspace
whose TikTok flag is off, or whose app is not the one the connection was made through, is
left alone (``skipped``).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, timedelta
from typing import Any

import httpx
import sqlalchemy as sa
from cryptography.exceptions import InvalidTag
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import RateLimiter
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, ErrorCode, NotFoundError
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.social import oauth, tiktok
from app.social.channels import ChannelService, new_ownership_code
from app.social.leaving import forget_account, revoke_at_platform
from app.social.models import (
    ChannelStatus,
    ConnectionEnvironment,
    ConnectionStatus,
    SocialChannel,
    SocialConnection,
)
from app.social.port import (
    SANDBOX_LEVEL,
    Connection,
    PlatformUnavailableError,
    SocialError,
    get_manifest,
)
from app.social.tokens import TokenCipher, token_context

__all__ = ["ConnectionService", "social_token_refresh"]

log = get_logger(__name__)

#: Instagram's token lives 60 days and renews itself while it is valid.
INSTAGRAM_REFRESH_AHEAD = timedelta(days=10)


def _http_client() -> httpx.AsyncClient:
    """The client for platform calls (tests replace it with recorded fixtures)."""
    return httpx.AsyncClient(timeout=20.0)


class ConnectionService:
    def __init__(
        self, db: AsyncSession, settings: Settings, *, http: httpx.AsyncClient | None = None
    ) -> None:
        self.db = db
        self.settings = settings
        self.http = http

    async def _ready(self, platform: str, tenant_id: uuid.UUID) -> TokenCipher:
        if platform not in oauth.OAUTH_PROVIDERS:
            raise PlatformUnavailableError(f"{platform} has no connection", reason="NO_OAUTH")
        if platform == tiktok.PLATFORM:
            return TokenCipher(self.settings)  # ``tiktok.available`` asked the rest
        manifest = get_manifest(platform)
        flags = FeatureFlagService(self.db)
        if not await flags.is_enabled(FlagKey(manifest.flag), tenant_id=tenant_id):
            raise PlatformUnavailableError(f"{platform} is off", reason="FLAG_OFF")
        if platform == "youtube" and self.settings.youtube_api_key is None:
            raise PlatformUnavailableError("no YouTube key", reason=manifest.blocked_code)
        return TokenCipher(self.settings)

    async def start(
        self, platform: str, *, tenant_id: uuid.UUID, user_id: uuid.UUID, client: str = "web"
    ) -> str:
        environment = await self._environment(platform, tenant_id)
        await self._ready(platform, tenant_id)
        state = await oauth.new_state(tenant_id, user_id, platform, environment, client)
        return oauth.authorize_url(platform, state, self.settings, environment)

    async def _environment(self, platform: str, tenant_id: uuid.UUID) -> str:
        """Which of the platform's apps serves this workspace; an error when none does."""
        if platform != tiktok.PLATFORM:
            return ConnectionEnvironment.PRODUCTION
        environment, why = await tiktok.available(self.db, self.settings, tenant_id)
        if environment is None:
            raise PlatformUnavailableError("tiktok is not open", reason=why)
        return environment

    async def live(self) -> list[SocialConnection]:
        rows = await self.db.scalars(
            sa.select(SocialConnection)
            .where(SocialConnection.status != ConnectionStatus.REVOKED)
            .order_by(SocialConnection.created_at)
        )
        return list(rows.all())

    async def connect(self, state: oauth.OAuthState, code: str) -> Sequence[SocialChannel]:
        """Finish a login: the channels it connected. Runs in the state's tenant scope."""
        if state.platform == "youtube":
            await self._ready(state.platform, state.tenant_id)
            grant = await self._grant(state, code)
            return await ChannelService(self.db, self.settings).prove_by_login(
                state.tenant_id, state.platform, [a.external_account_id for a in grant.accounts]
            )
        rows = await self.complete(state, code)
        found = await self.db.scalars(
            sa.select(SocialChannel).where(
                SocialChannel.tenant_id == state.tenant_id,
                SocialChannel.connection_id.in_([r.id for r in rows]),
            )
        )
        return list(found.all())

    async def _grant(self, state: oauth.OAuthState, code: str) -> oauth.Grant:
        client = self.http or _http_client()
        try:
            return await oauth.exchange_code(
                state.platform, code, self.settings, client, state.environment
            )
        finally:
            if self.http is None:
                await client.aclose()

    async def complete(self, state: oauth.OAuthState, code: str) -> list[SocialConnection]:
        """Exchange the code and store the accounts. Runs in the state's tenant scope. An
        account another workspace has is left out; an error when nothing is left."""
        cipher = await self._ready(state.platform, state.tenant_id)
        if await self._environment(state.platform, state.tenant_id) != state.environment:
            raise PlatformUnavailableError("the app changed", reason="ENVIRONMENT_CHANGED")
        grant = await self._grant(state, code)
        now = utc_now()
        rows: list[SocialConnection] = []
        for account in grant.accounts:
            if await self._claimed(state.tenant_id, account):
                continue
            row = await self.db.scalar(
                sa.select(SocialConnection).where(
                    SocialConnection.platform == account.platform,
                    SocialConnection.external_account_id == account.external_account_id,
                )
            )
            if row is None:
                row = SocialConnection(
                    platform=account.platform, external_account_id=account.external_account_id
                )
                self.db.add(row)
            ctx = token_context(
                state.tenant_id, account.platform, account.external_account_id, "access"
            )
            row.account_name = (account.name or "")[:200] or None
            row.token_enc = cipher.encrypt(account.access_token, context=ctx)
            row.refresh_token_enc = (
                cipher.encrypt(account.refresh_token, context=ctx.replace(":access", ":refresh"))
                if account.refresh_token
                else None
            )
            row.scopes = list(grant.scopes)
            row.status = ConnectionStatus.LIVE
            row.expires_at = (
                now + timedelta(seconds=account.expires_in) if account.expires_in else None
            )
            row.refresh_expires_at = (
                now + timedelta(seconds=account.refresh_expires_in)
                if account.refresh_expires_in
                else None
            )
            row.last_refreshed_at = now
            row.connected_by = state.user_id
            row.provider_user_id = account.provider_user_id
            row.last_error = None
            row.environment = state.environment
            row.last_synced_at = now if account.profile is not None else row.last_synced_at
            await self.db.flush()
            await self._channel(row, account)
            rows.append(row)
        if grant.accounts and not rows:
            raise ConflictError(code=ErrorCode.SOCIAL_CHANNEL_CLAIMED)
        await self.db.flush()
        return rows

    async def _claimed(self, tenant_id: uuid.UUID, account: oauth.Account) -> bool:
        """One account serves one workspace: two would both be paid for its videos."""
        with allow_cross_tenant("social: is this account connected to another workspace"):
            other = await self.db.scalar(
                sa.select(SocialConnection.id)
                .where(
                    SocialConnection.platform == account.platform,
                    SocialConnection.external_account_id == account.external_account_id,
                    SocialConnection.status == ConnectionStatus.LIVE,
                    SocialConnection.tenant_id != tenant_id,
                )
                .limit(1)
            )
        return other is not None

    async def _channel(self, row: SocialConnection, account: oauth.Account) -> None:
        channel = await self.db.scalar(
            sa.select(SocialChannel).where(
                SocialChannel.platform == row.platform,
                SocialChannel.channel_id == row.external_account_id,
            )
        )
        if channel is None:
            channel = SocialChannel(
                platform=row.platform,
                channel_id=row.external_account_id,
                url=_profile_url(row.platform, account),
                ownership_code=new_ownership_code(),
            )
            self.db.add(channel)
        channel.title = (account.name or "")[:200] or channel.title
        channel.handle = (account.handle or "")[:100] or channel.handle
        channel.followers = account.followers
        channel.stats_read_at = utc_now()
        channel.status = ChannelStatus.VERIFIED
        channel.verified_level = get_manifest(row.platform).level
        if row.environment == ConnectionEnvironment.SANDBOX:
            channel.verified_level = SANDBOX_LEVEL
        if account.profile is not None:
            tiktok.apply_profile(channel, account.profile, utc_now())
        channel.ownership_method = "OAUTH"
        channel.ownership_verified_at = utc_now()
        channel.connection_id = row.id

    async def get(self, connection_id: uuid.UUID) -> SocialConnection:
        row = await self.db.get(SocialConnection, connection_id)
        if row is None or row.status == ConnectionStatus.REVOKED:
            raise NotFoundError()
        return row

    def connection(self, row: SocialConnection) -> Connection:
        """The decrypted connection for an adapter. Never returned by the API."""
        if row.status != ConnectionStatus.LIVE or not row.token_enc:
            raise PlatformUnavailableError("connection not live", reason="CONNECTION_NOT_LIVE")
        ctx = token_context(row.tenant_id, row.platform, row.external_account_id, "access")
        token = TokenCipher(self.settings).decrypt(row.token_enc, context=ctx)
        return Connection(
            row.platform,
            row.external_account_id,
            token,
            tuple(row.scopes or ()),
            row.environment,
        )

    async def revoke(self, row: SocialConnection) -> None:
        if row.platform == tiktok.PLATFORM:
            await tiktok.disconnect(self.db, self.settings, row)
            return
        await revoke_at_platform(self.db, self.settings, row)
        await forget_account(
            self.db,
            tenant_id=row.tenant_id,
            platform=row.platform,
            account_id=row.external_account_id,
        )

    async def mark_expired(self, row: SocialConnection, reason: str) -> None:
        row.status = ConnectionStatus.EXPIRED
        row.last_error = reason[:40]
        await self.db.flush()
        from app.hires.events import connection_expired_event

        await connection_expired_event(self.db, row.id, row.tenant_id)

    async def _refresh_instagram(self, row: SocialConnection, client: httpx.AsyncClient) -> str:
        """``REFRESHED``, ``EXPIRED``/``REFUSED`` (the creator must connect again) or ``RETRY``."""
        now = utc_now()
        ends = row.expires_at
        if ends is None or (ends if ends.tzinfo else ends.replace(tzinfo=UTC)) <= now:
            await self.mark_expired(row, "TOKEN_EXPIRED")
            return "EXPIRED"
        try:
            token = self.connection(row).access_token
            account = await oauth.refresh_instagram(token, client)
        except oauth.GrantRefusedError as exc:
            await self.mark_expired(row, str(exc.reason or exc.code))
            return "REFUSED"
        except (SocialError, InvalidTag, ValueError) as exc:
            row.last_error = str(getattr(exc, "reason", None) or "TOKEN_UNREADABLE")[:40]
            log.warning("instagram: token not renewed", extra={"reason": row.last_error})
            await self.db.flush()
            return "RETRY"
        ctx = token_context(row.tenant_id, row.platform, row.external_account_id, "access")
        row.token_enc = TokenCipher(self.settings).encrypt(account.access_token, context=ctx)
        row.expires_at = now + timedelta(seconds=account.expires_in or 5_184_000)
        row.last_refreshed_at, row.last_error = now, None
        await self.db.flush()
        return "REFRESHED"

    async def refresh_due(self, *, limit: int = 200) -> dict[str, int]:
        """Across tenants (system session): refresh or expire. Bounded per run. Every
        renewal is committed by itself: TikTok has replaced the old refresh token, so
        losing the new one would cut the creator off. Those that failed last time come
        last, so they never keep a healthy one waiting."""
        now = utc_now()
        counts = {"refreshed": 0, "expired": 0, "failed": 0, "retry": 0, "skipped": 0}
        due = (
            SocialConnection.status == ConnectionStatus.LIVE,
            SocialConnection.expires_at.is_not(None),
            sa.or_(
                SocialConnection.expires_at <= now + tiktok.REFRESH_AHEAD,
                sa.and_(
                    SocialConnection.platform == "instagram",
                    SocialConnection.expires_at <= now + INSTAGRAM_REFRESH_AHEAD,
                ),
            ),
        )
        rows = (
            (
                await self.db.execute(
                    sa.select(
                        SocialConnection.id,
                        SocialConnection.tenant_id,
                        SocialConnection.platform,
                        SocialConnection.environment,
                    )
                    .where(*due)
                    .order_by(SocialConnection.last_error.is_not(None), SocialConnection.expires_at)
                )
            )
            .tuples()
            .all()
        )
        apps = await tiktok.serving(
            self.db, self.settings, {t for _, t, platform, _ in rows if platform == tiktok.PLATFORM}
        )
        ids = [
            connection_id
            for connection_id, tenant_id, platform, environment in rows
            if platform != tiktok.PLATFORM or apps.get(tenant_id) == environment
        ]
        counts["skipped"] = len(rows) - len(ids)
        if not ids:
            return counts
        names = {"REFRESHED": "refreshed", "EXPIRED": "expired", "REFUSED": "failed"}
        client = self.http or _http_client()
        try:
            for connection_id in ids[:limit]:
                async with RateLimiter().lock(
                    tiktok.refresh_lock(connection_id), ttl_seconds=45
                ) as mine:
                    if not mine:
                        continue
                    # Read it again under the lock: a screen may have renewed it just now.
                    row = await self.db.scalar(
                        sa.select(SocialConnection)
                        .where(SocialConnection.id == connection_id, *due)
                        .execution_options(populate_existing=True)
                    )
                    if row is None:
                        continue
                    if row.platform == "instagram":
                        outcome = await self._refresh_instagram(row, client)
                    else:
                        outcome = await tiktok.refresh_row(self.db, row, self.settings, client)
                    await self.db.commit()
                    counts[names.get(outcome, "retry")] += 1
        finally:
            if self.http is None:
                await client.aclose()
        return counts


def _profile_url(platform: str, account: oauth.Account) -> str:
    if platform == "facebook_page":
        return f"https://www.facebook.com/{account.external_account_id}"
    if platform == "instagram":
        return f"https://www.instagram.com/{account.handle or account.external_account_id}"
    # Without the profile permission there is no @name, and the account id is not one.
    return (
        f"https://www.tiktok.com/@{account.handle}" if account.handle else "https://www.tiktok.com/"
    )


async def social_token_refresh(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """V6 job (hourly, spec §6.5): refresh or expire connections. Idempotent."""
    from app.core.config import get_settings
    from app.db.session import system_session

    settings = get_settings()
    if settings.social_token_enc_key is None:
        return {"refreshed": 0, "expired": 0, "failed": 0, "retry": 0, "skipped": 1}
    async with system_session("social: token refresh") as db:
        counts = await ConnectionService(db, settings).refresh_due()
    log.info("social token refresh", extra=counts)
    return counts
