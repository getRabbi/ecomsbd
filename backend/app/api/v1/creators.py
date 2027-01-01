"""``POST /v1/creators`` (WP-M1.1): create a creator workspace and switch to it.

Any signed-in user may call it (from a shop, or with no workspace yet), so the
router serves every workspace kind. WP "Two personas": always open. The new
workspace starts REQUESTED (it builds its profile and waits for support) unless
:func:`app.creators.service.creator_signup_open` says it starts APPROVED. An
``invite`` from a shop's link records the shop (fast track in the admin queue).
One creator workspace per user: a second call is 409 ``MARKET_CREATOR_EXISTS``
with the existing workspace's id, which the client switches to.

``GET /v1/creators/handle`` says whether a name can be had, while it is typed and
before there is a workspace to save it in.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field

from app.api.deps import AuthServiceDep, CurrentPrincipal, DbSession, SettingsDep
from app.api.v1.auth import _to_session_response
from app.api.v1.schemas import SessionResponse, ShopSessionResponse
from app.common.cache import RateLimiter
from app.core.errors import RateLimitedError
from app.creators.handles import normalize_handle
from app.creators.service import CreatorService
from app.network.service import invite_shop

router = APIRouter(tags=["creators"])


#: A pause of 400 ms between two questions leaves room for a long name and a few more tries.
HANDLE_CHECKS_PER_MINUTE = 60


class HandleAnswer(BaseModel):
    handle: str
    state: Literal["free", "format", "reserved", "taken"]


@router.get("/creators/handle", response_model=HandleAnswer, summary="Can I have this name?")
async def check_handle(
    name: Annotated[str, Query(max_length=60)], principal: CurrentPrincipal, db: DbSession
) -> HandleAnswer:
    """Every name is public at ``ecomsbd.com/@name`` anyway; the limit is against lists of names."""
    turn = await RateLimiter().hit(
        "creator_handle_check",
        str(principal.user_id),
        limit=HANDLE_CHECKS_PER_MINUTE,
        window_seconds=60,
    )
    if not turn.allowed:
        raise RateLimitedError(retry_after_seconds=turn.retry_after_seconds)
    state = await CreatorService(db).handle_state(name, principal.tenant_id)
    return HandleAnswer.model_validate({"handle": normalize_handle(name), "state": state})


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
