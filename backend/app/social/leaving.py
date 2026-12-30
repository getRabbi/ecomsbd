"""Forgetting a connected account: the creator disconnects it, removes the channel, or asks
the platform to have their data deleted.

Everything read from the account goes: the connection with its tokens, the channel, its posts
and their readings. What a paid job was settled on (``metric_snapshots``) stays with the job.

Meta also tells us itself (:func:`parse_signed_request`): "deauthorize" when a person removes
ecomsbd in their settings, "data deletion" when they ask for it there. Both are signed with
the app's secret and name the person by the id Meta gave this app
(``social_connections.provider_user_id``).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxTopic, enqueue
from app.core.config import Settings
from app.core.logging import get_logger
from app.social import oauth
from app.social.models import SocialChannel, SocialConnection

__all__ = ["forget_account", "forget_person", "parse_signed_request", "revoke_at_platform"]

log = get_logger(__name__)


async def forget_account(
    db: AsyncSession, *, tenant_id: uuid.UUID, platform: str, account_id: str
) -> None:
    from app.creator_profiles.models import PortfolioItem
    from app.metrics.models import VideoReading

    channels = (
        await db.scalars(
            sa.select(SocialChannel.id).where(
                SocialChannel.tenant_id == tenant_id,
                SocialChannel.platform == platform,
                SocialChannel.channel_id == account_id,
            )
        )
    ).all()
    connections = (
        await db.scalars(
            sa.select(SocialConnection.id).where(
                SocialConnection.tenant_id == tenant_id,
                SocialConnection.platform == platform,
                SocialConnection.external_account_id == account_id,
            )
        )
    ).all()
    items = sa.select(PortfolioItem.id).where(
        PortfolioItem.tenant_id == tenant_id,
        PortfolioItem.platform == platform,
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
        (SocialConnection, connections),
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


async def revoke_at_platform(db: AsyncSession, settings: Settings, row: SocialConnection) -> bool:
    """Take ecomsbd off the person's connected apps, where the platform has a call for it.

    Facebook revokes the whole login, so it waits until the person's last Page here goes.
    Instagram has no such call: the token is deleted here, and the creator can remove the app
    in Instagram's own settings. Leaving never depends on the platform answering."""
    if row.platform != "facebook_page" or not row.provider_user_id:
        return False
    others = await db.scalar(
        sa.select(sa.func.count())
        .select_from(SocialConnection)
        .where(
            SocialConnection.platform == row.platform,
            SocialConnection.provider_user_id == row.provider_user_id,
            SocialConnection.token_enc.is_not(None),
            SocialConnection.id != row.id,
        )
    )
    if others:
        return False
    from app.social import connections

    client = connections._http_client()
    try:
        await oauth.revoke_facebook(row.provider_user_id, settings, client)
        return True
    except Exception as exc:
        log.warning("facebook: revoke not confirmed", extra={"error": type(exc).__name__})
        return False
    finally:
        await client.aclose()


async def forget_person(db: AsyncSession, platform: str, provider_user_id: str) -> int:
    """Every account this person connected, in any workspace (system session); how many."""
    rows = (
        await db.scalars(
            sa.select(SocialConnection).where(
                SocialConnection.platform == platform,
                sa.or_(
                    SocialConnection.provider_user_id == provider_user_id,
                    SocialConnection.external_account_id == provider_user_id,
                ),
            )
        )
    ).all()
    for row in rows:
        await forget_account(
            db,
            tenant_id=row.tenant_id,
            platform=row.platform,
            account_id=row.external_account_id,
        )
    return len(rows)


def _unpack(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def parse_signed_request(value: str, secret: str) -> dict[str, Any] | None:
    """What Meta sent, or ``None`` when it was not signed with this app's secret."""
    signature, dot, payload = value.partition(".")
    if not dot or len(value) > 4096:
        return None
    expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    try:
        if not hmac.compare_digest(_unpack(signature), expected):
            return None
        data = json.loads(_unpack(payload))
    except (ValueError, binascii.Error):
        return None
    if not isinstance(data, dict) or str(data.get("algorithm", "")).upper() != "HMAC-SHA256":
        return None
    return data
