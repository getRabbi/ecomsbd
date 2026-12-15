"""Stage B: the learned ranker's pure parts (V5 spec §4.5, Appendix A.9-A.10).

* **Feature hashing** into 2^18 buckets with ``blake2b(digest_size=8)`` (never
  Python's randomised ``hash()``), so a feature id is the same in every
  process, today and next year.
* **Heads**: ``open`` (impression → open) and ``take`` (open → take) are
  logistic regressions; ``sales`` (take → delivered orders in 30 days) is a
  Poisson regression with offset ``log(days_active / 30)`` so a contract
  younger than 30 days counts correctly.
* Every head also carries the **Stage A estimate as its base margin** (the
  logit of the listing's Beta posterior mean, or ``log(λ_u·κ_l)`` for sales):
  the hashed features cannot hold per-listing evidence, so the model learns
  how to correct Stage A (the affinity curve, crosses) rather than relearn it.
  Posterior buckets of the listing's own rates are therefore not features: they
  would duplicate the base margin and learn the winner's curse of what was shown.
* **Training**: AdaGrad SGD, L2 1e-6, learning rate 0.05, 3 epochs, streamed in
  chunks; weights in ``array('d')`` (2^18 doubles = 2 MB per head).
* Open/take heads train on the downsampled set unweighted and are
  **recalibrated** at serving: ``q = p / (p + (1 − p)/w)`` (He et al., ADKDD
  2014); evaluation weights negatives by ``1/w`` to measure the population.
* **Metrics**: normalised entropy ``NE = logloss / H(base rate)``, AUC,
  calibration ``Σp / Σy``.
* **Interleaving**: team-draft merge and a one-sided sign test.

Weights are stored as zlib-compressed sparse ``(uint32 index, float32 value)``
pairs: data, never a pickle.
"""

from __future__ import annotations

import hashlib
import math
import random
import struct
import zlib
from array import array
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from app.discovery.scoring import Item, Viewer, affinity, stage_a_predict
from app.discovery.vectors import unit_cosine

__all__ = [
    "ALL_HEADS",
    "BUCKETS",
    "CALIBRATION_PROMOTE",
    "HEADS",
    "NE_GAIN",
    "POISSON_HEADS",
    "SELLER_HEADS",
    "LinearHead",
    "Row",
    "auc",
    "base_margins",
    "beats",
    "calibration",
    "context_feature_ids",
    "evaluate",
    "featurize",
    "hash_feature",
    "head_ready",
    "listing_feature_ids",
    "loss_key",
    "normalised_entropy",
    "one_chunk",
    "pair_feature_ids",
    "recalibrate",
    "sampled_offset",
    "sign_test_p",
    "team_draft",
    "viewer_feature_ids",
]

BUCKET_BITS = 18
BUCKETS = 1 << BUCKET_BITS
HEADS = ("open", "take", "sales")
#: Analytics M5: the seller side. ``invite`` = the invite was accepted (logistic);
#: ``s_sales`` = delivered orders from that creator within 30 days (Poisson). A seller
#: head's sample has the seller as viewer and the creator workspace as the item.
SELLER_HEADS = ("invite", "s_sales")
ALL_HEADS = (*HEADS, *SELLER_HEADS)
POISSON_HEADS = ("sales", "s_sales")
LEARNING_RATE = 0.05
L2 = 1e-6
EPOCHS = 3
_EPS = 1e-7
_MAGIC = b"DSB1"


@lru_cache(maxsize=65_536)
def hash_feature(name: str) -> int:
    digest = hashlib.blake2b(name.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") & (BUCKETS - 1)


def _bucket(value: float, edges: Sequence[float]) -> int:
    for i, edge in enumerate(edges):
        if value < edge:
            return i
    return len(edges)


def _vigintile(value: float) -> int:
    return max(0, min(19, int((value + 1.0) * 10)))  # cosine → 0..19


def _decile(value: float) -> int:
    return max(0, min(9, int((value + 1.0) * 5)))  # cosine in [-1, 1] → 0..9


def listing_feature_ids(item: Item) -> tuple[int, ...]:
    """The listing's own hashed features (cache per listing per stats refresh)."""
    trust = -1 if item.seller_lb is None else _bucket(item.seller_lb, (0.5, 0.6, 0.7, 0.8))
    saturation = (
        -1
        if not item.capacity
        else _bucket(item.active_contracts / item.capacity, (0.25, 0.5, 0.75, 1.0))
    )
    names = (
        f"l:category={item.category}",
        f"l:price={_bucket(math.log10(max(1, item.price_paisa)), (4.0, 4.5, 5.0, 5.5, 6.0))}",
        f"l:rate={_bucket(item.rate_bps, (500, 800, 1000, 1500, 2000, 3000))}",
        f"l:cpo={_cpo_bucket(item)}",
        f"l:trust={trust}",
        f"l:age={_bucket(item.age_days, (1, 3, 7, 14, 30, 90))}",
        f"l:saturation={saturation}",
        f"l:discount={int(item.has_discount)}",
        f"l:deal={item.deal_mode}",
    )
    return tuple(hash_feature(name) for name in names)


def viewer_feature_ids(viewer: Viewer) -> tuple[int, ...]:
    """The creator's own hashed features (cache per request)."""
    names = (
        "bias",
        f"u:level={viewer.level}",
        f"u:delivered={_delivered_bucket(viewer)}",
        *(f"u:niche={niche}" for niche in viewer.niches[:3]),
    )
    return tuple(hash_feature(name) for name in names)


def context_feature_ids(
    *, surface: str, hour: int, weekday: int, platform: str, position: int
) -> tuple[int, ...]:
    names = (
        f"c:surface={surface}",
        f"c:hour={hour // 3}",
        f"c:weekday={weekday}",
        f"c:platform={platform}",
        f"c:position={min(position, 25)}",
    )
    return tuple(hash_feature(name) for name in names)


def _cpo_bucket(item: Item) -> int:
    return _bucket(item.per_delivered_paisa, (3_000, 6_000, 10_000, 20_000, 40_000))


def _delivered_bucket(viewer: Viewer) -> int:
    return _bucket(viewer.delivered, (1, 3, 10, 30))


def pair_feature_ids(viewer: Viewer, item: Item) -> tuple[int, ...]:
    """Crosses of one creator and one listing (§4.5)."""
    cos = _decile(unit_cosine(viewer.interest, item.sketch))
    niche = int(item.category in viewer.niches)
    overlap = bool(set(item.districts) & set(viewer.districts)) if item.districts else None
    names = (
        f"x:niche_cat={niche}|{item.category}",
        f"x:cos={cos}",
        f"x:cos20={_vigintile(unit_cosine(viewer.interest, item.sketch))}",
        f"x:cos_cat={cos}|{item.category}",
        f"x:cos_niche={cos}|{niche}",
        f"x:aff={_bucket(affinity(viewer, item), (0.5, 0.7, 0.9, 1.1, 1.3))}",
        f"x:level_deal={viewer.level}|{item.deal_mode}",
        f"x:district={overlap}",
        f"x:delivered_cpo={_delivered_bucket(viewer)}|{_cpo_bucket(item)}",
    )
    return tuple(hash_feature(name) for name in names)


def featurize(
    viewer: Viewer,
    item: Item,
    *,
    surface: str = "for_you",
    hour: int = 12,
    weekday: int = 0,
    platform: str = "web",
    position: int = 1,
    listing_ids: Sequence[int] | None = None,
    viewer_ids: Sequence[int] | None = None,
) -> list[int]:
    """The hashed feature ids of one (context, creator, listing) triple (§4.5).

    Position is a training feature and is 1 at serving (position-bias
    correction). Callers scoring many pairs pass the cached listing/viewer parts.
    """
    ids = {
        *(viewer_ids if viewer_ids is not None else viewer_feature_ids(viewer)),
        *(listing_ids if listing_ids is not None else listing_feature_ids(item)),
        *context_feature_ids(
            surface=surface, hour=hour, weekday=weekday, platform=platform, position=position
        ),
        *pair_feature_ids(viewer, item),
    }
    return sorted(ids)


@dataclass(slots=True)
class Row:
    """One training example: feature ids, label, sample weight, exposure days, base margin."""

    ids: Sequence[int]
    label: float
    weight: float = 1.0
    exposure_days: float = 30.0
    offset: float = 0.0


def one_chunk(rows: Sequence[Row]) -> Callable[[], list[Sequence[Row]]]:
    """``epochs_data`` for :meth:`LinearHead.train` over rows already in memory."""
    return lambda: [rows]


def _logit(p: float) -> float:
    q = min(1 - 1e-6, max(1e-6, p))
    return math.log(q / (1 - q))


def base_margins(viewer: Viewer, item: Item) -> dict[str, float]:
    """Stage A's full estimates (affinity included) as each head's base margin.

    The heads learn a residual on top of Stage A: with no evidence they serve
    Stage A's numbers, and every feature only moves them where data says so.
    """
    p_open, p_take, sales, _ = stage_a_predict(viewer, item)
    return {
        "open": _logit(p_open),
        "take": _logit(p_take),
        "sales": math.log(max(1e-6, sales)),
    }


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


class LinearHead:
    """A hashed linear model: logistic (``open``/``take``) or Poisson (``sales``)."""

    def __init__(self, head: str, weights: array[float] | None = None) -> None:
        if head not in ALL_HEADS:
            raise ValueError(f"unknown head {head!r}")
        self.head = head
        self.poisson = head in POISSON_HEADS
        self.w = weights if weights is not None else array("d", [0.0]) * BUCKETS

    def margin(self, ids: Sequence[int]) -> float:
        return float(sum(map(self.w.__getitem__, ids)))

    def predict(
        self, ids: Sequence[int], *, exposure_days: float = 30.0, offset: float = 0.0
    ) -> float:
        z = self.margin(ids) + offset
        if self.poisson:
            return math.exp(max(-20.0, min(8.0, z + math.log(max(1.0, exposure_days) / 30.0))))
        return _sigmoid(z)

    def train(
        self,
        epochs_data: Callable[[], Iterable[Sequence[Row]]],
        *,
        epochs: int = EPOCHS,
        learning_rate: float = LEARNING_RATE,
        l2: float = L2,
        use_weights: bool | None = None,
        acc: array[float] | None = None,
    ) -> int:
        """AdaGrad SGD over ``epochs`` passes of chunked rows; returns rows seen.

        ``acc`` (the squared-gradient sums) lets a caller stream chunks across
        several calls and keep one AdaGrad state (the nightly job).
        """
        weighted = self.poisson if use_weights is None else use_weights
        if acc is None:
            acc = array("d", [0.0]) * BUCKETS
        w = self.w
        seen = 0
        for _ in range(epochs):
            for chunk in epochs_data():
                for row in chunk:
                    prediction = self.predict(
                        row.ids, exposure_days=row.exposure_days, offset=row.offset
                    )
                    g = prediction - row.label
                    if weighted:
                        g *= row.weight
                    for i in row.ids:
                        grad = g + l2 * w[i]
                        acc[i] += grad * grad
                        w[i] -= learning_rate * grad / (math.sqrt(acc[i]) + 1e-8)
                    seen += 1
        return seen

    def to_bytes(self) -> bytes:
        pairs = [(i, v) for i, v in enumerate(self.w) if v != 0.0]
        out = bytearray(_MAGIC)
        out += struct.pack("<BI", ALL_HEADS.index(self.head), len(pairs))
        for index, value in pairs:
            out += struct.pack("<If", index, value)
        return zlib.compress(bytes(out), 6)

    @classmethod
    def from_bytes(cls, raw: bytes) -> LinearHead:
        data = zlib.decompress(raw)
        if data[:4] != _MAGIC:
            raise ValueError("not a discovery head")
        head_no, count = struct.unpack_from("<BI", data, 4)
        weights = array("d", [0.0]) * BUCKETS
        offset = 9
        for _ in range(count):
            index, value = struct.unpack_from("<If", data, offset)
            offset += 8
            if 0 <= index < BUCKETS:
                weights[index] = value
        return cls(ALL_HEADS[head_no], weights)


#: §4.5: a head turns on with ≥ 2,000 positive labels and ≥ 14 days of samples.
MIN_POSITIVE_LABELS = 2000
MIN_SAMPLE_DAYS = 14


def head_ready(
    positives: int,
    sample_days: int,
    *,
    min_positives: int = MIN_POSITIVE_LABELS,
    min_days: int = MIN_SAMPLE_DAYS,
) -> bool:
    return positives >= min_positives and sample_days >= min_days


def sampled_offset(base: float, keep_rate: float) -> float:
    """The base margin on the downsampled scale: ``logit + log(1/w)``.

    Negatives kept at rate ``w`` multiply the odds by ``1/w``. Training and
    serving a logistic head with this offset means a head with no evidence,
    after :func:`recalibrate`, returns Stage A's estimate exactly; the weights
    only learn residuals instead of the downsampling bias.
    """
    if keep_rate >= 1.0 or keep_rate <= 0.0:
        return base
    return base - math.log(keep_rate)


#: §4.5 promotion: NE (Poisson deviance for ``sales``) at least 1% better than the
#: reference on the validation day, calibration ``Σp/Σy`` within [0.9, 1.1].
NE_GAIN = 0.01
CALIBRATION_PROMOTE = (0.9, 1.1)


def loss_key(head: str) -> str:
    return "poisson_deviance" if head in POISSON_HEADS else "ne"


def beats(head: str, metrics: dict[str, float], reference: dict[str, float]) -> bool:
    """Whether a head's validation numbers earn it a place over ``reference`` (§4.5)."""
    key = loss_key(head)
    ours, theirs, cal = metrics.get(key), reference.get(key), metrics.get("calibration")
    if ours is None or theirs is None or cal is None:
        return False
    if any(math.isnan(v) for v in (ours, theirs, cal)):
        return False
    return (
        ours <= (1 - NE_GAIN) * theirs and CALIBRATION_PROMOTE[0] <= cal <= CALIBRATION_PROMOTE[1]
    )


def recalibrate(p: float, keep_rate: float) -> float:
    """A.9: ``q = p / (p + (1 − p)/w)``; w = 0.05, p = 0.30 → 0.021."""
    if keep_rate >= 1.0 or p <= 0.0:
        return p
    return p / (p + (1.0 - p) / keep_rate)


def _entropy(base: float) -> float:
    b = min(1 - _EPS, max(_EPS, base))
    return -(b * math.log(b) + (1 - b) * math.log(1 - b))


def normalised_entropy(
    predictions: Sequence[float], labels: Sequence[float], weights: Sequence[float] | None = None
) -> float:
    """A.10: weighted log loss over the entropy of the base rate (lower is better)."""
    ws = weights or [1.0] * len(labels)
    total = sum(ws)
    if total <= 0:
        return float("nan")
    loss = 0.0
    positives = 0.0
    for p, y, w in zip(predictions, labels, ws, strict=True):
        q = min(1 - _EPS, max(_EPS, p))
        loss -= w * (y * math.log(q) + (1 - y) * math.log(1 - q))
        positives += w * y
    base = positives / total
    entropy = _entropy(base)
    return (loss / total) / entropy if entropy > 0 else float("nan")


def auc(
    predictions: Sequence[float], labels: Sequence[float], weights: Sequence[float] | None = None
) -> float:
    """Weighted area under the ROC curve (ties count half)."""
    ws = weights or [1.0] * len(labels)
    order = sorted(range(len(predictions)), key=lambda i: predictions[i])
    pos_total = sum(w for y, w in zip(labels, ws, strict=True) if y > 0)
    neg_total = sum(w for y, w in zip(labels, ws, strict=True) if y <= 0)
    if pos_total <= 0 or neg_total <= 0:
        return float("nan")
    area = 0.0
    neg_below = 0.0
    i = 0
    while i < len(order):
        j = i
        tie_pos = tie_neg = 0.0
        while j < len(order) and predictions[order[j]] == predictions[order[i]]:
            k = order[j]
            if labels[k] > 0:
                tie_pos += ws[k]
            else:
                tie_neg += ws[k]
            j += 1
        area += tie_pos * (neg_below + tie_neg / 2)
        neg_below += tie_neg
        i = j
    return area / (pos_total * neg_total)


def calibration(
    predictions: Sequence[float], labels: Sequence[float], weights: Sequence[float] | None = None
) -> float:
    ws = weights or [1.0] * len(labels)
    expected = sum(p * w for p, w in zip(predictions, ws, strict=True))
    observed = sum(y * w for y, w in zip(labels, ws, strict=True))
    return expected / observed if observed > 0 else float("nan")


def evaluate(head: LinearHead, rows: Sequence[Row], *, keep_rate: float = 1.0) -> dict[str, float]:
    """NE, AUC and calibration on held-out rows, recalibrated, population-weighted."""
    predictions: list[float] = []
    labels: list[float] = []
    weights: list[float] = []
    for row in rows:
        p = head.predict(row.ids, exposure_days=row.exposure_days, offset=row.offset)
        if not head.poisson:
            p = recalibrate(p, keep_rate)
        predictions.append(p)
        labels.append(row.label)
        weights.append(row.weight)
    if not rows:
        return {"n": 0}
    metrics: dict[str, float] = {
        "n": float(len(rows)),
        "calibration": calibration(predictions, labels, weights),
    }
    if not head.poisson:
        metrics["ne"] = normalised_entropy(predictions, labels, weights)
        metrics["auc"] = auc(predictions, labels, weights)
    else:
        loss = sum(
            w * (p - y * math.log(max(p, _EPS)))
            for p, y, w in zip(predictions, labels, weights, strict=True)
        )
        metrics["poisson_deviance"] = loss / max(sum(weights), _EPS)
    return metrics


def team_draft(
    a: Sequence[str], b: Sequence[str], k: int, rng: random.Random
) -> tuple[list[str], dict[str, str]]:
    """Team-draft interleaving: the team with fewer picks (coin on ties) picks next."""
    merged: list[str] = []
    team: dict[str, str] = {}
    picks = {"A": 0, "B": 0}
    lists = {"A": list(a), "B": list(b)}
    cursor = {"A": 0, "B": 0}

    def _next(name: str) -> str | None:
        source = lists[name]
        while cursor[name] < len(source) and source[cursor[name]] in team:
            cursor[name] += 1
        return source[cursor[name]] if cursor[name] < len(source) else None

    while len(merged) < k:
        if picks["A"] != picks["B"]:
            name = "A" if picks["A"] < picks["B"] else "B"
        else:
            name = "A" if rng.random() < 0.5 else "B"
        candidate = _next(name)
        if candidate is None:
            name = "B" if name == "A" else "A"
            candidate = _next(name)
            if candidate is None:
                break
        merged.append(candidate)
        team[candidate] = name
        picks[name] += 1
    return merged, team


def sign_test_p(wins: int, losses: int) -> float:
    """One-sided P(X ≥ wins) for X ~ Binomial(wins + losses, 1/2)."""
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(wins, n + 1))
    return tail / 2**n
