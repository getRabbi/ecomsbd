"""One intro video on a creator's profile: who they are, in at most a minute.

The file goes the way a listing's video goes (:mod:`app.market.video`): a signed PUT under
``market-uploads/``, a check of the MP4's index with ranged reads, a copy of exactly the
file that was checked. Two things differ: an intro may be 60 MB, and one whose index still
holds a ``udta`` or ``meta`` box is refused, because a phone writes there where it filmed.

* **Shown** at once, to whoever sees the profile, while ``creator_intro_enabled`` is on for
  the creator. The public row (``market_public_creators``) has it only while it is LIVE, and
  :func:`shown` asks the row itself again, so a hidden video is gone at once.
* **Reported** by a shop: gone for that shop; three shops hide it for everybody until staff
  decide. The creator never learns who reported.
* **No way around a decision**: after a removal, a hide, or a replace or delete while a
  report is undecided, the creator's next video is HELD until staff keep it
  (``needs_check``). The row outlives its video to remember that.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any, NamedTuple

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import (
    AppError,
    ConflictError,
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.creator_profiles.models import (
    CreatorIntroReport,
    CreatorIntroVideo,
    IntroHold,
    IntroState,
)
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.market.models import MarketPublicCreator
from app.market.video import (
    UPLOAD_LINK_SECONDS,
    UPLOADS,
    VIDEO_TYPE,
    check_size,
    delete_files,
    mp4_seconds,
    video_invalid,
    video_url,
)
from app.reviews.models import ReportReason
from app.tenants.models import Tenant

__all__ = [
    "HIDE_AT",
    "MAX_INTRO_BYTES",
    "MAX_INTRO_SECONDS",
    "REPORT_REASONS",
    "close",
    "confirm",
    "decide",
    "enabled",
    "intro_projection",
    "own_view",
    "queue",
    "remove",
    "report",
    "shown",
    "staff_view",
    "start",
    "waiting",
]

#: A phone's own recording is bigger than an exported clip, so twice a listing's limit.
MAX_INTRO_BYTES = 60_000_000
MAX_INTRO_SECONDS = 60
#: Different shops that report a video before it is hidden for everybody.
HIDE_AT = 3
REPORT_REASONS = (ReportReason.ABUSE, ReportReason.PRIVATE_INFO, ReportReason.FAKE)
#: Decided videos, and new ones, that staff see besides the waiting ones.
LATEST = 20


def _upload_key(tenant_id: uuid.UUID, upload_id: uuid.UUID) -> str:
    return f"{UPLOADS}{tenant_id}/intro/{upload_id.hex}.mp4"


def _video_key(tenant_id: uuid.UUID, upload_id: uuid.UUID) -> str:
    return f"market/{tenant_id}/profile/intro-{upload_id.hex}.mp4"


async def enabled(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    return await FeatureFlagService(db).is_enabled(
        FlagKey.CREATOR_INTRO_ENABLED, tenant_id=tenant_id
    )


async def _may_upload(db: AsyncSession, settings: Settings, tenant_id: uuid.UUID) -> None:
    if not await enabled(db, tenant_id):
        raise ForbiddenError(code=ErrorCode.FEATURE_DISABLED, details={"feature": "creator_intro"})
    if not settings.r2_configured:
        raise AppError(
            "Videos cannot be stored right now", code=ErrorCode.AUDIO_STORAGE_NOT_CONFIGURED
        )


async def _own(
    db: AsyncSession, tenant_id: uuid.UUID, *, lock: bool = False
) -> CreatorIntroVideo | None:
    stmt = sa.select(CreatorIntroVideo).where(CreatorIntroVideo.tenant_id == tenant_id)
    if lock:
        # The state may have changed since this session read the row.
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    row: CreatorIntroVideo | None = await db.scalar(stmt)
    return row


async def _changed(db: AsyncSession, tenant_id: uuid.UUID, drop: Sequence[str] = ()) -> None:
    """Rewrite the public row; ``drop``: files to delete once the change is saved."""
    await enqueue(
        db,
        OutboxTopic.MARKET_PUBLIC_PROFILE_CHANGED,
        {"kind": "CREATOR", "tenant_id": str(tenant_id)} | ({"drop": list(drop)} if drop else {}),
        tenant_id=tenant_id,
    )


# ------------------------------------------------------------- the creator ---


async def start(
    db: AsyncSession, settings: Settings, tenant_id: uuid.UUID, *, size: int, content_type: str
) -> dict[str, Any]:
    """A link the browser or the app PUTs one video to; nothing is shown yet."""
    from app.common.object_storage import ObjectStorage

    await _may_upload(db, settings, tenant_id)
    if content_type != VIDEO_TYPE:
        raise video_invalid("type")
    check_size(size, max_bytes=MAX_INTRO_BYTES)
    upload_id = uuid.uuid4()
    return {
        "upload_id": upload_id,
        "url": await ObjectStorage(settings).presigned_put_url(
            _upload_key(tenant_id, upload_id),
            content_type=VIDEO_TYPE,
            size=size,
            expires_seconds=UPLOAD_LINK_SECONDS,
        ),
        "headers": {"Content-Type": VIDEO_TYPE},
    }


async def confirm(
    db: AsyncSession, settings: Settings, tenant_id: uuid.UUID, upload_id: uuid.UUID
) -> CreatorIntroVideo:
    """Check the uploaded file and make it the creator's intro."""
    from app.common.object_storage import ObjectStorage

    await _may_upload(db, settings, tenant_id)
    source, key = _upload_key(tenant_id, upload_id), _video_key(tenant_id, upload_id)
    row = await _own(db, tenant_id)
    if row is not None and row.video_key == key:
        return row  # the answer to the first try was lost
    storage = ObjectStorage(settings)
    found = await storage.head(source)
    if found is None:
        raise video_invalid("missing")
    size, etag = found
    check_size(size, max_bytes=MAX_INTRO_BYTES)

    async def read(start_at: int, length: int) -> bytes:
        return await storage.get_range(source, start_at, length, etag=etag)

    try:
        seconds = await mp4_seconds(read, size, max_seconds=MAX_INTRO_SECONDS, refuse_metadata=True)
        await storage.copy(source, key, etag=etag, content_type=VIDEO_TYPE)
    except RuntimeError:
        # Another file took its place while it was checked: only what was checked is shown.
        raise video_invalid("missing") from None

    row = await _locked(db, tenant_id)
    if row.video_key == key:
        return row
    old = await _clear(db, row)
    row.video_key, row.video_seconds = key, max(1, round(seconds))
    row.uploaded_at = utc_now()
    row.state = str(IntroState.HELD if row.needs_check else IntroState.LIVE)
    row.hold_reason = str(IntroHold.CHECK) if row.needs_check else None
    await db.flush()
    await _changed(db, tenant_id, [source, *old])
    return row


async def _locked(db: AsyncSession, tenant_id: uuid.UUID) -> CreatorIntroVideo:
    """The creator's row, made on the first video; two at once make one."""
    row = await _own(db, tenant_id, lock=True)
    if row is None:
        try:
            async with db.begin_nested():
                db.add(CreatorIntroVideo(tenant_id=tenant_id, state=str(IntroState.LIVE)))
        except IntegrityError:
            pass
        row = await _own(db, tenant_id, lock=True)
    assert row is not None  # noqa: S101
    return row


async def _clear(db: AsyncSession, row: CreatorIntroVideo) -> list[str]:
    """Take the video off the row, with its reports and the decision about it. What was
    held, or reported and not decided yet, has the next one looked at first."""
    undecided = row.report_count > 0 and row.decided_at is None
    if row.video_key and (undecided or row.state == IntroState.HELD):
        row.needs_check = True
    old = [row.video_key] if row.video_key else []
    if row.report_count:
        with allow_cross_tenant("intro video: the reports about a video that is gone"):
            await db.execute(
                sa.delete(CreatorIntroReport).where(CreatorIntroReport.intro_id == row.id)
            )
    row.video_key = row.video_seconds = row.uploaded_at = None
    row.report_count = 0
    row.state, row.hold_reason = str(IntroState.LIVE), None
    row.decided_at = row.decided_by = row.decision_note = None
    return old


async def remove(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """The creator takes their own video off. Works with the switch off too."""
    row = await _own(db, tenant_id, lock=True)
    if row is None or row.video_key is None:
        return
    old = await _clear(db, row)
    await db.flush()
    await _changed(db, tenant_id, old)


async def own_view(
    db: AsyncSession, settings: Settings, tenant_id: uuid.UUID
) -> dict[str, Any] | None:
    """What the creator sees in their Studio: also a held video, and that one was removed."""
    row = await _own(db, tenant_id)
    if row is None or (row.video_key is None and row.state != IntroState.REMOVED):
        return None
    return {
        "url": await video_url(settings, row.video_key),
        "seconds": row.video_seconds,
        "state": row.state,
    }


# ------------------------------------------------------------- the profile ---


async def intro_projection(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, Any]:
    """The two columns of the public row (``market.projections.sync_creator``)."""
    row = (
        await db.execute(
            sa.select(CreatorIntroVideo.video_key, CreatorIntroVideo.video_seconds).where(
                CreatorIntroVideo.tenant_id == tenant_id,
                CreatorIntroVideo.state == str(IntroState.LIVE),
            )
        )
    ).first()
    return {
        "intro_video_key": row.video_key if row else None,
        "intro_video_seconds": row.video_seconds if row else None,
    }


async def shown(
    db: AsyncSession,
    settings: Settings,
    creator: MarketPublicCreator,
    *,
    viewer: uuid.UUID | None = None,
) -> dict[str, Any] | None:
    """The intro on a public row, for ``viewer`` or for anybody. A creator without one costs
    no read; with one, the row is asked again, as the public row follows a moment later."""
    if creator.intro_video_key is None:
        return None
    reported = sa.exists().where(
        CreatorIntroReport.intro_id == CreatorIntroVideo.id, CreatorIntroReport.tenant_id == viewer
    )
    with allow_cross_tenant("intro video: is it still shown, and did this shop report it"):
        tenant_id = await db.scalar(
            sa.select(CreatorIntroVideo.tenant_id)
            .join(CreatorProfile, CreatorProfile.tenant_id == CreatorIntroVideo.tenant_id)
            .where(
                CreatorProfile.id == creator.id,
                CreatorIntroVideo.state == str(IntroState.LIVE),
                CreatorIntroVideo.video_key == creator.intro_video_key,
                *([] if viewer is None else [~reported]),
            )
        )
    if tenant_id is None or not await enabled(db, tenant_id):
        return None
    url = await video_url(settings, creator.intro_video_key)
    return {"url": url, "seconds": creator.intro_video_seconds} if url else None


async def report(
    db: AsyncSession, shop: uuid.UUID, handle: str, reason: str, *, is_test: bool
) -> None:
    """Hide the video for this shop; at :data:`HIDE_AT` shops, for everybody until staff
    decide. After a staff decision a report still hides it for the reporter only."""
    if reason not in REPORT_REASONS:
        raise ValidationError(
            "Pick a reason",
            details={"field": "reason", "reason": "unknown"},
            message_bn="একটি কারণ বেছে নিন",
        )
    with allow_cross_tenant("intro video: a shop reports a creator's"):
        row = await db.scalar(
            sa.select(CreatorIntroVideo)
            .join(CreatorProfile, CreatorProfile.tenant_id == CreatorIntroVideo.tenant_id)
            .join(MarketPublicCreator, MarketPublicCreator.id == CreatorProfile.id)
            .join(Tenant, Tenant.id == CreatorIntroVideo.tenant_id)
            .where(
                MarketPublicCreator.handle == handle,
                CreatorIntroVideo.video_key.is_not(None),
                Tenant.is_test.is_(is_test),
            )
            .with_for_update(of=CreatorIntroVideo)
        )
        if row is None or not await enabled(db, row.tenant_id):
            raise NotFoundError("Video not found")
        if await db.scalar(
            sa.select(CreatorIntroReport.id).where(
                CreatorIntroReport.intro_id == row.id, CreatorIntroReport.tenant_id == shop
            )
        ):
            return
        if row.state != IntroState.LIVE:
            raise NotFoundError("Video not found")
        db.add(CreatorIntroReport(tenant_id=shop, intro_id=row.id, reason=str(reason)))
        row.report_count += 1
        if row.report_count >= HIDE_AT and row.decided_at is None:
            row.state, row.hold_reason = str(IntroState.HELD), str(IntroHold.REPORTS)
            row.needs_check = True
            await _changed(db, row.tenant_id)
        await db.flush()


# --------------------------------------------------------------------- staff ---


def waiting() -> tuple[sa.ColumnElement[bool], ...]:
    """Videos staff have to look at: held, or reported by anybody."""
    return (
        CreatorIntroVideo.video_key.is_not(None),
        CreatorIntroVideo.decided_at.is_(None),
        sa.or_(CreatorIntroVideo.state == str(IntroState.HELD), CreatorIntroVideo.report_count > 0),
    )


class Queue(NamedTuple):
    waiting: list[CreatorIntroVideo]
    decided: list[CreatorIntroVideo]
    #: The newest videos, for a look without a decision.
    recent: list[CreatorIntroVideo]
    #: ``{intro: {reason: reports}}``
    reasons: dict[uuid.UUID, dict[str, int]]


async def queue(db: AsyncSession, *, limit: int = 100) -> Queue:
    """In a system session."""
    newest = CreatorIntroVideo.uploaded_at.desc()

    async def rows(stmt: sa.Select[tuple[CreatorIntroVideo]]) -> list[CreatorIntroVideo]:
        return list((await db.scalars(stmt)).all())

    base = sa.select(CreatorIntroVideo)
    open_ = await rows(base.where(*waiting()).order_by(CreatorIntroVideo.uploaded_at).limit(limit))
    decided = await rows(
        base.where(CreatorIntroVideo.decided_at.is_not(None))
        .order_by(CreatorIntroVideo.decided_at.desc())
        .limit(LATEST)
    )
    recent = await rows(
        base.where(CreatorIntroVideo.video_key.is_not(None)).order_by(newest).limit(LATEST)
    )
    reasons: dict[uuid.UUID, dict[str, int]] = {}
    ids = {row.id for row in (*open_, *decided, *recent) if row.report_count}
    if ids:
        for intro_id, reason, count in await db.execute(
            sa.select(CreatorIntroReport.intro_id, CreatorIntroReport.reason, sa.func.count())
            .where(CreatorIntroReport.intro_id.in_(ids))
            .group_by(CreatorIntroReport.intro_id, CreatorIntroReport.reason)
        ):
            reasons.setdefault(intro_id, {})[reason] = int(count)
    return Queue(open_, decided, recent, reasons)


async def staff_view(
    settings: Settings, row: CreatorIntroVideo, reasons: dict[str, int] | None = None
) -> dict[str, Any]:
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "video_url": await video_url(settings, row.video_key),
        "video_seconds": row.video_seconds,
        "state": row.state,
        "hold_reason": row.hold_reason,
        "report_count": row.report_count,
        "report_reasons": reasons or {},
        "uploaded_at": row.uploaded_at,
        "decided_at": row.decided_at,
        "decided_by": row.decided_by,
        "decision_note": row.decision_note,
    }


async def decide(
    db: AsyncSession, intro_id: uuid.UUID, decision: str, *, reason: str, by: str, now: datetime
) -> CreatorIntroVideo:
    """``KEEP`` shows it, also when it was held, and the creator's next one needs no look.
    ``REMOVE`` deletes the file; the creator may add another, which staff see first."""
    row = await db.scalar(
        sa.select(CreatorIntroVideo).where(CreatorIntroVideo.id == intro_id).with_for_update()
    )
    if row is None:
        raise NotFoundError("Video not found")
    if row.video_key is None:
        raise ConflictError("This video is gone already")
    drop: list[str] = []
    if decision == "REMOVE":
        drop = [row.video_key]
        row.video_key = row.video_seconds = None
        row.state, row.needs_check = str(IntroState.REMOVED), True
    else:
        row.state, row.needs_check = str(IntroState.LIVE), False
        row.hold_reason = None
    row.decided_at, row.decided_by, row.decision_note = now, by[:120], reason
    await db.flush()
    await _changed(db, row.tenant_id, drop)
    return row


# ---------------------------------------------------------- account deletion ---


async def close(db: AsyncSession, settings: Settings, tenant_id: uuid.UUID) -> int:
    """The workspace's video with its file and reports, and the reports it made (inside
    ``privacy.market.close_marketplace``). Returns the videos deleted."""
    row = await _own(db, tenant_id)
    if row is not None and row.video_key:
        await delete_files(settings, [row.video_key])
    await db.execute(
        sa.delete(CreatorIntroReport).where(
            sa.or_(
                CreatorIntroReport.tenant_id == tenant_id,
                *([] if row is None else [CreatorIntroReport.intro_id == row.id]),
            )
        )
    )
    await db.execute(sa.delete(CreatorIntroVideo).where(CreatorIntroVideo.tenant_id == tenant_id))
    return int(row is not None and row.video_key is not None)
