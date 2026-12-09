"""Overlay kits (V6 WP-H3.2, migration ``a63001``): what an overlay shows for one hire
or one V5 deal, so both sides see what the creator was given. ``PartyOwned``.

The PNGs themselves are drawn and saved on the device: nothing is stored in R2.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PartyOwned, PrimaryKeyMixin, TimestampMixin
from app.db.types import GUID, Paisa

__all__ = ["OVERLAY_TABLES", "OverlayAsset"]


class OverlayAsset(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "overlay_assets"
    __table_args__ = (
        sa.UniqueConstraint("hire_id", name="uq_overlay_assets_hire"),
        sa.UniqueConstraint("contract_id", name="uq_overlay_assets_contract"),
        sa.CheckConstraint("(hire_id IS NULL) <> (contract_id IS NULL)", name="one_source"),
    )

    hire_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("hires.id", ondelete="CASCADE"), nullable=True
    )
    #: A V5 deal (``market_contracts``): the creator's own code on a listing.
    contract_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    title: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    price_paisa: Mapped[int | None] = mapped_column(Paisa, nullable=True)
    #: The promo code and the short link's code (``ecomsbd.com/go/{link_code}``).
    code: Mapped[str | None] = mapped_column(sa.String(12), nullable=True)
    link_code: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    message: Mapped[str | None] = mapped_column(sa.String(60), nullable=True)
    #: Object-storage key of the listing or product photo (read through the API).
    photo_key: Mapped[str | None] = mapped_column(sa.String(400), nullable=True)
    #: ``SELLER`` | ``CREATOR``: who made or last changed it.
    made_by: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)


OVERLAY_TABLES = ("overlay_assets",)
