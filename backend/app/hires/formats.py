"""Placement formats (``formats.yaml``, V6 spec §2.2, WP-H0.2).

The catalogue is data: which platforms a format runs on, which pricing models it
allows, which proofs a deliverable needs, its default SLA and on-screen minimum.
CPM is permitted only on a format's ``cpm_platforms`` (never on a platform without
an API, spec H3); at hire time the platform manifest and the creator's live
connection decide too (ADR 0010).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

__all__ = [
    "API_PLATFORMS",
    "CPM_MODELS",
    "PLATFORMS",
    "PRICING_MODELS",
    "Format",
    "FormatCatalogue",
    "get_formats",
]

_FILE = Path(__file__).resolve().parent / "formats.yaml"

PRICING_MODELS = ("FLAT", "CPM", "FLAT_PLUS_CPM", "CPC", "CPA", "HYBRID")
#: Models whose amount depends on views: allowed only with API-verified views.
CPM_MODELS = frozenset({"CPM", "FLAT_PLUS_CPM"})
#: Platforms with an API that can report views (manifests decide which are live).
API_PLATFORMS = ("youtube", "facebook_page", "instagram", "tiktok")
#: Every platform a deliverable can be on; the rest never carry CPM.
PLATFORMS = (*API_PLATFORMS, "facebook_profile", "facebook_group", "whatsapp")


@dataclass(frozen=True, slots=True)
class Format:
    code: str
    name_en: str
    name_bn: str
    platforms: tuple[str, ...]
    pricing: tuple[str, ...]
    cpm_platforms: tuple[str, ...]
    proofs: tuple[str, ...]
    sla_days: int
    min_on_screen_seconds: int | None = None
    segment_seconds: tuple[int, int] | None = None
    positions: tuple[str, ...] = ()
    publishes: bool = True
    licensed: bool = False
    bundle: bool = False

    def allows(self, model: str, platform: str | None) -> bool:
        """``model`` may price this format on ``platform`` (``None`` = no platform, UGC)."""
        if model not in self.pricing:
            return False
        if self.platforms and platform not in self.platforms:
            return False
        if not self.platforms and platform is not None:
            return False
        if model in CPM_MODELS:
            return platform in self.cpm_platforms
        return True

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name_en": self.name_en,
            "name_bn": self.name_bn,
            "platforms": list(self.platforms),
            "pricing": list(self.pricing),
            "cpm_platforms": list(self.cpm_platforms),
            "proofs": list(self.proofs),
            "sla_days": self.sla_days,
            "min_on_screen_seconds": self.min_on_screen_seconds,
            "segment_seconds": list(self.segment_seconds) if self.segment_seconds else None,
            "positions": list(self.positions),
            "publishes": self.publishes,
            "licensed": self.licensed,
            "bundle": self.bundle,
        }


class FormatCatalogue:
    def __init__(self, formats: list[Format]) -> None:
        self._by_code = {f.code: f for f in formats}
        self.formats = tuple(formats)

    def get(self, code: str) -> Format | None:
        return self._by_code.get(code)

    def require(self, code: str) -> Format:
        found = self._by_code.get(code)
        if found is None:
            raise KeyError(code)
        return found

    def codes(self) -> tuple[str, ...]:
        return tuple(self._by_code)


def _format(raw: dict[str, Any]) -> Format:
    code = str(raw["code"])
    platforms = tuple(str(p) for p in raw.get("platforms") or ())
    pricing = tuple(str(m) for m in raw["pricing"])
    cpm_platforms = tuple(str(p) for p in raw.get("cpm_platforms") or ())
    unknown_platforms = set(platforms) - set(PLATFORMS)
    if unknown_platforms:
        raise ValueError(f"{code}: unknown platforms {sorted(unknown_platforms)}")
    unknown_models = set(pricing) - set(PRICING_MODELS)
    if unknown_models:
        raise ValueError(f"{code}: unknown pricing models {sorted(unknown_models)}")
    if not set(cpm_platforms) <= set(platforms) or not set(cpm_platforms) <= set(API_PLATFORMS):
        raise ValueError(f"{code}: cpm_platforms must be API platforms the format runs on")
    if bool(CPM_MODELS & set(pricing)) != bool(cpm_platforms):
        raise ValueError(f"{code}: CPM pricing needs cpm_platforms and the other way round")
    segment = raw.get("segment_seconds")
    return Format(
        code=code,
        name_en=str(raw["name_en"]),
        name_bn=str(raw["name_bn"]),
        platforms=platforms,
        pricing=pricing,
        cpm_platforms=cpm_platforms,
        proofs=tuple(str(p) for p in raw["proofs"]),
        sla_days=int(raw["sla_days"]),
        min_on_screen_seconds=(
            int(raw["min_on_screen_seconds"]) if raw.get("min_on_screen_seconds") else None
        ),
        segment_seconds=(int(segment[0]), int(segment[1])) if segment else None,
        positions=tuple(str(p) for p in raw.get("positions") or ()),
        publishes=bool(raw.get("publishes", True)),
        licensed=bool(raw.get("licensed", False)),
        bundle=bool(raw.get("bundle", False)),
    )


@lru_cache(maxsize=1)
def get_formats() -> FormatCatalogue:
    raw = yaml.safe_load(_FILE.read_text(encoding="utf-8"))
    if raw.get("schema") != 1:
        raise ValueError("formats.yaml: unknown schema")
    formats = [_format(item) for item in raw["formats"]]
    if len({f.code for f in formats}) != len(formats):
        raise ValueError("formats.yaml: duplicate format code")
    return FormatCatalogue(formats)
