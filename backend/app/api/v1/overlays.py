"""V6 Overlay Studio routes (spec §5, §6.4 ``POST /overlays``, WP-H3.2), both kinds.

* ``GET /overlays/templates``: the layouts (no kit needed to preview them).
* ``POST /overlays``: make or change the kit of a hire (either party, once it has
  its code) or of a creator's live V5 deal: title, price, photo, code, QR.
* ``GET /overlays/{id}``: the kit; ``GET /overlays/{id}/photo``: its photo through
  the API, so a canvas can draw it without cross-origin rules.

Needs ``overlay_studio_enabled`` for the workspace, besides the V6 access rules.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.deps import DbSession, Principal, SettingsDep
from app.api.v1.hire_access import hire_access
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.errors import AppError, ErrorCode, ForbiddenError, NotFoundError
from app.hires.models import Hire
from app.market.deal_models import Party
from app.overlay_studio.models import OverlayAsset
from app.overlay_studio.service import OverlayService, kit_view
from app.overlay_studio.templates import SIZES, get_templates
from app.tenants.models import TenantKind
from app.tenants.roles import Permission

__all__ = ["router"]

router = APIRouter(prefix="/overlays", tags=["overlays"])


async def _studio(
    principal: Annotated[
        Principal, Depends(hire_access((Permission.HIRE_MANAGE, Permission.MARKET_MANAGE)))
    ],
    db: DbSession,
) -> Principal:
    flags = FeatureFlagService(db)
    if not await flags.is_enabled(FlagKey.OVERLAY_STUDIO_ENABLED, tenant_id=principal.tenant_id):
        raise ForbiddenError(
            "Overlay Studio is not on",
            code=ErrorCode.FEATURE_DISABLED,
            message_bn="ওভারলে স্টুডিও চালু নেই",
        )
    return principal


Studio = Annotated[Principal, Depends(_studio)]


def _side(principal: Principal) -> Party:
    return Party.CREATOR if principal.tenant_kind == str(TenantKind.CREATOR) else Party.SELLER


async def _view(db: DbSession, row: OverlayAsset) -> dict[str, Any]:
    fmt = None
    if row.hire_id is not None:
        hire = await db.get(Hire, row.hire_id)
        fmt = hire.format if hire else None
    return kit_view(row, fmt=fmt)


class KitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hire_id: uuid.UUID | None = None
    contract_id: uuid.UUID | None = None
    #: Shorter words for the overlay than the listing's title.
    title: str | None = Field(default=None, max_length=120)
    #: A top-banner line, e.g. "Eid sale: 20 % off".
    message: str | None = Field(default=None, max_length=60)

    @model_validator(mode="after")
    def _one(self) -> KitIn:
        if (self.hire_id is None) == (self.contract_id is None):
            raise ValueError("send a hire_id or a contract_id")
        return self


@router.get("/templates", summary="Overlay layouts for both sizes")
async def templates(principal: Studio) -> dict[str, Any]:
    return {
        "items": get_templates().as_list(),
        "sizes": {k: list(v) for k, v in SIZES.items()},
    }


@router.post("", status_code=201, summary="Make the overlay kit of a hire or a deal")
async def make_kit(body: KitIn, principal: Studio, db: DbSession) -> dict[str, Any]:
    service = OverlayService(db)
    side = _side(principal)
    if body.contract_id is not None:
        row = await service.for_contract(
            body.contract_id, side, title=body.title, message=body.message
        )
    elif body.hire_id is not None:
        row = await service.for_hire(body.hire_id, side, title=body.title, message=body.message)
    else:  # pragma: no cover - the validator
        raise NotFoundError()
    return await _view(db, row)


@router.get("/{asset_id}", summary="One overlay kit")
async def kit(asset_id: uuid.UUID, principal: Studio, db: DbSession) -> dict[str, Any]:
    return await _view(db, await OverlayService(db).get(asset_id))


_TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


@router.get("/{asset_id}/photo", summary="The kit's photo (for drawing it)")
async def photo(
    asset_id: uuid.UUID, principal: Studio, db: DbSession, settings: SettingsDep
) -> Response:
    row = await OverlayService(db).get(asset_id)
    if row.photo_key is None:
        raise NotFoundError("No photo")
    if not settings.r2_configured:
        raise AppError(
            "Images cannot be read right now", code=ErrorCode.AUDIO_STORAGE_NOT_CONFIGURED
        )
    from app.common.object_storage import ObjectStorage

    content = await ObjectStorage(settings).get(row.photo_key)
    kind = _TYPES.get(row.photo_key.rsplit(".", 1)[-1].lower(), "application/octet-stream")
    return Response(
        content=content, media_type=kind, headers={"Cache-Control": "private, max-age=3600"}
    )
