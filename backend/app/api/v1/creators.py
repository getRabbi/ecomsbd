"""``POST /v1/creators`` (WP-M1.1): create a creator workspace and switch to it.

Any signed-in user may call it (from a shop, or with no workspace yet), so the
router serves every workspace kind. Behind ``market_creator_signup_enabled``; a user
in ``MARKET_CREATOR_SIGNUP_ALLOWLIST`` may call it while the flag is off.
One creator workspace per user: a second call is 409 ``MARKET_CREATOR_EXISTS``
with the existing workspace's id, which the client switches to.
"""

from __future__ import annotations

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app.api.deps import AuthServiceDep, CurrentPrincipal, DbSession, SettingsDep
from app.api.v1.auth import _to_session_response
from app.api.v1.schemas import SessionResponse, ShopSessionResponse
from app.core.errors import ErrorCode, ForbiddenError
from app.creators.service import CreatorService, creator_signup_open

router = APIRouter(tags=["creators"])


class CreatorCreatePayload(BaseModel):
    display_name: str = Field(min_length=2, max_length=80)
    #: WP-M6.3: the handle from an ``/earn?ref=`` link; ignored when it does not resolve.
    referrer_handle: str | None = Field(default=None, max_length=30)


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
    if not await creator_signup_open(db, settings, principal.user_id):
        raise ForbiddenError(
            "Creator sign-up is not open yet",
            code=ErrorCode.MARKET_DISABLED,
            message_bn="ক্রিয়েটর সাইন-আপ এখনো চালু হয়নি",
        )
    tenant = await CreatorService(db).create_workspace(
        user_id=principal.user_id,
        display_name=payload.display_name,
        referrer_handle=payload.referrer_handle,
    )
    result = await auth.bind_session_tenant(session_id=principal.session_id, tenant_id=tenant.id)
    return _to_session_response(result)


__all__ = ["router"]
