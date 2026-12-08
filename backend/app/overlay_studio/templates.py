"""Overlay templates (``templates.yaml``, V6 spec §5, §6.1, WP-H3.2).

A template is a layout per canvas size (1920×1080 and 1080×1920): boxes, the
photo, text slots and the QR. The clients draw it into a PNG (web canvas, Flutter
``RepaintBoundary.toImage``): the server needs no image library. Checked when
loaded: every element inside its canvas, known types, slots and colours.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

__all__ = ["KINDS", "SIZES", "TEXT_SLOTS", "OverlayTemplates", "get_templates"]

_FILE = Path(__file__).resolve().parent / "templates.yaml"
KINDS = ("LOWER_THIRD", "CORNER", "TOP_BANNER", "END_CARD")
TEXT_SLOTS = ("title", "price", "code_line", "cta", "message", "link")
SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920)}
_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?")
_TYPES = {"rect", "image", "text", "qr"}


def _check(code: str, aspect: str, element: dict[str, Any]) -> None:
    width, height = SIZES[aspect]
    kind = element.get("type")
    where = f"{code} {aspect} {kind}"
    if kind not in _TYPES:
        raise ValueError(f"{where}: unknown element type")
    x, y, w, h = (int(element[k]) for k in ("x", "y", "w", "h"))
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > width or y + h > height:
        raise ValueError(f"{where}: outside the canvas")
    if kind == "rect" and not _COLOUR.fullmatch(str(element.get("fill"))):
        raise ValueError(f"{where}: fill colour")
    if kind == "image" and element.get("slot") != "photo":
        raise ValueError(f"{where}: an image shows the photo")
    if kind == "text":
        if element.get("slot") not in TEXT_SLOTS:
            raise ValueError(f"{where}: unknown text slot")
        if not _COLOUR.fullmatch(str(element.get("color"))):
            raise ValueError(f"{where}: text colour")
        if element.get("align") not in ("left", "center", "right"):
            raise ValueError(f"{where}: align")
        if not 12 <= int(element["size"]) <= int(element["h"]) + 40:
            raise ValueError(f"{where}: font size")
    if kind == "qr" and w != h:
        raise ValueError(f"{where}: a QR box is square")


class OverlayTemplates:
    def __init__(self, raw: dict[str, Any]) -> None:
        if raw.get("schema") != 1:
            raise ValueError("templates.yaml: unknown schema")
        sizes = {k: tuple(v) for k, v in raw["sizes"].items()}
        if sizes != SIZES:
            raise ValueError("templates.yaml: sizes are 16:9 1920×1080 and 9:16 1080×1920")
        self.items: list[dict[str, Any]] = []
        for item in raw["templates"]:
            code = str(item["code"])
            if item["kind"] not in KINDS:
                raise ValueError(f"{code}: unknown kind")
            if set(item["layouts"]) != set(SIZES):
                raise ValueError(f"{code}: a layout for each size")
            for aspect, elements in item["layouts"].items():
                for element in elements:
                    _check(code, aspect, element)
            self.items.append(item)
        if len({i["code"] for i in self.items}) != len(self.items):
            raise ValueError("templates.yaml: duplicate code")

    def as_list(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self.items]

    def codes(self) -> list[str]:
        return [str(item["code"]) for item in self.items]

    def for_format(self, fmt: str | None) -> list[str]:
        """Templates that fit a hire's format first (all of them otherwise)."""
        fitting = [str(i["code"]) for i in self.items if fmt in (i.get("formats") or ())]
        return fitting or self.codes()


@lru_cache(maxsize=1)
def get_templates() -> OverlayTemplates:
    return OverlayTemplates(yaml.safe_load(_FILE.read_text(encoding="utf-8")))
