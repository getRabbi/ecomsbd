"""Overlay kits for a hire or a V5 deal (V6 WP-H3.2, spec §5, §2.10.2).

A kit holds what every overlay shows: the product's title and price, its photo,
the hire's (or deal's) own promo code and the QR for ``ecomsbd.com/go/{code}``,
so orders and clicks from an overlay count for that hire. Either party of a hire
may make or change it once the hire has its code (money secured); a creator makes
one for its own live deal. The QR is encoded here (``qr.py``); the PNGs are drawn
on the device.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.db.tenancy import allow_cross_tenant
from app.hires.models import Hire
from app.market.deal_models import (
    ContractStatus,
    MarketContract,
    MarketPromoCode,
    MarketTrackingLink,
    Party,
)
from app.market.masking import mask_contacts
from app.market.models import MarketListing
from app.market.taxonomy import get_taxonomy
from app.overlay_studio.models import OverlayAsset
from app.overlay_studio.qr import encode
from app.overlay_studio.templates import SIZES, get_templates
from app.products.models import Product

__all__ = ["GO_BASE", "OverlayService", "kit_view"]

#: Short links live on the public network host (V5 M12).
GO_BASE = "https://ecomsbd.com/go/"


def _no_code() -> ConflictError:
    return ConflictError(
        "The link and code come when the money is secured",
        details={"reason": "no_code_yet"},
        message_bn="টাকা নিশ্চিত হলে লিংক ও কোড আসবে",
    )


def _clean(text: str | None, field: str, limit: int) -> str | None:
    if text is None or not text.strip():
        return None
    clean = mask_contacts(" ".join(text.split())).text[:limit]
    hits = get_taxonomy().prohibited_hits(clean)
    if hits:
        raise ValidationError(
            "ecomsbd does not allow paid posts about this",
            details={"field": field, "reason": "prohibited", "words": hits[:5]},
            message_bn="এই বিষয়ে পেইড পোস্ট করা যায় না",
        )
    return clean


class OverlayService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get(self, asset_id: uuid.UUID) -> OverlayAsset:
        """Party-scoped: only the seller and the creator of its hire or deal."""
        row = await self.db.get(OverlayAsset, asset_id)
        if row is None:
            raise NotFoundError()
        return row

    async def _product(
        self, listing_id: uuid.UUID | None, product_id: uuid.UUID | None
    ) -> tuple[str | None, int | None, str | None]:
        """Title, price and photo of the listing (else the product) the work is for."""
        with allow_cross_tenant("overlay: the seller's product the creator promotes"):
            if listing_id is not None:
                listing = await self.db.get(MarketListing, listing_id)
                if listing is not None:
                    photo = next((k for k in listing.images or [] if k.startswith("market/")), None)
                    return (
                        listing.title_bn or listing.title_en,
                        listing.display_price_paisa,
                        photo,
                    )
            if product_id is not None:
                product = await self.db.get(Product, product_id)
                if product is not None:
                    return (
                        product.name,
                        product.default_selling_price_paisa or None,
                        product.image_storage_key,
                    )
        return None, None, None

    async def for_hire(
        self, hire_id: uuid.UUID, side: Party, *, title: str | None, message: str | None
    ) -> OverlayAsset:
        hire = await self.db.get(Hire, hire_id)
        if hire is None:
            raise NotFoundError("Hire not found")
        if hire.link_id is None:
            raise _no_code()
        link = await self.db.get(MarketTrackingLink, hire.link_id)
        promo = await self.db.get(MarketPromoCode, hire.promo_id) if hire.promo_id else None
        if link is None or link.disabled_at is not None:
            raise _no_code()
        name, price, photo = await self._product(hire.listing_id, hire.product_id)
        row = await self.db.scalar(sa.select(OverlayAsset).where(OverlayAsset.hire_id == hire.id))
        changed = row is not None
        if row is None:
            row = OverlayAsset(
                seller_tenant_id=hire.seller_tenant_id,
                creator_tenant_id=hire.creator_tenant_id,
                hire_id=hire.id,
                made_by=str(side),
                version=1,
                title="",
                link_code="",
            )
            self.db.add(row)
        return await self._fill(
            row,
            side,
            title=_clean(title, "title", 120) or name or hire.title,
            price=price,
            photo=photo,
            code=promo.code if promo and promo.disabled_at is None else None,
            link_code=link.code,
            message=_clean(message, "message", 60),
            changed=changed,
        )

    async def for_contract(
        self, contract_id: uuid.UUID, side: Party, *, title: str | None, message: str | None
    ) -> OverlayAsset:
        contract = await self.db.get(MarketContract, contract_id)
        if contract is None:
            raise NotFoundError("Deal not found")
        if side is not Party.CREATOR or contract.status != ContractStatus.ACTIVE:
            raise ConflictError(
                "Overlays are made for a live deal by its creator",
                details={"reason": "deal_not_live"},
                message_bn="চালু ডিলের ক্রিয়েটরই ওভারলে বানাতে পারেন",
            )
        link = await self.db.scalar(
            sa.select(MarketTrackingLink)
            .where(
                MarketTrackingLink.contract_id == contract.id,
                MarketTrackingLink.disabled_at.is_(None),
            )
            .order_by(MarketTrackingLink.created_at)
            .limit(1)
        )
        if link is None:
            raise _no_code()
        promo = await self.db.scalar(
            sa.select(MarketPromoCode)
            .where(
                MarketPromoCode.contract_id == contract.id,
                MarketPromoCode.disabled_at.is_(None),
            )
            .limit(1)
        )
        name, price, photo = await self._product(contract.listing_id, None)
        row = await self.db.scalar(
            sa.select(OverlayAsset).where(OverlayAsset.contract_id == contract.id)
        )
        changed = row is not None
        if row is None:
            row = OverlayAsset(
                seller_tenant_id=contract.seller_tenant_id,
                creator_tenant_id=contract.creator_tenant_id,
                contract_id=contract.id,
                made_by=str(side),
                version=1,
                title="",
                link_code="",
            )
            self.db.add(row)
        return await self._fill(
            row,
            side,
            title=_clean(title, "title", 120) or name or "",
            price=price,
            photo=photo,
            code=promo.code if promo else None,
            link_code=link.code,
            message=_clean(message, "message", 60),
            changed=changed,
        )

    async def _fill(
        self,
        row: OverlayAsset,
        side: Party,
        *,
        title: str,
        price: int | None,
        photo: str | None,
        code: str | None,
        link_code: str,
        message: str | None,
        changed: bool,
    ) -> OverlayAsset:
        values = {
            "title": title[:120],
            "price_paisa": price,
            "photo_key": photo,
            "code": code,
            "link_code": link_code,
            "message": message,
        }
        # Opening the studio again changes nothing: only new words make a new version.
        if changed and all(getattr(row, k) == v for k, v in values.items()):
            return row
        for key, value in values.items():
            setattr(row, key, value)
        row.made_by = str(side)
        if changed:
            row.version += 1
        await self.db.flush()
        return row


def kit_view(row: OverlayAsset, *, fmt: str | None = None) -> dict[str, Any]:
    """Everything a client needs to draw every template, both sizes."""
    link = GO_BASE + row.link_code
    qr = encode(link)
    templates = get_templates()
    return {
        "id": row.id,
        "hire_id": row.hire_id,
        "contract_id": row.contract_id,
        "title": row.title,
        "price_paisa": row.price_paisa,
        "code": row.code,
        "link": link,
        "link_text": link.removeprefix("https://"),
        "message": row.message,
        "photo": row.photo_key is not None,
        "made_by": row.made_by,
        "qr": {"version": qr.version, "mask": qr.mask, "rows": list(qr.rows)},
        "sizes": {k: list(v) for k, v in SIZES.items()},
        "templates": templates.as_list(),
        "suggested": templates.for_format(fmt),
        "version": row.version,
    }
