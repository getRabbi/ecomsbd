"""The signed-in side of the public site's funnel (WP-S4, WP-S5).

``PUT /me/signup-intent``
    The role picked on ``/signup?as=seller|creator``. Stored on the user, so it
    survives the email or OTP round trip; the first time it is set the funnel
    records ``signup_completed`` with the role.

``GET /early-access`` and ``POST /early-access``
    "Request access" to a feature that is opening in stages, and the creator
    waitlist (``feature=creator``, with up to five channel links). One row per
    user and feature; asking twice is harmless (new links replace the old ones
    while the request waits). Rate-limited per user. Each item carries support's
    decision (pilot prep): PENDING, APPROVED or DECLINED.

``PATCH /workspace/mode``
    A seller turns the business dashboard on (``FULL``) or back off
    (``NETWORK_SIMPLE``). Navigation only: no data or permission changes.
    Needs ``settings.manage``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

import sqlalchemy as sa
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentPrincipal, DbSession, Principal, SettingsDep, require_permission
from app.common.cache import RateLimiter
from app.core.context import use_context
from app.core.errors import (
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    RateLimitedError,
    ValidationError,
)
from app.product_events.models import ProductEventName
from app.product_events.service import ProductEventService
from app.site.models import (
    CREATOR_WAITLIST,
    EARLY_ACCESS_FEATURES,
    MAX_CHANNEL_LINKS,
    EarlyAccessRequest,
    EarlyAccessStatus,
)
from app.tenants.models import Tenant, TenantKind, WorkspaceMode
from app.tenants.roles import Permission

router = APIRouter(tags=["site-account"])


async def _count(
    db: AsyncSession,
    name: ProductEventName,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    dedupe_key: str,
    props: dict[str, Any] | None = None,
) -> None:
    """Count a funnel step in the workspace it belongs to.

    That is often the platform's own, while the session has a shop open: without
    this scope the tenancy guard takes it for a write to someone else's shop.
    """
    with use_context(tenant_id=tenant_id):
        await ProductEventService(db).record(
            name, tenant_id=tenant_id, user_id=user_id, props=props, dedupe_key=dedupe_key
        )


#: Early-access requests per user per hour.
EARLY_ACCESS_PER_HOUR = 20


class SignupIntentPayload(BaseModel):
    role: Literal["seller", "creator"]


class SignupIntentResponse(BaseModel):
    signup_intent: str


@router.put(
    "/me/signup-intent",
    response_model=SignupIntentResponse,
    summary="The role picked at sign-up",
)
async def put_signup_intent(
    payload: SignupIntentPayload,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: SettingsDep,
) -> SignupIntentResponse:
    user, role = principal.user, payload.role.upper()
    first = user.signup_intent is None
    if user.signup_intent == role:  # a login tells it again; nothing to save
        return SignupIntentResponse(signup_intent=role)
    user.signup_intent = role
    await db.flush()
    if first:
        await _count(
            db,
            ProductEventName.SIGNUP_COMPLETED,
            # Before a workspace exists the funnel lives in the platform's own.
            tenant_id=settings.market_platform_tenant_id,
            user_id=user.id,
            props={"role": payload.role},
            dedupe_key=f"user:{user.id}",
        )
    return SignupIntentResponse(signup_intent=user.signup_intent)


class EarlyAccessPayload(BaseModel):
    feature: str = Field(min_length=1, max_length=32)
    #: Creator waitlist only: where the creator posts (any http(s) link).
    channel_links: list[str] = Field(default_factory=list, max_length=MAX_CHANNEL_LINKS)


class EarlyAccessItem(BaseModel):
    feature: str
    requested_at: datetime
    status: str = EarlyAccessStatus.PENDING
    channel_links: list[str] = Field(default_factory=list)
    decided_at: datetime | None = None


def clean_channel_links(raw: list[str]) -> list[str]:
    """http(s) links with a host, at most 300 characters each, duplicates dropped.

    Anything else is refused rather than dropped, so the creator sees the problem.
    """
    out: list[str] = []
    for value in raw:
        link = value.strip()
        if not link:
            continue
        if "://" not in link:
            link = f"https://{link}"
        parts = urlsplit(link)
        if parts.scheme not in ("http", "https") or not parts.hostname or "." not in parts.hostname:
            raise ValidationError(
                "That does not look like a link",
                details={"field": "channel_links", "reason": "url"},
                message_bn="এটি লিংক বলে মনে হচ্ছে না",
            )
        if len(link) > 300:
            raise ValidationError(
                "The link is too long",
                details={"field": "channel_links", "reason": "length"},
                message_bn="লিংকটি অনেক লম্বা",
            )
        if link not in out:
            out.append(link)
    return out


class EarlyAccessList(BaseModel):
    items: list[EarlyAccessItem]


async def _requests(db: DbSession, user_id: uuid.UUID) -> list[EarlyAccessItem]:
    rows = (
        await db.scalars(
            sa.select(EarlyAccessRequest)
            .where(EarlyAccessRequest.user_id == user_id)
            .order_by(EarlyAccessRequest.created_at)
        )
    ).all()
    return [
        EarlyAccessItem(
            feature=row.feature,
            requested_at=row.created_at,
            status=row.status,
            channel_links=[str(link) for link in row.channel_links or []],
            decided_at=row.decided_at,
        )
        for row in rows
    ]


@router.get("/early-access", response_model=EarlyAccessList, summary="Features I asked for")
async def list_early_access(principal: CurrentPrincipal, db: DbSession) -> EarlyAccessList:
    return EarlyAccessList(items=await _requests(db, principal.user_id))


@router.post(
    "/early-access",
    response_model=EarlyAccessList,
    summary="Ask for a feature that is opening in stages, or join the creator waitlist",
)
async def request_early_access(
    payload: EarlyAccessPayload,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: SettingsDep,
) -> EarlyAccessList:
    feature = payload.feature.strip().lower()
    if feature not in EARLY_ACCESS_FEATURES:
        raise ValidationError("Unknown feature")
    links = clean_channel_links(payload.channel_links) if feature == CREATOR_WAITLIST else []
    limit = await RateLimiter().hit(
        "early_access", str(principal.user_id), limit=EARLY_ACCESS_PER_HOUR, window_seconds=3600
    )
    if not limit.allowed:
        raise RateLimitedError(retry_after_seconds=limit.retry_after_seconds)
    existing = await db.scalar(
        sa.select(EarlyAccessRequest).where(
            EarlyAccessRequest.user_id == principal.user_id,
            EarlyAccessRequest.feature == feature,
        )
    )
    if existing is not None and links and existing.status == EarlyAccessStatus.PENDING:
        existing.channel_links = links
        await db.flush()
    if existing is None:
        # A seller feature is asked for from a shop; the creator waitlist from no workspace.
        seller = principal.tenant_id if principal.tenant_kind == TenantKind.SELLER else None
        async with db.begin_nested():
            db.add(
                EarlyAccessRequest(
                    user_id=principal.user_id,
                    tenant_id=None if feature == CREATOR_WAITLIST else seller,
                    feature=feature,
                    channel_links=links,
                )
            )
        if feature == CREATOR_WAITLIST:
            await _count(
                db,
                ProductEventName.CREATOR_WAITLIST_JOINED,
                tenant_id=settings.market_platform_tenant_id,
                user_id=principal.user_id,
                dedupe_key=f"user:{principal.user_id}",
            )
        else:
            await _count(
                db,
                ProductEventName.EARLY_ACCESS_REQUESTED,
                tenant_id=seller or settings.market_platform_tenant_id,
                user_id=principal.user_id,
                props={"feature": feature},
                dedupe_key=f"{feature}:{principal.user_id}"[:64],
            )
    return EarlyAccessList(items=await _requests(db, principal.user_id))


class WorkspaceModePayload(BaseModel):
    mode: Literal["NETWORK_SIMPLE", "FULL"]


class WorkspaceModeResponse(BaseModel):
    workspace_mode: str


@router.patch(
    "/workspace/mode",
    response_model=WorkspaceModeResponse,
    summary="Turn the business dashboard on or off (navigation only)",
)
async def patch_workspace_mode(
    payload: WorkspaceModePayload,
    db: DbSession,
    principal: Annotated[Principal, Depends(require_permission(Permission.SETTINGS_MANAGE))],
) -> WorkspaceModeResponse:
    if principal.tenant_kind != TenantKind.SELLER:
        raise ForbiddenError(code=ErrorCode.MARKET_WRONG_WORKSPACE)
    tenant = await db.get(Tenant, principal.tenant_id)
    if tenant is None:
        raise NotFoundError("Shop not found")
    turned_on = tenant.workspace_mode != WorkspaceMode.FULL and payload.mode == "FULL"
    tenant.workspace_mode = payload.mode
    await db.flush()
    if turned_on:
        await ProductEventService(db).record(
            ProductEventName.BUSINESS_DASHBOARD_ENABLED,
            tenant_id=tenant.id,
            user_id=principal.user_id,
            # Counted once per shop: switching it off and on again is not a new step.
            dedupe_key="once",
        )
    return WorkspaceModeResponse(workspace_mode=tenant.workspace_mode)


__all__ = ["router"]
