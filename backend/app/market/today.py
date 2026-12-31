"""Today cards (Marketplace V2, D8): what is new today, in one rail on both homes.

* **Posted** by a verified shop or creator: one photo, one line, an optional second line
  and an optional attachment (a creator's own package, a shop's own live listing). It shows
  to the other side for 24 hours; at most :data:`MAX_LIVE` at once. The price on it is the
  attachment's, never typed. Contact details are masked; a contact detail, a prohibited word
  or a typed sales claim holds the card for staff.
* **Automatic**, never stored: a creator who just became available, a post that sold (the
  only sales claim there is, from recorded deliveries, as a band), a creator approved in the
  last 14 days; for creators, a new listing.
* **Reports**: the card is gone for the reporter at once; three different reporters hide it
  for everybody until staff decide. Its workspace never learns who reported.
* Test workspaces see and reach only cards of test workspaces, and the other way round.
* Two days after its end a card and its photo are deleted (:func:`market_today_cleanup`),
  unless it was reported and nobody has decided yet.

Nothing here counts views. Which cards a person has seen stays on their device.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import get_cache
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import ensure_utc, utc_now
from app.core.config import Settings, get_settings
from app.core.errors import (
    ConflictError,
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.logging import get_logger
from app.creator_profiles.explore import MAX_SCAN
from app.creator_profiles.models import RateCard, RateCardPackage
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.hires.terms import FlatTerms, parse_terms
from app.market.deal_models import Party
from app.market.images import image_urls
from app.market.listings import store_image
from app.market.masking import mask_contacts
from app.market.models import (
    ListingStatus,
    MarketListing,
    MarketPublicCreator,
    MarketPublicListing,
    SellerMarketSettings,
)
from app.market.taxonomy import get_taxonomy
from app.market.today_models import (
    HoldReason,
    MarketTodayCard,
    MarketTodayReport,
    TodayKind,
    TodayState,
)
from app.market.video import delete_files
from app.market.visibility import shown_to_shops
from app.reviews.models import ReportReason
from app.tenants.models import NetworkStatus, Tenant, TenantKind, TenantStatus

__all__ = [
    "KINDS",
    "MAX_CARDS",
    "MAX_LIVE",
    "REPORT_REASONS",
    "decide",
    "end",
    "market_today_cleanup",
    "post",
    "queue",
    "rail",
    "report",
    "side_of",
    "sold",
    "staff_view",
]

log = get_logger(__name__)

SHOWN_FOR = timedelta(hours=24)
MAX_LIVE = 3
MAX_CARDS = 12
LINE_MAX, TEXT_MAX = 60, 140
#: The largest photo, in pixels: a phone screen held upright.
PHOTO_WITHIN = (1080, 1920)
#: Different workspaces that report a card before it is hidden for everybody.
HIDE_AT = 3
KEEP_AFTER_END = timedelta(hours=48)
CLEANUP_CHUNK = 500

KINDS: dict[str, tuple[str, ...]] = {
    str(Party.CREATOR): (TodayKind.FREE_TODAY, TodayKind.NEW_WORK, TodayKind.OFFER),
    str(Party.SELLER): (
        TodayKind.NEW_PRODUCT,
        TodayKind.NEED_CREATORS,
        TodayKind.BACK_IN_STOCK,
        TodayKind.OFFER,
    ),
}
REPORT_REASONS = (ReportReason.ABUSE, ReportReason.PRIVATE_INFO, ReportReason.FAKE)

#: Automatic cards and the sold list are the same for every shop (or creator), so one
#: answer serves all of them for this long. Shorter than an image link lives.
POOL_SECONDS = 600
AVAILABLE_FOR = timedelta(hours=24)
APPROVED_FOR = timedelta(days=14)
NEW_LISTING_FOR = timedelta(days=7)
SOLD_CARD_FOR = timedelta(days=7)
#: "Videos that sold": posts of the last month, best first.
SOLD_POSTED_DAYS = 30
SOLD_LIST = 12

#: "18 sold", "১৮টা বিক্রি", "sold 18": only the system says what sold.
_SALES_CLAIM = re.compile(
    r"\d[\d,.]*\S*\s+(?:\S+\s+){0,2}?(?:sold|delivered|বিক্রি)"
    r"|(?:sold|delivered|বিক্রি)\s+(?:\S+\s+)?\d",
    re.IGNORECASE,
)


def side_of(tenant: Tenant) -> Party:
    return Party.CREATOR if tenant.kind == TenantKind.CREATOR else Party.SELLER


def _other(side: Party) -> Party:
    return Party.SELLER if side is Party.CREATOR else Party.CREATOR


def _reachable(is_test: bool) -> tuple[sa.ColumnElement[bool], ...]:
    """Verified workspaces nobody blocked or closed, of the reader's own kind (test or real)."""
    return (
        Tenant.network_status == str(NetworkStatus.APPROVED),
        Tenant.status != str(TenantStatus.SUSPENDED),
        Tenant.deleted_at.is_(None),
        Tenant.is_test.is_(is_test),
    )


async def _image(settings: Settings, key: str | None) -> str | None:
    return next(iter(await image_urls(settings, [key] if key else [], limit=1)), None)


# ------------------------------------------------------------------- posting ---


def _clean(field: str, raw: str | None, limit: int) -> str | None:
    text = " ".join((raw or "").split())
    if len(text) > limit:
        raise ValidationError(
            f"At most {limit} characters",
            details={"field": field, "reason": "length", "limit": limit},
            message_bn=f"সর্বোচ্চ {limit} অক্ষর",
        )
    return text or None


def _refuse(field: str, reason: str, en: str, bn: str) -> ValidationError:
    return ValidationError(en, details={"field": field, "reason": reason}, message_bn=bn)


async def _attachment(
    db: AsyncSession,
    side: Party,
    package_id: uuid.UUID | None,
    listing_id: uuid.UUID | None,
) -> None:
    """The one thing a card may be about must be the workspace's own, and open now."""
    if package_id is not None:
        found = side is Party.CREATOR and await db.scalar(
            sa.select(RateCardPackage.id)
            .join(RateCard, RateCard.id == RateCardPackage.rate_card_id)
            .where(RateCardPackage.id == package_id, RateCardPackage.active, RateCard.published)
        )
        if not found:
            raise _refuse(
                "package_id", "not_yours", "Pick one of your packages", "আপনার একটি প্যাকেজ বেছে নিন"
            )
    if listing_id is not None:
        found = side is Party.SELLER and await db.scalar(
            sa.select(MarketListing.id).where(
                MarketListing.id == listing_id, MarketListing.status == ListingStatus.ACTIVE
            )
        )
        if not found:
            raise _refuse(
                "listing_id",
                "not_yours",
                "Pick one of your live listings",
                "আপনার একটি চালু লিস্টিং বেছে নিন",
            )


async def post(
    db: AsyncSession,
    settings: Settings,
    me: Tenant,
    *,
    user_id: uuid.UUID | None,
    kind: str,
    line: str,
    text: str | None,
    image: bytes,
    package_id: uuid.UUID | None = None,
    listing_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or utc_now()
    side = side_of(me)
    if me.network_status != NetworkStatus.APPROVED:
        raise ForbiddenError(
            "Get verified first, then show a Today card", code=ErrorCode.MARKET_DISABLED
        )
    if kind not in KINDS[side]:
        raise _refuse("kind", "unknown", "Pick what the card is about", "কার্ডটি কী নিয়ে তা বেছে নিন")
    first, second = _clean("line", line, LINE_MAX), _clean("text", text, TEXT_MAX)
    if first is None:
        raise _refuse("line", "required", "Write one line", "এক লাইন লিখুন")
    if side is Party.CREATOR and not await db.scalar(
        sa.select(MarketPublicCreator.id)
        .join(CreatorProfile, CreatorProfile.id == MarketPublicCreator.id)
        .where(CreatorProfile.tenant_id == me.id)
    ):
        # A card leads to the profile; with the profile hidden nobody would see it.
        raise _refuse(
            "storefront", "off", "Show your profile first", "আগে আপনার প্রোফাইল দেখানো চালু করুন"
        )
    await _attachment(db, side, package_id, listing_id)
    # One post of a workspace at a time, so two cannot take the last place. The weaker lock:
    # orders and everything else that points at this workspace go on.
    await db.execute(sa.select(Tenant.id).where(Tenant.id == me.id).with_for_update(key_share=True))
    showing = await db.scalar(
        sa.select(sa.func.count())
        .select_from(MarketTodayCard)
        .where(
            MarketTodayCard.tenant_id == me.id,
            MarketTodayCard.state.in_([str(TodayState.LIVE), str(TodayState.HELD)]),
            MarketTodayCard.expires_at > now,
        )
    )
    if int(showing or 0) >= MAX_LIVE:
        raise ConflictError(code=ErrorCode.MARKET_TODAY_LIMIT, details={"limit": MAX_LIVE})
    said = f"{first} {second or ''}"
    masked = [mask_contacts(part) if part else None for part in (first, second)]
    hold = (
        any(part is not None and part.masked for part in masked)
        or bool(get_taxonomy().prohibited_hits(said))
        or _SALES_CLAIM.search(said) is not None
    )
    card = MarketTodayCard(
        tenant_id=me.id,
        user_id=user_id,
        side=str(side),
        kind=kind,
        line=(masked[0].text if masked[0] else "")[:LINE_MAX],
        text=masked[1].text[:TEXT_MAX] if masked[1] else None,
        image_key=await store_image(settings, f"market/{me.id}/today/", image, within=PHOTO_WITHIN),
        package_id=package_id,
        listing_id=listing_id,
        state=str(TodayState.HELD if hold else TodayState.LIVE),
        hold_reason=str(HoldReason.WORDS) if hold else None,
        expires_at=now + SHOWN_FOR,
    )
    db.add(card)
    await db.flush()
    [view] = await _views(db, settings, me, await _read(db, me.id, MarketTodayCard.id == card.id))
    return view


async def end(
    db: AsyncSession, me: uuid.UUID, card_id: uuid.UUID, *, now: datetime | None = None
) -> None:
    """The workspace takes its own card down. Again is fine."""
    card = await db.scalar(
        sa.select(MarketTodayCard).where(
            MarketTodayCard.id == card_id, MarketTodayCard.tenant_id == me
        )
    )
    if card is None:
        raise NotFoundError("Card not found")
    if card.state in (TodayState.LIVE, TodayState.HELD):
        card.state = str(TodayState.ENDED)
        card.ended_at = now or utc_now()
        await db.flush()


# ------------------------------------------------------------------- reading ---


async def _read(db: AsyncSession, me: uuid.UUID, *where: sa.ColumnElement[bool]) -> list[Any]:
    """Cards with whose they are and what is attached, in one read: ``me``'s own first, then
    the newest. The caller names whose cards it may read."""
    with allow_cross_tenant("today: cards of the other side of the network, and one's own"):
        rows = await db.execute(
            sa.select(
                MarketTodayCard,
                Tenant,
                CreatorProfile,
                MarketPublicCreator,
                SellerMarketSettings,
                MarketPublicListing,
            )
            .join(Tenant, Tenant.id == MarketTodayCard.tenant_id)
            .outerjoin(CreatorProfile, CreatorProfile.tenant_id == MarketTodayCard.tenant_id)
            .outerjoin(MarketPublicCreator, MarketPublicCreator.id == CreatorProfile.id)
            .outerjoin(
                SellerMarketSettings, SellerMarketSettings.tenant_id == MarketTodayCard.tenant_id
            )
            .outerjoin(MarketPublicListing, MarketPublicListing.id == MarketTodayCard.listing_id)
            .where(*where)
            .order_by(
                sa.case((MarketTodayCard.tenant_id == me, 0), else_=1),
                MarketTodayCard.created_at.desc(),
                MarketTodayCard.id.desc(),
            )
            .limit(MAX_CARDS)
        )
        return list(rows.all())


async def _shop_face(settings: Settings, tenant: Tenant, shop: Any) -> dict[str, Any]:
    return {
        "side": str(Party.SELLER),
        "id": str(tenant.id),
        "handle": None,
        "name": (shop.public_name if shop else None) or tenant.name,
        "image_url": await _image(settings, shop.logo_key if shop else None),
        "category": tenant.business_category or (shop.shop_category if shop else None),
        "hire_open": False,
    }


async def _creator_face(settings: Settings, profile: Any, hiring: set[uuid.UUID]) -> dict[str, Any]:
    return {
        "side": str(Party.CREATOR),
        "id": str(profile.tenant_id),
        "handle": profile.handle,
        "name": profile.display_name,
        "image_url": await _image(settings, profile.avatar_key),
        "category": next(iter(profile.niches or []), None),
        "hire_open": profile.tenant_id in hiring,
    }


def _listing_part(row: MarketPublicListing) -> dict[str, Any]:
    return {
        "type": "LISTING",
        "id": str(row.id),
        "slug": row.slug,
        "title_en": row.title_en,
        "title_bn": row.title_bn,
        "per_delivered_paisa": row.per_delivered_paisa,
        "commission": row.commission_display or {},
    }


def _package_part(public: MarketPublicCreator, package_id: uuid.UUID) -> dict[str, Any] | None:
    """The package as the creator publishes it now; nothing once it is off the rate card."""
    for package in (public.rate_card or {}).get("packages") or []:
        if package.get("id") == str(package_id):
            terms = parse_terms(package["terms"])
            price = terms.price_paisa if isinstance(terms, FlatTerms) else None
            return {"type": "PACKAGE", **package, "price_paisa": price}
    return None


async def _views(
    db: AsyncSession, settings: Settings, me: Tenant, rows: list[Any]
) -> list[dict[str, Any]]:
    hiring = await FeatureFlagService(db).enabled_for(
        FlagKey.HIRE_ENABLED, [r[0].tenant_id for r in rows if r[0].side == Party.CREATOR]
    )
    out: list[dict[str, Any]] = []
    for card, tenant, profile, public, shop, listing in rows:
        mine = card.tenant_id == me.id
        attachment = None
        if listing is not None:
            attachment = _listing_part(listing)
        elif card.package_id is not None and public is not None:
            attachment = _package_part(public, card.package_id)
        out.append(
            {
                "id": str(card.id),
                "source": "POST",
                "kind": card.kind,
                "line": card.line,
                "text": card.text,
                "params": {},
                "image_url": await _image(settings, card.image_key),
                "at": card.created_at,
                "expires_at": card.expires_at,
                "by": await _creator_face(settings, profile, hiring)
                if card.side == Party.CREATOR and profile is not None
                else await _shop_face(settings, tenant, shop),
                "attachment": attachment,
                "mine": mine,
                # Only to its own workspace: waiting for staff, or taken down by them.
                "state": card.state if mine else None,
            }
        )
    return out


async def rail(
    db: AsyncSession, settings: Settings, me: Tenant, *, now: datetime | None = None
) -> list[dict[str, Any]]:
    """The cards one workspace sees: its own first, then what the other side posted, then
    automatic ones, at most :data:`MAX_CARDS`."""
    now = now or utc_now()
    other = _other(side_of(me))
    card = MarketTodayCard
    reported = sa.exists().where(
        MarketTodayReport.card_id == card.id, MarketTodayReport.tenant_id == me.id
    )
    theirs = [
        card.side == str(other),
        card.state == str(TodayState.LIVE),
        sa.not_(reported),
        *_reachable(me.is_test),
    ]
    if other is Party.CREATOR:
        theirs.append(MarketPublicCreator.id.is_not(None))
    rows = await _read(
        db,
        me.id,
        card.expires_at > now,
        sa.or_(
            sa.and_(card.tenant_id == me.id, card.state != str(TodayState.ENDED)),
            sa.and_(*theirs),
        ),
    )
    cards = await _views(db, settings, me, rows)
    if len(cards) < MAX_CARDS:
        shown = {view["by"]["id"] for view in cards}
        pool = await _pool(db, settings, other, me.is_test, now)
        cards += [auto for auto in pool["cards"] if auto["by"]["id"] not in shown][
            : MAX_CARDS - len(cards)
        ]
    return cards


# ----------------------------------------------------------------- automatic ---


async def _pool(
    db: AsyncSession,
    settings: Settings,
    side: Party,
    is_test: bool,
    now: datetime,
    *,
    renew: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    """``{"cards": [...], "sold": [...]}`` about one side, the same for every reader."""
    build = _about_creators if side is Party.CREATOR else _about_shops
    return await _kept(
        f"market:today:{side}:{'test' if is_test else 'real'}",
        lambda: build(db, settings, is_test, now),
        settings,
        renew=renew,
    )


async def renew_about_creators(db: AsyncSession, settings: Settings) -> None:
    """Before what shops share runs out, so that no request waits for it."""
    for is_test in (False, True):
        await _pool(db, settings, Party.CREATOR, is_test, utc_now(), renew=True)


async def _kept(
    key: str, build: Callable[[], Awaitable[Any]], settings: Settings, *, renew: bool = False
) -> Any:
    keep = settings.discovery_feed_cache_seconds > 0
    try:
        if keep and not renew and (raw := await get_cache().get(key)):
            return json.loads(raw)
    except Exception:
        log.debug("today pool cache read skipped", exc_info=True)
    found = await build()
    if keep:
        try:
            await get_cache().set(key, json.dumps(found), ttl_seconds=POOL_SECONDS)
        except Exception:
            log.debug("today pool cache write skipped", exc_info=True)
    return found


def _auto(
    kind: str, by: dict[str, Any], image_url: str | None, at: datetime, **more: Any
) -> dict[str, Any]:
    """An automatic card has a kind and facts; the app writes the words in EN and BN."""
    return {
        "id": f"{kind.lower()}:{more.pop('about', by['id'])}",
        "source": "AUTO",
        "kind": kind,
        "line": None,
        "text": None,
        "params": more.pop("params", {}),
        "image_url": image_url,
        "at": ensure_utc(at).isoformat(),
        "expires_at": None,
        "by": by,
        "attachment": more.pop("attachment", None),
        "mine": False,
        "state": None,
    }


def _opened_at(person: Any, now: datetime) -> datetime | None:
    """When a creator became available, if that is less than a day ago."""
    at = person.open_since if person.availability_status == "OPEN" else None
    if person.availability_status == "BUSY":
        at = person.available_from
    if at is None or not now - AVAILABLE_FOR <= ensure_utc(at) <= now:
        return None
    return ensure_utc(at)


async def _about_creators(
    db: AsyncSession, settings: Settings, is_test: bool, now: datetime
) -> dict[str, list[dict[str, Any]]]:
    from app.discovery.seller_feed import SellerFeedService

    with allow_cross_tenant("today: public creators, for automatic cards"):
        people = (
            await db.execute(
                sa.select(
                    CreatorProfile.tenant_id,
                    CreatorProfile.availability_status,
                    CreatorProfile.available_from,
                    CreatorProfile.open_since,
                    Tenant.network_decided_at,
                    MarketPublicCreator.handle,
                    MarketPublicCreator.display_name,
                    MarketPublicCreator.avatar_key,
                    MarketPublicCreator.niches,
                    MarketPublicCreator.rate_from_paisa,
                )
                .join(CreatorProfile, CreatorProfile.id == MarketPublicCreator.id)
                .join(Tenant, Tenant.id == CreatorProfile.tenant_id)
                .where(*_reachable(is_test), shown_to_shops())
                .order_by(MarketPublicCreator.created_at.desc())
                .limit(MAX_SCAN)
            )
        ).all()
    ids = [str(p.tenant_id) for p in people]
    posts = await SellerFeedService(db, settings).post_sold(ids, posted_within=SOLD_POSTED_DAYS)
    hiring = await FeatureFlagService(db).enabled_for(
        FlagKey.HIRE_ENABLED, [p.tenant_id for p in people]
    )
    by_id = {str(p.tenant_id): p for p in people}
    best = sorted(posts, key=lambda i: (-posts[i]["delivered"], i))
    seller_list = []
    for i in best[:SOLD_LIST]:
        facts = posts[i]
        seller_list.append(
            {
                "creator": await _creator_face(settings, by_id[i], hiring),
                "platform": facts["platform"],
                "band": facts["band"],
                "days": facts["days"],
                "posted_at": facts["posted_at"],
                "rate_from_paisa": by_id[i].rate_from_paisa,
            }
        )
    # One card per creator, the strongest news first. Without a photo there is no card.
    news: dict[str, tuple[str, datetime, dict[str, Any]]] = {}
    for i in best:
        at = datetime.fromisoformat(posts[i]["posted_at"])
        if at >= now - SOLD_CARD_FOR:
            news[i] = ("SOLD", at, {k: posts[i][k] for k in ("platform", "band", "days")})
    opened = [(since, i) for i, p in by_id.items() if (since := _opened_at(p, now)) is not None]
    for since, i in sorted(opened, reverse=True):
        news.setdefault(i, ("AVAILABLE", since, {}))
    joined = [
        (ensure_utc(p.network_decided_at), i)
        for i, p in by_id.items()
        if p.network_decided_at and ensure_utc(p.network_decided_at) >= now - APPROVED_FOR
    ]
    for at, i in sorted(joined, reverse=True):
        news.setdefault(i, ("NEW_CREATOR", at, {}))
    cards: list[dict[str, Any]] = []
    for i, (kind, at, params) in news.items():
        if by_id[i].avatar_key and len(cards) < MAX_CARDS:
            by = await _creator_face(settings, by_id[i], hiring)
            cards.append(_auto(kind, by, by["image_url"], at, params=params))
    return {"cards": cards, "sold": seller_list}


async def _about_shops(
    db: AsyncSession, settings: Settings, is_test: bool, now: datetime
) -> dict[str, list[dict[str, Any]]]:
    with allow_cross_tenant("today: new public listings, for automatic cards"):
        rows = (
            await db.execute(
                sa.select(MarketPublicListing, Tenant, SellerMarketSettings)
                .join(MarketListing, MarketListing.id == MarketPublicListing.id)
                .join(Tenant, Tenant.id == MarketListing.tenant_id)
                .outerjoin(SellerMarketSettings, SellerMarketSettings.tenant_id == Tenant.id)
                .where(
                    MarketPublicListing.published_at >= now - NEW_LISTING_FOR, *_reachable(is_test)
                )
                .order_by(MarketPublicListing.published_at.desc())
                .limit(10 * MAX_CARDS)
            )
        ).all()
    cards: dict[uuid.UUID, dict[str, Any]] = {}
    for listing, tenant, shop in rows:
        if not listing.images or tenant.id in cards or len(cards) == MAX_CARDS:
            continue
        cards[tenant.id] = _auto(
            "NEW_LISTING",
            await _shop_face(settings, tenant, shop),
            await _image(settings, listing.images[0]),
            listing.published_at,
            about=listing.id,
            attachment=_listing_part(listing),
        )
    return {"cards": list(cards.values()), "sold": []}


async def sold(
    db: AsyncSession, settings: Settings, is_test: bool, *, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Posts with 5 or more delivered orders in their first 7 days, best first: whose, on
    which platform and the band. Never the shop, never the count."""
    pool = await _pool(db, settings, Party.CREATOR, is_test, now or utc_now())
    return pool["sold"]


# ------------------------------------------------------------------- reports ---


async def report(
    db: AsyncSession, me: Tenant, card_id: uuid.UUID, reason: str, *, now: datetime | None = None
) -> None:
    """Hide the card for this workspace; at :data:`HIDE_AT` reporters, for everybody until
    staff decide. After a staff decision a report still hides it for the reporter only."""
    now = now or utc_now()
    if reason not in REPORT_REASONS:
        raise _refuse("reason", "unknown", "Pick a reason", "একটি কারণ বেছে নিন")
    with allow_cross_tenant("today: a report about a card of the other side"):
        card = await db.scalar(
            sa.select(MarketTodayCard)
            .join(Tenant, Tenant.id == MarketTodayCard.tenant_id)
            .where(
                MarketTodayCard.id == card_id,
                MarketTodayCard.side == str(_other(side_of(me))),
                MarketTodayCard.expires_at > now,
                Tenant.is_test.is_(me.is_test),
            )
            .with_for_update(of=MarketTodayCard)
        )
        if card is None or card.state == TodayState.ENDED:
            raise NotFoundError("Card not found")
        if await db.scalar(
            sa.select(MarketTodayReport.id).where(
                MarketTodayReport.card_id == card.id, MarketTodayReport.tenant_id == me.id
            )
        ):
            return
        if card.state != TodayState.LIVE:
            raise NotFoundError("Card not found")
        db.add(MarketTodayReport(tenant_id=me.id, card_id=card.id, reason=str(reason)))
        card.report_count += 1
        if card.report_count >= HIDE_AT and card.decided_at is None:
            card.state = str(TodayState.HELD)
            card.hold_reason = str(HoldReason.REPORTS)
        await db.flush()


# --------------------------------------------------------------------- staff ---


def waiting() -> tuple[sa.ColumnElement[bool], ...]:
    """Cards staff have to look at: held, or reported by anybody."""
    return (
        MarketTodayCard.decided_at.is_(None),
        sa.or_(MarketTodayCard.state == str(TodayState.HELD), MarketTodayCard.report_count > 0),
    )


async def queue(
    db: AsyncSession, *, limit: int = 100
) -> tuple[list[MarketTodayCard], list[MarketTodayCard], dict[uuid.UUID, dict[str, int]]]:
    """``(waiting, last decided, {card: {reason: reports}})``, in a system session."""
    open_ = (
        await db.scalars(
            sa.select(MarketTodayCard)
            .where(*waiting())
            .order_by(MarketTodayCard.created_at)
            .limit(limit)
        )
    ).all()
    decided = (
        await db.scalars(
            sa.select(MarketTodayCard)
            .where(MarketTodayCard.decided_at.is_not(None))
            .order_by(MarketTodayCard.decided_at.desc())
            .limit(20)
        )
    ).all()
    reasons: dict[uuid.UUID, dict[str, int]] = {}
    ids = [card.id for card in (*open_, *decided) if card.report_count]
    if ids:
        for card_id, reason, count in await db.execute(
            sa.select(MarketTodayReport.card_id, MarketTodayReport.reason, sa.func.count())
            .where(MarketTodayReport.card_id.in_(ids))
            .group_by(MarketTodayReport.card_id, MarketTodayReport.reason)
        ):
            reasons.setdefault(card_id, {})[reason] = int(count)
    return list(open_), list(decided), reasons


async def staff_view(
    settings: Settings, card: MarketTodayCard, reasons: dict[str, int] | None = None
) -> dict[str, Any]:
    return {
        "id": card.id,
        "tenant_id": card.tenant_id,
        "side": card.side,
        "kind": card.kind,
        "line": card.line,
        "text": card.text,
        "image_url": await _image(settings, card.image_key),
        "state": card.state,
        "hold_reason": card.hold_reason,
        "report_count": card.report_count,
        "report_reasons": reasons or {},
        "created_at": card.created_at,
        "expires_at": card.expires_at,
        "decided_at": card.decided_at,
        "decided_by": card.decided_by,
        "decision_note": card.decision_note,
    }


async def decide(
    db: AsyncSession, card_id: uuid.UUID, decision: str, *, reason: str, by: str, now: datetime
) -> MarketTodayCard:
    """``KEEP`` or ``REMOVE``. A card held for its words was never shown, so its 24 hours
    start when staff keep it."""
    card = await db.scalar(
        sa.select(MarketTodayCard).where(MarketTodayCard.id == card_id).with_for_update()
    )
    if card is None:
        raise NotFoundError("Card not found")
    if decision == "KEEP" and card.state == TodayState.REMOVED:
        raise ConflictError("This card was removed already")
    if decision == "REMOVE":
        card.state = str(TodayState.REMOVED)
        card.ended_at = card.ended_at or now
    elif card.state == TodayState.HELD:
        card.state = str(TodayState.LIVE)
        if card.hold_reason == HoldReason.WORDS:
            card.expires_at = now + SHOWN_FOR
    card.decided_at, card.decided_by, card.decision_note = now, by[:120], reason
    await db.flush()
    return card


# ------------------------------------------------------------------- cleanup ---


async def delete_cards(
    db: AsyncSession, settings: Settings, cards: list[tuple[uuid.UUID, str]]
) -> int:
    """Cards with their photo and reports. One whose photo cannot be deleted now stays, so
    the next night tries again."""
    stayed = await delete_files(settings, [key for _id, key in cards])
    gone = [card_id for card_id, key in cards if key not in stayed]
    if gone:
        await db.execute(sa.delete(MarketTodayReport).where(MarketTodayReport.card_id.in_(gone)))
        await db.execute(sa.delete(MarketTodayCard).where(MarketTodayCard.id.in_(gone)))
    return len(gone)


async def market_today_cleanup(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Nightly: cards that ended two days ago, unless a report about one is undecided."""
    from app.db.session import system_session

    settings = get_settings()
    before = utc_now() - KEEP_AFTER_END
    card = MarketTodayCard
    deleted, last = 0, uuid.UUID(int=0)
    while True:
        async with system_session("today cards: two days after they ended") as db:
            rows = (
                await db.execute(
                    sa.select(card.id, card.image_key)
                    .where(
                        sa.func.coalesce(card.ended_at, card.expires_at) < before,
                        sa.or_(card.report_count == 0, card.decided_at.is_not(None)),
                        card.id > last,
                    )
                    .order_by(card.id)
                    .limit(CLEANUP_CHUNK)
                )
            ).all()
            if not rows:
                break
            last = rows[-1][0]
            deleted += await delete_cards(db, settings, [(i, key) for i, key in rows])
    log.info("ended today cards deleted", extra={"deleted": deleted})
    return {"deleted": deleted}
