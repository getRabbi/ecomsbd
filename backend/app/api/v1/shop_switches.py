"""The shop's own opt-in switches (launch run 19): Settings → Features.

``GET /v1/shop/switches`` lists every switch with ``available`` (the platform
side: the flag and what the feature needs), ``enabled`` (the shop's choice)
and a ``blocker`` code when it cannot be turned on or does nothing yet.
``PATCH`` turns one on or off. Owner or manager only. Everything is off until
the shop turns it on, even with the platform flag on for every shop
(:mod:`app.tenants.switches`).

``limits`` are the platform's server-side ceilings, so clients can say why
something stopped (the manual path still works when one is reached).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from app.api.deps import DbSession, TenantPrincipal
from app.core.config import get_settings
from app.core.errors import ForbiddenError
from app.pricing.service import active
from app.tenants.roles import TenantRole
from app.tenants.switches import ShopSwitch, set_switch, switch_states

router = APIRouter(prefix="/shop", tags=["shop"])


class SwitchView(BaseModel):
    key: ShopSwitch
    available: bool
    enabled: bool
    blocker: str | None
    read_only: bool
    detail: dict[str, Any]


class Limits(BaseModel):
    voice_calls_per_shop_per_day: int
    ai_readings_per_shop_per_month: int
    autopilot_orders_per_shop_per_day: int


class SwitchesResponse(BaseModel):
    switches: list[SwitchView]
    limits: Limits


class SwitchPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: ShopSwitch
    enabled: bool


def _owner_or_manager(principal: TenantPrincipal) -> None:
    if principal.role not in (TenantRole.OWNER, TenantRole.MANAGER):
        raise ForbiddenError("Only the shop owner or a manager can change these")


async def _response(db: DbSession, principal: TenantPrincipal) -> SwitchesResponse:
    settings = get_settings()
    states = await switch_states(db, principal.require_tenant())
    fair_use = (await active(db)).body.fair_use
    return SwitchesResponse(
        switches=[SwitchView.model_validate(state.as_dict()) for state in states],
        limits=Limits(
            voice_calls_per_shop_per_day=settings.voice_daily_shop_cap,
            ai_readings_per_shop_per_month=fair_use.ai_parse_monthly,
            autopilot_orders_per_shop_per_day=settings.autopilot_daily_shop_cap,
        ),
    )


@router.get("/switches", response_model=SwitchesResponse, summary="The shop's own switches")
async def get_switches(db: DbSession, principal: TenantPrincipal) -> SwitchesResponse:
    _owner_or_manager(principal)
    return await _response(db, principal)


@router.patch(
    "/switches",
    response_model=SwitchesResponse,
    summary="Turn one of the shop's switches on or off",
)
async def update_switch(
    payload: SwitchPatch, db: DbSession, principal: TenantPrincipal
) -> SwitchesResponse:
    _owner_or_manager(principal)
    await set_switch(db, principal.require_tenant(), payload.key, payload.enabled)
    return await _response(db, principal)


__all__ = ["router"]
