"""Fair price and price advice (V6 spec §4.2). Pure maths, the seed table and the
nightly ``price_benchmarks`` job (02:45 Dhaka).

* **Benchmarks** per (platform, format, tier, niche) from settled hires: the
  effective CPM ``gross / V_settle × 1000`` (paisa per 1,000 settle-day views), its
  median shrunk towards the platform-format median with the weight of 10 hires
  (``(n·m_cell + 10·m_pf) / (n + 10)``), the P25–P75 band scaled the same way. A cell
  answers only once it has **30** settled hires; until then the operator's seed table
  (``hires/price_seeds.yaml``) answers, labelled "starting estimate". Cells are kept
  at three levels: (platform, format, tier, niche), (…, tier, ``*``) and the
  platform-format row (``*``, ``*``); the finest level with 30 hires answers.
* **Creator bid advisor**: "fair range for you" = the creator's predicted content
  views (median) × the CPM band (P25–P75), with the acceptance rate of past bids
  inside and above that range when ≥ 10 were decided.
* **Seller budget advisor** (see :mod:`app.discovery.hire.advice`): budget → views
  (P10–P90), clicks, orders and how many creators it buys.

Advice only: no amount is ever set from here (invariant 8).
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import sqlalchemy as sa
import yaml
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.discovery.hire.models import CreatorMetricModel, PriceBenchmark
from app.discovery.hire.predict import BANDS
from app.hires.formats import get_formats
from app.social.port import PLATFORM_CODES

__all__ = [
    "ACCEPTANCE_MIN",
    "MIN_SETTLED",
    "SHRINK_WEIGHT",
    "Band",
    "Seeds",
    "SettledCpm",
    "acceptance",
    "beta_rate",
    "cell_rows",
    "choose_band",
    "fair_range",
    "load_seeds",
    "percentile",
    "price_benchmarks",
    "write_benchmarks",
]

log = get_logger(__name__)

_SEEDS = Path(__file__).resolve().parents[2] / "hires" / "price_seeds.yaml"
SHRINK_WEIGHT = 10
MIN_SETTLED = 30
ACCEPTANCE_MIN = 10
#: Fair prices are shown to the nearest ৳10.
ROUND_PAISA = 1_000
ANY = "*"
_TIERS = {name for name, _floor in BANDS}


# ------------------------------------------------------------------- seeds ---


@dataclass(frozen=True, slots=True)
class Seed:
    platform: str
    format: str
    tier: str
    p25: int
    median: int
    p75: int


@dataclass(frozen=True, slots=True)
class Seeds:
    status: str
    ctr_mean_bps: int
    ctr_weight: int
    conversion_mean_bps: int
    conversion_weight: int
    cpm: tuple[Seed, ...]

    def cpm_for(self, platform: str, fmt: str, tier: str) -> Seed:
        index = {(s.platform, s.format, s.tier): s for s in self.cpm}
        for key in (
            (platform, fmt, tier),
            (platform, fmt, ANY),
            (platform, ANY, tier),
            (platform, ANY, ANY),
            (ANY, ANY, ANY),
        ):
            if key in index:
                return index[key]
        raise KeyError("price_seeds.yaml has no (*, *, *) row")


def parse_seeds(raw: Mapping[str, Any]) -> Seeds:
    """Checked on load: known platforms, formats and tiers, ``0 < p25 ≤ median ≤ p75``."""
    if raw.get("schema") != 1:
        raise ValueError("price_seeds.yaml: schema must be 1")
    formats = set(get_formats().codes())
    rows: list[Seed] = []
    seen: set[tuple[str, str, str]] = set()
    for entry in raw.get("cpm") or []:
        seed = Seed(
            str(entry["platform"]),
            str(entry["format"]),
            str(entry["tier"]),
            int(entry["p25"]),
            int(entry["median"]),
            int(entry["p75"]),
        )
        key = (seed.platform, seed.format, seed.tier)
        if seed.platform not in (ANY, *PLATFORM_CODES):
            raise ValueError(f"price_seeds.yaml: unknown platform {seed.platform}")
        if seed.format != ANY and seed.format not in formats:
            raise ValueError(f"price_seeds.yaml: unknown format {seed.format}")
        if seed.tier != ANY and seed.tier not in _TIERS:
            raise ValueError(f"price_seeds.yaml: unknown tier {seed.tier}")
        if not 0 < seed.p25 <= seed.median <= seed.p75:
            raise ValueError(f"price_seeds.yaml: {key} needs 0 < p25 <= median <= p75")
        if key in seen:
            raise ValueError(f"price_seeds.yaml: {key} twice")
        seen.add(key)
        rows.append(seed)
    if (ANY, ANY, ANY) not in seen:
        raise ValueError("price_seeds.yaml: the (*, *, *) row is required")
    ctr, conversion = raw.get("ctr") or {}, raw.get("conversion") or {}
    return Seeds(
        status=str(raw.get("status") or "PLACEHOLDER"),
        ctr_mean_bps=int(ctr["mean_bps"]),
        ctr_weight=int(ctr["weight"]),
        conversion_mean_bps=int(conversion["mean_bps"]),
        conversion_weight=int(conversion["weight"]),
        cpm=tuple(rows),
    )


@lru_cache(maxsize=1)
def load_seeds() -> Seeds:
    return parse_seeds(yaml.safe_load(_SEEDS.read_text(encoding="utf-8")))


# ---------------------------------------------------------------- benchmarks ---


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
class SettledCpm:
    platform: str
    format: str
    tier: str
    niche: str
    #: Paisa per 1,000 settle-day views.
    cpm: float


@dataclass(frozen=True, slots=True)
class Cell:
    platform: str
    format: str
    tier: str
    niche: str
    n: int
    p25: int
    median: int
    p75: int
    raw_median: int

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.platform, self.format, self.tier, self.niche)


def cell_rows(rows: Sequence[SettledCpm]) -> list[Cell]:
    """Every cell with at least one settled hire, shrunk towards its platform-format."""
    groups: dict[tuple[str, str, str, str], list[float]] = defaultdict(list)
    for row in rows:
        if row.cpm <= 0:
            continue
        groups[(row.platform, row.format, ANY, ANY)].append(row.cpm)
        if row.tier != ANY:
            groups[(row.platform, row.format, row.tier, ANY)].append(row.cpm)
            if row.niche != ANY:
                groups[(row.platform, row.format, row.tier, row.niche)].append(row.cpm)
    out: list[Cell] = []
    for key, values in sorted(groups.items()):
        platform, fmt, tier, niche = key
        raw = statistics.median(values)
        p25, p75 = percentile(values, 0.25), percentile(values, 0.75)
        if tier == ANY:
            median = raw
        else:
            base = statistics.median(groups[(platform, fmt, ANY, ANY)])
            median = (len(values) * raw + SHRINK_WEIGHT * base) / (len(values) + SHRINK_WEIGHT)
        scale = median / raw if raw > 0 else 1.0
        out.append(
            Cell(
                platform,
                fmt,
                tier,
                niche,
                len(values),
                round(p25 * scale),
                round(median),
                round(p75 * scale),
                round(raw),
            )
        )
    return out


@dataclass(frozen=True, slots=True)
class Band:
    """A CPM band (paisa per 1,000 views) and where it came from."""

    p25: int
    median: int
    p75: int
    #: ``SETTLED`` (≥ 30 settled hires in the cell) | ``SEED`` ("starting estimate").
    source: str
    #: Settled hires in the finest cell asked for.
    n: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "p25_paisa": self.p25,
            "median_paisa": self.median,
            "p75_paisa": self.p75,
            "source": self.source,
            "settled_hires": self.n,
        }


def choose_band(
    cells: Mapping[tuple[str, str, str, str], Any],
    seeds: Seeds,
    platform: str,
    fmt: str,
    tier: str,
    niche: str | None,
) -> Band:
    """The finest level with ≥ 30 settled hires, else the seed (``cells`` values need
    ``n``, ``cpm_p25_paisa``/``p25`` … attributes: a ``Cell`` or a ``PriceBenchmark``)."""
    keys = [
        (platform, fmt, tier, niche or ANY),
        (platform, fmt, tier, ANY),
        (platform, fmt, ANY, ANY),
    ]
    finest = cells.get(keys[0])
    for key in keys:
        cell = cells.get(key)
        if cell is not None and cell.n >= MIN_SETTLED:
            p25, median, p75 = _amounts(cell)
            return Band(p25, median, p75, "SETTLED", int(finest.n) if finest is not None else 0)
    seed = seeds.cpm_for(platform, fmt, tier)
    return Band(seed.p25, seed.median, seed.p75, "SEED", int(finest.n) if finest is not None else 0)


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


def beta_rate(mean_bps: int, weight: int, successes: float, trials: float) -> float:
    """A Beta posterior mean: the seed rate (``weight`` pseudo-trials) moved by data."""
    return (mean_bps / 10_000 * weight + max(0.0, successes)) / (weight + max(0.0, trials))


# ---------------------------------------------------------------------- job ---


async def _settled(db: AsyncSession) -> list[SettledCpm]:
    from app.hires.models import Hire, HireSettlement

    rows = (
        await db.execute(
            sa.select(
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
                Hire.platform.is_not(None),
            )
        )
    ).all()
    tiers = (
        {
            (row.creator_tenant_id, row.platform): row.tier
            for row in (
                await db.scalars(
                    sa.select(CreatorMetricModel).where(
                        CreatorMetricModel.creator_tenant_id.in_({r[0] for r in rows})
                    )
                )
            ).all()
        }
        if rows
        else {}
    )
    out = []
    for creator, platform, fmt, gross, views in rows:
        tier = tiers.get((creator, platform))
        band_name, niche = tier_parts(tier)
        out.append(SettledCpm(platform, fmt, band_name, niche, int(gross) * 1000 / int(views)))
    return out


async def write_benchmarks(db: AsyncSession, now: datetime | None = None) -> dict[str, Any]:
    now = now or utc_now()
    with allow_cross_tenant("price benchmarks: settled hires across shops"):
        cells = cell_rows(await _settled(db))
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
    return {
        "cells": len(cells),
        "answering": sum(1 for c in cells if c.n >= MIN_SETTLED),
        "removed": len(existing),
    }


async def price_benchmarks(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """02:45 Dhaka (after the view models at 02:15, which give each hire's tier)."""
    from app.db.session import system_session

    load_seeds()  # a broken seed file fails the job loudly, not a request
    async with system_session("hire intelligence: price benchmarks") as db:
        report = await write_benchmarks(db)
    log.info("price benchmarks", extra=report)
    return report


async def load_cells(db: AsyncSession) -> dict[tuple[str, str, str, str], PriceBenchmark]:
    """The whole table (one row per cell with a settled hire: small)."""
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
