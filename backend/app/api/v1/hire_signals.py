"""``POST /v1/hire/events`` (V6 spec §2.10.12): what a list showed and what was opened.

A creator reports campaigns seen in Opportunities, a shop creators seen on Explore, the
Spotlight rail and "recommended for this brief". Batches of at most 50, V5's limit per
minute; counters only (:mod:`app.discovery.hire.signals`)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import Principal
from app.api.v1.discovery import EVENT_BATCHES_PER_MINUTE
from app.api.v1.hire_access import hire_access
from app.common.cache import RateLimiter
from app.core.errors import RateLimitedError
from app.discovery.hire import signals
from app.tenants.models import TenantKind
from app.tenants.roles import Permission

__all__ = ["router"]

router = APIRouter(prefix="/hire", tags=["hires"])

Viewer = Annotated[Principal, Depends(hire_access(Permission.HIRE_MANAGE, Permission.MARKET_VIEW))]


class HireEvents(BaseModel):
    events: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


@router.post("/events", summary="Campaigns or creators seen and opened (batched)")
async def hire_events(payload: HireEvents, principal: Viewer) -> dict[str, int]:
    tenant_id = principal.require_tenant()
    limited = await RateLimiter().hit(
        "hire_events", str(tenant_id), limit=EVENT_BATCHES_PER_MINUTE, window_seconds=60
    )
    if not limited.allowed:
        raise RateLimitedError(retry_after_seconds=limited.retry_after_seconds)
    creator = principal.tenant_kind == str(TenantKind.CREATOR)
    return await signals.push(
        tenant_id, signals.BRIEF if creator else signals.CREATOR, payload.events
    )
