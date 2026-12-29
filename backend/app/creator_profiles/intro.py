"""One intro video on a creator's profile: who they are, in at most three minutes.

The video is on YouTube, public or unlisted. The creator pastes its link; only the
11-character id is kept (``youtube_id``), and every address is built from it, so nobody can
put another site on a profile. YouTube is asked before it is saved whether the video plays
on our pages, and a link that could not be checked is never saved.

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
from app.market.video import delete_files
from app.reviews.models import ReportReason
from app.social.port import PlatformUnavailableError, QuotaExhaustedError, UnsupportedUrlError
from app.social.youtube import YouTubePublic, parse_url
from app.tenants.models import Tenant

__all__ = [
    "HIDE_AT",
    "MAX_INTRO_SECONDS",
    "REPORT_REASONS",
    "close",
    "decide",
    "enabled",
    "intro_projection",
    "own_view",
    "queue",
    "remove",
    "report",
    "save_link",
    "shown",
    "staff_view",
    "waiting",
]

#: Three minutes, and the second by which YouTube's length can differ.
MAX_INTRO_SECONDS = 181
#: Where the video has to play.
COUNTRY = "BD"
#: Different shops that report a video before it is hidden for everybody.
HIDE_AT = 3
REPORT_REASONS = (ReportReason.ABUSE, ReportReason.PRIVATE_INFO, ReportReason.FAKE)
#: Decided videos, and new ones, that staff see besides the waiting ones.
LATEST = 20


_REFUSED = {
    "link": (
        "This is not a YouTube video link. Open the video, tap Share, then Copy link.",
        "এটি YouTube ভিডিওর লিংক নয়। ভিডিওটি খুলে Share, তারপর Copy link চাপুন।",
    ),
    "missing": (
        "We cannot open this video. If it is Private, change it to Unlisted or Public.",
        "ভিডিওটি খোলা যাচ্ছে না। Private থাকলে Unlisted বা Public করে আবার দিন।",
    ),
    "processing": (
        "YouTube is still working on this video. Try again in a few minutes.",
        "YouTube এখনো ভিডিওটি তৈরি করছে। কয়েক মিনিট পরে আবার দিন।",
    ),
    "embed": (
        "YouTube does not let this video play on other sites. In YouTube Studio, open the "
        "video, tap Show more, turn on Allow embedding, and try again.",
        "এই ভিডিও অন্য সাইটে চালানোর অনুমতি নেই। YouTube Studio-তে ভিডিওটি খুলে Show more থেকে "
        "Allow embedding চালু করে আবার দিন।",
    ),
    "age": (
        "YouTube shows this video to adults only, so it cannot play here. Use another video.",
        "YouTube এই ভিডিও শুধু প্রাপ্তবয়স্কদের দেখায়, তাই এখানে চলবে না। অন্য ভিডিও দিন।",
    ),
    "region": (
        "This video cannot be watched in Bangladesh. Change that in YouTube Studio, "
        "or use another video.",
        "এই ভিডিও বাংলাদেশে দেখা যায় না। YouTube Studio-তে তা বদলে নিন, অথবা অন্য ভিডিও দিন।",
    ),
    "live": (
        "This is a live stream. Use a finished video.",
        "এটি লাইভ স্ট্রিম। শেষ হওয়া একটি ভিডিও দিন।",
    ),
    "length": (
        "The video is longer than 3 minutes. Cut it and try again.",
        "ভিডিওটি ৩ মিনিটের বেশি। কেটে ছোট করে আবার দিন।",
    ),
}


def _refused(reason: str) -> ValidationError:
    message, message_bn = _REFUSED[reason]
    return ValidationError(
        message, details={"field": "url", "reason": reason}, message_bn=message_bn
    )


async def enabled(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    return await FeatureFlagService(db).is_enabled(
        FlagKey.CREATOR_INTRO_ENABLED, tenant_id=tenant_id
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


async def _checked_id(settings: Settings, url: str) -> str:
    """The id behind a pasted link, once YouTube said that the video plays on our pages."""
    try:
        kind, youtube_id = parse_url(url)
    except UnsupportedUrlError:
        raise _refused("link") from None
    # A ``/live/`` link may be of a stream that is over; YouTube says so.
    if kind not in ("video", "short", "live"):
        raise _refused("link")
    try:
        # Not ``registry.platform_for``: its switch belongs to paid hires.
        problem = await YouTubePublic(settings).embed_problem(
            youtube_id, max_seconds=MAX_INTRO_SECONDS, country=COUNTRY
        )
    except (PlatformUnavailableError, QuotaExhaustedError) as exc:
        raise AppError(
            "We cannot check the video with YouTube right now. Try again a little later.",
            code=ErrorCode.SOCIAL_PLATFORM_UNAVAILABLE,
            message_bn="এখন YouTube-এ ভিডিওটি যাচাই করা যাচ্ছে না। একটু পরে আবার চেষ্টা করুন।",
        ) from exc
    if problem is not None:
        raise _refused(problem)
    return youtube_id


async def save_link(
    db: AsyncSession, settings: Settings, tenant_id: uuid.UUID, url: str
) -> CreatorIntroVideo:
    """Make the YouTube video behind ``url`` the creator's intro. The same video again
    changes nothing: its state and its reports stay."""
    if not await enabled(db, tenant_id):
        raise ForbiddenError(code=ErrorCode.FEATURE_DISABLED, details={"feature": "creator_intro"})
    # Before any row is locked: YouTube may take its time.
    youtube_id = await _checked_id(settings, url)
    row = await _locked(db, tenant_id)
    if row.youtube_id == youtube_id:
        return row
    old = await _clear(db, row)
    row.youtube_id = youtube_id
    row.uploaded_at = utc_now()
    row.state = str(IntroState.HELD if row.needs_check else IntroState.LIVE)
    row.hold_reason = str(IntroHold.CHECK) if row.needs_check else None
    await db.flush()
    await _changed(db, tenant_id, old)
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
    held, or reported and not decided yet, has the next one looked at first. Returns the
    file to delete, where one is left from the time of uploads."""
    undecided = row.report_count > 0 and row.decided_at is None
    if undecided or row.state == IntroState.HELD:
        row.needs_check = True
    old = [row.video_key] if row.video_key else []
    if row.report_count:
        with allow_cross_tenant("intro video: the reports about a video that is gone"):
            await db.execute(
                sa.delete(CreatorIntroReport).where(CreatorIntroReport.intro_id == row.id)
            )
    row.youtube_id = row.video_key = row.video_seconds = row.uploaded_at = None
    row.report_count = 0
    row.state, row.hold_reason = str(IntroState.LIVE), None
    row.decided_at = row.decided_by = row.decision_note = None
    return old


async def remove(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """The creator takes their own video off. Works with the switch off too."""
    row = await _own(db, tenant_id, lock=True)
    if row is None or (row.youtube_id is None and row.video_key is None):
        return
    old = await _clear(db, row)
    await db.flush()
    await _changed(db, tenant_id, old)


async def own_view(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, Any] | None:
    """What the creator sees in their Studio: also a held video, and that one was removed."""
    row = await _own(db, tenant_id)
    if row is None or (row.youtube_id is None and row.state != IntroState.REMOVED):
        return None
    return {"youtube_id": row.youtube_id, "state": row.state}


# ------------------------------------------------------------- the profile ---


async def intro_projection(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, Any]:
    """The columns of the public row (``market.projections.sync_creator``)."""
    return {
        "intro_youtube_id": await db.scalar(
            sa.select(CreatorIntroVideo.youtube_id).where(
                CreatorIntroVideo.tenant_id == tenant_id,
                CreatorIntroVideo.state == str(IntroState.LIVE),
            )
        ),
        # From the time of uploads.
        "intro_video_key": None,
        "intro_video_seconds": None,
    }


async def shown(
    db: AsyncSession, creator: MarketPublicCreator, *, viewer: uuid.UUID | None = None
) -> dict[str, Any] | None:
    """The intro on a public row, for ``viewer`` or for anybody. A creator without one costs
    no read; with one, the row is asked again, as the public row follows a moment later."""
    if creator.intro_youtube_id is None:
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
                CreatorIntroVideo.youtube_id == creator.intro_youtube_id,
                *([] if viewer is None else [~reported]),
            )
        )
    if tenant_id is None or not await enabled(db, tenant_id):
        return None
    return {"youtube_id": creator.intro_youtube_id}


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
                CreatorIntroVideo.youtube_id.is_not(None),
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
        CreatorIntroVideo.youtube_id.is_not(None),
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
        base.where(CreatorIntroVideo.youtube_id.is_not(None)).order_by(newest).limit(LATEST)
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


def staff_view(row: CreatorIntroVideo, reasons: dict[str, int] | None = None) -> dict[str, Any]:
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "youtube_id": row.youtube_id,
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
    ``REMOVE`` takes it off ecomsbd (YouTube keeps it); the creator may add another, which
    staff see first."""
    row = await db.scalar(
        sa.select(CreatorIntroVideo).where(CreatorIntroVideo.id == intro_id).with_for_update()
    )
    if row is None:
        raise NotFoundError("Video not found")
    if row.youtube_id is None:
        raise ConflictError("This video is gone already")
    if decision == "REMOVE":
        row.youtube_id = None
        row.state, row.needs_check = str(IntroState.REMOVED), True
    else:
        row.state, row.needs_check = str(IntroState.LIVE), False
        row.hold_reason = None
    row.decided_at, row.decided_by, row.decision_note = now, by[:120], reason
    await db.flush()
    await _changed(db, row.tenant_id)
    return row


# ---------------------------------------------------------- account deletion ---


async def close(db: AsyncSession, settings: Settings, tenant_id: uuid.UUID) -> int:
    """The workspace's video with its reports, a file left from the time of uploads, and the
    reports the workspace made (inside ``privacy.market.close_marketplace``). Returns the
    videos deleted."""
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
    return int(row is not None and (row.youtube_id or row.video_key) is not None)
