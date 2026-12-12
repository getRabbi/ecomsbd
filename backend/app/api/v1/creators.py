"""``POST /v1/creators`` (WP-M1.1): create a creator workspace and switch to it.

Any signed-in user may call it (from a shop, or with no workspace yet), so the
router serves every workspace kind. WP "Two personas": always open. The new
workspace starts REQUESTED (it builds its profile and waits for support) unless
:func:`app.creators.service.creator_signup_open` says it starts APPROVED. An
``invite`` from a shop's link records the shop (fast track in the admin queue).
One creator workspace per user: a second call is 409 ``MARKET_CREATOR_EXISTS``
with the existing workspace's id, which the client switches to.
"""

from __future__ import annotations

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app.api.deps import AuthServiceDep, CurrentPrincipal, DbSession, SettingsDep
from app.api.v1.auth import _to_session_response
from app.api.v1.schemas import SessionResponse, ShopSessionResponse
from app.creators.service import CreatorService
from app.network.service import invite_shop

router = APIRouter(tags=["creators"])


class CreatorCreatePayload(BaseModel):
    display_name: str = Field(min_length=2, max_length=80)
    #: WP-M6.3: the handle from an ``/earn?ref=`` link; ignored when it does not resolve.
    referrer_handle: str | None = Field(default=None, max_length=30)
    #: WP "Two personas": the token from a shop's "Invite creators you work with" link.
    invite: str | None = Field(default=None, max_length=64)


@router.post(
    "/creators",
    response_model=ShopSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create your creator workspace and switch this session to it",
)
async def create_creator_workspace(
    payload: CreatorCreatePayload,
    principal: CurrentPrincipal,
    db: DbSession,
    auth: AuthServiceDep,
    settings: SettingsDep,
) -> SessionResponse:
    tenant = await CreatorService(db).create_workspace(
        user_id=principal.user_id,
        display_name=payload.display_name,
        referrer_handle=payload.referrer_handle,
        # A link that does not verify records nothing; sign-up goes on.
        invited_by=invite_shop(settings, payload.invite),
    )
    result = await auth.bind_session_tenant(session_id=principal.session_id, tenant_id=tenant.id)
    response = _to_session_response(result)
    # Commit before answering: the app's next call (select-tenant, /me) must see the
    # new Studio and the session's binding, not race the after-response commit.
    await db.commit()
    return response


__all__ = ["router"]
