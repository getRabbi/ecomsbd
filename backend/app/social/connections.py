"""Creators' OAuth connections (V6 WP-H1.2, spec §6.4–6.5, §2.10.11).

``start`` checks the platform flag, the app credentials and the token key, and
returns the platform's consent URL with a one-use ``state``. ``complete`` (the
callback) consumes the state, exchanges the code, stores every account the grant
covers with encrypted tokens, and marks the matching channel ``VERIFIED`` at L2
(ownership by OAuth). ``revoke`` deletes the tokens. ``refresh_due`` (job
``social_token_refresh``, hourly) refreshes TikTok tokens that expire within
two hours and marks connections whose refresh failed or ran out ``EXPIRED``.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import httpx
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.social import oauth
from app.social.channels import new_ownership_code
from app.social.models import (
    ChannelStatus,
    ConnectionStatus,
    SocialChannel,
    SocialConnection,
)
from app.social.port import Connection, PlatformUnavailableError, SocialError, get_manifest
from app.social.tokens import TokenCipher, token_context

__all__ = ["ConnectionService", "social_token_refresh"]

log = get_logger(__name__)
_REFRESH_AHEAD = timedelta(hours=2)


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

    async def _ready(self, platform: str) -> TokenCipher:
        if platform not in oauth.OAUTH_PROVIDERS:
            raise PlatformUnavailableError(f"{platform} has no connection", reason="NO_OAUTH")
        manifest = get_manifest(platform)
        if not await FeatureFlagService(self.db).is_enabled(FlagKey(manifest.flag)):
            raise PlatformUnavailableError(f"{platform} is off", reason="FLAG_OFF")
        return TokenCipher(self.settings)

    async def start(self, platform: str, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> str:
        await self._ready(platform)
        state = await oauth.new_state(tenant_id, user_id, platform)
        return oauth.authorize_url(platform, state, self.settings)

    async def live(self) -> list[SocialConnection]:
        rows = await self.db.scalars(
            sa.select(SocialConnection)
            .where(SocialConnection.status != ConnectionStatus.REVOKED)
            .order_by(SocialConnection.created_at)
        )
        return list(rows.all())

    async def complete(self, state: oauth.OAuthState, code: str) -> list[SocialConnection]:
        """Runs inside the state's tenant scope (the callback sets it)."""
        cipher = await self._ready(state.platform)
        client = self.http or _http_client()
        try:
            grant = await oauth.exchange_code(state.platform, code, self.settings, client)
        finally:
            if self.http is None:
                await client.aclose()
        now = utc_now()
        rows: list[SocialConnection] = []
        for account in grant.accounts:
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
            row.last_error = None
            await self.db.flush()
            await self._channel(row, account)
            rows.append(row)
        await self.db.flush()
        return rows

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
        return Connection(row.platform, row.external_account_id, token, tuple(row.scopes or ()))

    async def revoke(self, row: SocialConnection) -> None:
        row.status = ConnectionStatus.REVOKED
        row.token_enc = None
        row.refresh_token_enc = None
        await self.db.execute(
            sa.update(SocialChannel)
            .where(SocialChannel.connection_id == row.id)
            .values(status=ChannelStatus.REMOVED, verified_level="L0", connection_id=None)
        )
        await self.db.flush()

    async def mark_expired(self, row: SocialConnection, reason: str) -> None:
        row.status = ConnectionStatus.EXPIRED
        row.last_error = reason[:40]
        await self.db.flush()
        from app.hires.events import connection_expired_event

        await connection_expired_event(self.db, row.id, row.tenant_id)

    async def refresh_due(self, *, limit: int = 200) -> dict[str, int]:
        """Across tenants (system session): refresh or expire. Bounded per run."""
        now = utc_now()
        counts = {"refreshed": 0, "expired": 0, "failed": 0}
        rows = (
            await self.db.scalars(
                sa.select(SocialConnection)
                .where(
                    SocialConnection.status == ConnectionStatus.LIVE,
                    SocialConnection.expires_at.is_not(None),
                    SocialConnection.expires_at <= now + _REFRESH_AHEAD,
                )
                .order_by(SocialConnection.expires_at)
                .limit(limit)
            )
        ).all()
        if not rows:
            return counts
        cipher = TokenCipher(self.settings)
        client = self.http or _http_client()
        try:
            for row in rows:
                ctx = token_context(row.tenant_id, row.platform, row.external_account_id, "access")
                refresh_ctx = ctx.replace(":access", ":refresh")
                out_of_time = row.refresh_expires_at is not None and row.refresh_expires_at <= now
                if not row.refresh_token_enc or out_of_time:
                    await self.mark_expired(row, "REFRESH_EXPIRED")
                    counts["expired"] += 1
                    continue
                try:
                    account = await oauth.refresh_grant(
                        row.platform,
                        cipher.decrypt(row.refresh_token_enc, context=refresh_ctx),
                        self.settings,
                        client,
                    )
                except SocialError as exc:
                    reason = getattr(exc, "reason", None) or exc.code
                    await self.mark_expired(row, str(reason))
                    counts["failed"] += 1
                    continue
                row.token_enc = cipher.encrypt(account.access_token, context=ctx)
                if account.refresh_token:
                    row.refresh_token_enc = cipher.encrypt(
                        account.refresh_token, context=refresh_ctx
                    )
                row.expires_at = now + timedelta(seconds=account.expires_in or 86_400)
                if account.refresh_expires_in:
                    row.refresh_expires_at = now + timedelta(seconds=account.refresh_expires_in)
                row.last_refreshed_at = now
                row.last_error = None
                counts["refreshed"] += 1
        finally:
            if self.http is None:
                await client.aclose()
        await self.db.flush()
        return counts


def _profile_url(platform: str, account: oauth.Account) -> str:
    if platform == "facebook_page":
        return f"https://www.facebook.com/{account.external_account_id}"
    if platform == "instagram":
        return f"https://www.instagram.com/{account.handle or account.external_account_id}"
    return f"https://www.tiktok.com/@{account.handle or account.external_account_id}"


async def social_token_refresh(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """V6 job (hourly, spec §6.5): refresh or expire connections. Idempotent."""
    from app.core.config import get_settings
    from app.db.session import system_session

    settings = get_settings()
    if settings.social_token_enc_key is None:
        return {"refreshed": 0, "expired": 0, "failed": 0, "skipped": 1}
    async with system_session("social: token refresh") as db:
        counts = await ConnectionService(db, settings).refresh_due()
    log.info("social token refresh", extra=counts)
    return counts
