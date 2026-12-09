"""Predicted views per creator, platform and format (V6 spec §4.1, Appendix A.2). Pure.

For each (creator, platform): the verified day-7 views of the last ``n ≤ 20``
videos, ``ln(views) ~ Normal(μ, σ²)``. The prior is the creator's **tier**
(platform × follower band × niche): ``μ0`` = the median log-views of the tier's
videos, weight ``n0 = 4`` pseudo-videos. Posterior
``μ̂ = (n0·μ0 + n·mean(ln v)) / (n0 + n)``; ``σ̂`` = the sample sd (the tier's
when ``n < 3``). Reported: median ``e^μ̂``, P25 ``e^(μ̂ − 0.674σ̂)``,
P10/P90 ``e^(μ̂ ∓ 1.282σ̂)`` (and P75 for the price band).

A tier with too few videos or creators backs off to ``platform:BAND:*`` and then
to ``platform:*:*``. No verified reading of the creator's own → no prediction
(a tier is never shown as if it were the creator).

Formats: the **content factor** says how many views the platform will count for
the content of that format (a Short ≈ the platform's Short/all median ratio; the
rest = the video's or post's own views), learned per platform and format from
settled hires once 30 exist; the **exposure share** says who of those viewers sees
the placement (mid-roll segment 0.6 retention, overlays their on-screen share).
Predicted placement views = content views × exposure share. Predictions rank and
advise; they never change an amount (V6 invariant 8).
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

__all__ = [
    "BANDS",
    "EXPOSURE",
    "LAST_N",
    "N0",
    "Factors",
    "Prediction",
    "Prior",
    "Sample",
    "band",
    "build_priors",
    "factors_for",
    "posterior",
    "prior_for",
    "tier_key",
]

N0 = 4
LAST_N = 20
MIN_SD_VIDEOS = 3
#: A tier (or band) prior needs this many videos from this many creators.
MIN_TIER_VIDEOS = 10
MIN_TIER_CREATORS = 3
#: Only when neither the creator nor any tier has three videos (labelled ``prior_key`` None).
DEFAULT_SIGMA = 0.8
Z10 = 1.282
Z25 = 0.674
#: Follower bands (BD creator market): lower bound of each.
BANDS: tuple[tuple[str, int], ...] = (
    ("NANO", 0),
    ("MICRO", 10_000),
    ("MID", 50_000),
    ("MACRO", 200_000),
    ("MEGA", 1_000_000),
)
SHORT_KINDS = frozenset({"short", "reel"})
#: Who of the content's viewers sees the placement (priors; the API cannot measure it).
EXPOSURE: dict[str, float | None] = {
    "MIDROLL_SEGMENT": 0.6,
    "DEDICATED_VIDEO": 1.0,
    "SHORT_VIDEO": 1.0,
    "OVERLAY_LOWER_THIRD": 0.6,
    "OVERLAY_CORNER": 0.7,
    "OVERLAY_TOP_BANNER": 0.6,
    "END_CARD": 0.3,
    "PINNED_LINK": 0.2,
    "STORY_SET": 1.0,
    "LIVE_SHOUTOUT": 1.0,
    "LIVE_SELLING": 1.0,
    "UGC_ASSET": None,
    "GIVEAWAY": 1.0,
    "BUNDLE": 1.0,
}
#: Settled hires a (platform, format) needs before its learned content factor is used.
MIN_LEARNED = 30


def band(followers: int | None) -> str:
    value = int(followers or 0)
    out = BANDS[0][0]
    for name, floor in BANDS:
        if value >= floor:
            out = name
    return out


def tier_key(platform: str, band_name: str, niche: str | None) -> str:
    return f"{platform}:{band_name}:{niche or '*'}"


def _back_off(key: str) -> list[str]:
    platform, band_name, _niche = key.split(":", 2)
    return [key, f"{platform}:{band_name}:*", f"{platform}:*:*"]


@dataclass(frozen=True, slots=True)
class Sample:
    """One creator's verified readings on one platform (newest first)."""

    creator: str
    platform: str
    followers: int | None
    niche: str | None
    views: tuple[int, ...]

    @property
    def tier(self) -> str:
        return tier_key(self.platform, band(self.followers), self.niche)

    def logs(self) -> list[float]:
        return [math.log(v) for v in self.views[:LAST_N] if v > 0]


@dataclass(frozen=True, slots=True)
class Prior:
    key: str
    mu: float
    sigma: float | None
    videos: int
    creators: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "mu": round(self.mu, 6),
            "sigma": None if self.sigma is None else round(self.sigma, 6),
            "videos": self.videos,
            "creators": self.creators,
        }

    @classmethod
    def from_dict(cls, key: str, raw: Mapping[str, Any]) -> Prior:
        sigma = raw.get("sigma")
        return cls(
            key,
            float(raw["mu"]),
            None if sigma is None else float(sigma),
            int(raw.get("videos", 0)),
            int(raw.get("creators", 0)),
        )


def build_priors(samples: Iterable[Sample]) -> dict[str, Prior]:
    """Tier, band and platform priors from every creator's last ``n`` log-views."""
    pools: dict[str, list[float]] = defaultdict(list)
    creators: dict[str, set[str]] = defaultdict(set)
    for sample in samples:
        logs = sample.logs()
        if not logs:
            continue
        for key in _back_off(sample.tier):
            pools[key].extend(logs)
            creators[key].add(sample.creator)
    out: dict[str, Prior] = {}
    for key, logs in pools.items():
        coarse = key.endswith(":*:*")
        if not coarse and (len(logs) < MIN_TIER_VIDEOS or len(creators[key]) < MIN_TIER_CREATORS):
            continue
        sigma = statistics.stdev(logs) if len(logs) >= MIN_SD_VIDEOS else None
        out[key] = Prior(key, statistics.median(logs), sigma, len(logs), len(creators[key]))
    return out


def prior_for(tier: str, priors: Mapping[str, Prior]) -> Prior | None:
    for key in _back_off(tier):
        if key in priors:
            return priors[key]
    return None


@dataclass(frozen=True, slots=True)
class Prediction:
    mu: float
    sigma: float
    n: int
    p10: int
    p25: int
    median: int
    p75: int
    p90: int

    @classmethod
    def of(cls, mu: float, sigma: float, n: int, factor: float = 1.0) -> Prediction:
        def q(z: float) -> int:
            return round(math.exp(mu + z * sigma) * factor)

        return cls(mu, sigma, n, q(-Z10), q(-Z25), q(0.0), q(Z25), q(Z10))

    def scaled(self, factor: float) -> Prediction:
        return Prediction.of(self.mu, self.sigma, self.n, factor)

    def quantiles(self) -> dict[str, int]:
        return {
            "p10": self.p10,
            "p25": self.p25,
            "median": self.median,
            "p75": self.p75,
            "p90": self.p90,
        }


def posterior(logs: Sequence[float], prior: Prior | None) -> Prediction | None:
    """§4.1: shrink the creator's mean log-views towards the tier with ``n0 = 4``."""
    n = len(logs)
    if n == 0:
        return None
    mean = sum(logs) / n
    mu = mean if prior is None else (N0 * prior.mu + n * mean) / (N0 + n)
    if n >= MIN_SD_VIDEOS:
        sigma = statistics.stdev(logs)
    elif prior is not None and prior.sigma is not None:
        sigma = prior.sigma
    else:
        sigma = DEFAULT_SIGMA
    return Prediction.of(mu, sigma, n)


# ----------------------------------------------------------------- formats ---


@dataclass(frozen=True, slots=True)
class Factors:
    #: Views the platform will count for this format's content, × the model median.
    content: float
    #: Share of those viewers who see the placement.
    exposure: float
    #: ``True`` when ``content`` comes from ≥ 30 settled hires.
    learned: bool

    @property
    def placement(self) -> float:
        return self.content * self.exposure


def factors_for(fmt: str, platform: str, learned: Mapping[str, Any]) -> Factors | None:
    """``None`` for a format with no views of its own (UGC: the seller posts it).

    ``learned``: ``{"<platform>:<FORMAT>": {"factor": f, "n": k}, "<platform>:SHORT":
    {"factor": r, ...}}`` as the nightly job wrote it.
    """
    exposure = EXPOSURE.get(fmt, 1.0)
    if exposure is None:
        return None
    hit = learned.get(f"{platform}:{fmt}") or {}
    if int(hit.get("n") or 0) >= MIN_LEARNED and float(hit.get("factor") or 0) > 0:
        return Factors(float(hit["factor"]), exposure, True)
    content = 1.0
    if fmt == "SHORT_VIDEO":
        short = learned.get(f"{platform}:SHORT") or {}
        content = float(short.get("factor") or 1.0)
    return Factors(content, exposure, False)


def short_ratio(short_views: Sequence[int], other_views: Sequence[int]) -> float | None:
    """Median Short views ÷ median views of everything else on a platform (≥ 30 each)."""
    if len(short_views) < MIN_LEARNED or len(other_views) < MIN_LEARNED:
        return None
    other = statistics.median(other_views)
    return statistics.median(short_views) / other if other > 0 else None


def learned_factor(pairs: Sequence[tuple[int, int]]) -> float | None:
    """Median of settle-day views ÷ the creator's model median, from ≥ 30 settled hires."""
    ratios = [v / m for v, m in pairs if v > 0 and m > 0]
    return statistics.median(ratios) if len(ratios) >= MIN_LEARNED else None
