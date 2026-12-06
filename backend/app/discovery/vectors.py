"""Vector arithmetic in pure Python (V5 spec §4.7; no numpy, §4.6).

* Full provider vectors (1024-d for bge-m3) are stored as little-endian
  float16 bytes (2,048 B each).
* Every in-Python similarity uses a **128-d sketch**: a fixed-seed Gaussian
  random projection of the full vector, L2-normalised (Johnson-Lindenstrauss:
  cosines are preserved to within a few hundredths at this size). The seed
  and size are pinned by ``SKETCH_VERSION``; changing either is a new version
  and every sketch is recomputed.
* Degraded mode (no provider, over budget): a category's fallback sketch is a
  fixed Gaussian vector seeded by its slug, so listings of one category sit
  together and feeds keep working with zero external calls.

Dot products use ``sum(map(operator.mul, a, b))`` (the loop runs in C).
"""

from __future__ import annotations

import hashlib
import math
import operator
import random
import struct
from array import array
from collections.abc import Iterable, Sequence
from functools import lru_cache

__all__ = [
    "FULL_DIM",
    "SKETCH_DIM",
    "SKETCH_VERSION",
    "Vector",
    "cosine",
    "dot",
    "fallback_sketch",
    "mean",
    "normalise",
    "pack_f16",
    "sketch_of",
    "unit_cosine",
    "unpack_f16",
]

FULL_DIM = 1024
SKETCH_DIM = 128
SKETCH_VERSION = 1
_PROJECTION_SEED = 20261207

Vector = Sequence[float]


def dot(a: Vector, b: Vector) -> float:
    return float(sum(map(operator.mul, a, b)))


def normalise(values: Iterable[float]) -> array[float]:
    out = array("d", values)
    norm = math.sqrt(dot(out, out))
    if norm > 0:
        for i in range(len(out)):
            out[i] /= norm
    return out


def cosine(a: Vector | None, b: Vector | None) -> float:
    """Cosine of two vectors; both sketches are unit length, so this is a dot."""
    if a is None or b is None or len(a) != len(b) or not len(a):
        return 0.0
    na = math.sqrt(dot(a, a))
    nb = math.sqrt(dot(b, b))
    if na == 0 or nb == 0:
        return 0.0
    return max(-1.0, min(1.0, dot(a, b) / (na * nb)))


def unit_cosine(a: Vector | None, b: Vector | None) -> float:
    """Cosine of two vectors already of unit length (sketches, interests): a dot."""
    if a is None or b is None or len(a) != len(b):
        return 0.0
    value = sum(map(operator.mul, a, b))
    return -1.0 if value < -1.0 else (1.0 if value > 1.0 else float(value))


def mean(vectors: Sequence[Vector]) -> array[float] | None:
    """Element-wise mean, L2-normalised; ``None`` for no vectors."""
    usable = [v for v in vectors if v is not None and len(v)]
    if not usable:
        return None
    size = len(usable[0])
    total = array("d", [0.0]) * size
    for vector in usable:
        if len(vector) != size:
            continue
        for i, value in enumerate(vector):
            total[i] += value
    return normalise(total)


def pack_f16(values: Vector) -> bytes:
    """Little-endian IEEE float16 (values outside ±65504 are clamped)."""
    clamped = [max(-65504.0, min(65504.0, float(v))) for v in values]
    return struct.pack(f"<{len(clamped)}e", *clamped)


def unpack_f16(raw: bytes | None) -> array[float] | None:
    if not raw:
        return None
    count = len(raw) // 2
    return array("d", struct.unpack(f"<{count}e", raw[: count * 2]))


@lru_cache(maxsize=4)
def _projection(input_dim: int, version: int = SKETCH_VERSION) -> tuple[array[float], ...]:
    """``SKETCH_DIM`` rows of ``input_dim`` N(0, 1) draws from a fixed seed."""
    rng = random.Random(_PROJECTION_SEED * 31 + input_dim * 7 + version)  # noqa: S311 - seeded, not security
    return tuple(
        array("d", (rng.gauss(0.0, 1.0) for _ in range(input_dim))) for _ in range(SKETCH_DIM)
    )


def sketch_of(vector: Vector) -> array[float]:
    """The 128-d unit sketch of a full vector (any input size)."""
    rows = _projection(len(vector))
    return normalise(dot(row, vector) for row in rows)


@lru_cache(maxsize=256)
def _fallback(slug: str) -> tuple[float, ...]:
    seed = int.from_bytes(hashlib.blake2b(slug.encode(), digest_size=8).digest(), "big")
    rng = random.Random(seed)  # noqa: S311 - seeded, not security
    return tuple(normalise(rng.gauss(0.0, 1.0) for _ in range(SKETCH_DIM)))


def fallback_sketch(slug: str) -> array[float]:
    """A category's fixed vector in sketch space (degraded mode)."""
    return array("d", _fallback(slug or "uncategorised"))
