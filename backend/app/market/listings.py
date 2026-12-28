"""Seller listings (WP-M1.2) and the seller's marketplace settings (WP-M1.5).

A listing is made from one of the shop's products: name, description, images
and price are copied; the product's cost never leaves the seller tenant. Terms
are versioned (``market_listing_terms``, append-only). Publishing needs the
seller terms accepted ("Join ecomsbd Network"), valid terms, a listable
category and room in ``market_active_listings``; moderation then makes it
ACTIVE or holds it for review. Every change that can alter what the public
network shows enqueues ``market.listing.changed`` (the projection handler).
"""

from __future__ import annotations

import re
import secrets
import unicodedata
import uuid
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Literal

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import AppError, ConflictError, ErrorCode, NotFoundError, ValidationError
from app.entitlements.catalog import Entitlement
from app.entitlements.service import EntitlementService
from app.market.ai import MarketAi
from app.market.listing_extras import clean_brief, clean_destination_url, clean_requirements
from app.market.models import (
    DealMode,
    Destination,
    ListingStatus,
    MarketListing,
    MarketListingTerms,
    ModerationState,
    SellerMarketSettings,
)
from app.market.moderation import ModerationResult, moderate
from app.market.projections import sync_listing
from app.market.taxonomy import fold, get_taxonomy
from app.market.terms import TermsChange, TermsV1, check_bounds, classify
from app.market.video import (
    UPLOAD_LINK_SECONDS,
    VIDEO_TYPE,
    check_size,
    mp4_seconds,
    upload_key,
    video_invalid,
    video_key,
)
from app.products.models import Product, ProductVariant

if TYPE_CHECKING:
    from app.market.contracts import TermsPlan

__all__ = [
    "MAX_IMAGES",
    "MAX_IMAGE_BYTES",
    "SELLER_TERMS_VERSION",
    "TAKEN_DOWN",
    "ListingService",
    "guess_category",
    "image_type",
    "slugify",
    "store_image",
]

#: Why a deal waits (``moderation_reason``) and the event's name after staff took it down.
TAKEN_DOWN = "taken_down"
#: The seller marketplace terms the app shows; bump when the text changes.
SELLER_TERMS_VERSION = "2026-12-seller-v1"
MAX_IMAGES = 6
#: Clients compress to at most 1600 px before upload.
MAX_IMAGE_BYTES = 1_000_000
_PUBLIC_SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,48}[a-z0-9])$")
_WEB_LINK = re.compile(r"^https?://[a-z0-9.-]+\.[a-z]{2,}(?:[/?#][^\s]*)?$", re.IGNORECASE)
#: A Facebook page username or numeric id (``m.me/{page}``).
_PAGE_REF = re.compile(r"^[A-Za-z0-9.]{3,80}$")


def _invalid(field: str, reason: str, message: str, message_bn: str) -> ValidationError:
    return ValidationError(
        message, details={"field": field, "reason": reason}, message_bn=message_bn
    )


def slugify(text: str) -> str:
    ascii_text = (
        unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    )
    words = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    base = words[:60].rstrip("-") or "deal"
    return f"{base}-{secrets.token_hex(3)}"


def guess_category(*texts: str | None) -> str | None:
    """The listable category whose names or synonyms appear in the text."""
    taxonomy = get_taxonomy()
    folded = fold(" ".join(t for t in texts if t))
    best: tuple[int, str] | None = None
    for category in taxonomy.listable():
        score = sum(
            1
            for word in (category.name_en, category.name_bn, *category.synonyms)
            if fold(word) and fold(word) in folded
        )
        if score and (best is None or score > best[0]):
            best = (score, category.slug)
    return best[1] if best else None


def image_type(content: bytes) -> tuple[str, str] | None:
    """``(content type, extension)`` for a JPEG, PNG or WebP, else ``None``."""
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


def image_size(content: bytes) -> tuple[int, int] | None:
    """``(width, height)`` from the header of a JPEG, PNG or WebP, else ``None``."""

    def number(at: int, length: int, order: Literal["big", "little"]) -> int:
        part = content[at : at + length]
        if len(part) < length:
            raise ValueError("the header is cut off")
        return int.from_bytes(part, order)

    found = image_type(content)
    try:
        if found is None:
            return None
        if found[1] == "png":
            return number(16, 4, "big"), number(20, 4, "big")
        if found[1] == "webp":
            chunk = content[12:16]
            if chunk == b"VP8X":
                return number(24, 3, "little") + 1, number(27, 3, "little") + 1
            if chunk == b"VP8L":
                bits = number(21, 4, "little")
                return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
            return number(26, 2, "little") & 0x3FFF, number(28, 2, "little") & 0x3FFF
        at = 2
        while number(at, 1, "big") == 0xFF:
            marker = number(at + 1, 1, "big")
            if marker == 0xFF:  # padding
                at += 1
            elif 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                return number(at + 7, 2, "big"), number(at + 5, 2, "big")
            else:
                at += 2 + number(at + 2, 2, "big")
    except ValueError:
        pass
    return None


async def store_image(
    settings: Settings, prefix: str, content: bytes, *, within: tuple[int, int] | None = None
) -> str:
    """Check and store one market image (listing photo, shop logo or cover, creator
    photo, Today card); returns its object key, ``prefix`` + a random name. ``within``: the
    largest width and height. The apps make a photo smaller before they send it; the server
    has no image library and only checks."""
    if len(content) > MAX_IMAGE_BYTES:
        raise _invalid("image", "size", "The image is larger than 1 MB", "ছবিটি ১ MB-এর বেশি")
    found = image_type(content)
    if found is None:
        raise _invalid("image", "type", "Use a JPEG, PNG or WebP image", "JPEG, PNG বা WebP ছবি দিন")
    if within is not None:
        size = image_size(content)
        if size is None or 0 in size:
            raise _invalid("image", "type", "This photo cannot be read", "ছবিটি পড়া যাচ্ছে না")
        if size[0] > within[0] or size[1] > within[1]:
            raise _invalid(
                "image",
                "dimensions",
                f"The photo is larger than {within[0]} × {within[1]}",
                f"ছবিটি {within[0]} × {within[1]}-এর চেয়ে বড়",
            )
    if not settings.r2_configured:
        raise AppError(
            "Images cannot be stored right now", code=ErrorCode.AUDIO_STORAGE_NOT_CONFIGURED
        )
    from app.common.object_storage import ObjectStorage

    content_type, extension = found
    key = f"{prefix}{uuid.uuid4().hex}.{extension}"
    await ObjectStorage(settings).put(key, content, content_type)
    return key


class ListingService:
    def __init__(self, db: AsyncSession, settings: Settings, *, ai: MarketAi | None = None) -> None:
        self._db = db
        self._settings = settings
        self._ai = ai

    # ------------------------------------------------------------- settings ---

    async def settings_row(self, tenant_id: uuid.UUID) -> SellerMarketSettings:
        row = await self._db.scalar(
            sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id == tenant_id)
        )
        if row is None:
            row = SellerMarketSettings(
                tenant_id=tenant_id,
                default_terms={},
                default_destination=Destination.FORM,
                public_page_enabled=False,
                max_auto_invites_daily=self._settings.market_auto_invites_per_listing_daily,
            )
            self._db.add(row)
            await self._db.flush()
        return row

    async def join_network(self, tenant_id: uuid.UUID, version: str) -> SellerMarketSettings:
        if version != SELLER_TERMS_VERSION:
            raise _invalid(
                "version",
                "outdated",
                "Those are not the current marketplace terms",
                "এগুলো মার্কেটপ্লেসের বর্তমান শর্ত নয়",
            )
        row = await self.settings_row(tenant_id)
        row.terms_accepted_version = version
        row.terms_accepted_at = utc_now()
        await self._db.flush()
        return row

    async def update_settings(
        self, tenant_id: uuid.UUID, changes: dict[str, Any]
    ) -> SellerMarketSettings:
        row = await self.settings_row(tenant_id)
        if "public_slug" in changes:
            slug = (changes["public_slug"] or "").strip().lower() or None
            if slug is not None:
                if not _PUBLIC_SLUG.match(slug):
                    raise _invalid(
                        "public_slug",
                        "format",
                        "Use 3 to 50 lower-case letters, numbers and -",
                        "৩ থেকে ৫০টি ছোট হাতের অক্ষর, সংখ্যা ও - ব্যবহার করুন",
                    )
                from app.db.tenancy import allow_cross_tenant

                with allow_cross_tenant("seller public slug: unique across shops"):
                    taken = await self._db.scalar(
                        sa.select(SellerMarketSettings.tenant_id).where(
                            SellerMarketSettings.public_slug == slug
                        )
                    )
                if taken is not None and taken != tenant_id:
                    raise ConflictError(
                        "That address is taken",
                        details={"field": "public_slug", "reason": "taken"},
                        message_bn="এই ঠিকানাটি আগেই নেওয়া হয়েছে",
                    )
            row.public_slug = slug
        if "public_name" in changes:
            name = " ".join(str(changes["public_name"] or "").split()) or None
            if name is not None and len(name) > 120:
                raise _invalid("public_name", "length", "Too long", "অনেক লম্বা")
            row.public_name = name
        if changes.get("public_page_enabled") is not None:
            enabled = bool(changes["public_page_enabled"])
            if enabled and not row.public_slug:
                raise _invalid(
                    "public_slug",
                    "required",
                    "Choose your page address first",
                    "আগে পেজের ঠিকানা বেছে নিন",
                )
            row.public_page_enabled = enabled
        if changes.get("default_destination") is not None:
            destination = self._destination(str(changes["default_destination"]))
            if destination == Destination.WEBSITE:
                # The website link belongs to one listing, not to the shop's default.
                raise _invalid(
                    "default_destination",
                    "per_listing",
                    "Choose the website link on each deal",
                    "ওয়েবসাইটের লিংক প্রতিটি ডিলে আলাদা করে দিন",
                )
            row.default_destination = destination
        if "default_deal_mode" in changes:
            mode = changes["default_deal_mode"]
            if mode is not None and mode not in set(DealMode):
                raise _invalid("default_deal_mode", "unknown", "Unknown deal type", "অজানা ডিলের ধরন")
            row.default_deal_mode = mode
        if "default_max_creators" in changes:
            row.default_max_creators = self._max_creators(changes["default_max_creators"])
        if changes.get("default_terms") is not None:
            terms = self._parse_terms(changes["default_terms"])
            row.default_terms = terms.dump()
        if "whatsapp_number" in changes:
            # Where /go sends shoppers for a WhatsApp deal (WP-M2.3), encrypted.
            raw = (changes["whatsapp_number"] or "").strip()
            if not raw:
                row.whatsapp_number_enc = None
            else:
                from app.common.phone import try_normalize_bd_phone
                from app.core.security import CredentialVault

                number = try_normalize_bd_phone(raw)
                if number is None:
                    raise _invalid(
                        "whatsapp_number",
                        "format",
                        "Use a Bangladeshi mobile number",
                        "বাংলাদেশি মোবাইল নম্বর দিন",
                    )
                row.whatsapp_number_enc = CredentialVault(self._settings).encrypt(
                    number.national, context=f"market_whatsapp:{tenant_id}"
                )
        if "messenger_page_ref" in changes:
            page = (changes["messenger_page_ref"] or "").strip().removeprefix("@") or None
            if page is not None and not _PAGE_REF.match(page):
                raise _invalid(
                    "messenger_page_ref",
                    "format",
                    "Use the page's username, e.g. noorfashion",
                    "পেজের ইউজারনেম দিন, যেমন noorfashion",
                )
            row.messenger_page_ref = page
        self._profile_fields(row, changes)
        await self._db.flush()
        await enqueue(
            self._db,
            OutboxTopic.MARKET_PUBLIC_PROFILE_CHANGED,
            {"kind": "SELLER", "tenant_id": str(tenant_id)},
            tenant_id=tenant_id,
        )
        await self._resync_active(tenant_id)
        return row

    @staticmethod
    def _require_destination_url(listing: MarketListing) -> None:
        """B2: a WEBSITE deal needs the https page buyers order on."""
        if listing.destination == Destination.WEBSITE and not listing.destination_url:
            raise _invalid(
                "destination_url",
                "required",
                "Add the link to your website or Facebook post",
                "আপনার ওয়েবসাইট বা ফেসবুক পোস্টের লিংক দিন",
            )

    @staticmethod
    def _destination(value: str) -> str:
        if value not in set(Destination):
            raise _invalid("destination", "unknown", "Unknown destination", "অজানা গন্তব্য")
        return value

    @staticmethod
    def _max_creators(value: Any) -> int | None:
        if value is None:
            return None
        number = int(value)
        if not 1 <= number <= 10_000:
            raise _invalid("max_creators", "range", "Use 1 to 10000", "১ থেকে ১০০০০")
        return number

    def _parse_terms(self, raw: Any) -> TermsV1:
        try:
            return TermsV1.model_validate(raw)
        except Exception as exc:  # pydantic.ValidationError
            raise _invalid(
                "terms", "shape", "The deal terms are not valid", "ডিলের শর্ত সঠিক নয়"
            ) from exc

    # ------------------------------------------------------------- listings ---

    async def get(self, tenant_id: uuid.UUID, listing_id: uuid.UUID) -> MarketListing:
        row = await self._db.scalar(
            sa.select(MarketListing).where(
                MarketListing.id == listing_id, MarketListing.tenant_id == tenant_id
            )
        )
        if row is None:
            raise NotFoundError("Listing not found")
        return row

    async def listings(
        self, tenant_id: uuid.UUID, *, status: str | None = None
    ) -> list[MarketListing]:
        stmt = sa.select(MarketListing).where(MarketListing.tenant_id == tenant_id)
        if status:
            stmt = stmt.where(MarketListing.status == status)
        return list(
            (
                await self._db.scalars(stmt.order_by(MarketListing.created_at.desc()).limit(200))
            ).all()
        )

    async def terms(self, listing: MarketListing) -> TermsV1 | None:
        if listing.current_terms_version <= 0:
            return None
        row = await self._db.scalar(
            sa.select(MarketListingTerms).where(
                MarketListingTerms.listing_id == listing.id,
                MarketListingTerms.version == listing.current_terms_version,
            )
        )
        return TermsV1.model_validate(row.terms) if row is not None else None

    async def terms_of(self, listings: Sequence[MarketListing]) -> dict[uuid.UUID, TermsV1]:
        """The current terms of each listing, in one round trip."""
        ids = [row.id for row in listings if row.current_terms_version > 0]
        if not ids:
            return {}
        rows = await self._db.execute(
            sa.select(MarketListingTerms.listing_id, MarketListingTerms.terms)
            .join(
                MarketListing,
                sa.and_(
                    MarketListing.id == MarketListingTerms.listing_id,
                    MarketListing.current_terms_version == MarketListingTerms.version,
                ),
            )
            .where(MarketListingTerms.listing_id.in_(ids))
        )
        return {listing_id: TermsV1.model_validate(raw) for listing_id, raw in rows.all()}

    async def terms_history(self, listing: MarketListing) -> list[MarketListingTerms]:
        return list(
            (
                await self._db.scalars(
                    sa.select(MarketListingTerms)
                    .where(MarketListingTerms.listing_id == listing.id)
                    .order_by(MarketListingTerms.version)
                )
            ).all()
        )

    async def create_from_product(
        self,
        tenant_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        product_id: uuid.UUID,
        variant_ids: list[uuid.UUID] | None = None,
        category: str | None = None,
    ) -> MarketListing:
        product = await self._db.scalar(
            sa.select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id)
        )
        if product is None or not product.is_active:
            raise NotFoundError("Product not found")
        variants: list[ProductVariant] = []
        if variant_ids:
            variants = list(
                (
                    await self._db.scalars(
                        sa.select(ProductVariant).where(
                            ProductVariant.product_id == product.id,
                            ProductVariant.id.in_(variant_ids),
                            ProductVariant.is_active.is_(True),
                        )
                    )
                ).all()
            )
            if len(variants) != len(set(variant_ids)):
                raise _invalid(
                    "variant_ids",
                    "unknown",
                    "Pick variants of this product",
                    "এই পণ্যের ভ্যারিয়েন্ট বেছে নিন",
                )
        prices = [v.price_paisa for v in variants if v.price_paisa]
        price = min(prices) if prices else product.default_selling_price_paisa
        if price <= 0:
            raise _invalid(
                "product_id",
                "price",
                "Set the product's selling price first",
                "আগে পণ্যের বিক্রয়মূল্য দিন",
            )
        if category is not None and not get_taxonomy().is_listable(category):
            raise _invalid("category", "unknown", "Pick a category", "একটি ক্যাটাগরি বেছে নিন")
        chosen = category or guess_category(product.name, product.description) or ""
        settings_row = await self.settings_row(tenant_id)
        listing = MarketListing(
            tenant_id=tenant_id,
            product_id=product.id,
            variant_ids=[str(v.id) for v in variants],
            slug=slugify(product.name),
            title_en=product.name[:120],
            description_en=product.description,
            category=chosen,
            tags=[],
            display_price_paisa=price,
            images=[product.image_storage_key] if product.image_storage_key else [],
            # Q-1: the shop's "who approves applications" default, new listings only.
            deal_mode=settings_row.default_deal_mode or DealMode.OPEN,
            current_terms_version=0,
            status=ListingStatus.DRAFT,
            auto_approve={},
            destination=settings_row.default_destination,
            max_creators=settings_row.default_max_creators,
            moderation_state=ModerationState.NONE,
        )
        self._db.add(listing)
        await self._db.flush()
        # The shop's default deal, or 10%: a starting point the wizard edits.
        defaults = {"basis": "PERCENT", "rate_bps": 1000, **(settings_row.default_terms or {})}
        try:
            terms = TermsV1.model_validate(defaults)
        except Exception:
            terms = None
        if terms is not None and not check_bounds(
            terms, price_paisa=price, settings=self._settings
        ):
            await self._write_terms(listing, terms, user_id=user_id)
        return listing

    async def create_with_product(
        self,
        tenant_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        name: str,
        price_paisa: int,
        category: str,
        description_en: str | None = None,
        description_bn: str | None = None,
        name_bn: str | None = None,
        stock_tracking_enabled: bool = False,
        images: list[bytes] | None = None,
    ) -> MarketListing:
        """Listings B1: a new shop product, its photos and the listing, in one transaction.

        The product is a normal one (stock tracking off unless asked), so the
        Workstation sees it later. Nothing is stored when any part is refused:
        the request's session rolls back on the error.
        """
        from app.products.service import ProductService

        title = " ".join((name or "").split())
        if not 3 <= len(title) <= 120:
            raise _invalid("name", "length", "Write the product name", "পণ্যের নাম লিখুন")
        if price_paisa <= 0:
            raise _invalid("price_paisa", "price", "Set the selling price", "বিক্রয়মূল্য দিন")
        if not get_taxonomy().is_listable(category):
            raise _invalid("category", "unknown", "Pick a category", "একটি ক্যাটাগরি বেছে নিন")
        photos = list(images or [])
        if len(photos) > MAX_IMAGES:
            raise _invalid("images", "count", "Up to 6 photos", "সর্বোচ্চ ৬টি ছবি")
        kinds = []
        for content in photos:
            if len(content) > MAX_IMAGE_BYTES:
                raise _invalid(
                    "image", "size", "The image is larger than 1 MB", "ছবিটি ১ MB-এর বেশি"
                )
            kind = image_type(content)
            if kind is None:
                raise _invalid(
                    "image", "type", "Use a JPEG, PNG or WebP image", "JPEG, PNG বা WebP ছবি দিন"
                )
            kinds.append(kind)
        if photos and not self._settings.r2_configured:
            raise AppError(
                "Images cannot be stored right now",
                code=ErrorCode.AUDIO_STORAGE_NOT_CONFIGURED,
            )
        product = await ProductService(self._db).create(
            name=title,
            description=(description_en or "").strip() or None,
            default_selling_price_paisa=price_paisa,
            stock_tracking_enabled=stock_tracking_enabled,
        )
        listing = await self.create_from_product(
            tenant_id, user_id=user_id, product_id=product.id, category=category
        )
        if name_bn is not None or description_bn is not None:
            await self.update(
                tenant_id,
                listing.id,
                {
                    k: v
                    for k, v in (("title_bn", name_bn), ("description_bn", description_bn))
                    if v is not None
                },
            )
        if photos:
            from app.common.object_storage import ObjectStorage

            storage = ObjectStorage(self._settings)
            keys = []
            for content, (content_type, extension) in zip(photos, kinds, strict=True):
                key = f"market/{tenant_id}/{listing.id}/{uuid.uuid4().hex}.{extension}"
                await storage.put(key, content, content_type)
                keys.append(key)
            listing.images = keys
            product.image_storage_key = keys[0]
            await self._db.flush()
        return listing

    async def update(
        self, tenant_id: uuid.UUID, listing_id: uuid.UUID, changes: dict[str, Any]
    ) -> MarketListing:
        listing = await self.get(tenant_id, listing_id)
        if listing.status == ListingStatus.ENDED:
            raise ConflictError(
                "An ended listing cannot change", message_bn="শেষ হওয়া ডিল বদলানো যায় না"
            )
        was = listing.status
        content_changed = False
        for field, limit in (("title_en", 120), ("title_bn", 120)):
            if field in changes:
                value = " ".join(str(changes[field] or "").split()) or None
                if field == "title_en" and (value is None or len(value) < 3):
                    raise _invalid(field, "length", "Write a title", "শিরোনাম লিখুন")
                if value is not None and len(value) > limit:
                    raise _invalid(field, "length", "Too long", "অনেক লম্বা")
                content_changed |= value != getattr(listing, field)
                setattr(listing, field, value)
        for field in ("description_en", "description_bn"):
            if field in changes:
                value = (changes[field] or "").strip() or None
                if value is not None and len(value) > 4000:
                    raise _invalid(field, "length", "Too long", "অনেক লম্বা")
                content_changed |= value != getattr(listing, field)
                setattr(listing, field, value)
        if changes.get("category") is not None:
            if not get_taxonomy().is_listable(str(changes["category"])):
                raise _invalid("category", "unknown", "Pick a category", "একটি ক্যাটাগরি বেছে নিন")
            content_changed |= changes["category"] != listing.category
            listing.category = str(changes["category"])
        if changes.get("tags") is not None:
            tags = [" ".join(str(t).split())[:30] for t in changes["tags"] if str(t).strip()]
            listing.tags = list(dict.fromkeys(tags))[:10]
            content_changed = True
        if changes.get("deal_mode") is not None:
            if changes["deal_mode"] not in set(DealMode):
                raise _invalid("deal_mode", "unknown", "Unknown deal type", "অজানা ডিলের ধরন")
            listing.deal_mode = str(changes["deal_mode"])
        if changes.get("destination") is not None:
            listing.destination = self._destination(str(changes["destination"]))
        if "max_creators" in changes:
            listing.max_creators = self._max_creators(changes["max_creators"])
        if changes.get("auto_approve") is not None:
            # Listings B3: creator requirements (or the older auto-approve rule).
            listing.auto_approve = clean_requirements(changes["auto_approve"])
        if "destination_url" in changes:
            listing.destination_url = clean_destination_url(changes["destination_url"])
        if "brief" in changes:
            brief = clean_brief(changes["brief"])
            content_changed |= brief != listing.brief
            listing.brief = brief
        self._require_destination_url(listing)
        if changes.get("images") is not None:
            keep = [str(k) for k in changes["images"]]
            if not set(keep) <= set(listing.images or []):
                raise _invalid("images", "unknown", "Unknown image", "অজানা ছবি")
            if listing.video_key and not keep:
                raise video_invalid("photo_first")  # the first photo is the video's poster
            listing.images = keep[:MAX_IMAGES]
        if "ends_at" in changes:
            listing.ends_at = changes["ends_at"]
        await self._db.flush()
        if content_changed and listing.status == ListingStatus.ACTIVE:
            # New words on a live deal are checked again before the public sees them.
            await self._moderate(listing)
        await self._changed(listing, was=was)
        return listing

    async def plan_terms(
        self, tenant_id: uuid.UUID, listing_id: uuid.UUID, raw: Any
    ) -> tuple[MarketListing, TermsV1, TermsPlan, list[str]]:
        """The new terms, what they would do and what is wrong with them (QA-04).

        The seller's preview and :meth:`set_terms` both start here."""
        from app.market.contracts import ContractService

        listing = await self.get(tenant_id, listing_id)
        if listing.status == ListingStatus.ENDED:
            raise ConflictError(
                "An ended listing cannot change", message_bn="শেষ হওয়া ডিল বদলানো যায় না"
            )
        terms = self._parse_terms(raw)
        problems = check_bounds(
            terms, price_paisa=listing.display_price_paisa, settings=self._settings
        )
        plan = await ContractService(self._db, self._settings).plan_terms(
            listing, terms, current=await self.terms(listing)
        )
        return listing, terms, plan, problems

    async def set_terms(
        self, tenant_id: uuid.UUID, listing_id: uuid.UUID, raw: Any, *, user_id: uuid.UUID
    ) -> TermsPlan:
        from app.market.contracts import ContractService

        listing, terms, plan, problems = await self.plan_terms(tenant_id, listing_id, raw)
        if plan.same:
            # The contract the listing already has (QA-03): no new version, and
            # nothing for creators to accept or wait for.
            return plan
        if problems:
            raise ValidationError(
                "The deal terms are outside the marketplace limits",
                details={"field": "terms", "reason": problems[0], "problems": problems},
                message_bn="ডিলের শর্ত মার্কেটপ্লেসের সীমার বাইরে",
            )
        row = await self._write_terms(listing, terms, user_id=user_id)
        # Existing contracts follow (§3.3): at once when no worse for the
        # creator, else after their consent or the notice period.
        await ContractService(self._db, self._settings).propagate_terms(plan, row.version, terms)
        await self._changed(listing)
        return plan

    async def _write_terms(
        self, listing: MarketListing, terms: TermsV1, *, user_id: uuid.UUID | None
    ) -> MarketListingTerms:
        previous = await self.terms(listing)
        change = classify(previous, terms, price_paisa=listing.display_price_paisa)
        version = listing.current_terms_version + 1
        row = MarketListingTerms(
            tenant_id=listing.tenant_id,
            listing_id=listing.id,
            version=version,
            terms=terms.dump(),
            change=str(change if change is not TermsChange.NEW else TermsChange.NEUTRAL),
            created_by_user_id=user_id,
        )
        self._db.add(row)
        listing.current_terms_version = version
        await self._db.flush()
        return row

    # ------------------------------------------------------------ lifecycle ---

    async def publish(self, tenant_id: uuid.UUID, listing_id: uuid.UUID) -> MarketListing:
        listing = await self.get(tenant_id, listing_id)
        if listing.status not in {ListingStatus.DRAFT, ListingStatus.REJECTED}:
            raise ConflictError("Only a draft can be published", message_bn="শুধু খসড়া ডিল প্রকাশ করা যায়")
        settings_row = await self.settings_row(tenant_id)
        if settings_row.terms_accepted_version != SELLER_TERMS_VERSION:
            raise ConflictError(
                "Join ecomsbd Network first (accept the marketplace terms)",
                details={"reason": "seller_terms"},
                message_bn="আগে ecomsbd Network-এ যোগ দিন (মার্কেটপ্লেসের শর্ত মেনে নিন)",
            )
        if not get_taxonomy().get(listing.category):
            raise _invalid("category", "required", "Pick a category", "একটি ক্যাটাগরি বেছে নিন")
        self._require_destination_url(listing)
        terms = await self.terms(listing)
        if terms is None or check_bounds(
            terms, price_paisa=listing.display_price_paisa, settings=self._settings
        ):
            raise _invalid("terms", "required", "Set the deal terms first", "আগে ডিলের শর্ত দিন")
        await self._require_room(tenant_id, exclude=listing.id)
        await self._require_wallet(tenant_id)
        was = listing.status
        await self._moderate(listing)
        await self._changed(listing, was=was)
        return listing

    async def _require_wallet(self, tenant_id: uuid.UUID) -> None:
        """WP-M4.3: in ESCROW a listing needs ``MARKET_MIN_WALLET_TO_PUBLISH_PAISA``."""
        from app.market_ledger.escrow import EscrowService

        if await EscrowService(self._db, self._settings).publish_problem(tenant_id):
            raise ConflictError(
                "Add money to your creator wallet before publishing",
                details={
                    "reason": "wallet_low",
                    "min_wallet_paisa": self._settings.market_min_wallet_to_publish_paisa,
                },
                message_bn="ডিল প্রকাশের আগে ক্রিয়েটর ওয়ালেটে টাকা যোগ করুন",
            )

    async def _require_room(self, tenant_id: uuid.UUID, *, exclude: uuid.UUID) -> None:
        count = int(
            await self._db.scalar(
                sa.select(sa.func.count())
                .select_from(MarketListing)
                .where(
                    MarketListing.tenant_id == tenant_id,
                    MarketListing.id != exclude,
                    MarketListing.status.in_([ListingStatus.ACTIVE, ListingStatus.PENDING_REVIEW]),
                )
            )
            or 0
        )
        await EntitlementService(self._db, settings=self._settings).require_within_limit(
            tenant_id, Entitlement.MARKET_ACTIVE_LISTINGS, current_count=count
        )

    async def _moderate(self, listing: MarketListing) -> None:
        if listing.moderation_state == ModerationState.TAKEN_DOWN:
            # The rules let it through once already, so a person looks this time.
            result = ModerationResult(ModerationState.FLAGGED, TAKEN_DOWN)
        else:
            result = await moderate(listing, tenant_id=listing.tenant_id, ai=self._ai)
        listing.moderation_state = str(result.state)
        listing.moderation_reason = result.reason
        if result.state is ModerationState.PASSED:
            listing.status = ListingStatus.ACTIVE
            listing.published_at = listing.published_at or utc_now()
            listing.pause_reason = None
        else:
            listing.status = ListingStatus.PENDING_REVIEW
        await self._db.flush()

    async def pause(
        self, tenant_id: uuid.UUID, listing_id: uuid.UUID, *, reason: str | None
    ) -> MarketListing:
        listing = await self.get(tenant_id, listing_id)
        if listing.status != ListingStatus.ACTIVE:
            raise ConflictError("Only a live deal can be paused", message_bn="শুধু চালু ডিল থামানো যায়")
        listing.status = ListingStatus.PAUSED
        listing.pause_reason = (reason or "").strip()[:120] or None
        await self._db.flush()
        await self._changed(listing, was=ListingStatus.ACTIVE)
        return listing

    async def resume(self, tenant_id: uuid.UUID, listing_id: uuid.UUID) -> MarketListing:
        listing = await self.get(tenant_id, listing_id)
        if listing.status != ListingStatus.PAUSED:
            raise ConflictError(
                "Only a paused deal can resume", message_bn="শুধু থামানো ডিল আবার চালু করা যায়"
            )
        await self._require_room(tenant_id, exclude=listing.id)
        listing.status = ListingStatus.ACTIVE
        listing.pause_reason = None
        await self._db.flush()
        await self._changed(listing, was=ListingStatus.PAUSED)
        return listing

    async def end(self, tenant_id: uuid.UUID, listing_id: uuid.UUID) -> MarketListing:
        listing = await self.get(tenant_id, listing_id)
        if listing.status == ListingStatus.ENDED:
            return listing
        listing.status = ListingStatus.ENDED
        listing.ends_at = listing.ends_at or utc_now()
        await self._db.flush()
        from app.market.contracts import ContractService

        await ContractService(self._db, self._settings).end_for_listing(listing)
        await self._changed(listing)
        return listing

    # ---------------------------------------------------------- moderation ---

    async def decide(
        self, listing_id: uuid.UUID, *, approve: bool, reason: str | None
    ) -> MarketListing:
        """Admin queue decision (system session)."""
        listing = await self._db.get(MarketListing, listing_id)
        if listing is None:
            raise NotFoundError("Listing not found")
        if listing.status != ListingStatus.PENDING_REVIEW:
            raise ConflictError("This listing is not waiting for review")
        if approve:
            listing.moderation_state = ModerationState.APPROVED
            listing.moderation_reason = (reason or "").strip()[:300] or None
            listing.status = ListingStatus.ACTIVE
            listing.published_at = listing.published_at or utc_now()
        else:
            if not (reason or "").strip():
                raise _invalid("reason", "required", "Give the seller a reason", "বিক্রেতাকে কারণ জানান")
            # Taken down before: the next try waits for a person too.
            listing.moderation_state = (
                ModerationState.TAKEN_DOWN
                if listing.moderation_reason == TAKEN_DOWN
                else ModerationState.REJECTED
            )
            listing.moderation_reason = (reason or "").strip()[:300]
            listing.status = ListingStatus.REJECTED
        await self._db.flush()
        await self._changed(listing, was=ListingStatus.PENDING_REVIEW)
        return listing

    async def take_down(self, listing_id: uuid.UUID, *, reason: str) -> MarketListing:
        """Staff stop a deal the public sees or could see again (system session).

        It leaves the public pages at once and its links stop leading to it. The shop is
        told and reads the reason on its deals page; publishing it again waits for staff.
        Orders and commissions already made stay as they are.
        """
        listing = await self._db.scalar(
            sa.select(MarketListing).where(MarketListing.id == listing_id).with_for_update()
        )
        if listing is None:
            raise NotFoundError("Listing not found")
        if listing.status not in {ListingStatus.ACTIVE, ListingStatus.PAUSED}:
            raise ConflictError("Only a live or paused deal can be taken down")
        was = listing.status
        listing.status = ListingStatus.REJECTED
        listing.moderation_state = ModerationState.TAKEN_DOWN
        listing.moderation_reason = reason.strip()[:300]
        listing.pause_reason = None
        await self._db.flush()
        await sync_listing(self._db, listing.id)
        await self._changed(listing, event=TAKEN_DOWN, was=was)
        return listing

    # --------------------------------------------------------------- images ---

    @staticmethod
    def _profile_fields(row: SellerMarketSettings, changes: dict[str, Any]) -> None:
        """Network-first P5: the shop profile's text fields (trimmed; empty clears)."""
        limits = {
            "about_en": 1000,
            "about_bn": 1000,
            "shop_category": 60,
            "facebook_page": 200,
            "website": 200,
            "city": 80,
            # Q-1 "Paying creators": shown on every creator statement.
            "payout_note": 300,
        }
        for field, limit in limits.items():
            if field not in changes:
                continue
            raw = changes[field]
            text = (str(raw).strip() if raw is not None else "") or None
            if field not in ("about_en", "about_bn", "payout_note") and text is not None:
                text = " ".join(text.split())
            if text is not None and len(text) > limit:
                raise _invalid(field, "length", "Too long", "অনেক লম্বা")
            if text is not None and field in ("facebook_page", "website"):
                if not text.lower().startswith(("https://", "http://")):
                    text = f"https://{text}"
                if not _WEB_LINK.match(text) or (
                    field == "facebook_page"
                    and "facebook.com/" not in text.lower()
                    and "fb.com/" not in text.lower()
                ):
                    raise _invalid(
                        field,
                        "format",
                        "Use a full link, e.g. https://facebook.com/yourshop",
                        "পুরো লিংক দিন, যেমন https://facebook.com/yourshop",
                    )
            setattr(row, field, text)

    async def set_profile_image(
        self, tenant_id: uuid.UUID, kind: str, content: bytes
    ) -> SellerMarketSettings:
        """The shop's logo or cover, through the market image pipeline."""
        if kind not in ("logo", "cover"):
            raise _invalid("kind", "choice", "Choose logo or cover", "লোগো বা কভার বেছে নিন")
        key = await store_image(self._settings, f"market/{tenant_id}/profile/{kind}-", content)
        row = await self.settings_row(tenant_id)
        setattr(row, f"{kind}_key", key)
        await self._db.flush()
        return row

    async def add_image(
        self, tenant_id: uuid.UUID, listing_id: uuid.UUID, content: bytes
    ) -> MarketListing:
        listing = await self.get(tenant_id, listing_id)
        if len(listing.images or []) >= MAX_IMAGES:
            raise ConflictError(
                "A listing has up to 6 images",
                details={"field": "image", "reason": "count"},
                message_bn="একটি ডিলে সর্বোচ্চ ৬টি ছবি",
            )
        key = await store_image(self._settings, f"market/{tenant_id}/{listing.id}/", content)
        listing.images = [*(listing.images or []), key]
        await self._db.flush()
        await self._changed(listing)
        return listing

    # ---------------------------------------------------------------- video ---

    async def _for_video(self, tenant_id: uuid.UUID, listing_id: uuid.UUID) -> MarketListing:
        listing = await self.get(tenant_id, listing_id)
        if listing.status == ListingStatus.ENDED:
            raise ConflictError(
                "An ended listing cannot change", message_bn="শেষ হওয়া ডিল বদলানো যায় না"
            )
        if not self._settings.r2_configured:
            raise AppError(
                "Videos cannot be stored right now", code=ErrorCode.AUDIO_STORAGE_NOT_CONFIGURED
            )
        return listing

    async def start_video(
        self, tenant_id: uuid.UUID, listing_id: uuid.UUID, *, size: int, content_type: str
    ) -> dict[str, Any]:
        """A link the browser PUTs one video to; nothing is attached yet."""
        from app.common.object_storage import ObjectStorage

        listing = await self._for_video(tenant_id, listing_id)
        if not listing.images:
            raise video_invalid("photo_first")
        if content_type != VIDEO_TYPE:
            raise video_invalid("type")
        check_size(size)
        upload_id = uuid.uuid4()
        return {
            "upload_id": upload_id,
            "url": await ObjectStorage(self._settings).presigned_put_url(
                upload_key(tenant_id, listing.id, upload_id),
                content_type=VIDEO_TYPE,
                size=size,
                expires_seconds=UPLOAD_LINK_SECONDS,
            ),
            "headers": {"Content-Type": VIDEO_TYPE},
        }

    async def confirm_video(
        self, tenant_id: uuid.UUID, listing_id: uuid.UUID, upload_id: uuid.UUID
    ) -> MarketListing:
        """Check the uploaded file and make it the listing's video."""
        from app.common.object_storage import ObjectStorage

        listing = await self._for_video(tenant_id, listing_id)
        source = upload_key(tenant_id, listing.id, upload_id)
        key = video_key(tenant_id, listing.id, upload_id)
        if listing.video_key == key:
            return listing  # the answer to the first try was lost
        if not listing.images:
            raise video_invalid("photo_first")
        storage = ObjectStorage(self._settings)
        found = await storage.head(source)
        if found is None:
            raise video_invalid("missing")
        size, etag = found
        check_size(size)

        async def read(start: int, length: int) -> bytes:
            return await storage.get_range(source, start, length, etag=etag)

        seconds = await mp4_seconds(read, size)
        await storage.copy(source, key, etag=etag, content_type=VIDEO_TYPE)
        old = listing.video_key
        listing.video_key, listing.video_seconds = key, max(1, round(seconds))
        await self._db.flush()
        await self._changed(listing, drop=[source, *([old] if old else [])])
        return listing

    async def remove_video(self, tenant_id: uuid.UUID, listing_id: uuid.UUID) -> MarketListing:
        listing = await self.get(tenant_id, listing_id)
        if old := listing.video_key:
            listing.video_key = listing.video_seconds = None
            await self._db.flush()
            await self._changed(listing, drop=[old])
        return listing

    # -------------------------------------------------------------- helpers ---

    async def _changed(
        self,
        listing: MarketListing,
        *,
        event: str | None = None,
        was: str | None = None,
        drop: Sequence[str] = (),
    ) -> None:
        """``was``: the status before, where the change may stop or restart the deal.
        ``drop``: files the listing no longer uses, deleted once the change is saved."""
        await enqueue(
            self._db,
            OutboxTopic.MARKET_LISTING_CHANGED,
            {"listing_id": str(listing.id)}
            | ({"event": event} if event else {})
            | ({"drop": list(drop)} if drop else {}),
            tenant_id=listing.tenant_id,
        )
        if was is not None:
            from app.market.contracts import ContractService

            await ContractService(self._db, self._settings).listing_moved(listing, was)

    async def _resync_active(self, tenant_id: uuid.UUID) -> None:
        """The seller's name or slug is on every public listing of the shop."""
        ids = (
            await self._db.scalars(
                sa.select(MarketListing.id).where(
                    MarketListing.tenant_id == tenant_id,
                    MarketListing.status == ListingStatus.ACTIVE,
                )
            )
        ).all()
        for listing_id in ids:
            await enqueue(
                self._db,
                OutboxTopic.MARKET_LISTING_CHANGED,
                {"listing_id": str(listing_id)},
                tenant_id=tenant_id,
            )
