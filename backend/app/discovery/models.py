"""Discovery rows (V5 spec §6.6, migration ``a55001``).

Every table is a **system** table (no tenant; written under ``system_session``)
except ``discovery_interactions``, which is the viewer's own (``TenantOwned``).
Nothing here is ever exposed raw: feeds and admin views read through services.

Raw impressions are never stored one row each (§1.7, §4.3): they live in a
Redis buffer and the rollup folds them into ``discovery_item_daily`` counters,
meaningful events into ``discovery_interactions`` and a sampled training set
into ``discovery_samples`` (every positive; negatives at rate ``w``).

The schema forbids float columns, so ML numbers that need a column are scaled
integers: sample weights in thousandths, propensities in millionths,
neighbour scores in ten-thousandths (the M3 review-score pattern). Posterior
parameters and metrics live in JSON.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

__all__ = [
    "DISCOVERY_TABLES",
    "DiscoveryCluster",
    "DiscoveryEmbedding",
    "DiscoveryEntityStats",
    "DiscoveryExperiment",
    "DiscoveryInteraction",
    "DiscoveryItemDaily",
    "DiscoveryModel",
    "DiscoveryNeighbor",
    "DiscoverySample",
    "EmbeddingEntity",
    "InteractionKind",
    "ModelStatus",
    "NeighborKind",
]


class InteractionKind(StrEnum):
    SAVE = "SAVE"
    UNSAVE = "UNSAVE"
    HIDE = "HIDE"
    SHARE = "SHARE"
    COPY_LINK = "COPY_LINK"
    COPY_CAPTION = "COPY_CAPTION"
    TAKE = "TAKE"
    APPLY = "APPLY"
    FOLLOW = "FOLLOW"
    #: Analytics M6: "Not interested" undone.
    UNHIDE = "UNHIDE"
    #: Analytics M2: interest in paid work while V6 is off.
    PAID_INTEREST = "PAID_INTEREST"
    #: Analytics M5-M7: a seller's actions on a creator (``target_tenant_id``).
    INVITE_CREATOR = "INVITE_CREATOR"
    SAVE_CREATOR = "SAVE_CREATOR"
    UNSAVE_CREATOR = "UNSAVE_CREATOR"
    HIDE_CREATOR = "HIDE_CREATOR"
    UNHIDE_CREATOR = "UNHIDE_CREATOR"
    MESSAGE_CREATOR = "MESSAGE_CREATOR"


class EmbeddingEntity(StrEnum):
    LISTING = "LISTING"
    CREATOR_PROFILE = "CREATOR_PROFILE"
    CREATOR_INTEREST = "CREATOR_INTEREST"
    CATEGORY = "CATEGORY"
    #: Analytics M9: a shop (about, category, its products' names and descriptions).
    SHOP = "SHOP"


class NeighborKind(StrEnum):
    #: "Creators who took X also took Y".
    CO_TAKE = "CO_TAKE"
    #: Nearest listings by sketch cosine.
    SKETCH = "SKETCH"
    #: Nearest creators by profile/interest sketch (seller lookalikes).
    CREATOR = "CREATOR"


class ModelStatus(StrEnum):
    TRAINING = "TRAINING"
    SHADOW = "SHADOW"
    INTERLEAVE = "INTERLEAVE"
    ACTIVE = "ACTIVE"
    RETIRED = "RETIRED"
    ROLLED_BACK = "ROLLED_BACK"
    #: Trained but failed its gates (NE, calibration).
    REJECTED = "REJECTED"


class DiscoveryItemDaily(Base, PrimaryKeyMixin, TimestampMixin):
    """Counters per (day, entity, surface). ``surface`` ``all`` sums the rest."""

    __tablename__ = "discovery_item_daily"
    __table_args__ = (
        sa.UniqueConstraint(
            "day", "entity_type", "entity_id", "surface", name="uq_discovery_item_daily_key"
        ),
        sa.Index("ix_discovery_item_daily_entity_day", "entity_type", "entity_id", "day"),
    )

    day: Mapped[date] = mapped_column(sa.Date, nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    surface: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    impressions: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    opens: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    saves: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    shares: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    takes: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    applies: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    hides: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    clicks: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    orders: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    delivered: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    returns: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    delivered_value_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)


class DiscoveryItemMonthly(Base, PrimaryKeyMixin, TimestampMixin):
    """Daily counters past ``MARKET_RETENTION_COUNTER_DAYS``, added up per
    (month, entity, surface) before the daily rows are deleted (WP-M7.1
    follow-up D1): daily + monthly always gives the same totals."""

    __tablename__ = "discovery_item_monthly"
    __table_args__ = (
        sa.UniqueConstraint(
            "month", "entity_type", "entity_id", "surface", name="uq_discovery_item_monthly_key"
        ),
        sa.Index("ix_discovery_item_monthly_entity_month", "entity_type", "entity_id", "month"),
    )

    #: The first day of the BDT month.
    month: Mapped[date] = mapped_column(sa.Date, nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    surface: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    impressions: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    opens: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    saves: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    shares: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    takes: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    applies: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    hides: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    clicks: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    orders: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    delivered: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    returns: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    delivered_value_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)


#: The counter columns shared by the daily and the monthly table.
COUNTER_COLUMNS = (
    "impressions",
    "opens",
    "saves",
    "shares",
    "takes",
    "applies",
    "hides",
    "clicks",
    "orders",
    "delivered",
    "returns",
    "delivered_value_paisa",
)


class DiscoverySample(Base, PrimaryKeyMixin, TimestampMixin):
    """One training row: every positive, negatives kept at rate ``w`` (weight 1/w)."""

    __tablename__ = "discovery_samples"
    __table_args__ = (sa.Index("ix_discovery_samples_head_served", "head", "served_at"),)

    #: ``open`` (impression → open), ``take`` (open → take), ``sales`` (take →
    #: delivered orders within 30 days, with ``exposure_days`` as the offset).
    head: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    viewer_tenant_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False, index=True)
    listing_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    feature_ids: Mapped[list[int]] = mapped_column(JSONColumn, nullable=False, default=list)
    #: 0/1 for ``open`` and ``take``; a count for ``sales``.
    label: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    #: 1/w in thousandths (1000 = weight 1.0).
    weight_milli: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1000)
    position: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    model_version: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    #: Probability the item was shown in that slot, in millionths.
    propensity_ppm: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    exposure_days: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    #: Stage A's estimate for this head at serving, as a margin ×1000 (logit for
    #: open/take, log rate for sales): the learned heads train on top of it.
    base_milli: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    served_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)


class DiscoveryInteraction(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """A meaningful event of one viewer (save, hide, take, apply, share, follow); 180 days."""

    __tablename__ = "discovery_interactions"
    __table_args__ = (
        sa.Index("ix_discovery_interactions_tenant_kind", "tenant_id", "kind", "occurred_at"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    kind: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    listing_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    #: The seller a FOLLOW points at.
    target_tenant_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: HIDE reason: NOT_MY_NICHE / COMMISSION_LOW / SELLER_TRUST / ALREADY_PROMOTED.
    reason: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)
    surface: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False, index=True)


class DiscoveryEntityStats(Base, PrimaryKeyMixin, TimestampMixin):
    """Posterior parameters and windows of one listing, creator, seller or category."""

    __tablename__ = "discovery_entity_stats"
    __table_args__ = (
        sa.UniqueConstraint("entity_type", "entity_id", name="uq_discovery_entity_stats_key"),
    )

    entity_type: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: A UUID, or a category slug.
    entity_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    windows: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)


class DiscoveryEmbedding(Base, PrimaryKeyMixin, TimestampMixin):
    """A full vector (fp16, optional) and its 128-d sketch (fp16) for one entity."""

    __tablename__ = "discovery_embeddings"
    __table_args__ = (
        sa.UniqueConstraint("entity_type", "entity_id", name="uq_discovery_embeddings_key"),
    )

    entity_type: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    entity_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: The provider model, or ``fallback:category`` in degraded mode.
    model: Mapped[str] = mapped_column(sa.String(60), nullable=False)
    dim: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    vector: Mapped[bytes | None] = mapped_column(sa.LargeBinary, nullable=True)
    sketch: Mapped[bytes] = mapped_column(sa.LargeBinary, nullable=False)
    sketch_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    text_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False, default="")
    #: The IVF cluster the nightly k-means put a listing in.
    cluster: Mapped[int | None] = mapped_column(sa.Integer, nullable=True, index=True)


class DiscoveryNeighbor(Base, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "discovery_neighbors"
    __table_args__ = (
        sa.UniqueConstraint("kind", "entity_id", "neighbor_id", name="uq_discovery_neighbors_pair"),
        sa.Index("ix_discovery_neighbors_entity", "kind", "entity_id", "rank"),
    )

    kind: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    neighbor_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    #: Similarity in ten-thousandths.
    score_e4: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    rank: Mapped[int] = mapped_column(sa.Integer, nullable=False)


class DiscoveryCluster(Base, PrimaryKeyMixin, TimestampMixin):
    """One k-means centroid of the listing index (``PyIvfIndex``)."""

    __tablename__ = "discovery_clusters"
    __table_args__ = (sa.UniqueConstraint("cluster_no", name="uq_discovery_clusters_no"),)

    cluster_no: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    centroid: Mapped[bytes] = mapped_column(sa.LargeBinary, nullable=False)
    size: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    index_version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)
    sketch_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)


class DiscoveryModel(Base, PrimaryKeyMixin, TimestampMixin):
    """One ranker head version and where it is in SHADOW → INTERLEAVE → ACTIVE."""

    __tablename__ = "discovery_models"
    __table_args__ = (sa.UniqueConstraint("head", "version", name="uq_discovery_models_version"),)

    head: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    version: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(16), nullable=False, index=True)
    #: zlib-compressed sparse weights (index, value) pairs; never a pickle.
    params: Mapped[bytes | None] = mapped_column(sa.LargeBinary, nullable=True)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    trained_from: Mapped[date | None] = mapped_column(sa.Date, nullable=True)
    trained_to: Mapped[date | None] = mapped_column(sa.Date, nullable=True)
    status_changed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: ``[{at, from, to, by, reason}]``.
    history: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, nullable=False, default=list)


class DiscoveryExperiment(Base, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "discovery_experiments"
    __table_args__ = (sa.UniqueConstraint("key", name="uq_discovery_experiments_key"),)

    key: Mapped[str] = mapped_column(sa.String(60), nullable=False)
    #: ``[{name, weight}]``; weights sum to 10,000 within the traffic share.
    variants: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, nullable=False, default=list)
    #: Share of viewers in the experiment, in basis points.
    traffic_bps: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(sa.String(12), nullable=False, default="DRAFT")
    started_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


DISCOVERY_TABLES: tuple[str, ...] = (
    "discovery_item_daily",
    "discovery_samples",
    "discovery_interactions",
    "discovery_entity_stats",
    "discovery_embeddings",
    "discovery_neighbors",
    "discovery_clusters",
    "discovery_models",
    "discovery_experiments",
)
