"""Identity and shop endpoints.

Master spec section 39::

    GET   /v1/me
    GET   /v1/tenant
    PATCH /v1/tenant

Shop creation (``POST /v1/tenants``) is the onboarding step that turns a
signed-in phone number into a working shop.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import (
    AuthServiceDep,
    CurrentPrincipal,
    DbSession,
    SettingsDep,
    TenantPrincipal,
    get_vault,
    require_permission,
)
from app.api.v1.auth import _to_session_response
from app.api.v1.schemas import (
    MeResponse,
    SessionResponse,
    ShopCreatePayload,
    ShopSessionResponse,
    ShopUpdatePayload,
    TenantResponse,
    TenantSummaryResponse,
)
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.errors import ConflictError
from app.network.features import hires_open, network_features, workstation_used
from app.network.service import browse_open
from app.tenants.models import Tenant
from app.tenants.roles import Permission, listed_permissions
from app.tenants.service import TenantService

router = APIRouter(tags=["tenant"])


async def _tenant_service(db: DbSession, settings: SettingsDep) -> TenantService:
    return TenantService(db, vault=get_vault(settings))


TenantServiceDep = Annotated[TenantService, Depends(_tenant_service)]


@router.get("/me", response_model=MeResponse, summary="The signed-in user and their shops")
async def get_me(
    principal: CurrentPrincipal, auth: AuthServiceDep, db: DbSession, settings: SettingsDep
) -> MeResponse:
    # P1: the principal already read them for this request.
    memberships = list(principal.memberships) or await auth.list_memberships(principal.user_id)
    active = next((m for m in memberships if m.id == principal.tenant_id), None)
    flags = FeatureFlagService(db)
    autopilot = principal.tenant_id is not None and await flags.is_enabled(
        FlagKey.AUTOPILOT_ENABLED, tenant_id=principal.tenant_id
    )
    voice = principal.tenant_id is not None and await flags.is_enabled(
        FlagKey.VOICE_CONFIRMATION_ENABLED, tenant_id=principal.tenant_id
    )
    # V5 WP-M0.5: the seller "Creators" section and the market permissions
    # appear only for a shop whose market is on (G-M0: no change otherwise).
    market = principal.tenant_id is not None and await flags.is_enabled(
        FlagKey.MARKET_ENABLED, tenant_id=principal.tenant_id
    )
    status = active.network_status if active is not None else "NONE"
    features = await network_features(
        db, tenant_id=principal.tenant_id, kind=principal.tenant_kind, network_status=status
    )
    return MeResponse(
        user_id=principal.user_id,
        display_name=principal.user.display_name,
        masked_phone=principal.user.masked_phone,
        locale=principal.user.locale,
        session_id=principal.session_id,
        tenant_id=principal.tenant_id,
        role=str(principal.role) if principal.role else None,
        permissions=listed_permissions(
            principal.role, kind=principal.tenant_kind, market_enabled=market
        ),
        tenants=[
            TenantSummaryResponse(
                id=m.id,
                name=m.name,
                role=m.role,
                onboarding_complete=m.onboarding_complete,
                kind=m.kind,
                workspace_mode=m.workspace_mode,
                network_status=m.network_status,
                is_test=m.is_test,
            )
            for m in memberships
        ],
        needs_onboarding=active is None or not active.onboarding_complete,
        autopilot_available=autopilot,
        voice_available=voice,
        market_available=market,
        market_seller_tab=settings.market_seller_tab,
        # WP "Two personas": creator sign-up is always open; support approves the workspace.
        market_creator_signup=True,
        network_status=status,
        network_browse=await browse_open(db),
        hire_available=(market or principal.tenant_kind == "CREATOR")
        and principal.tenant_id is not None
        and await flags.is_enabled(FlagKey.HIRE_ENABLED, tenant_id=principal.tenant_id),
        market_escrow=principal.tenant_kind == "CREATOR"
        and await flags.is_enabled(FlagKey.MARKET_ESCROW_ENABLED),
        signup_intent=principal.user.signup_intent,
        last_tenant_id=principal.user.last_tenant_id,
        network_features=features,
        hires_open=await hires_open(db, principal.tenant_id, features),
        workstation_used=await workstation_used(db, principal.tenant_id, principal.tenant_kind),
    )


@router.post(
    "/tenants",
    response_model=ShopSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a shop and attach the current session to it",
)
async def create_shop(
    payload: ShopCreatePayload,
    principal: CurrentPrincipal,
    tenants: TenantServiceDep,
    auth: AuthServiceDep,
    db: DbSession,
) -> SessionResponse:
    """Create the seller's shop.

    Returns shop routing metadata. Supabase credentials remain unchanged.
    """
    tenant = await tenants.create_shop(
        owner_user_id=principal.user_id,
        name=payload.name,
        business_category=payload.business_category,
        pickup_contact_name=payload.pickup_contact_name,
        pickup_phone=payload.pickup_phone,
        pickup_address=payload.pickup_address,
        pickup_district=payload.pickup_district,
        pickup_area=payload.pickup_area,
    )
    result = await auth.bind_session_tenant(session_id=principal.session_id, tenant_id=tenant.id)
    response = _to_session_response(result)
    # Commit before answering: the app's next call (PATCH /tenant, /me) must see the
    # new shop and the session's binding, not race the after-response commit.
    await db.commit()
    return response


@router.get("/tenant", response_model=TenantResponse, summary="The active shop")
async def get_tenant(principal: TenantPrincipal, tenants: TenantServiceDep) -> Tenant:
    return await tenants.get(principal.require_tenant())


@router.patch(
    "/tenant",
    response_model=TenantResponse,
    summary="Update the active shop",
    dependencies=[Depends(require_permission(Permission.SETTINGS_MANAGE))],
)
async def update_tenant(
    payload: ShopUpdatePayload,
    principal: TenantPrincipal,
    tenants: TenantServiceDep,
    db: DbSession,
) -> Tenant:
    tenant_id = principal.require_tenant()
    if not payload.model_dump(exclude_unset=True):
        raise ConflictError("No fields to update")
    tenant = await tenants.update(
        tenant_id,
        name=payload.name,
        business_category=payload.business_category,
        pickup_contact_name=payload.pickup_contact_name,
        pickup_phone=payload.pickup_phone,
        pickup_address=payload.pickup_address,
        pickup_district=payload.pickup_district,
        pickup_area=payload.pickup_area,
        onboarding_step=payload.onboarding_step,
    )
    # Commit before answering: the app reads /me next to leave shop setup.
    await db.commit()
    return tenant


__all__ = ["router"]
