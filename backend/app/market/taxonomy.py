"""The marketplace taxonomy (``taxonomy.yaml``, WP-M1.2)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

__all__ = [
    "Category",
    "Taxonomy",
    "fold",
    "get_taxonomy",
]

_FILE = Path(__file__).resolve().parent / "taxonomy.yaml"


def fold(text: str | None) -> str:
    """Lower-case, NFC, single spaces: how listing text is matched and searched."""
    if not text:
        return ""
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


@dataclass(frozen=True, slots=True)
class Category:
    slug: str
    name_en: str
    name_bn: str
    synonyms: tuple[str, ...]
    prohibited: bool
    parent: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name_en": self.name_en,
            "name_bn": self.name_bn,
            "parent": self.parent,
            "prohibited": self.prohibited,
        }


@dataclass(frozen=True, slots=True)
class Taxonomy:
    version: int
    categories: tuple[Category, ...]
    prohibited_keywords: tuple[str, ...]

    def get(self, slug: str | None) -> Category | None:
        return next((c for c in self.categories if c.slug == slug), None)

    def listable(self) -> tuple[Category, ...]:
        return tuple(c for c in self.categories if not c.prohibited)

    def is_listable(self, slug: str | None) -> bool:
        category = self.get(slug)
        return category is not None and not category.prohibited

    def prohibited_hits(self, text: str) -> list[str]:
        """Prohibited keywords found in ``text`` as whole words."""
        folded = fold(text)
        hits: list[str] = []
        for keyword in self.prohibited_keywords:
            needle = fold(keyword)
            if needle and _whole_word(needle).search(folded):
                hits.append(keyword)
        return hits

    def search_words(self, slug: str | None) -> str:
        category = self.get(slug)
        if category is None:
            return ""
        return " ".join(fold(w) for w in (category.name_en, category.name_bn, *category.synonyms))


@lru_cache(maxsize=512)
def _whole_word(needle: str) -> re.Pattern[str]:
    # Word edges that work for Bangla too: not preceded/followed by a letter,
    # a digit or a Bangla combining sign.
    return re.compile(rf"(?<![\wঀ-৿]){re.escape(needle)}(?![\wঀ-৿])")


@lru_cache(maxsize=1)
def get_taxonomy() -> Taxonomy:
    raw = yaml.safe_load(_FILE.read_text(encoding="utf-8"))
    categories = tuple(
        Category(
            slug=str(item["slug"]),
            name_en=str(item["name_en"]),
            name_bn=str(item["name_bn"]),
            synonyms=tuple(str(word) for word in item.get("synonyms") or ()),
            prohibited=bool(item.get("prohibited", False)),
            parent=item.get("parent"),
        )
        for item in raw["categories"]
    )
    return Taxonomy(
        version=int(raw.get("version", 1)),
        categories=categories,
        prohibited_keywords=tuple(str(word) for word in raw.get("prohibited_keywords") or ()),
    )
