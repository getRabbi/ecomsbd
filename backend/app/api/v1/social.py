"""V6 social routes (spec §6.4, WP-H1.1).

* ``creator_router`` (CREATOR, ``hire_enabled``): platforms, the creator's
  channels, add by link, prove ownership, remove.
* ``creator_router`` connections (WP-H1.2): list, start OAuth, revoke.
* ``oauth_router`` (no session: the one-use ``state`` identifies the workspace):
  the platform's callback, then a redirect to the Studio channels screen, where the
  signed-in person finishes it (:mod:`app.api.v1.social_accounts`). Meta's signed calls
  when a person removes the app or asks for their data to be deleted.
* ``admin_router``: manifest status and today's quota use per platform.
"""

from __future__ import annotations

import secrets
import uuid
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Form, Path, Response
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import DbSession, Principal, SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.api.v1.hire_access import hire_access, social_errors
from app.common.audit import AuditLog, record_audit
from app.core.context import ActorType
from app.core.errors import ForbiddenError, NotFoundError
from app.db.session import system_session
from app.social import oauth, quota, registry
from app.social.channels import ChannelService
from app.social.connections import ConnectionService
from app.social.leaving import forget_person, parse_signed_request
from app.social.models import ChannelStatus, SocialChannel, SocialConnection
from app.social.port import PLATFORM_CODES, SocialError
from app.tenants.roles import Permission

creator_router = APIRouter(prefix="/social", tags=["social"])
admin_router = APIRouter(prefix="/admin/social", tags=["admin"], include_in_schema=False)
oauth_router = APIRouter(prefix="/social/oauth", tags=["social"], include_in_schema=False)

#: WP "Two personas": a creator builds this before approval (``building``).
Viewer = Annotated[
    Principal,
    Depends(hire_access(Permission.HIRE_MANAGE, Permission.MARKET_VIEW, building=True)),
]
Manager = Annotated[Principal, Depends(hire_access(Permission.HIRE_MANAGE, building=True))]

_HOW_TO = {
    "en": "Paste the code into your channel description (or a video description) and save. "
    "Then tap Verify. You can remove it afterwards.",
    "bn": "কোডটি আপনার চ্যানেলের বিবরণে (বা কোনো ভিডিওর বিবরণে) বসিয়ে সেভ করুন, তারপর "
    "‘যাচাই করুন’ চাপুন। যাচাইয়ের পরে কোডটি মুছে ফেলতে পারবেন।",
}


def _view(row: SocialChannel) -> dict[str, Any]:
    pending = row.status == ChannelStatus.PENDING
    return {
        "id": row.id,
        "platform": row.platform,
        "channel_id": row.channel_id,
        "url": row.url,
        "handle": row.handle,
        "title": row.title,
        "thumbnail_url": row.thumbnail_url,
        "followers": row.followers,
        "video_count": row.video_count,
        "view_count": row.view_count,
        "stats_read_at": row.stats_read_at,
        "verified_level": row.verified_level,
        "status": row.status,
        "ownership_code": row.ownership_code if pending else None,
        "ownership_how_to": _HOW_TO if pending else None,
        "ownership_method": row.ownership_method,
        "ownership_verified_at": row.ownership_verified_at,
    }


class AddChannel(BaseModel):
    platform: str = Field(pattern="^(youtube|facebook_page|instagram|tiktok)$")
    url: str = Field(min_length=8, max_length=300)


class VerifyChannel(BaseModel):
    video_url: str | None = Field(default=None, min_length=8, max_length=300)


@creator_router.get("/platforms", summary="Platforms and what each can verify")
async def platforms(principal: Viewer, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    return {"items": await registry.status(db, settings, tenant_id=principal.require_tenant())}


@creator_router.get("/channels", summary="My channels")
async def list_channels(principal: Viewer, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    rows = await ChannelService(db, settings).list()
    return {"items": [_view(r) for r in rows]}


@creator_router.post("/channels", status_code=201, summary="Add a channel by link")
async def add_channel(
    body: AddChannel, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    with social_errors():
        row = await ChannelService(db, settings).add(
            body.platform, body.url, principal.require_tenant()
        )
    return _view(row)


@creator_router.post(
    "/channels/{channel_row_id}/verify-ownership", summary="Prove the channel is mine"
)
async def verify_channel(
    channel_row_id: uuid.UUID,
    body: VerifyChannel,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
) -> dict[str, Any]:
    service = ChannelService(db, settings)
    row = await service.get(channel_row_id)
    with social_errors():
        await service.verify(row, video_url=body.video_url)
    return _view(row)


@creator_router.delete("/channels/{channel_row_id}", status_code=204, summary="Remove a channel")
async def remove_channel(
    channel_row_id: uuid.UUID, principal: Manager, db: DbSession, settings: SettingsDep
) -> Response:
    service = ChannelService(db, settings)
    await service.remove(await service.get(channel_row_id))
    return Response(status_code=204)


def _connection_view(row: SocialConnection) -> dict[str, Any]:
    # No token, ever (invariant 7).
    return {
        "id": row.id,
        "platform": row.platform,
        "external_account_id": row.external_account_id,
        "account_name": row.account_name,
        "scopes": list(row.scopes or []),
        "status": row.status,
        "expires_at": row.expires_at,
        "last_refreshed_at": row.last_refreshed_at,
        "last_error": row.last_error,
    }


@creator_router.get("/connections", summary="My connected accounts")
async def list_connections(
    principal: Viewer, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    rows = await ConnectionService(db, settings).live()
    return {"items": [_connection_view(r) for r in rows]}


class StartLogin(BaseModel):
    #: ``app``: the browser goes back to the phone app instead of the web Studio.
    client: Literal["web", "app"] = "web"


@creator_router.post("/connections/{platform}/start", summary="Start connecting an account")
async def start_connection(
    platform: str,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    body: StartLogin | None = None,
) -> dict[str, Any]:
    with social_errors():
        url = await ConnectionService(db, settings).start(
            platform,
            tenant_id=principal.require_tenant(),
            user_id=principal.user_id,
            client=body.client if body else "web",
        )
    return {"authorize_url": url}


@creator_router.delete("/connections/{connection_id}", status_code=204, summary="Disconnect")
async def revoke_connection(
    connection_id: uuid.UUID, principal: Manager, db: DbSession, settings: SettingsDep
) -> Response:
    service = ConnectionService(db, settings)
    await service.revoke(await service.get(connection_id))
    return Response(status_code=204)


APP_SCHEME = "com.ecomsbd.app"


def _studio(
    settings: Any, outcome: str, ticket: str | None = None, *, client: str = "web"
) -> RedirectResponse:
    base = (settings.public_web_url or "https://app.ecomsbd.com").rstrip("/")
    url = f"{base}/studio/channels?social={outcome}"
    if client == "app":
        url = f"{APP_SCHEME}://integrations/return?social={outcome}"
    if ticket is not None:
        url += f"&ticket={ticket}"
    return RedirectResponse(url, status_code=302, headers={"Cache-Control": "no-store"})


@oauth_router.get("/{provider}/callback", summary="OAuth callback")
async def oauth_callback(
    provider: str,
    settings: SettingsDep,
    state: str = "",
    code: str = "",
    error: str | None = None,
) -> RedirectResponse:
    found = await oauth.consume_state(state)
    if found is None or oauth.OAUTH_PROVIDERS.get(found.platform) != provider:
        return _studio(settings, "expired")
    if error or not code:
        return _studio(settings, "declined", client=found.client)
    # The signed-in Studio finishes it (``POST /social/connections/finish``), so a link sent to
    # someone else cannot connect their account here.
    try:
        ticket = await oauth.park_code(found, code, settings)
    except SocialError:
        return _studio(settings, "failed", client=found.client)
    return _studio(settings, "finish", ticket, client=found.client)


#: Which of Meta's two apps calls, the platform it is about and the secret it signs with.
_META_APPS = {
    "meta": ("facebook_page", "meta_app_secret"),
    "instagram": ("instagram", "instagram_app_secret"),
}


async def _signed_person(provider: str, signed_request: str, settings: Any) -> tuple[str, str]:
    """``(platform, the person's id)`` from a call Meta signed; anything else is refused."""
    found = _META_APPS.get(provider)
    if found is None:
        raise NotFoundError()
    platform, name = found
    secret = getattr(settings, name)
    data = (
        parse_signed_request(signed_request, secret.get_secret_value())
        if secret is not None
        else None
    )
    person = str((data or {}).get("user_id") or "")
    if not person or len(person) > 64:
        raise ForbiddenError("Not a signed request")
    return platform, person


async def _forget(platform: str, person: str, why: str) -> str:
    """Delete it now and keep only a receipt: a random code, and how many accounts."""
    receipt = secrets.token_hex(8)
    async with system_session(f"social: {why}") as db:
        count = await forget_person(db, platform, person)
        await record_audit(
            db,
            f"social.{why}",
            entity_type="social_data_request",
            entity_id=receipt,
            actor_type=ActorType.SYSTEM,
            context={"platform": platform, "accounts": count},
        )
    return receipt


@oauth_router.post("/{provider}/deauthorize", summary="A person removed ecomsbd at Meta")
async def deauthorize(
    provider: str, settings: SettingsDep, signed_request: Annotated[str, Form(max_length=4096)]
) -> dict[str, Any]:
    platform, person = await _signed_person(provider, signed_request, settings)
    await _forget(platform, person, "deauthorized")
    return {"success": True}


@oauth_router.post("/{provider}/data-deletion", summary="A person asked Meta to delete their data")
async def data_deletion(
    provider: str, settings: SettingsDep, signed_request: Annotated[str, Form(max_length=4096)]
) -> dict[str, Any]:
    platform, person = await _signed_person(provider, signed_request, settings)
    receipt = await _forget(platform, person, "data_deleted")
    base = settings.public_base_url.rstrip("/")
    return {
        "url": f"{base}/v1/social/oauth/deletion/{receipt}",
        "confirmation_code": receipt,
    }


@oauth_router.get("/deletion/{receipt}", summary="What happened to a deletion request")
async def deletion_receipt(
    receipt: Annotated[str, Path(pattern="^[0-9a-f]{16}$")],
) -> PlainTextResponse:
    async with system_session("social: a deletion receipt") as db:
        done_at = await db.scalar(
            sa.select(AuditLog.created_at).where(
                AuditLog.entity_type == "social_data_request", AuditLog.entity_id == receipt
            )
        )
    if done_at is None:
        raise NotFoundError()
    return PlainTextResponse(
        f"ecomsbd: request {receipt} is done. The connected account, its posts and their numbers "
        f"were deleted on {done_at:%Y-%m-%d %H:%M} UTC.\n",
        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"},
    )


@admin_router.get("/status", summary="Platform manifests and today's quota")
async def admin_status(admin: CurrentAdmin, db: AdminDb, settings: SettingsDep) -> dict[str, Any]:
    admin.require(AdminPermission.OPS_READ)
    return {
        "platforms": await registry.status(db, settings),
        "quota": [await quota.usage(code, settings) for code in PLATFORM_CODES],
    }
