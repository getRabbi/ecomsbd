"""Fair price and price advice (V6 spec §4.2). Pure maths and the nightly
``price_benchmarks`` job (02:45 Dhaka).

* **Benchmarks** per (platform, format, tier, niche) from real market data only
  (operator, 2026-12-09: no seed table). Every price becomes an effective CPM
  (paisa per 1,000 views):

  - a published rate-card package (weight 1, what a creator asks),
  - an accepted bid (weight 2, a price a shop agreed to),
  - a settled hire (weight 3, ``gross / V_settle × 1000``: a price paid against
    verified views); a hire that settled counts once, not again as its bid.

  A CPM rate is its own CPM; a flat price, or a flat base plus its CPM part up to
  the cap (as settlement pays it), is divided by the creator's predicted content
  views (§4.1). A hybrid counts its base part; CPC, CPA and UGC licences have no
  views and count nothing. The median and the P25–P75 band are weighted; the
  median is shrunk towards the platform-format median with the weight of 10 data
  points (``(n·m_cell + 10·m_pf) / (n + 10)``), the band scaled the same way.
  Cells are kept at three levels: (platform, format, tier, niche), (…, tier,
  ``*``) and the platform-format row (``*``, ``*``); the finest level with **30**
  data points answers. Where none has 30, there is no band: the creator's fair
  range and the seller's budget advisor say "not enough data yet".
* **Creator bid advisor**: "fair range for you" = the creator's predicted content
  views (median) × the CPM band (P25–P75), with the acceptance rate of past bids
  inside and above that range when ≥ 10 were decided.
* **Seller budget advisor** (see :mod:`app.discovery.hire.advice`): budget → views
  (P10–P90), clicks, orders and how many creators it buys.

Advice only: no amount is ever set from here (invariant 8).
"""

from __future__ import annotations

import statistics
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.discovery.hire.models import PriceBenchmark
from app.hires.terms import CpmTerms, FlatPlusCpmTerms, FlatTerms, HybridTerms, parse_terms
from app.social.port import PLATFORM_CODES

__all__ = [
    "ACCEPTANCE_MIN",
    "MIN_DATA_POINTS",
    "SHRINK_WEIGHT",
    "WEIGHTS",
    "Band",
    "Cell",
    "DataPoint",
    "acceptance",
    "cell_rows",
    "choose_band",
    "fair_range",
    "percentile",
    "price_benchmarks",
    "terms_cpm",
    "write_benchmarks",
]

log = get_logger(__name__)

SHRINK_WEIGHT = 10
#: A cell answers (and a rate is used) only from this many data points.
MIN_DATA_POINTS = 30
ACCEPTANCE_MIN = 10
#: How much one data point counts in a cell's weighted median and band.
WEIGHTS: dict[str, int] = {"RATE_CARD": 1, "ACCEPTED_BID": 2, "SETTLED_HIRE": 3}
#: Fair prices are shown to the nearest ৳10.
ROUND_PAISA = 1_000
ANY = "*"


# ---------------------------------------------------------------- data points ---


def percentile(values: Sequence[float], q: float) -> float:
    """Linear interpolation between closest ranks (``q`` in [0, 1])."""
    ordered = sorted(values)
    if not ordered:
        raise ValueError("no values")
    position = (len(ordered) - 1) * q
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


@dataclass(frozen=True, slots=True)
class DataPoint:
    platform: str
    format: str
    tier: str
    niche: str
    #: Paisa per 1,000 views.
    cpm: float
    #: ``RATE_CARD`` | ``ACCEPTED_BID`` | ``SETTLED_HIRE`` (a key of :data:`WEIGHTS`).
    source: str

    @property
    def weight(self) -> int:
        return WEIGHTS[self.source]


def terms_cpm(raw: Mapping[str, Any], views: float | None) -> float | None:
    """The CPM a price stands for (paisa per 1,000 views), or ``None`` when it has none."""
    try:
        terms = parse_terms(dict(raw))
    except (ValidationError, TypeError, ValueError):
        return None
    base = terms.base if isinstance(terms, HybridTerms) else terms
    if isinstance(base, CpmTerms):
        return float(base.rate_per_1000_paisa)
    if views is None or views <= 0:
        return None
    if isinstance(base, FlatTerms):
        return None if base.licence is not None else base.price_paisa * 1000 / views
    if isinstance(base, FlatPlusCpmTerms):
        above = max(0.0, views - base.threshold_views)
        gross = base.base_paisa + min(
            base.cap_paisa - base.base_paisa, base.rate_per_1000_paisa * above / 1000
        )
        return gross * 1000 / views
    return None


# ---------------------------------------------------------------- benchmarks ---


@dataclass(frozen=True, slots=True)
class Cell:
    platform: str
    format: str
    tier: str
    niche: str
    #: Data points in the cell (each counted once, whatever its weight).
    n: int
    p25: int
    median: int
    p75: int
    raw_median: int

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.platform, self.format, self.tier, self.niche)


def _weighted(points: Sequence[DataPoint]) -> list[float]:
    """Each value repeated by its weight: plain percentiles of this list are weighted."""
    return [p.cpm for p in points for _ in range(p.weight)]


def cell_rows(points: Sequence[DataPoint]) -> list[Cell]:
    """Every cell with at least one data point, shrunk towards its platform-format."""
    groups: dict[tuple[str, str, str, str], list[DataPoint]] = defaultdict(list)
    for point in points:
        if point.cpm <= 0:
            continue
        groups[(point.platform, point.format, ANY, ANY)].append(point)
        if point.tier != ANY:
            groups[(point.platform, point.format, point.tier, ANY)].append(point)
            if point.niche != ANY:
                groups[(point.platform, point.format, point.tier, point.niche)].append(point)
    out: list[Cell] = []
    for key, members in sorted(groups.items()):
        platform, fmt, tier, niche = key
        values = _weighted(members)
        raw = statistics.median(values)
        p25, p75 = percentile(values, 0.25), percentile(values, 0.75)
        if tier == ANY:
            median = raw
        else:
            base = statistics.median(_weighted(groups[(platform, fmt, ANY, ANY)]))
            median = (len(members) * raw + SHRINK_WEIGHT * base) / (len(members) + SHRINK_WEIGHT)
        scale = median / raw if raw > 0 else 1.0
        out.append(
            Cell(
                platform,
                fmt,
                tier,
                niche,
                len(members),
                round(p25 * scale),
                round(median),
                round(p75 * scale),
                round(raw),
            )
        )
    return out


@dataclass(frozen=True, slots=True)
class Band:
    """A CPM band (paisa per 1,000 views) from a cell with enough data points."""

    p25: int
    median: int
    p75: int
    #: Data points in the cell that answered.
    n: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "p25_paisa": self.p25,
            "median_paisa": self.median,
            "p75_paisa": self.p75,
            "data_points": self.n,
        }


def choose_band(
    cells: Mapping[tuple[str, str, str, str], Any],
    platform: str,
    fmt: str,
    tier: str,
    niche: str | None,
) -> Band | None:
    """The finest level with ≥ 30 data points, else ``None`` ("not enough data yet").
    ``cells`` values need ``n`` and ``cpm_p25_paisa``/``p25`` … attributes: a ``Cell``
    or a ``PriceBenchmark``."""
    for key in (
        (platform, fmt, tier, niche or ANY),
        (platform, fmt, tier, ANY),
        (platform, fmt, ANY, ANY),
    ):
        cell = cells.get(key)
        if cell is not None and cell.n >= MIN_DATA_POINTS:
            p25, median, p75 = _amounts(cell)
            return Band(p25, median, p75, int(cell.n))
    return None


def _amounts(cell: Any) -> tuple[int, int, int]:
    if isinstance(cell, Cell):
        return cell.p25, cell.median, cell.p75
    return int(cell.cpm_p25_paisa), int(cell.cpm_median_paisa), int(cell.cpm_p75_paisa)


def _round(paisa: float) -> int:
    return max(ROUND_PAISA, round(paisa / ROUND_PAISA) * ROUND_PAISA)


def fair_range(content_median: int, band: Band) -> dict[str, int]:
    """ "Fair range for you": predicted content views × the CPM band, to the nearest ৳10."""
    return {
        "low_paisa": _round(content_median * band.p25 / 1000),
        "mid_paisa": _round(content_median * band.median / 1000),
        "high_paisa": _round(content_median * band.p75 / 1000),
    }


def acceptance(points: Sequence[tuple[float, bool]], high_ratio: float) -> dict[str, Any] | None:
    """Past decided bids as ``(price ÷ the fair middle, hired?)``: how often bids
    inside the fair range and above it were hired, each only from ≥ 10 bids."""

    def part(rows: list[bool]) -> dict[str, int] | None:
        if len(rows) < ACCEPTANCE_MIN:
            return None
        hired = sum(rows)
        return {"hired": hired, "decided": len(rows), "rate_bps": hired * 10_000 // len(rows)}

    inside = part([h for ratio, h in points if ratio <= high_ratio])
    above = part([h for ratio, h in points if ratio > high_ratio])
    if inside is None and above is None:
        return None
    return {"inside": inside, "above": above}


# ---------------------------------------------------------------------- job ---


async def _data_points(db: AsyncSession) -> list[DataPoint]:
    """Published rate-card packages, accepted bids and settled hires on platforms with an
    API (views to price against). Call inside ``allow_cross_tenant``."""
    from app.creator_profiles.models import RateCard, RateCardPackage
    from app.discovery.hire.service import load_factors, load_models, view_prediction
    from app.hire_campaigns.models import BidState, HireCampaignBid
    from app.hires.models import Hire, HireSettlement
    from app.tenants.models import test_tenant_ids

    platforms = tuple(PLATFORM_CODES)
    settled = (
        await db.execute(
            sa.select(
                Hire.id,
                Hire.creator_tenant_id,
                Hire.platform,
                Hire.format,
                HireSettlement.gross_paisa,
                HireSettlement.views_settle,
            )
            .join(HireSettlement, HireSettlement.hire_id == Hire.id)
            .where(
                HireSettlement.kind == "SETTLED",
                HireSettlement.views_settle > 0,
                HireSettlement.gross_paisa > 0,
                Hire.platform.in_(platforms),
                Hire.creator_tenant_id.not_in(test_tenant_ids()),
                Hire.seller_tenant_id.not_in(test_tenant_ids()),
            )
        )
    ).all()
    settled_ids = {row[0] for row in settled}
    bids = [
        row
        for row in (
            await db.execute(
                sa.select(
                    HireCampaignBid.creator_tenant_id,
                    HireCampaignBid.platform,
                    HireCampaignBid.format,
                    HireCampaignBid.terms,
                    HireCampaignBid.hire_id,
                ).where(
                    HireCampaignBid.state == str(BidState.ACCEPTED),
                    HireCampaignBid.platform.in_(platforms),
                    HireCampaignBid.creator_tenant_id.not_in(test_tenant_ids()),
                )
            )
        ).all()
        if row[4] is None or row[4] not in settled_ids
    ]
    packages = (
        await db.execute(
            sa.select(
                RateCardPackage.tenant_id,
                RateCardPackage.platform,
                RateCardPackage.format,
                RateCardPackage.terms,
            )
            .join(RateCard, RateCard.id == RateCardPackage.rate_card_id)
            .where(
                RateCard.published.is_(True),
                RateCardPackage.active.is_(True),
                RateCardPackage.platform.in_(platforms),
                RateCardPackage.tenant_id.not_in(test_tenant_ids()),
            )
        )
    ).all()
    creators: set[uuid.UUID] = (
        {r[1] for r in settled} | {r[0] for r in bids} | {r[0] for r in packages}
    )
    models = await load_models(db, creators) if creators else {}
    factors = await load_factors(db) if creators else {}

    def point(creator: uuid.UUID, platform: str, fmt: str, cpm: float | None, source: str) -> None:
        if cpm is None or cpm <= 0:
            return
        model = models.get((creator, platform))
        tier, niche = tier_parts(model.tier if model else None)
        out.append(DataPoint(platform, fmt, tier, niche, cpm, source))

    def predicted(creator: uuid.UUID, platform: str, fmt: str) -> float | None:
        prediction = view_prediction(models.get((creator, platform)), fmt, factors)
        return float(prediction["content"]["median"]) if prediction else None

    out: list[DataPoint] = []
    for _hire, creator, platform, fmt, gross, views in settled:
        point(creator, platform, fmt, int(gross) * 1000 / int(views), "SETTLED_HIRE")
    for creator, platform, fmt, terms, _hire_id in bids:
        point(
            creator,
            platform,
            fmt,
            terms_cpm(terms or {}, predicted(creator, platform, fmt)),
            "ACCEPTED_BID",
        )
    for creator, platform, fmt, terms in packages:
        point(
            creator,
            platform,
            fmt,
            terms_cpm(terms or {}, predicted(creator, platform, fmt)),
            "RATE_CARD",
        )
    return out


async def write_benchmarks(db: AsyncSession, now: datetime | None = None) -> dict[str, Any]:
    now = now or utc_now()
    with allow_cross_tenant("price benchmarks: market prices across shops and creators"):
        points = await _data_points(db)
    cells = cell_rows(points)
    existing = {
        (r.platform, r.format, r.tier, r.niche): r
        for r in (await db.scalars(sa.select(PriceBenchmark))).all()
    }
    for cell in cells:
        row = existing.pop(cell.key, None)
        if row is None:
            row = PriceBenchmark(
                platform=cell.platform, format=cell.format, tier=cell.tier, niche=cell.niche
            )
            db.add(row)
        row.n = cell.n
        row.cpm_p25_paisa, row.cpm_median_paisa, row.cpm_p75_paisa = cell.p25, cell.median, cell.p75
        row.raw_median_paisa = cell.raw_median
        row.computed_at = now
    for stale in existing.values():
        await db.delete(stale)
    await db.flush()
    by_source = dict.fromkeys(WEIGHTS, 0)
    for p in points:
        by_source[p.source] += 1
    return {
        "cells": len(cells),
        "answering": sum(1 for c in cells if c.n >= MIN_DATA_POINTS),
        "removed": len(existing),
        "rate_cards": by_source["RATE_CARD"],
        "accepted_bids": by_source["ACCEPTED_BID"],
        "settled_hires": by_source["SETTLED_HIRE"],
    }


async def price_benchmarks(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """02:45 Dhaka (after the view models at 02:15, which give each creator's tier)."""
    from app.db.session import system_session

    async with system_session("hire intelligence: price benchmarks") as db:
        report = await write_benchmarks(db)
    log.info("price benchmarks", extra=report)
    return report


async def load_cells(db: AsyncSession) -> dict[tuple[str, str, str, str], PriceBenchmark]:
    """The whole table (one row per cell with a data point: small)."""
    return {
        (r.platform, r.format, r.tier, r.niche): r
        for r in (await db.scalars(sa.select(PriceBenchmark))).all()
    }


def tier_parts(tier: str | None) -> tuple[str, str]:
    """``platform:BAND:niche`` → ``(BAND, niche)``; unknown → ``(*, *)``."""
    if not tier or tier.count(":") < 2:
        return ANY, ANY
    _platform, band_name, niche = tier.split(":", 2)
    return band_name, niche
