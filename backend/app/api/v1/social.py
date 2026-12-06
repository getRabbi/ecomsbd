"""V6 social routes (spec §6.4, WP-H1.1).

* ``creator_router`` (CREATOR, ``hire_enabled``): platforms, the creator's
  channels, add by link, prove ownership, remove.
* ``admin_router``: manifest status and today's quota use per platform.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import DbSession, Principal, SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.api.v1.hire_access import hire_access, social_errors
from app.social import quota, registry
from app.social.channels import ChannelService
from app.social.models import ChannelStatus, SocialChannel
from app.social.port import PLATFORM_CODES
from app.tenants.roles import Permission

creator_router = APIRouter(prefix="/social", tags=["social"])
admin_router = APIRouter(prefix="/admin/social", tags=["admin"], include_in_schema=False)

Viewer = Annotated[Principal, Depends(hire_access(Permission.HIRE_MANAGE, Permission.MARKET_VIEW))]
Manager = Annotated[Principal, Depends(hire_access(Permission.HIRE_MANAGE))]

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
    return {"items": await registry.status(db, settings)}


@creator_router.get("/channels", summary="My channels")
async def list_channels(principal: Viewer, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    rows = await ChannelService(db, settings).list()
    return {"items": [_view(r) for r in rows]}


@creator_router.post("/channels", status_code=201, summary="Add a channel by link")
async def add_channel(
    body: AddChannel, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    with social_errors():
        row = await ChannelService(db, settings).add(body.platform, body.url)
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


@admin_router.get("/status", summary="Platform manifests and today's quota")
async def admin_status(admin: CurrentAdmin, db: AdminDb, settings: SettingsDep) -> dict[str, Any]:
    admin.require(AdminPermission.OPS_READ)
    return {
        "platforms": await registry.status(db, settings),
        "quota": [await quota.usage(code, settings) for code in PLATFORM_CODES],
    }
