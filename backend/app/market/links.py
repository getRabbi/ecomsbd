"""Tracking links, promo codes and ``/go`` (WP-M2.3, spec §3.4, §5.2).

* Link codes: 7 characters of Crockford base32 from :mod:`secrets`, unique
  across the platform. Read case-insensitively (``O``→``0``, ``I``/``L``→``1``).
* Promo codes: from the creator's handle, upper-case, 4-12 letters/digits,
  unique per seller; the creator may change it once.
* ``/go/{code}``: the web route signs the visitor's address, user agent,
  referrer and visitor cookie with ``MARKET_LINK_HMAC_KEY``; the API checks the
  signature, records one click (address hashed with a salt that rotates daily,
  link-preview crawlers and bots flagged, ``CLICK_FLOOD`` above 20 an hour per
  address and link) and answers where to send the visitor.

Nothing here stores an address or a raw user agent.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Literal
from urllib.parse import quote, urlsplit

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import business_date, utc_now
from app.core.config import Settings
from app.core.errors import ConflictError
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant

if TYPE_CHECKING:
    from app.market.deal_models import MarketLinkClick, MarketPromoCode, MarketTrackingLink

__all__ = [
    "CLICK_FLOOD_PER_HOUR",
    "CROCKFORD",
    "MAX_LINKS_PER_CONTRACT",
    "PREVIEW_SECONDS",
    "SIGNATURE_MAX_SKEW_SECONDS",
    "GoResult",
    "classify_user_agent",
    "default_promo_code",
    "ip_hash",
    "issue_link",
    "issue_promo",
    "new_link_code",
    "normalize_link_code",
    "normalize_promo_code",
    "preview_ok",
    "preview_token",
    "promo_code_problem",
    "resolve_go",
    "sign",
    "verify_signature",
]

log = get_logger(__name__)

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
LINK_CODE_LENGTH = 7
MAX_LINKS_PER_CONTRACT = 10
CLICK_FLOOD_PER_HOUR = 20
SIGNATURE_MAX_SKEW_SECONDS = 300
_PROMO = re.compile(r"^[A-Z0-9]{4,12}$")
_RESERVED_PROMO = frozenset({"ECOMSBD", "ADMIN", "SUPPORT", "TEST", "FREE", "COD"})
_CONFUSABLE = str.maketrans({"O": "0", "I": "1", "L": "1", "U": "V"})
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

#: Link-preview fetchers: the post was shared, nobody clicked yet.
_PREVIEW_AGENTS = (
    "facebookexternalhit",
    "facebot",
    "whatsapp",
    "telegrambot",
    "twitterbot",
    "slackbot",
    "discordbot",
    "linkedinbot",
    "skypeuripreview",
    "viber",
    "pinterest",
    "embedly",
)
_BOT_AGENTS = (
    "bot",
    "crawler",
    "spider",
    "curl/",
    "wget/",
    "python-requests",
    "python-urllib",
    "httpclient",
    "go-http-client",
    "headlesschrome",
    "phantomjs",
    "lighthouse",
    "scrapy",
    "axios/",
    "node-fetch",
    "java/",
)


# ------------------------------------------------------------------ codes ---


def new_link_code() -> str:
    return "".join(secrets.choice(CROCKFORD) for _ in range(LINK_CODE_LENGTH))


def normalize_link_code(raw: str) -> str | None:
    code = raw.strip().upper().replace("-", "").translate(_CONFUSABLE)
    if len(code) != LINK_CODE_LENGTH or any(c not in CROCKFORD for c in code):
        return None
    return code


def normalize_promo_code(raw: str) -> str:
    """Upper-case, Bangla digits to ASCII, no spaces or dashes (§3.4 matching)."""
    return re.sub(r"[\s\-_.]", "", raw.translate(_BN_DIGITS).upper())


def promo_code_problem(code: str) -> str | None:
    if not _PROMO.match(code):
        return "format"
    if code in _RESERVED_PROMO or code.startswith("ECOMSBD"):
        return "reserved"
    return None


def default_promo_code(handle: str | None) -> str:
    base = re.sub(r"[^A-Z0-9]", "", (handle or "").upper())[:12]
    if promo_code_problem(base) == "reserved":
        base = base.replace("ECOMSBD", "")
        if base in _RESERVED_PROMO:
            base = ""
    while len(base) < 4:
        base += secrets.choice("23456789")
    return base


# --------------------------------------------------------- clicks & hashes ---


def _key(settings: Settings) -> bytes:
    key = settings.market_ip_hash_key
    if key is None:
        raise RuntimeError("MARKET_IP_HASH_KEY is not set")
    return key.get_secret_value().encode()


def ip_hash(settings: Settings, address: str, *, at: datetime | None = None) -> str:
    """HMAC of the address with a salt that changes every BDT day."""
    day = business_date(at=at or utc_now()).isoformat()
    return hmac.new(_key(settings), f"{day}|{address}".encode(), hashlib.sha256).hexdigest()[:32]


def _vid_hash(settings: Settings, vid: str | None) -> str | None:
    if not vid:
        return None
    return hmac.new(_key(settings), f"vid|{vid[:80]}".encode(), hashlib.sha256).hexdigest()[:32]


def classify_user_agent(user_agent: str | None) -> tuple[str, str | None]:
    """``(family, bot reason)``: reason ``PREVIEW``, ``BOT`` or ``None``."""
    ua = (user_agent or "").strip().lower()
    if not ua:
        return "empty", "BOT"
    for agent in _PREVIEW_AGENTS:
        if agent in ua:
            return f"preview:{agent}"[:24], "PREVIEW"
    for agent in _BOT_AGENTS:
        if agent in ua:
            return "bot", "BOT"
    if "fban" in ua or "fbav" in ua:
        return "facebook-app", None
    if "instagram" in ua:
        return "instagram-app", None
    for needle, family in (
        ("samsungbrowser", "samsung"),
        ("ucbrowser", "uc"),
        ("opr/", "opera"),
        ("edg/", "edge"),
        ("firefox", "firefox"),
        ("chrome", "chrome"),
        ("safari", "safari"),
    ):
        if needle in ua:
            return family, None
    return "other", None


def _referrer_host(referrer: str | None) -> str | None:
    if not referrer:
        return None
    try:
        host = urlsplit(referrer).hostname
    except ValueError:
        return None
    return host[:120] if host else None


# ------------------------------------------------------------- signatures ---


def sign(key: str, timestamp: int, message: str) -> str:
    return hmac.new(key.encode(), f"{timestamp}.{message}".encode(), hashlib.sha256).hexdigest()


def signature_header(key: str, message: str, *, now: float | None = None) -> str:
    """``t=<unix seconds>,v1=<hex>``: what the web route sends (tools and tests)."""
    timestamp = int(now if now is not None else time.time())
    return f"t={timestamp},v1={sign(key, timestamp, message)}"


def verify_signature(
    settings: Settings, header: str | None, message: str, *, now: float | None = None
) -> bool:
    """``X-Market-Signature: t=<unix seconds>,v1=<hex>`` over ``"{t}.{message}"``."""
    key = settings.market_link_hmac_key
    if key is None or not header:
        return False
    parts = dict(part.split("=", 1) for part in header.split(",") if "=" in part)
    try:
        timestamp = int(parts.get("t", ""))
    except ValueError:
        return False
    if abs((now if now is not None else time.time()) - timestamp) > SIGNATURE_MAX_SKEW_SECONDS:
        return False
    expected = sign(key.get_secret_value(), timestamp, message)
    return hmac.compare_digest(expected, parts.get("v1", ""))


#: How long the operator can look at a test shop's page from one link.
PREVIEW_SECONDS = 3600


def preview_token(settings: Settings, slug: str, *, now: float | None = None) -> str | None:
    """``<expires>.<hex>``: opens one test shop's deal on the public site for an hour. Test
    shops stay hidden from everybody who has no such link."""
    key = settings.market_link_hmac_key
    if key is None:
        return None
    expires = int(now if now is not None else time.time()) + PREVIEW_SECONDS
    return f"{expires}.{sign(key.get_secret_value(), expires, f'preview.{slug}')}"


def preview_ok(
    settings: Settings, token: str | None, slug: str, *, now: float | None = None
) -> bool:
    key = settings.market_link_hmac_key
    if key is None or not token:
        return False
    expires, _, given = token.partition(".")
    if not (expires.isascii() and expires.isdigit() and given.isascii()):
        return False
    left = int(expires) - (now if now is not None else time.time())
    return 0 < left <= PREVIEW_SECONDS and hmac.compare_digest(
        sign(key.get_secret_value(), int(expires), f"preview.{slug}"), given
    )


# --------------------------------------------------------------- resolving ---


@dataclass(frozen=True, slots=True)
class GoResult:
    #: REDIRECT: send the visitor to ``url``. FALLBACK: the creator's storefront
    #: (or the deals page) with the promo code shown. NOT_FOUND: unknown code.
    kind: Literal["REDIRECT", "FALLBACK", "NOT_FOUND"]
    url: str | None = None
    handle: str | None = None
    promo_code: str | None = None
    click_id: uuid.UUID | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "url": self.url,
            "handle": self.handle,
            "promo_code": self.promo_code,
        }


def _fallback(handle: str | None, promo: str | None) -> GoResult:
    return GoResult("FALLBACK", f"/u/{handle}" if handle else "/deals", handle, promo)


async def _destination(
    db: AsyncSession,
    settings: Settings,
    *,
    preferred: str,
    seller_tenant_id: uuid.UUID,
    slug: str | None,
    title: str,
    code: str,
    promo: str | None,
    website_url: str | None = None,
) -> str | None:
    from app.market.models import Destination, SellerMarketSettings
    from app.tenants.models import Tenant

    flags = FeatureFlagService(db)
    found = (
        await db.execute(
            sa.select(SellerMarketSettings, Tenant.is_test)
            .select_from(Tenant)
            .outerjoin(SellerMarketSettings, SellerMarketSettings.tenant_id == Tenant.id)
            .where(Tenant.id == seller_tenant_id)
        )
    ).first()
    seller, is_test = found if found is not None else (None, False)
    order = [preferred, *[d for d in Destination if d != preferred]]
    for destination in order:
        if destination == Destination.WEBSITE:
            # Listings B6: the seller's own website or Facebook post (https, checked
            # on save). The click is already logged; buyers order there with the code.
            if website_url and website_url.startswith("https://"):
                return website_url
        elif destination == Destination.FORM:
            if slug and await flags.is_enabled(FlagKey.MARKET_LANDING_ORDERS_ENABLED):
                # A test shop's page is hidden: its link brings the key to it.
                token = preview_token(settings, slug) if is_test else None
                return f"/o/{slug}?r={code}" + (f"&preview={token}" if token else "")
        elif destination == Destination.WHATSAPP:
            if seller is not None and seller.whatsapp_number_enc:
                from app.core.security import CredentialVault

                number = CredentialVault(settings).decrypt(
                    seller.whatsapp_number_enc, context=f"market_whatsapp:{seller_tenant_id}"
                )
                digits = re.sub(r"\D", "", number)
                if digits.startswith("0"):
                    digits = f"88{digits}"
                text = f'Assalamu alaikum! Ami "{title}" order korte chai.'
                if promo:
                    text += f" Code: {promo}"
                return f"https://wa.me/{digits}?text={quote(text)}"
        elif (
            destination == Destination.MESSENGER
            and seller is not None
            and seller.messenger_page_ref
        ):
            url = f"https://m.me/{quote(seller.messenger_page_ref, safe='.')}"
            if await flags.is_enabled(FlagKey.MARKET_MESSENGER_REF_ENABLED):
                url += f"?ref={code}"
            return url
    return None


async def _record_click(
    db: AsyncSession,
    settings: Settings,
    link: MarketTrackingLink,
    *,
    address: str,
    user_agent: str | None,
    referrer: str | None,
    vid: str | None,
) -> MarketLinkClick:
    """One click row and the link's counters (which outlive the row)."""
    from app.market.deal_models import MarketLinkClick, MarketTrackingLink

    now = utc_now()
    family, reason = classify_user_agent(user_agent)
    hashed = ip_hash(settings, address, at=now)
    if reason is None:
        recent = int(
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(MarketLinkClick)
                .where(
                    MarketLinkClick.link_id == link.id,
                    MarketLinkClick.ip_hash == hashed,
                    MarketLinkClick.clicked_at >= now - timedelta(hours=1),
                )
            )
            or 0
        )
        if recent >= CLICK_FLOOD_PER_HOUR:
            reason = "CLICK_FLOOD"
    click = MarketLinkClick(
        seller_tenant_id=link.seller_tenant_id,
        creator_tenant_id=link.creator_tenant_id,
        link_id=link.id,
        clicked_at=now,
        ip_hash=hashed,
        ua_family=family,
        is_bot=reason is not None,
        bot_reason=reason,
        referrer_host=_referrer_host(referrer),
        vid_hash=_vid_hash(settings, vid),
    )
    db.add(click)
    await db.execute(
        sa.update(MarketTrackingLink)
        .where(MarketTrackingLink.id == link.id)
        .values(
            clicks_total=MarketTrackingLink.clicks_total + 1,
            clicks_human=MarketTrackingLink.clicks_human + (0 if reason else 1),
        )
        .execution_options(synchronize_session=False)
    )
    await db.flush()
    return click


async def resolve_go(
    db: AsyncSession,
    settings: Settings,
    *,
    code: str,
    address: str,
    user_agent: str | None,
    referrer: str | None,
    vid: str | None,
) -> GoResult:
    """Resolve one ``/go`` click. ``db`` is a ``system_session("market.link_resolve")``."""
    from app.creators.models import CreatorProfile
    from app.market.deal_models import (
        ContractStatus,
        MarketContract,
        MarketPromoCode,
        MarketTrackingLink,
    )
    from app.market.models import ListingStatus, MarketListing

    normalized = normalize_link_code(code)
    if normalized is None:
        return GoResult("NOT_FOUND")
    link = await db.scalar(
        sa.select(MarketTrackingLink).where(MarketTrackingLink.code == normalized)
    )
    if link is None:
        return GoResult("NOT_FOUND")
    if link.contract_id is None:
        return await _resolve_hire(
            db,
            settings,
            link,
            address=address,
            user_agent=user_agent,
            referrer=referrer,
            vid=vid,
        )
    contract = await db.get(MarketContract, link.contract_id)
    if contract is None:
        return GoResult("NOT_FOUND")
    listing = await db.get(MarketListing, contract.listing_id)
    handle = await db.scalar(
        sa.select(CreatorProfile.handle).where(
            CreatorProfile.tenant_id == contract.creator_tenant_id
        )
    )
    promo = await db.scalar(
        sa.select(MarketPromoCode.code).where(
            MarketPromoCode.contract_id == contract.id, MarketPromoCode.disabled_at.is_(None)
        )
    )
    live = (
        link.disabled_at is None
        and contract.status == ContractStatus.ACTIVE
        and listing is not None
        and listing.status == ListingStatus.ACTIVE
    )
    if not live or listing is None:
        return _fallback(handle, None)

    # The contract's earlier human clicks come from the links' counters, which
    # outlive the click rows (WP-M7.1 follow-up D1): a contract whose old
    # clicks were pruned does not get a second "first click".
    earlier = int(
        await db.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(MarketTrackingLink.clicks_human), 0)).where(
                MarketTrackingLink.contract_id == contract.id
            )
        )
        or 0
    )
    click = await _record_click(
        db,
        settings,
        link,
        address=address,
        user_agent=user_agent,
        referrer=referrer,
        vid=vid,
    )
    if not click.is_bot and earlier == 0:
        await enqueue(
            db,
            OutboxTopic.MARKET_CONTRACT_CHANGED,
            {
                "event": "FIRST_CLICK",
                "actor": "SYSTEM",
                "contract_id": str(contract.id),
                "listing_id": str(listing.id),
            },
            tenant_id=contract.seller_tenant_id,
        )
    url = await _destination(
        db,
        settings,
        preferred=listing.destination,
        seller_tenant_id=contract.seller_tenant_id,
        slug=listing.slug,
        title=listing.title_bn or listing.title_en,
        code=normalized,
        promo=promo,
        website_url=listing.destination_url,
    )
    if url is None:
        result = _fallback(handle, promo)
        return GoResult(result.kind, result.url, handle, promo, click.id)
    return GoResult("REDIRECT", url, handle, promo, click.id)


async def _resolve_hire(
    db: AsyncSession,
    settings: Settings,
    link: MarketTrackingLink,
    *,
    address: str,
    user_agent: str | None,
    referrer: str | None,
    vid: str | None,
) -> GoResult:
    """V6: a hire's own link (no commission contract). The visitor goes where the
    hire's deal sends them, or to the shop's WhatsApp / Messenger without a deal."""
    from app.creators.models import CreatorProfile
    from app.hires.models import STARTED, Hire
    from app.market.deal_models import MarketPromoCode
    from app.market.models import Destination, ListingStatus, MarketListing

    hire = await db.get(Hire, link.hire_id) if link.hire_id else None
    if hire is None:
        return GoResult("NOT_FOUND")
    handle = await db.scalar(
        sa.select(CreatorProfile.handle).where(CreatorProfile.tenant_id == hire.creator_tenant_id)
    )
    if link.disabled_at is not None or hire.state not in STARTED:
        return _fallback(handle, None)
    promo = await db.scalar(
        sa.select(MarketPromoCode.code).where(
            MarketPromoCode.id == hire.promo_id, MarketPromoCode.disabled_at.is_(None)
        )
    )
    click = await _record_click(
        db, settings, link, address=address, user_agent=user_agent, referrer=referrer, vid=vid
    )
    listing = await db.get(MarketListing, hire.listing_id) if hire.listing_id else None
    if listing is not None and listing.status != ListingStatus.ACTIVE:
        listing = None
    url = await _destination(
        db,
        settings,
        preferred=listing.destination if listing else Destination.WHATSAPP,
        seller_tenant_id=hire.seller_tenant_id,
        slug=listing.slug if listing else None,
        title=(listing.title_bn or listing.title_en) if listing else hire.title,
        code=link.code,
        promo=promo,
        website_url=listing.destination_url if listing else None,
    )
    if url is None:
        result = _fallback(handle, promo)
        return GoResult(result.kind, result.url, handle, promo, click.id)
    return GoResult("REDIRECT", url, handle, promo, click.id)


async def issue_link(
    db: AsyncSession,
    *,
    seller_tenant_id: uuid.UUID,
    creator_tenant_id: uuid.UUID,
    contract_id: uuid.UUID | None = None,
    hire_id: uuid.UUID | None = None,
    channel_tag: str | None = None,
) -> MarketTrackingLink:
    """A new link with a random code, for a contract, a hire or both."""
    from app.market.deal_models import MarketTrackingLink

    for _ in range(20):
        code = new_link_code()
        if not await code_taken(db, code):
            break
    else:  # pragma: no cover - 32^7 codes
        raise ConflictError("Could not make a link code; try again")
    link = MarketTrackingLink(
        seller_tenant_id=seller_tenant_id,
        creator_tenant_id=creator_tenant_id,
        contract_id=contract_id,
        hire_id=hire_id,
        code=code,
        channel_tag=channel_tag,
    )
    db.add(link)
    await db.flush()
    return link


async def issue_promo(
    db: AsyncSession,
    *,
    seller_tenant_id: uuid.UUID,
    creator_tenant_id: uuid.UUID,
    handle: str | None,
    contract_id: uuid.UUID | None = None,
    hire_id: uuid.UUID | None = None,
) -> MarketPromoCode:
    """A new promo code from the creator's handle, unique in the shop."""
    from app.market.deal_models import MarketPromoCode

    base = default_promo_code(handle)
    code = base
    for attempt in range(30):
        if not await promo_taken(db, seller_tenant_id, code):
            break
        code = (
            f"{base[:10]}{secrets.randbelow(90) + 10}"
            if attempt < 20
            else f"{base[:8]}{secrets.randbelow(9000) + 1000}"
        )
    promo = MarketPromoCode(
        seller_tenant_id=seller_tenant_id,
        creator_tenant_id=creator_tenant_id,
        contract_id=contract_id,
        hire_id=hire_id,
        code=code,
    )
    db.add(promo)
    await db.flush()
    return promo


async def code_taken(db: AsyncSession, code: str) -> bool:
    from app.market.deal_models import MarketTrackingLink

    with allow_cross_tenant("market link code: unique across the platform"):
        return (
            await db.scalar(
                sa.select(MarketTrackingLink.id).where(MarketTrackingLink.code == code).limit(1)
            )
        ) is not None


async def promo_taken(
    db: AsyncSession, seller_tenant_id: uuid.UUID, code: str, *, exclude: uuid.UUID | None = None
) -> bool:
    from app.market.deal_models import MarketPromoCode

    stmt = sa.select(MarketPromoCode.id).where(
        MarketPromoCode.seller_tenant_id == seller_tenant_id, MarketPromoCode.code == code
    )
    if exclude is not None:
        stmt = stmt.where(MarketPromoCode.id != exclude)
    with allow_cross_tenant("market promo code: unique per seller"):
        return (await db.scalar(stmt.limit(1))) is not None
