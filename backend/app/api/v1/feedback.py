"""``POST /v1/feedback`` — "Feedback pathan" (launch run 19).

Any member of the shop. A multipart form: ``text`` (3-2000 characters), and,
filled in by the app, ``screen``, ``app_version`` and ``platform``
(``web`` / ``android`` / ``ios``); ``screenshot`` (PNG or JPEG, at most 2 MB)
is optional. The answer is the reference the seller can quote.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile, status
from pydantic import BaseModel

from app.api.deps import DbSession, TenantPrincipal
from app.feedback.service import MAX_SCREENSHOT_BYTES, FeedbackInput, submit_feedback

router = APIRouter(prefix="/feedback", tags=["feedback"])


class FeedbackReceived(BaseModel):
    reference: str
    received: bool = True


@router.post(
    "",
    response_model=FeedbackReceived,
    status_code=status.HTTP_201_CREATED,
    summary="Send the ecomsbd team feedback (text, optional screenshot)",
)
async def send_feedback(
    db: DbSession,
    principal: TenantPrincipal,
    text: Annotated[str, Form(max_length=4000)],
    screen: Annotated[str | None, Form(max_length=200)] = None,
    app_version: Annotated[str | None, Form(max_length=100)] = None,
    platform: Annotated[str | None, Form(max_length=20)] = None,
    screenshot: Annotated[UploadFile | None, File()] = None,
) -> FeedbackReceived:
    content = None
    if screenshot is not None:
        # One byte over the limit is enough to refuse it.
        content = await screenshot.read(MAX_SCREENSHOT_BYTES + 1) or None
    case = await submit_feedback(
        db,
        tenant_id=principal.require_tenant(),
        user_id=principal.user_id,
        feedback=FeedbackInput(
            text=text,
            screen=screen,
            app_version=app_version,
            platform=platform,
            screenshot=content,
        ),
    )
    return FeedbackReceived(reference=case.reference)


__all__ = ["router"]
