"""Which fee rates a deal has: the Pricing Book's for a new one, its own for an old one."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from app.pricing.service import active

if TYPE_CHECKING:
    from app.market.deal_models import MarketContract

__all__ = ["Rates", "contract_fee_bps", "current"]


@dataclass(frozen=True, slots=True)
class Rates:
    version_id: uuid.UUID
    number: int
    seller_fee_bps: int
    creator_fee_bps: int
    vat_bps: int


async def current(db: AsyncSession) -> Rates:
    """For a deal made now. Store ``version_id`` and the rates on the deal."""
    version = await active(db)
    return Rates(
        version_id=version.id,
        number=version.number,
        seller_fee_bps=version.body.seller_fee_bps,
        creator_fee_bps=version.body.creator_fee_bps,
        vat_bps=version.body.vat_bps,
    )


async def contract_fee_bps(db: AsyncSession, contract: MarketContract) -> int:
    """The seller fee of a commission contract: the rate it was made under, for its life."""
    if contract.seller_fee_bps is not None:
        return contract.seller_fee_bps
    # Made by the previous build between the migration and the deploy.
    return (await active(db, contract.started_at)).body.seller_fee_bps
