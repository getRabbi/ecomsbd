"""The ranker port and the model registry (V5 spec §4.5, locked decision M9).

``Ranker`` is what a feed asks for: a version string and, for Stage B, the
``predict`` function :func:`score_items` takes. :class:`BayesianRanker` (Stage
A) is always available. :class:`LearnedRanker` serves the ACTIVE head versions
from ``discovery_models`` while ``market_learned_ranker_enabled`` is on; a head
that is not ACTIVE serves Stage A's own estimate (its base margin). One flag
rolls everything back to Stage A.

A head goes TRAINING → SHADOW (scored offline on logged samples, never served)
→ INTERLEAVE (team-draft on 10% of For You requests) → ACTIVE. Heads are
cached in-process by version (2 MB each).
"""

from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.discovery.learned import (
    HEADS,
    LinearHead,
    base_margins,
    featurize,
    recalibrate,
    sampled_offset,
    viewer_feature_ids,
)
from app.discovery.models import DiscoveryModel, ModelStatus
from app.discovery.scoring import STAGE_A_VERSION, Item, Predict, Viewer

__all__ = [
    "INTERLEAVE_SHARE_BPS",
    "BayesianRanker",
    "LearnedRanker",
    "Ranker",
    "bucket",
    "interleave_candidate",
    "load_head",
    "select_ranker",
]

INTERLEAVE_SHARE_BPS = 1000
_HEAD_CACHE: dict[str, tuple[float, LinearHead]] = {}
_CACHE_SECONDS = 600


def bucket(key: str, viewer: object) -> int:
    """Stable assignment ``blake2b(key + viewer) mod 10000`` (§4.10): no table writes."""
    digest = hashlib.blake2b(f"{key}{viewer}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") % 10_000


class Ranker(Protocol):
    @property
    def version(self) -> str: ...

    def predictor(self, context: dict[str, Any]) -> Predict | None: ...


@dataclass(slots=True)
class BayesianRanker:
    version: str = STAGE_A_VERSION

    def predictor(self, context: dict[str, Any]) -> Predict | None:
        return None


@dataclass(slots=True)
class LearnedRanker:
    """Stage B with whichever heads are given; the rest fall back to Stage A."""

    heads: dict[str, tuple[DiscoveryModel, LinearHead]] = field(default_factory=dict)

    @property
    def version(self) -> str:
        parts = [
            f"{name[0]}{self.heads[name][0].version[-12:]}" if name in self.heads else f"{name[0]}A"
            for name in HEADS
        ]
        return ("b:" + ".".join(parts))[:40]

    def predictor(self, context: dict[str, Any]) -> Predict | None:
        if not self.heads:
            return None
        listing_cache: dict[str, Any] = context.setdefault("_listing_ids", {})
        viewer_cache: dict[str, Any] = context.setdefault("_viewer_ids", {})
        heads = self.heads

        def predict(viewer: Viewer, item: Item) -> tuple[float, float, float]:
            from app.discovery.learned import listing_feature_ids

            lids = listing_cache.get(item.id)
            if lids is None:
                lids = listing_cache[item.id] = listing_feature_ids(item)
            vids = viewer_cache.get(viewer.id)
            if vids is None:
                vids = viewer_cache[viewer.id] = viewer_feature_ids(viewer)
            ids = featurize(
                viewer,
                item,
                surface=str(context.get("surface") or "for_you"),
                hour=int(context.get("hour") or 12),
                weekday=int(context.get("weekday") or 0),
                platform=str(context.get("platform") or "web"),
                position=1,
                listing_ids=lids,
                viewer_ids=vids,
            )
            margins = base_margins(viewer, item)
            out: list[float] = []
            for name in HEADS:
                entry = heads.get(name)
                if entry is None:
                    value = (
                        math.exp(margins[name])
                        if name == "sales"
                        else 1 / (1 + math.exp(-margins[name]))
                    )
                else:
                    model, head = entry
                    if name == "sales":
                        value = head.predict(ids, offset=margins[name])
                    else:
                        keep = float(model.metrics.get("keep_rate", 1.0))
                        value = recalibrate(
                            head.predict(ids, offset=sampled_offset(margins[name], keep)), keep
                        )
                out.append(value)
            return out[0], out[1], out[2]

        return predict


async def load_head(model: DiscoveryModel) -> LinearHead | None:
    cached = _HEAD_CACHE.get(f"{model.head}:{model.version}")
    if cached is not None and time.monotonic() - cached[0] < _CACHE_SECONDS:
        return cached[1]
    if not model.params:
        return None
    try:
        head = LinearHead.from_bytes(model.params)
    except (ValueError, OSError):
        return None
    _HEAD_CACHE[f"{model.head}:{model.version}"] = (time.monotonic(), head)
    return head


async def _models(db: AsyncSession, status: ModelStatus) -> dict[str, DiscoveryModel]:
    rows = (
        await db.scalars(
            sa.select(DiscoveryModel)
            .where(DiscoveryModel.status == str(status))
            .order_by(DiscoveryModel.created_at.desc())
        )
    ).all()
    out: dict[str, DiscoveryModel] = {}
    for row in rows:
        out.setdefault(row.head, row)
    return out


async def _learned(models: dict[str, DiscoveryModel]) -> LearnedRanker:
    heads: dict[str, tuple[DiscoveryModel, LinearHead]] = {}
    for name, model in models.items():
        head = await load_head(model)
        if head is not None:
            heads[name] = (model, head)
    return LearnedRanker(heads)


async def select_ranker(db: AsyncSession) -> Ranker:
    """The ranker For You serves now: Stage B's ACTIVE heads while the flag is on."""
    if not await FeatureFlagService(db).is_enabled(FlagKey.MARKET_LEARNED_RANKER_ENABLED):
        return BayesianRanker()
    active = await _models(db, ModelStatus.ACTIVE)
    if not active:
        return BayesianRanker()
    learned = await _learned(active)
    return learned if learned.heads else BayesianRanker()


async def interleave_candidate(db: AsyncSession, viewer: object, control: Ranker) -> Ranker | None:
    """The INTERLEAVE challenger for this viewer (10% of viewers), else ``None``.

    Nothing learned is served while ``market_learned_ranker_enabled`` is off.
    """
    if bucket("interleave", viewer) >= INTERLEAVE_SHARE_BPS:
        return None
    if not await FeatureFlagService(db).is_enabled(FlagKey.MARKET_LEARNED_RANKER_ENABLED):
        return None
    challengers = await _models(db, ModelStatus.INTERLEAVE)
    if not challengers:
        return None
    base: dict[str, DiscoveryModel] = {}
    if isinstance(control, LearnedRanker):
        base = {name: model for name, (model, _head) in control.heads.items()}
    learned = await _learned({**base, **challengers})
    return learned if learned.heads else None
