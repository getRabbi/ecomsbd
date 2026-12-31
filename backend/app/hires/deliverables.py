"""Deliverables: drafts, review, publish and the live check (V6 WP-H3.1, spec §2.4-§2.6,
§2.9, §2.10.6, H6, H7).

* **Draft**: an unlisted/private link or up to three images (≤ 20 MB each; ecomsbd
  never hosts video), with timestamps where the format's proof needs them.
* **Review**: the seller approves or asks for changes, at most ``revisions_allowed``
  times; no answer within ``HIRE_REVIEW_HOURS`` approves it (``hires_sla``).
* **Publish**: within ``HIRE_PUBLISH_DAYS`` of approval and inside the brief's window,
  with the disclosure tick. On a platform with a serving API the link must belong
  to a channel the creator has proven (ownership match); one hour later an API
  reading checks it is still up and public. Without an API (or while the platform
  waits for its approval) the seller confirms it within ``HIRE_REVIEW_HOURS``, else it
  is confirmed automatically; the creator may add up to three screenshots. A hire
  with a CPM part is never confirmed without an API (H3).
* A failed live check gives the creator ``HIRE_LIVE_FIX_HOURS``; then the hire goes
  to a dispute. ``UGC_ASSET`` ends with the approved draft and the file hand-over.

Every step is an append-only ``hire_events`` row through :class:`HireService`.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import AppError, ConflictError, ErrorCode, NotFoundError, ValidationError
from app.db.tenancy import allow_cross_tenant
from app.hires.formats import CPM_MODELS, Format, get_formats
from app.hires.models import (
    DeliverableState,
    Hire,
    HireDeliverable,
    HireDraftNote,
    HireState,
    LiveCheck,
)
from app.hires.service import HireService
from app.hires.terms import (
    FlatPlusCpmTerms,
    FlatTerms,
    HybridTerms,
    parse_terms,
    pricing_models,
)
from app.market.deal_models import Party
from app.market.masking import mask_contacts
from app.metrics.models import ReadingPurpose
from app.metrics.snapshots import (
    SnapshotService,
    adapter_for,
    content_ref,
    level_of,
    reading_ok,
)
from app.social.models import ChannelStatus, SocialChannel
from app.social.port import (
    SANDBOX_LEVEL,
    ContentRef,
    NotOwnVideoError,
    PlatformUnavailableError,
    SocialPlatform,
    UnsupportedUrlError,
)

__all__ = [
    "LIVE_CHECK_AFTER",
    "MAX_IMAGES",
    "MAX_UPLOADS",
    "MAX_UPLOAD_BYTES",
    "DeliverableService",
    "check_timestamps",
    "image_key_ok",
    "keep_live_days",
    "reading_ok",
]

S = HireState
D = DeliverableState
#: Spec §2.4: the live check is the reading one hour after publishing.
LIVE_CHECK_AFTER = timedelta(hours=1)
MAX_IMAGES = 3
MAX_UPLOAD_BYTES = 20_000_000
#: Images one hire may store in all (drafts over every round + screenshots).
MAX_UPLOADS = 20
MAX_NOTES = 100
_FIRST_DRAFT = (S.FUNDED, S.CONFIRMED, S.IN_PROGRESS)
_TIMED_PROOFS = {"TIMESTAMPS", "SEGMENT_TIMESTAMPS"}
#: Adapter failures that pass (retry later) rather than mean "no API here".
_BATCH = 500


def _state_error(state: str, **details: Any) -> ConflictError:
    return ConflictError(code=ErrorCode.HIRE_INVALID_STATE, details={"state": state, **details})


def _problem(message: str, reason: str, message_bn: str, **details: Any) -> ConflictError:
    return ConflictError(message, details={"reason": reason, **details}, message_bn=message_bn)


def image_key_ok(hire_id: uuid.UUID, key: str) -> bool:
    """Only images this hire's own upload route stored."""
    return re.fullmatch(rf"hires/{hire_id}/[0-9a-f]{{32}}\.(jpg|png|webp)", key) is not None


def _https(url: str, field: str) -> str:
    clean = url.strip()
    if (
        not clean.lower().startswith("https://")
        or len(clean) > 500
        or any(c.isspace() for c in clean)
    ):
        raise ValidationError(
            "Paste a full https link",
            details={"field": field, "reason": "url"},
            message_bn="পুরো https লিংক দিন",
        )
    return clean


def check_timestamps(fmt: Format, stamps: list[dict[str, Any]]) -> list[str]:
    """Problems with where a segment or an overlay sits (§2.2 proofs), as reason codes."""
    timed = bool(_TIMED_PROOFS & set(fmt.proofs))
    if not stamps:
        return ["timestamps_required"] if timed else []
    problems: list[str] = []
    total = 0
    for stamp in stamps:
        start, end = int(stamp["start_s"]), int(stamp["end_s"])
        if start < 0 or end <= start:
            problems.append("timestamps_order")
        total += max(0, end - start)
    if not timed:
        return problems
    if fmt.min_on_screen_seconds and total < fmt.min_on_screen_seconds:
        problems.append("on_screen_too_short")
    if fmt.segment_seconds and not fmt.segment_seconds[0] <= total <= fmt.segment_seconds[1]:
        problems.append("segment_length")
    return problems


def keep_live_days(terms_raw: dict[str, Any]) -> int | None:
    """A FLAT part is paid only if the content stays up ``min_live_days`` (§2.3)."""
    terms = parse_terms(terms_raw)
    base = terms.base if isinstance(terms, HybridTerms) else terms
    if isinstance(base, FlatTerms | FlatPlusCpmTerms):
        return base.min_live_days
    return None


class DeliverableService:
    def __init__(self, db: AsyncSession, settings: Settings, hires: HireService | None = None):
        self.db = db
        self.settings = settings
        self.hires = hires or HireService(db, settings)

    # ----------------------------------------------------------------- reads ---

    async def for_hire(self, hire_id: uuid.UUID, *, lock: bool = False) -> HireDeliverable | None:
        stmt = sa.select(HireDeliverable).where(HireDeliverable.hire_id == hire_id)
        return await self.db.scalar(stmt.with_for_update() if lock else stmt)

    async def ensure(self, hire: Hire) -> HireDeliverable:
        row = await self.for_hire(hire.id, lock=True)
        if row is None:
            row = HireDeliverable(
                seller_tenant_id=hire.seller_tenant_id,
                creator_tenant_id=hire.creator_tenant_id,
                hire_id=hire.id,
                format=hire.format,
                platform=hire.platform,
                state=D.DRAFTING,
                draft_images=[],
                timestamps=[],
                evidence=[],
                revision_count=0,
                published_late=False,
                disclosure_confirmed=False,
                upload_count=0,
                version=1,
            )
            self.db.add(row)
            await self.db.flush()
        return row

    async def _mine(self, hire: Hire, deliverable_id: uuid.UUID) -> HireDeliverable:
        row = await self.for_hire(hire.id, lock=True)
        if row is None or row.id != deliverable_id:
            raise NotFoundError()
        return row

    async def _step(
        self,
        hire: Hire,
        row: HireDeliverable,
        event: str,
        actor: Party,
        *,
        to: HireState | None = None,
        **data: Any,
    ) -> None:
        row.version += 1
        if to is None:
            await self.hires._note(hire, event, actor, **data)
        else:
            await self.hires.move(hire, to, event, actor, **data)

    # ---------------------------------------------------------------- uploads ---

    async def store_image(self, hire: Hire, content: bytes) -> str:
        """One image for a draft or as a screenshot: the creator only, ≤ 20 MB."""
        from app.market.listings import image_type

        if hire.state not in (*_FIRST_DRAFT, S.REVISION_REQUESTED, S.DRAFT_APPROVED, S.PUBLISHED):
            raise _state_error(hire.state)
        if len(content) > MAX_UPLOAD_BYTES:
            raise ValidationError(
                "The image is larger than 20 MB",
                details={"field": "image", "reason": "size"},
                message_bn="ছবিটি ২০ MB-এর বেশি",
            )
        kind = image_type(content)
        if kind is None:
            raise ValidationError(
                "Use a JPEG, PNG or WebP image",
                details={"field": "image", "reason": "type"},
                message_bn="JPEG, PNG বা WebP ছবি দিন",
            )
        row = await self.ensure(hire)
        if row.upload_count >= MAX_UPLOADS:
            raise ValidationError(
                "This hire has all the images it can store",
                details={"field": "image", "reason": "limit"},
                message_bn="এই হায়ারে আর ছবি রাখা যাবে না",
            )
        if not self.settings.r2_configured:
            raise AppError(
                "Images cannot be stored right now", code=ErrorCode.AUDIO_STORAGE_NOT_CONFIGURED
            )
        from app.common.object_storage import ObjectStorage

        content_type, extension = kind
        key = f"hires/{hire.id}/{uuid.uuid4().hex}.{extension}"
        await ObjectStorage(self.settings).put(key, content, content_type)
        row.upload_count += 1
        await self.db.flush()
        return key

    def _images(self, hire: Hire, keys: list[str], field: str) -> list[str]:
        clean = list(dict.fromkeys(keys))
        if len(clean) > MAX_IMAGES or not all(image_key_ok(hire.id, k) for k in clean):
            raise ValidationError(
                "Use up to three images uploaded to this hire",
                details={"field": field, "reason": "images"},
                message_bn="এই হায়ারে আপলোড করা সর্বোচ্চ তিনটি ছবি দিন",
            )
        return clean

    def _stamps(self, fmt: Format, stamps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        problems = check_timestamps(fmt, stamps)
        if problems:
            raise ValidationError(
                "Check where the segment or the overlay sits",
                details={"field": "timestamps", "reason": problems[0], "problems": problems},
                message_bn="সেগমেন্ট বা ওভারলে কোথায় আছে তা ঠিক করে দিন",
            )
        return [
            {
                "start_s": int(s["start_s"]),
                "end_s": int(s["end_s"]),
                "label": mask_contacts(str(s.get("label") or "")).text[:40] or None,
            }
            for s in stamps
        ]

    # ----------------------------------------------------------------- drafts ---

    async def submit_draft(
        self,
        hire: Hire,
        *,
        url: str | None,
        images: list[str],
        note: str | None,
        timestamps: list[dict[str, Any]],
    ) -> HireDeliverable:
        """The creator hands in a draft (first, or after a change request)."""
        if hire.state not in (*_FIRST_DRAFT, S.REVISION_REQUESTED):
            raise _state_error(hire.state)
        fmt = get_formats().require(hire.format)
        keys = self._images(hire, images, "images")
        link = _https(url, "url") if url else None
        if link is None and not keys:
            raise ValidationError(
                "Paste the draft link or add images",
                details={"field": "url", "reason": "required"},
                message_bn="ড্রাফটের লিংক দিন বা ছবি যোগ করুন",
            )
        stamps = self._stamps(fmt, timestamps) if fmt.publishes else []
        row = await self.ensure(hire)
        now = utc_now()
        row.draft_url = link
        row.draft_images = keys
        row.draft_note = mask_contacts(note).text[:500] if note else None
        row.draft_submitted_at = now
        row.review_due_at = now + timedelta(hours=self.settings.hire_review_hours)
        row.timestamps = stamps
        row.state = D.IN_REVIEW
        await self._step(
            hire,
            row,
            "DRAFT_SUBMITTED",
            Party.CREATOR,
            to=S.DRAFT_SUBMITTED,
            round=row.revision_count + 1,
            url=link,
            images=len(keys),
        )
        return row

    async def approve(
        self, hire: Hire, deliverable_id: uuid.UUID, *, actor: Party = Party.SELLER
    ) -> HireDeliverable:
        row = await self._mine(hire, deliverable_id)
        return await self._approve(hire, row, actor)

    async def _approve(self, hire: Hire, row: HireDeliverable, actor: Party) -> HireDeliverable:
        if hire.state != S.DRAFT_SUBMITTED or row.state != D.IN_REVIEW:
            raise _state_error(hire.state)
        now = utc_now()
        row.approved_at = now
        row.approved_by = str(actor)
        row.state = D.APPROVED
        row.publish_due_at = self.publish_due(hire, now)
        event = "DRAFT_APPROVED" if actor is Party.SELLER else "DRAFT_AUTO_APPROVED"
        await self._step(hire, row, event, actor, to=S.DRAFT_APPROVED)
        return row

    def publish_due(self, hire: Hire, approved_at: datetime) -> datetime:
        """``HIRE_PUBLISH_DAYS`` after approval, inside the brief's window (§2.5)."""
        start = max(approved_at, hire.publish_from or approved_at)
        due = start + timedelta(days=self.settings.hire_publish_days)
        if hire.publish_by is not None and hire.publish_by > start:
            due = min(due, hire.publish_by)
        return due

    async def request_revision(
        self, hire: Hire, deliverable_id: uuid.UUID, note: str
    ) -> HireDeliverable:
        row = await self._mine(hire, deliverable_id)
        if hire.state != S.DRAFT_SUBMITTED or row.state != D.IN_REVIEW:
            raise _state_error(hire.state)
        if row.revision_count >= hire.revisions_allowed:
            raise _problem(
                "Every revision round is used: approve the draft or reject it with the kill fee",
                "revisions_used",
                "সব রিভিশন শেষ: ড্রাফট অনুমোদন করুন বা কিল ফি দিয়ে বাতিল করুন",
                revisions_allowed=hire.revisions_allowed,
            )
        row.revision_count += 1
        row.revision_note = mask_contacts(note).text[:1000]
        row.review_due_at = None
        row.state = D.CHANGES_REQUESTED
        await self._step(
            hire,
            row,
            "REVISION_REQUESTED",
            Party.SELLER,
            to=S.REVISION_REQUESTED,
            round=row.revision_count,
        )
        return row

    # ------------------------------------------------------------------ notes ---

    async def notes(self, deliverable_id: uuid.UUID) -> list[HireDraftNote]:
        """The oldest first: a draft is read from its start."""
        return list(
            await self.db.scalars(
                sa.select(HireDraftNote)
                .where(HireDraftNote.deliverable_id == deliverable_id)
                .order_by(HireDraftNote.created_at, HireDraftNote.id)
                .limit(MAX_NOTES)
            )
        )

    async def add_note(
        self,
        hire: Hire,
        deliverable_id: uuid.UUID,
        side: Party,
        user_id: uuid.UUID | None,
        body: str,
        at_seconds: int | None,
    ) -> HireDraftNote:
        """A note on the draft the two are talking about, while it is not approved."""
        row = await self._mine(hire, deliverable_id)
        if row.state not in (D.IN_REVIEW, D.CHANGES_REQUESTED):
            raise _state_error(hire.state)
        text = mask_contacts(" ".join(body.split())).text[:500]
        if not text:
            raise ValidationError(
                "Write a note",
                details={"field": "body", "reason": "required"},
                message_bn="একটি নোট লিখুন",
            )
        if len(await self.notes(row.id)) >= MAX_NOTES:
            raise _problem(
                "This draft has all the notes it can hold", "limit", "এই ড্রাফটে আর নোট রাখা যাবে না"
            )
        note = HireDraftNote(
            seller_tenant_id=hire.seller_tenant_id,
            creator_tenant_id=hire.creator_tenant_id,
            deliverable_id=row.id,
            # The draft it is about: asking for changes closes a round.
            round=row.revision_count + (row.state == D.IN_REVIEW),
            at_seconds=at_seconds,
            body=text,
            author_side=str(side),
            author_user_id=user_id,
        )
        self.db.add(note)
        await self.db.flush()
        return note

    # --------------------------------------------------------- UGC hand-over ---

    async def deliver_files(self, hire: Hire, url: str) -> HireDeliverable:
        """UGC (§2.5): the approved files, handed over as a link; nothing is published."""
        fmt = get_formats().require(hire.format)
        row = await self.for_hire(hire.id, lock=True)
        if fmt.publishes or hire.state != S.DRAFT_APPROVED or row is None:
            raise _state_error(hire.state)
        if row.state not in (D.APPROVED, D.FILES_DELIVERED):
            raise _state_error(row.state)
        again = row.state == D.FILES_DELIVERED
        row.files_url = _https(url, "url")
        row.files_delivered_at = utc_now()
        row.state = D.FILES_DELIVERED
        await self._step(hire, row, "FILES_REPLACED" if again else "FILES_DELIVERED", Party.CREATOR)
        return row

    # ---------------------------------------------------------------- publish ---

    async def _adapter(self, hire: Hire) -> tuple[SocialPlatform | None, str | None]:
        """The platform's adapter, or ``None`` and why it does not serve (no API here).
        TikTok's Sandbox app serves a hire only between two test workspaces."""
        adapter, why = await adapter_for(
            self.db, self.settings, hire.platform, hire.creator_tenant_id
        )
        if adapter is not None and level_of(adapter) == SANDBOX_LEVEL:
            from app.tenants.models import Tenant

            with allow_cross_tenant("tiktok sandbox: is this hire between two test workspaces"):
                tests = await self.db.scalar(
                    sa.select(sa.func.count())
                    .select_from(Tenant)
                    .where(
                        Tenant.id.in_((hire.seller_tenant_id, hire.creator_tenant_id)),
                        Tenant.is_test.is_(True),
                    )
                )
            if tests != 2:
                return None, "SANDBOX_ONLY"
        return adapter, why

    async def publish(
        self,
        hire: Hire,
        *,
        url: str,
        disclosure: bool,
        timestamps: list[dict[str, Any]] | None,
        evidence: list[str],
    ) -> HireDeliverable:
        """The live link (§2.9: with the paid-partnership label ticked)."""
        fmt = get_formats().require(hire.format)
        row = await self.for_hire(hire.id, lock=True)
        fixing = row is not None and hire.state == S.PUBLISHED and row.state == D.FIX_NEEDED
        if (
            not fmt.publishes
            or row is None
            or not (fixing or (hire.state == S.DRAFT_APPROVED and row.state == D.APPROVED))
        ):
            raise _state_error(hire.state)
        if not disclosure:
            raise ValidationError(
                "Turn on the paid partnership label and tick the box",
                details={"field": "disclosure", "reason": "required"},
                message_bn="পেইড পার্টনারশিপ লেবেল চালু করে টিক দিন",
            )
        now = utc_now()
        if hire.publish_from is not None and now < hire.publish_from and not fixing:
            raise _problem(
                "The brief's publish window has not opened yet",
                "window_not_open",
                "ব্রিফের পোস্ট করার সময় এখনো শুরু হয়নি",
                publish_from=hire.publish_from.isoformat(),
            )
        link = _https(url, "url")
        stamps = self._stamps(fmt, timestamps) if timestamps is not None else row.timestamps
        keys = self._images(hire, evidence, "evidence")
        adapter, why = await self._adapter(hire)
        cpm = bool(CPM_MODELS & set(pricing_models(parse_terms(hire.terms))))
        if adapter is None and cpm:
            # A CPM part is paid only on API views (H3): wait until the platform serves.
            raise AppError(code=ErrorCode.SOCIAL_PLATFORM_UNAVAILABLE, details={"reason": why})
        if adapter is not None:
            ref = await adapter.resolve(link)
            if ref.platform == "tiktok" and ref.kind == "photo":
                raise UnsupportedUrlError("a paid TikTok post is a video, not a photo post")
            channel = await self._own_channel(hire, ref)
            row.content_ref = ref.as_dict()
            if level_of(adapter) == SANDBOX_LEVEL:
                # Money never moves by itself on this hire (``HireMoney.held_for``).
                row.content_ref = {**row.content_ref, "sandbox": True}
            row.channel_row_id = channel.id
            row.live_check = LiveCheck.API
            row.live_check_due_at = now + LIVE_CHECK_AFTER
            row.seller_confirm_due_at = (
                now + timedelta(hours=self.settings.hire_review_hours)
                if "SELLER_CONFIRM" in fmt.proofs
                else None
            )
        else:
            row.content_ref = None
            row.channel_row_id = None
            row.live_check = LiveCheck.SELLER
            row.live_check_due_at = None
            row.seller_confirm_due_at = now + timedelta(hours=self.settings.hire_review_hours)
        row.seller_confirmed_at = None
        row.seller_confirmed_by = None
        row.published_url = link
        row.timestamps = stamps
        row.evidence = keys
        row.disclosure_confirmed = True
        row.published_at = now
        row.published_late = bool(row.publish_due_at and now > row.publish_due_at)
        if hire.platform == "tiktok" and row.content_ref is not None:
            await self._follow(hire, row)
        days = keep_live_days(hire.terms)
        row.keep_live_until = now + timedelta(days=days) if days else None
        row.live_checked_at = None
        row.fix_by = None
        row.state = D.PUBLISHED
        check, late = row.live_check, row.published_late
        if fixing:
            await self._step(hire, row, "REPUBLISHED", Party.CREATOR, check=check, late=late)
        else:
            await self._step(
                hire, row, "PUBLISHED", Party.CREATOR, to=S.PUBLISHED, check=check, late=late
            )
        return row

    async def _follow(self, hire: Hire, row: HireDeliverable) -> None:
        """Follow the paid TikTok post for both sides' screens (:mod:`app.metrics.tracking`).
        The row is the creator's and hidden: a paid post is on the profile only when the
        creator puts it there. A replaced link stops being this hire's post."""
        from app.creator_profiles.models import PortfolioItem
        from app.metrics.tracking import follow

        ref = content_ref(row.content_ref or {})
        with allow_cross_tenant("tiktok: the creator's row for this hire's post"):
            rows = (
                await self.db.scalars(
                    sa.select(PortfolioItem).where(
                        PortfolioItem.tenant_id == hire.creator_tenant_id,
                        PortfolioItem.platform == ref.platform,
                        sa.or_(
                            PortfolioItem.content_id == ref.content_id,
                            PortfolioItem.hire_id == hire.id,
                        ),
                    )
                )
            ).all()
            item = next((r for r in rows if r.content_id == ref.content_id), None)
            for old in rows:
                if old is not item:
                    old.hire_id, old.sponsored = None, False
            if item is None:
                item = PortfolioItem(
                    tenant_id=hire.creator_tenant_id,
                    platform=ref.platform,
                    content_id=ref.content_id,
                    kind=ref.kind,
                    url=ref.url[:300],
                    source="HIRE",
                    hidden=True,
                )
                self.db.add(item)
            item.channel_row_id = row.channel_row_id
            item.hire_id, item.sponsored = hire.id, True
            await self.db.flush()
            now = utc_now()
            await follow(self.db, [item], now, self.settings)
            item.next_read_at = now  # the first numbers with the tracker's next run
            await self.db.flush()

    async def _own_channel(self, hire: Hire, ref: ContentRef) -> SocialChannel:
        """Spec §6.2: the live link must be on a channel this creator has proven."""
        channel = None
        if ref.kind != "channel" and ref.channel_id:
            channel = await self.db.scalar(
                sa.select(SocialChannel).where(
                    SocialChannel.tenant_id == hire.creator_tenant_id,
                    SocialChannel.platform == ref.platform,
                    SocialChannel.channel_id == ref.channel_id,
                    SocialChannel.status == ChannelStatus.VERIFIED,
                )
            )
        if channel is None:
            if ref.platform == "tiktok":
                raise NotOwnVideoError("not a video of a connected TikTok account")
            raise AppError(
                code=ErrorCode.SOCIAL_OWNERSHIP_UNPROVEN, details={"reason": "not_your_channel"}
            )
        return channel

    # ----------------------------------------------------- seller confirmation ---

    async def confirm(
        self, hire: Hire, deliverable_id: uuid.UUID, *, actor: Party = Party.SELLER
    ) -> HireDeliverable:
        """The seller says the post is up as agreed (§2.10.6, ``SELLER_CONFIRM``)."""
        row = await self._mine(hire, deliverable_id)
        return await self._confirm(hire, row, actor)

    async def _confirm(self, hire: Hire, row: HireDeliverable, actor: Party) -> HireDeliverable:
        waiting = row.seller_confirm_due_at is not None and row.seller_confirmed_at is None
        if not waiting or row.state not in (D.PUBLISHED, D.LIVE):
            raise _state_error(row.state)
        row.seller_confirmed_at = utc_now()
        row.seller_confirmed_by = str(actor)
        event = "SELLER_CONFIRMED" if actor is Party.SELLER else "SELLER_AUTO_CONFIRMED"
        if row.live_check == LiveCheck.SELLER and hire.state == S.PUBLISHED:
            row.state = D.LIVE
            row.live_checked_at = row.seller_confirmed_at
            await self._step(hire, row, event, actor, to=S.MEASURING, live=True)
        else:
            await self._step(hire, row, event, actor, live=False)
        return row

    # -------------------------------------------------------------------- due ---

    async def _due(self, *where: Any) -> list[tuple[HireDeliverable, Hire]]:
        rows = await self.db.execute(
            sa.select(HireDeliverable, Hire)
            .join(Hire, Hire.id == HireDeliverable.hire_id)
            .where(*where)
            .order_by(HireDeliverable.created_at)
            .limit(_BATCH)
            .with_for_update(skip_locked=True)
        )
        return [(d, h) for d, h in rows.tuples().all()]

    async def run_due(self, now: datetime | None = None) -> dict[str, int]:
        """``hires_sla`` (system session): auto-approve, auto-confirm, live checks,
        unfixed posts to a dispute, publish reminders. Bounded; idempotent."""
        now = now or utc_now()
        counts = {
            "auto_approved": 0,
            "auto_confirmed": 0,
            "live_ok": 0,
            "live_failed": 0,
            "disputed": 0,
            "publish_reminders": 0,
        }
        for row, hire in await self._due(
            HireDeliverable.state == D.IN_REVIEW,
            HireDeliverable.review_due_at <= now,
            Hire.state == S.DRAFT_SUBMITTED,
        ):
            await self._approve(hire, row, Party.SYSTEM)
            counts["auto_approved"] += 1
        for row, hire in await self._due(
            HireDeliverable.state.in_((D.PUBLISHED, D.LIVE)),
            HireDeliverable.seller_confirm_due_at <= now,
            HireDeliverable.seller_confirmed_at.is_(None),
            Hire.state.in_((S.PUBLISHED, S.MEASURING)),
        ):
            await self._confirm(hire, row, Party.SYSTEM)
            counts["auto_confirmed"] += 1
        checked = await self._live_checks(now)
        counts["live_ok"], counts["live_failed"] = checked
        for row, hire in await self._due(
            HireDeliverable.state == D.FIX_NEEDED,
            HireDeliverable.fix_by <= now,
            Hire.state == S.PUBLISHED,
        ):
            row.state = D.FAILED
            await self._step(
                hire, row, "LIVE_CHECK_DISPUTED", Party.SYSTEM, to=S.DISPUTED, reason="NOT_LIVE"
            )
            counts["disputed"] += 1
        soon = now + timedelta(hours=24)
        for row, hire in await self._due(
            HireDeliverable.state == D.APPROVED,
            HireDeliverable.publish_due_at <= soon,
            HireDeliverable.publish_reminded_at.is_(None),
            Hire.state == S.DRAFT_APPROVED,
        ):
            row.publish_reminded_at = now
            await self._step(hire, row, "PUBLISH_DUE", Party.SYSTEM)
            counts["publish_reminders"] += 1
        return counts

    async def _live_checks(self, now: datetime) -> tuple[int, int]:
        """Due API live checks, one batched read per platform (per creator where the
        platform needs a connection). A platform that does not answer is retried later."""
        due = await self._due(
            HireDeliverable.state == D.PUBLISHED,
            HireDeliverable.live_check == LiveCheck.API,
            HireDeliverable.live_check_due_at <= now,
            Hire.state == S.PUBLISHED,
        )
        snapshots = SnapshotService(self.db, self.settings)
        try:
            found = await snapshots.read(due, ReadingPurpose.LIVE_CHECK, now)
        except PlatformUnavailableError:
            return 0, 0
        ok = failed = 0
        for row, hire in due:
            if row.id not in found:
                continue  # the platform did not answer: the next run checks again
            reading, ref = found[row.id]
            row.live_checked_at = now
            if reading_ok(reading, ref):
                row.state = D.LIVE
                snapshots.plan_next(row, hire, now)
                await self._step(hire, row, "LIVE_CHECK_OK", Party.SYSTEM, to=S.MEASURING)
                ok += 1
            else:
                row.state = D.FIX_NEEDED
                row.fix_by = now + timedelta(hours=self.settings.hire_live_fix_hours)
                await self._step(hire, row, "LIVE_CHECK_FAILED", Party.SYSTEM)
                failed += 1
        return ok, failed

    async def late(self, hire: Hire, now: datetime | None = None) -> bool:
        """The seller may cancel with a full refund: not published (or handed over)
        ``HIRE_PUBLISH_LATE_DAYS`` after the due date (§2.5, §2.6)."""
        row = await self.for_hire(hire.id)
        if hire.state != S.DRAFT_APPROVED or row is None or row.state != D.APPROVED:
            return False
        if row.publish_due_at is None:
            return False
        grace = timedelta(days=self.settings.hire_publish_late_days)
        return (now or utc_now()) > row.publish_due_at + grace
