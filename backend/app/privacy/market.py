"""The marketplace part of account deletion (V5 WP-M7.2).

Runs inside :meth:`app.privacy.service.PrivacyService.execute`, after the grace
period, on the same system session, for either kind of workspace.

**Stopped:** every open contract the workspace is a party to ends
(``ACCOUNT_DELETED``, actor SYSTEM): its links and promo code stop counting new
clicks and orders, the other party is told through the usual contract event.
A seller's live listings end and leave the public network.

**Anonymised or erased** (they identify a person): a creator's handle, name,
bio, photo, districts, payout number and channel links; the public storefront
and handle redirects; follows; Today cards with their photos, the link to a
creator's intro video, and reports the workspace made; the creator's discovery
behaviour (samples, interactions, interest and profile vectors). A seller's
public page, WhatsApp number and Messenger page. The text of market messages and
reviews the workspace wrote.

**Retained** (records of money, invariants 2–5): attributions, commissions and
their transitions, the market ledger, statements, fee invoices, disputes and
the stars of reviews. After this they still balance and point at a workspace
named "Deleted …", not at a person.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.tenancy import allow_cross_tenant

__all__ = ["ANONYMISED", "RETAINED", "close_marketplace"]

ANONYMISED = (
    "Creator profile: handle, name, bio, photo, audience, payout number, channel links",
    "Public storefront, seller page and deal pages",
    "Text of marketplace messages and reviews you wrote",
    "What you browsed and saved in the deal feed",
    "Today cards with their photos, the link to a creator's intro video, and what you reported",
)
RETAINED = (
    "Commissions, statements and the marketplace ledger (records of money owed and paid)",
    "Disputes and review star ratings",
)
DELETED_REASON = "ACCOUNT_DELETED"


def _count(result: object) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


async def close_marketplace(
    db: AsyncSession, settings: Settings, tenant_id: uuid.UUID
) -> dict[str, int | str]:
    from app.creator_profiles.intro import close as close_intro
    from app.creators.models import (
        CreatorChannel,
        CreatorProfile,
        MarketFollow,
        MarketHandleRedirect,
    )
    from app.discovery.models import (
        DiscoveryEmbedding,
        DiscoveryInteraction,
        DiscoverySample,
        EmbeddingEntity,
    )
    from app.market.contracts import ContractService
    from app.market.deal_models import ContractStatus, MarketContract, MarketMessage, Party
    from app.market.listings import ListingService
    from app.market.models import ListingStatus, MarketListing, SellerMarketSettings
    from app.market.projections import sync_creator, sync_seller
    from app.market.today_models import MarketTodayCard, MarketTodayReport
    from app.market.video import delete_files
    from app.reviews.models import MarketReview

    steps: dict[str, int | str] = {}
    with allow_cross_tenant("account deletion: the workspace's marketplace rows"):
        # 1. Stop: open contracts on either side, then a seller's live listings.
        contracts = ContractService(db, settings)
        open_ids = (
            await db.scalars(
                sa.select(MarketContract.id).where(
                    sa.or_(
                        MarketContract.seller_tenant_id == tenant_id,
                        MarketContract.creator_tenant_id == tenant_id,
                    ),
                    MarketContract.status.in_((ContractStatus.ACTIVE, ContractStatus.PAUSED)),
                )
            )
        ).all()
        for contract_id in open_ids:
            await contracts.end(contract_id, side=Party.SYSTEM, reason=DELETED_REASON)
        steps["contracts_ended"] = len(open_ids)

        listings = ListingService(db, settings)
        live = (
            await db.scalars(
                sa.select(MarketListing.id).where(
                    MarketListing.tenant_id == tenant_id,
                    MarketListing.status != ListingStatus.ENDED,
                )
            )
        ).all()
        for listing_id in live:
            await listings.end(tenant_id, listing_id)
        steps["listings_ended"] = len(live)

        # 2. Creator profile and its public face.
        profile = await db.scalar(
            sa.select(CreatorProfile).where(CreatorProfile.tenant_id == tenant_id)
        )
        if profile is not None:
            profile.handle = None
            profile.display_name = f"Deleted creator {str(tenant_id)[:8]}"
            profile.bio_en = None
            profile.bio_bn = None
            profile.avatar_key = None
            profile.audience_districts = []
            profile.storefront_enabled = False
            profile.leaderboard_opt_in = False
            profile.receive_method_enc = None
            profile.receive_method_kind = None
            profile.receive_method_masked = None
            profile.receive_method_changed_at = None
            await db.flush()
            await sync_creator(db, tenant_id)
        steps["creator_profile_anonymised"] = int(profile is not None)
        steps["channels_deleted"] = _count(
            await db.execute(sa.delete(CreatorChannel).where(CreatorChannel.tenant_id == tenant_id))
        )
        await db.execute(
            sa.delete(MarketHandleRedirect).where(MarketHandleRedirect.tenant_id == tenant_id)
        )
        # Today cards with their photos and what others reported about them, and what this
        # workspace reported (a82001). How often a card was reported stays on that card.
        cards = (
            await db.execute(
                sa.select(MarketTodayCard.id, MarketTodayCard.image_key).where(
                    MarketTodayCard.tenant_id == tenant_id
                )
            )
        ).all()
        await delete_files(settings, [key for _id, key in cards])
        await db.execute(
            sa.delete(MarketTodayReport).where(
                sa.or_(
                    MarketTodayReport.tenant_id == tenant_id,
                    MarketTodayReport.card_id.in_([card_id for card_id, _key in cards]),
                )
            )
        )
        steps["today_cards_deleted"] = _count(
            await db.execute(
                sa.delete(MarketTodayCard).where(MarketTodayCard.tenant_id == tenant_id)
            )
        )
        steps["intro_videos_deleted"] = await close_intro(db, settings, tenant_id)
        steps["follows_deleted"] = _count(
            await db.execute(sa.delete(MarketFollow).where(MarketFollow.tenant_id == tenant_id))
        )

        # 3. Seller's public page and contact routes.
        seller = await db.scalar(
            sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id == tenant_id)
        )
        if seller is not None:
            seller.public_page_enabled = False
            seller.public_name = None
            seller.whatsapp_number_enc = None
            seller.messenger_page_ref = None
            await db.flush()
            await sync_seller(db, tenant_id)
        steps["seller_page_removed"] = int(seller is not None)

        # 4. Words the workspace wrote to the other side.
        steps["messages_erased"] = _count(
            await db.execute(
                sa.update(MarketMessage)
                .where(MarketMessage.sender_tenant_id == tenant_id, MarketMessage.body.is_not(None))
                .values(body=None, attachments=[])
            )
        )
        reviews = (
            await db.scalars(
                sa.select(MarketReview).where(
                    sa.or_(
                        sa.and_(
                            MarketReview.seller_tenant_id == tenant_id,
                            MarketReview.author_side == str(Party.SELLER),
                        ),
                        sa.and_(
                            MarketReview.creator_tenant_id == tenant_id,
                            MarketReview.author_side == str(Party.CREATOR),
                        ),
                    ),
                    MarketReview.text.is_not(None),
                )
            )
        ).all()
        for review in reviews:
            review.text = None
        steps["review_text_erased"] = len(reviews)
        # What it answered to the reviews it received, and what it told staff about them.
        received = (
            await db.scalars(
                sa.select(MarketReview).where(
                    sa.or_(
                        sa.and_(
                            MarketReview.seller_tenant_id == tenant_id,
                            MarketReview.author_side == str(Party.CREATOR),
                        ),
                        sa.and_(
                            MarketReview.creator_tenant_id == tenant_id,
                            MarketReview.author_side == str(Party.SELLER),
                        ),
                    ),
                    sa.or_(
                        MarketReview.reply_text.is_not(None), MarketReview.report_note.is_not(None)
                    ),
                )
            )
        ).all()
        for review in received:
            review.reply_text = review.report_note = None
        steps["review_replies_erased"] = len(received)

        # 5. Behaviour in the deal feed (pseudonymous, still the person's).
        entity_ids = [str(tenant_id)] + ([str(profile.id)] if profile is not None else [])
        deleted = 0
        for statement in (
            sa.delete(DiscoverySample).where(DiscoverySample.viewer_tenant_id == tenant_id),
            sa.delete(DiscoveryInteraction).where(DiscoveryInteraction.tenant_id == tenant_id),
            sa.delete(DiscoveryEmbedding).where(
                DiscoveryEmbedding.entity_type.in_(
                    (
                        str(EmbeddingEntity.CREATOR_PROFILE),
                        str(EmbeddingEntity.CREATOR_INTEREST),
                    )
                ),
                DiscoveryEmbedding.entity_id.in_(entity_ids),
            ),
        ):
            deleted += _count(await db.execute(statement))
        steps["discovery_rows_deleted"] = deleted
    await db.flush()
    steps["market_records_retained"] = "commissions, ledger, statements, disputes, ratings"
    return steps
