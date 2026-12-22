"""Seller feedback, "Feedback pathan" (launch run 19).

Any member of a shop can send the ecomsbd team a note from the web or the
phone: the text, an optional screenshot, and — filled in by the app — the app
version and the screen it was sent from. Each one is:

*   a ``support_cases`` row (``case_type`` ``FEEDBACK``, reference
    ``SC-YYYYMMDD-NNNN``), so the operator sees it beside every other case;
*   its screenshot, if any, in R2 at ``feedback/<tenant>/<case id>.<png|jpg>``
    (PNG or JPEG told apart by their bytes, at most 2 MiB);
*   one push to the operator: an outbox event whose handler raises one
    notification in the operator's own shop (``FEEDBACK_NOTIFY_TENANT_ID``),
    which the normal dispatcher pushes to the operator's phone.

A member may send :data:`DAILY_LIMIT` a day. The text is stored as written;
it is never logged.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.models import SupportCase, SupportCaseSeverity, SupportCaseStatus
from app.common.audit import AuditAction, record_audit
from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import business_date, business_day_bounds
from app.core.errors import AppError, ErrorCode, RateLimitedError, ValidationError
from app.core.logging import get_logger

__all__ = [
    "CASE_TYPE",
    "DAILY_LIMIT",
    "MAX_SCREENSHOT_BYTES",
    "MAX_TEXT",
    "FeedbackInput",
    "inspect_screenshot",
    "notify_operator",
    "submit_feedback",
]

log = get_logger("app.feedback")

CASE_TYPE = "FEEDBACK"
MAX_TEXT = 2000
MIN_TEXT = 3
MAX_SCREENSHOT_BYTES = 2 * 1024 * 1024
DAILY_LIMIT = 10
PLATFORMS = frozenset({"web", "android", "ios"})
_SCREEN = re.compile(r"^[A-Za-z0-9_./:\-\[\]]{1,80}$")
_VERSION = re.compile(r"^[A-Za-z0-9_.+\-]{1,40}$")


@dataclass(frozen=True, slots=True, repr=False)
class FeedbackInput:
    text: str
    screen: str | None
    app_version: str | None
    platform: str | None
    screenshot: bytes | None = None

    def __repr__(self) -> str:  # never the text
        return f"FeedbackInput(screen={self.screen!r}, {len(self.text)} chars)"


def inspect_screenshot(content: bytes) -> tuple[str, str]:
    """``(content_type, extension)`` of a PNG or JPEG, told apart by its bytes.
    Raises ``VALIDATION_ERROR`` otherwise."""
    if len(content) > MAX_SCREENSHOT_BYTES:
        raise ValidationError(
            "The screenshot is larger than 2 MB",
            details={"field": "screenshot", "reason": "TOO_LARGE"},
            message_bn="স্ক্রিনশটটি ২ MB-এর বেশি বড়",
        )
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if content[:3] == b"\xff\xd8\xff":
        return "image/jpeg", "jpg"
    raise ValidationError(
        "The screenshot must be a PNG or JPEG image",
        details={"field": "screenshot", "reason": "NOT_AN_IMAGE"},
        message_bn="স্ক্রিনশটটি PNG বা JPEG ছবি হতে হবে",
    )


def _clean(value: str | None, pattern: re.Pattern[str]) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text if text and pattern.fullmatch(text) else None


async def _sent_today(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID) -> int:
    start, end = business_day_bounds(business_date(None), None)
    rows = (
        await db.scalars(
            sa.select(SupportCase.metadata_json).where(
                SupportCase.tenant_id == tenant_id,
                SupportCase.case_type == CASE_TYPE,
                SupportCase.created_at >= start,
                SupportCase.created_at < end,
            )
        )
    ).all()
    return sum(1 for meta in rows if (meta or {}).get("user_id") == str(user_id))


async def next_case_reference(db: AsyncSession) -> str:
    """``SC-YYYYMMDD-NNNN``, the console's own numbering."""
    today = business_date()
    prefix = f"SC-{today:%Y%m%d}-"
    used = await db.scalar(
        sa.select(sa.func.count())
        .select_from(SupportCase)
        .where(SupportCase.reference.like(f"{prefix}%"))
    )
    return f"{prefix}{int(used or 0) + 1:04d}"


async def submit_feedback(
    db: AsyncSession, *, tenant_id: uuid.UUID, user_id: uuid.UUID, feedback: FeedbackInput
) -> SupportCase:
    """Store one feedback, its screenshot and the operator push (outbox)."""
    from app.common.object_storage import ObjectStorage
    from app.core.config import get_settings

    text = feedback.text.strip()
    if not MIN_TEXT <= len(text) <= MAX_TEXT:
        raise ValidationError(
            f"Write {MIN_TEXT} to {MAX_TEXT} characters",
            details={"field": "text"},
            message_bn=f"{MIN_TEXT} থেকে {MAX_TEXT} অক্ষরের মধ্যে লিখুন",
        )
    screenshot = feedback.screenshot or None
    image = inspect_screenshot(screenshot) if screenshot else None
    settings = get_settings()
    if image is not None and not settings.r2_configured:
        raise AppError(
            "Screenshots cannot be stored right now; send the text alone",
            code=ErrorCode.AUDIO_STORAGE_NOT_CONFIGURED,
        )
    if await _sent_today(db, tenant_id, user_id) >= DAILY_LIMIT:
        raise RateLimitedError(
            "You have sent a lot of feedback today; please try again tomorrow",
            message_bn="আজ অনেক ফিডব্যাক পাঠানো হয়েছে; কাল আবার চেষ্টা করুন",
            details={"limit": DAILY_LIMIT},
        )
    platform = (feedback.platform or "").strip().lower()
    case_id = uuid.uuid4()
    metadata: dict[str, Any] = {
        "source": "SELLER_FEEDBACK",
        "user_id": str(user_id),
        "screen": _clean(feedback.screen, _SCREEN),
        "app_version": _clean(feedback.app_version, _VERSION),
        "platform": platform if platform in PLATFORMS else None,
        "screenshot_key": None,
    }
    if image is not None and screenshot is not None:
        content_type, extension = image
        key = f"feedback/{tenant_id}/{case_id}.{extension}"
        await ObjectStorage(settings).put(key, screenshot, content_type)
        metadata.update(
            screenshot_key=key, screenshot_type=content_type, screenshot_bytes=len(screenshot)
        )
    case = SupportCase(
        id=case_id,
        reference=await next_case_reference(db),
        tenant_id=tenant_id,
        case_type=CASE_TYPE,
        severity=str(SupportCaseSeverity.NORMAL),
        status=str(SupportCaseStatus.OPEN),
        subject=" ".join(text.split())[:200],
        detail=text,
        metadata_json=metadata,
    )
    db.add(case)
    await db.flush()
    await enqueue(
        db,
        OutboxTopic.FEEDBACK_RECEIVED,
        {"case_id": str(case.id), "reference": case.reference},
        tenant_id=tenant_id,
        dedupe_key=f"feedback.received:{case.id}",
    )
    await record_audit(
        db,
        AuditAction.FEEDBACK_SENT,
        entity_type="support_case",
        entity_id=case.id,
        tenant_id=tenant_id,
        context={
            "reference": case.reference,
            "screen": metadata["screen"],
            "screenshot": image is not None,
        },
    )
    log.info(
        "feedback received",
        extra={"reference": case.reference, "screenshot": image is not None},
    )
    return case


async def notify_operator(case_id: uuid.UUID) -> str:
    """The ``feedback.received`` handler's work: one notification in the
    operator's shop (``FEEDBACK_NOTIFY_TENANT_ID``), pushed by the normal
    dispatcher. Returns a machine code."""
    from app.core.config import get_settings
    from app.core.context import ActorType, RequestContext, clear_context, set_context
    from app.db.session import session_scope, system_session
    from app.notifications.models import NotificationKind, Severity
    from app.notifications.service import NotificationService
    from app.notifications.templates import render
    from app.tenants.models import Tenant

    operator = get_settings().feedback_notify_tenant_id
    if operator is None:
        return "NO_OPERATOR_SHOP"
    async with system_session("feedback: the case") as db:
        case = await db.get(SupportCase, case_id)
        if case is None:
            return "GONE"
        shop = await db.get(Tenant, case.tenant_id) if case.tenant_id else None
        params = {
            "reference": case.reference,
            "shop": " ".join((shop.name if shop else "").split())[:40],
            "excerpt": " ".join((case.detail or "").split())[:120],
        }
    title, body = render(NotificationKind.SELLER_FEEDBACK, params, "en") or ("", "")
    token = set_context(
        RequestContext(
            trace_id=uuid.uuid4().hex,
            tenant_id=operator,
            actor_type=ActorType.SYSTEM,
            job_name="feedback_notify",
        )
    )
    try:
        async with session_scope() as db:
            made = await NotificationService(db).notify(
                kind=NotificationKind.SELLER_FEEDBACK,
                severity=Severity.ACTION,
                title=title,
                body=body,
                dedupe_key=f"feedback:{case_id}",
                payload={"params": params, "target": {"route": "notifications"}},
            )
    finally:
        clear_context(token)
    return "NOTIFIED" if made is not None else "DUPLICATE"
