"""Public projections (WP-M1.4, locked decision M3).

The public network reads only ``market_public_*``. These functions write them
under a system session from the private rows, copying an explicit whitelist of
fields: nothing else can leak because nothing else is copied (and the tables
have no column for it). An outbox handler calls them on every change
(``market.listing.changed``, ``market.public_profile.changed``); the nightly
``market_projection_sync`` job rebuilds everything in chunks.

Counts appear only as bands and only from k = 5 (§1.2 invariant 1).
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.estimate import per_delivered_paisa
from app.core.logging import get_logger
from app.creators.models import CreatorChannel, CreatorProfile
from app.market.models import (
    ListingStatus,
    MarketListing,
    MarketListingTerms,
    MarketPublicCreator,
    MarketPublicListing,
    MarketPublicSeller,
    SellerMarketSettings,
)
from app.market.taxonomy import fold, get_taxonomy
from app.market.terms import TermsV1
from app.tenants.models import Tenant, TenantKind, TenantStatus

__all__ = [
    "CHUNK",
    "K_MIN",
    "band",
    "rebuild_all",
    "sync_creator",
    "sync_listing",
    "sync_seller",
]

log = get_logger(__name__)

#: Smallest count a public page may show (§1.2 invariant 1).
K_MIN = 5
#: Rows per chunk in the nightly rebuild (§1.7).
CHUNK = 500


def band(count: int | None) -> str | None:
    """``"5+"`` … ``"100+"``; ``None`` below k = 5."""
    if count is None or count < K_MIN:
        return None
    for floor in (100, 50, 25, 10):
        if count >= floor:
            return f"{floor}+"
    return f"{K_MIN}+"


async def _blocked(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    """Staff blocked this workspace: nothing of it is public (``app.admin.blocking``)."""
    status = await db.scalar(sa.select(Tenant.status).where(Tenant.id == tenant_id))
    return status == TenantStatus.SUSPENDED


async def _seller_face(db: AsyncSession, tenant_id: uuid.UUID) -> tuple[str, str | None]:
    settings = await db.scalar(
        sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id == tenant_id)
    )
    tenant_name = await db.scalar(sa.select(Tenant.name).where(Tenant.id == tenant_id))
    name = (settings.public_name if settings else None) or tenant_name or "ecomsbd seller"
    slug = settings.public_slug if settings and settings.public_page_enabled else None
    return name, slug


async def _trust(db: AsyncSession, entity_type: str, tenant_id: uuid.UUID) -> dict[str, Any]:
    """The nightly trust numbers (WP-M6.1) for a CREATOR or SELLER, from
    ``discovery_entity_stats``; empty until the first nightly run."""
    from app.discovery.models import DiscoveryEntityStats

    params = await db.scalar(
        sa.select(DiscoveryEntityStats.params).where(
            DiscoveryEntityStats.entity_type == entity_type,
            DiscoveryEntityStats.entity_id == str(tenant_id),
        )
    )
    return dict(params or {})


def _public_rating(trust: dict[str, Any], key: str = "rating") -> str | None:
    """A rating (or, with ``rating_avg``, the plain average) appears on public pages only
    from k = 5 reviews."""
    from app.reviews.trust import PUBLIC_MIN_REVIEWS

    if int(trust.get("reviews") or 0) < PUBLIC_MIN_REVIEWS:
        return None
    rating = trust.get(key)
    return str(rating) if rating else None


def _badges(trust: dict[str, Any]) -> list[str]:
    from app.reviews.trust import BADGES

    return [b for b in trust.get("badges") or [] if b in BADGES]


async def _active_contracts(db: AsyncSession, listing_id: uuid.UUID) -> int:
    from app.market.deal_models import ContractStatus, MarketContract

    return int(
        await db.scalar(
            sa.select(sa.func.count())
            .select_from(MarketContract)
            .where(
                MarketContract.listing_id == listing_id,
                MarketContract.status == ContractStatus.ACTIVE,
            )
        )
        or 0
    )


#: Products on one storefront (§5.2 ``/@handle``).
STOREFRONT_ITEMS = 24


async def _storefront(db: AsyncSession, creator_tenant_id: uuid.UUID) -> list[dict[str, str]]:
    """``[{slug, code}]``: the creator's live deals and the link each Order button uses."""
    from app.market.deal_models import ContractStatus, MarketContract, MarketTrackingLink

    rows = (
        await db.execute(
            sa.select(MarketListing.slug, MarketContract.id)
            .join(MarketListing, MarketListing.id == MarketContract.listing_id)
            .where(
                MarketContract.creator_tenant_id == creator_tenant_id,
                MarketContract.status == ContractStatus.ACTIVE,
                MarketListing.status == ListingStatus.ACTIVE,
            )
            .order_by(MarketContract.started_at.desc())
            .limit(STOREFRONT_ITEMS)
        )
    ).all()
    items: list[dict[str, str]] = []
    for slug, contract_id in rows:
        code = await db.scalar(
            sa.select(MarketTrackingLink.code)
            .where(
                MarketTrackingLink.contract_id == contract_id,
                MarketTrackingLink.disabled_at.is_(None),
            )
            .order_by(MarketTrackingLink.created_at)
            .limit(1)
        )
        if code:
            items.append({"slug": slug, "code": code})
    return items


async def sync_listing(db: AsyncSession, listing_id: uuid.UUID) -> bool:
    """Write or remove one listing's projection. Returns whether it is public."""
    listing = await db.get(MarketListing, listing_id)
    public = await db.get(MarketPublicListing, listing_id)
    if (
        listing is None
        or listing.status != ListingStatus.ACTIVE
        or await _blocked(db, listing.tenant_id)
    ):
        if public is not None:
            await db.delete(public)
            await db.flush()
        return False
    terms_row = await db.scalar(
        sa.select(MarketListingTerms).where(
            MarketListingTerms.listing_id == listing.id,
            MarketListingTerms.version == listing.current_terms_version,
        )
    )
    terms = TermsV1.model_validate(terms_row.terms) if terms_row is not None else None
    # As the delivered order will pay it: the buyer's discount off first, then
    # the rate, then the cap (QA-02).
    per_delivered = per_delivered_paisa(terms, listing.display_price_paisa) if terms else 0
    seller_name, seller_slug = await _seller_face(db, listing.tenant_id)
    category = get_taxonomy().get(listing.category)
    values: dict[str, Any] = {
        "slug": listing.slug,
        "seller_slug": seller_slug,
        "seller_name": seller_name,
        "title_en": listing.title_en,
        "title_bn": listing.title_bn,
        "description_en": listing.description_en,
        "description_bn": listing.description_bn,
        "category": listing.category,
        "tags": list(listing.tags or []),
        "display_price_paisa": listing.display_price_paisa,
        "commission_display": {
            "basis": terms.basis if terms else None,
            "rate_bps": terms.rate_bps if terms else None,
            "fixed_paisa_per_unit": terms.fixed_paisa_per_unit if terms else None,
            "per_delivered_paisa": per_delivered,
            "customer_discount_bps": terms.customer_discount_bps if terms else 0,
            "cap_paisa_per_order": terms.cap_paisa_per_order if terms else None,
            "attribution_window_days": terms.attribution_window_days if terms else None,
            "samples_allowed": terms.samples_allowed if terms else False,
            "min_level": terms.eligibility.min_level if terms else 1,
        },
        "per_delivered_paisa": per_delivered,
        "images": list(listing.images or []),
        "video_key": listing.video_key,
        "video_seconds": listing.video_seconds,
        # The seller's badges (WP-M6.1), from the nightly trust numbers.
        "badges": _badges(await _trust(db, "SELLER", listing.tenant_id)),
        # Creators promoting the deal now (ACTIVE contracts), shown from k = 5.
        "creators_earning_band": band(await _active_contracts(db, listing.id)),
        "deal_mode": listing.deal_mode,
        "search_text": " ".join(
            part
            for part in (
                fold(listing.title_en),
                fold(listing.title_bn),
                fold(" ".join(listing.tags or [])),
                get_taxonomy().search_words(listing.category) if category else "",
            )
            if part
        ),
        "published_at": listing.published_at,
        # L10 "New shops": the shop's first deal, ended ones included.
        "shop_first_published_at": await db.scalar(
            sa.select(sa.func.min(MarketListing.published_at)).where(
                MarketListing.tenant_id == listing.tenant_id
            )
        ),
    }
    if public is None:
        db.add(MarketPublicListing(id=listing.id, **values))
    else:
        for key, value in values.items():
            setattr(public, key, value)
    await db.flush()
    return True


async def sync_creator(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    profile = await db.scalar(
        sa.select(CreatorProfile).where(CreatorProfile.tenant_id == tenant_id)
    )
    public = await db.get(MarketPublicCreator, profile.id) if profile is not None else None
    # WP "Two personas": a creator support has not approved is never public.
    status = await db.scalar(
        sa.select(Tenant.network_status).where(
            Tenant.id == tenant_id, Tenant.status != str(TenantStatus.SUSPENDED)
        )
    )
    visible = (
        profile is not None
        and profile.handle is not None
        and profile.onboarding_completed_at is not None
        and profile.storefront_enabled
        and status == "APPROVED"
    )
    if not visible:
        if public is not None:
            await db.delete(public)
            await db.flush()
        return False
    assert profile is not None and profile.handle is not None  # noqa: S101
    channels = (
        await db.scalars(
            sa.select(CreatorChannel)
            .where(CreatorChannel.tenant_id == tenant_id)
            .order_by(CreatorChannel.created_at)
        )
    ).all()
    # A handle another storefront still holds (a stale row) gives way first.
    await db.execute(
        sa.delete(MarketPublicCreator).where(
            MarketPublicCreator.handle == profile.handle, MarketPublicCreator.id != profile.id
        )
    )
    trust = await _trust(db, "CREATOR", tenant_id)
    values: dict[str, Any] = {
        "handle": profile.handle,
        "display_name": profile.display_name,
        "bio_en": profile.bio_en,
        "bio_bn": profile.bio_bn,
        "avatar_key": profile.avatar_key,
        "niches": list(profile.niches or []),
        # Links only: a follower count is a claim until support verifies it.
        "links": [{"platform": c.platform, "url": c.url} for c in channels],
        "level": profile.level,
        # WP-M6.1: delivered orders as a band (k = 5); the rating from 5 reviews.
        "delivered_band": band(int(trust.get("delivered_all") or 0)),
        "rating": _public_rating(trust),
        "rating_avg": _public_rating(trust, "rating_avg"),
        "storefront_items": await _storefront(db, tenant_id),
    }
    # V6 (§3.1): the channel profile. Written whether hiring is on or not (Marketplace V2,
    # D3: a signed-in shop sees prices and channels either way); every public reader asks
    # ``creator_profiles.public.hires_on`` before it shows any of it.
    from app.creator_profiles.public import channel_projection

    values.update(await channel_projection(db, profile))
    from app.creator_profiles.proof import measured
    from app.hires.reviews import jobs_done

    jobs, late = await jobs_done(db, tenant_id)
    values["proof"] = measured(
        delivered=int(trust.get("delivered_all") or 0),
        failed=int(trust.get("failed_all") or 0),
        jobs=jobs,
        late=late,
    )
    from app.creator_profiles.intro import intro_projection

    values.update(await intro_projection(db, tenant_id))
    if public is None:
        db.add(MarketPublicCreator(id=profile.id, **values))
    else:
        for key, value in values.items():
            setattr(public, key, value)
    await db.flush()
    return True


async def sync_seller(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    settings = await db.scalar(
        sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id == tenant_id)
    )
    public = await db.get(MarketPublicSeller, settings.id) if settings is not None else None
    if (
        settings is None
        or not settings.public_page_enabled
        or not settings.public_slug
        or await _blocked(db, tenant_id)
    ):
        if public is not None:
            await db.delete(public)
            await db.flush()
        return False
    name, slug = await _seller_face(db, tenant_id)
    assert slug is not None  # noqa: S101
    await db.execute(
        sa.delete(MarketPublicSeller).where(
            MarketPublicSeller.slug == slug, MarketPublicSeller.id != settings.id
        )
    )
    trust = await _trust(db, "SELLER", tenant_id)
    values: dict[str, Any] = {
        "slug": slug,
        "name": name,
        # WP-M6.1: badges and the delivered-rate band (k = 5 parcels).
        "badges": _badges(trust),
        "delivered_band": trust.get("delivered_rate_band"),
    }
    if public is None:
        db.add(MarketPublicSeller(id=settings.id, **values))
    else:
        for key, value in values.items():
            setattr(public, key, value)
    await db.flush()
    return True


async def _chunks(db: AsyncSession, stmt: Any) -> list[list[uuid.UUID]]:
    ids = list((await db.scalars(stmt)).all())
    return [ids[i : i + CHUNK] for i in range(0, len(ids), CHUNK)]


async def rebuild_all(db: AsyncSession) -> dict[str, int]:
    """Nightly: every projection from its source, stale rows removed."""
    counts = {"listings": 0, "creators": 0, "sellers": 0, "removed": 0}
    listing_ids = set(
        (
            await db.scalars(
                sa.select(MarketListing.id).where(MarketListing.status == ListingStatus.ACTIVE)
            )
        ).all()
    )
    for chunk in await _chunks(
        db, sa.select(MarketListing.id).where(MarketListing.status == ListingStatus.ACTIVE)
    ):
        for listing_id in chunk:
            counts["listings"] += int(await sync_listing(db, listing_id))
        await db.commit()
    stale = (
        await db.scalars(
            sa.select(MarketPublicListing.id).where(MarketPublicListing.id.not_in(listing_ids))
            if listing_ids
            else sa.select(MarketPublicListing.id)
        )
    ).all()
    for listing_id in stale:
        await sync_listing(db, listing_id)
        counts["removed"] += 1
    creator_tenants = (
        await db.scalars(
            sa.select(CreatorProfile.tenant_id)
            .join(Tenant, Tenant.id == CreatorProfile.tenant_id)
            .where(Tenant.kind == str(TenantKind.CREATOR))
        )
    ).all()
    for tenant_id in creator_tenants:
        counts["creators"] += int(await sync_creator(db, tenant_id))
    seller_tenants = (await db.scalars(sa.select(SellerMarketSettings.tenant_id))).all()
    for tenant_id in seller_tenants:
        counts["sellers"] += int(await sync_seller(db, tenant_id))
    await db.commit()
    return counts
