"""Reading the H5 models for the API (bounded: one query per batch of creators).

What leaves here is quantiles, a tier and a label: never a creator's tenant id to
another party, never the readings themselves.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.tenancy import allow_cross_tenant
from app.discovery.hire.models import CreatorMetricModel
from app.discovery.hire.predict import Prediction, factors_for
from app.discovery.hire.viewmodels import FACTORS_KEY
from app.discovery.models import DiscoveryEntityStats

__all__ = ["Models", "global_row", "load_models", "view_prediction"]

Models = dict[tuple[uuid.UUID, str], CreatorMetricModel]


async def load_models(db: AsyncSession, creator_ids: Iterable[uuid.UUID]) -> Models:
    ids = sorted(set(creator_ids))
    out: Models = {}
    with allow_cross_tenant("hire intelligence: view models of the creators shown"):
        for start in range(0, len(ids), 1000):
            rows = await db.scalars(
                sa.select(CreatorMetricModel).where(
                    CreatorMetricModel.creator_tenant_id.in_(ids[start : start + 1000])
                )
            )
            for row in rows.all():
                out[(row.creator_tenant_id, row.platform)] = row
    return out


async def global_row(db: AsyncSession, key: str) -> dict[str, Any]:
    row = await db.scalar(
        sa.select(DiscoveryEntityStats.params).where(
            DiscoveryEntityStats.entity_type == "GLOBAL", DiscoveryEntityStats.entity_id == key
        )
    )
    return dict(row or {})


async def load_factors(db: AsyncSession) -> dict[str, Any]:
    return dict((await global_row(db, FACTORS_KEY)).get("factors") or {})


def view_prediction(
    model: CreatorMetricModel | None, fmt: str, factors: dict[str, Any]
) -> dict[str, Any] | None:
    """Placement views (P10–P90) for one format, and the content views the API counts."""
    if model is None:
        return None
    f = factors_for(fmt, model.platform, factors)
    if f is None:
        return None
    placement = Prediction.of(model.mu, model.sigma, model.n, f.placement)
    content = Prediction.of(model.mu, model.sigma, model.n, f.content)
    return {
        "platform": model.platform,
        "format": fmt,
        **placement.quantiles(),
        "content": content.quantiles(),
        "exposure": f.exposure,
        "learned": f.learned,
        "videos": model.n,
        "tier": model.tier,
        "computed_at": model.computed_at,
    }
