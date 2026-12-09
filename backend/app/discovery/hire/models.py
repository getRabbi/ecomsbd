"""H5 system tables (V6 spec §6.3, migration ``a65001``). Written only by the nightly
jobs (system session); read by the API through :mod:`app.discovery.hire.service`,
which shows quantiles and bands, never another creator's tenant id.

* ``creator_metric_models``: ``ln(views) ~ N(μ̂, σ̂²)`` per creator and platform
  (§4.1) with the tier and the prior it shrank towards, and its quantiles.
  No floats in the schema: μ̂ and σ̂ are stored × 10⁶.
* ``price_benchmarks``: effective CPM (paisa per 1,000 settle-day views) per
  (platform, format, tier, niche) from settled hires, shrunk towards the
  platform-format median (§4.2). ``tier``/``niche`` ``*`` is the platform-format row.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TimestampMixin
from app.db.types import GUID, TZDateTime

__all__ = ["INTEL_TABLES", "CreatorMetricModel", "PriceBenchmark"]

SCALE = 1_000_000


class CreatorMetricModel(Base, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "creator_metric_models"
    __table_args__ = (
        sa.UniqueConstraint(
            "creator_tenant_id", "platform", name="uq_creator_metric_models_platform"
        ),
    )

    creator_tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    #: ``platform:BAND:niche`` of the creator (follower band of the proven channel).
    tier: Mapped[str] = mapped_column(sa.String(100), nullable=False)
    #: The tier (or the coarser one) whose prior the posterior used; ``None``: no prior.
    prior_key: Mapped[str | None] = mapped_column(sa.String(100), nullable=True)
    followers: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    n: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    mu_e6: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    sigma_e6: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    p10_views: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    p25_views: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    median_views: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    p75_views: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    p90_views: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)

    @property
    def mu(self) -> float:
        return self.mu_e6 / SCALE

    @property
    def sigma(self) -> float:
        return self.sigma_e6 / SCALE

    @staticmethod
    def scaled(value: float) -> int:
        return round(value * SCALE) if math.isfinite(value) else 0


class PriceBenchmark(Base, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "price_benchmarks"
    __table_args__ = (
        sa.UniqueConstraint("platform", "format", "tier", "niche", name="uq_price_benchmarks_cell"),
    )

    platform: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    format: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    #: Follower band (``NANO`` … ``MEGA``) or ``*``.
    tier: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    niche: Mapped[str] = mapped_column(sa.String(60), nullable=False)
    #: Data points in the cell (published rate cards, accepted bids, settled hires).
    n: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    cpm_p25_paisa: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    cpm_median_paisa: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    cpm_p75_paisa: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    #: The cell's own median before the shrinkage (for support).
    raw_median_paisa: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)


INTEL_TABLES = ("creator_metric_models", "price_benchmarks")
