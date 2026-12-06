"""PostgreSQL bytes per row: estimated from the models, or measured.

The estimate follows PostgreSQL's storage rules closely enough for a budget
(± 20 %): a heap tuple is a 23-byte header plus a null bitmap, rounded up to
8, then each column at its type's alignment, rounded to 8, plus a 4-byte line
pointer; every index (primary key, unique constraints, ``index=True``) adds an
8-byte index tuple header plus its key columns, rounded to 8, plus a line
pointer, on leaf pages filled to 90 %. Variable-width columns use a typical
length (:data:`WIDTH_HINTS`, else :func:`_default_text_width`). Rows that are
updated in place (the rollup's daily counters) carry dead versions until
vacuum: :data:`CHURN` multiplies those.

:func:`measure` replaces the estimate with ``pg_total_relation_size`` divided
by the live row count wherever a table has enough rows to mean something.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import sqlalchemy as sa

__all__ = [
    "CHURN",
    "WIDTH_HINTS",
    "RowSize",
    "estimate",
    "estimate_all",
    "measure",
]

PAGE = 8192
PAGE_HEADER = 24
HEAP_HEADER = 23
LINE_POINTER = 4
INDEX_TUPLE_HEADER = 8
LEAF_FILL = 0.90
#: A table needs this many live rows before a measured size replaces the estimate.
MIN_MEASURED_ROWS = 200

#: Typical stored length of variable-width columns, in bytes (before the
#: varlena header). Values from the code that writes them.
WIDTH_HINTS: dict[tuple[str, str], int] = {
    # app/discovery/features.py hashes ~30 features into a JSON int list.
    ("discovery_samples", "feature_ids"): 180,
    ("discovery_samples", "model_version"): 14,
    ("discovery_samples", "head"): 4,
    ("discovery_item_daily", "entity_type"): 7,
    ("discovery_item_daily", "surface"): 7,
    ("discovery_interactions", "kind"): 6,
    ("discovery_interactions", "reason"): 0,
    ("discovery_interactions", "surface"): 7,
    # fp16 1024-d vector (spec A.14) + 64-byte sketch.
    ("discovery_embeddings", "vector"): 2048,
    ("discovery_embeddings", "sketch"): 64,
    ("discovery_embeddings", "model"): 22,
    ("discovery_embeddings", "text_hash"): 64,
    ("market_link_clicks", "ip_hash"): 32,
    ("market_link_clicks", "vid_hash"): 32,
    ("market_link_clicks", "ua_family"): 8,
    ("market_link_clicks", "referrer_host"): 14,
    ("market_messages", "body"): 90,
    ("market_messages", "body_masked"): 90,
    ("outbox_events", "topic"): 24,
    ("outbox_events", "payload"): 200,
    ("outbox_events", "dedupe_key"): 40,
    ("outbox_events", "last_error"): 0,
    ("outbox_events", "locked_by"): 0,
    ("outbox_events", "trace_id"): 32,
    ("notifications", "title"): 40,
    ("notifications", "body"): 120,
    ("market_commission_transitions", "reason_code"): 16,
    ("market_commission_transitions", "business_key"): 60,
    ("market_commission_transitions", "amounts"): 120,
    ("market_journal_entries", "business_key"): 60,
    ("market_journal_entries", "memo"): 30,
    ("market_order_attributions", "evidence"): 120,
    ("market_contracts", "terms_snapshot"): 600,
    ("orders", "delivery_address_raw"): 70,
    ("orders", "delivery_address_normalized"): 70,
    ("chat_messages", "text"): 160,
}

#: Dead-tuple factor for tables whose rows are updated many times a day.
CHURN: dict[str, float] = {
    "discovery_item_daily": 1.6,  # every 5-minute rollup adds to today's counters
    "discovery_entity_stats": 1.5,  # rewritten nightly
    "outbox_events": 1.3,  # PENDING -> PROCESSING -> DONE
    "market_threads": 1.5,  # unread counters on every message
}

_FIXED: dict[type[Any], tuple[int, int]] = {
    sa.Uuid: (16, 1),
    sa.BigInteger: (8, 8),
    sa.SmallInteger: (2, 2),
    sa.Integer: (4, 4),
    sa.Boolean: (1, 1),
    sa.Date: (4, 4),
    sa.DateTime: (8, 8),
    sa.Float: (8, 8),
}


@dataclass(frozen=True, slots=True)
class RowSize:
    """Bytes one row costs on disk, heap and indexes together."""

    table: str
    heap: int
    indexes: int
    churn: float = 1.0
    measured: bool = False

    @property
    def total(self) -> int:
        return math.ceil((self.heap + self.indexes) * self.churn)


def _align(offset: int, alignment: int) -> int:
    return offset + (-offset % alignment)


def _default_text_width(column: sa.Column[Any]) -> int:
    length = getattr(column.type, "length", None)
    if isinstance(column.type, sa.Enum):
        return 8
    if length is None:
        return 48
    # Codes and statuses are short; free text fills about half its limit.
    return min(int(length), 12) if length <= 40 else min(int(length) // 2, 120)


def _base_type(column: sa.Column[Any]) -> sa.types.TypeEngine[Any]:
    kind = column.type
    impl = getattr(kind, "impl", None)
    if isinstance(impl, sa.types.TypeEngine):
        return impl
    return kind


def column_width(table: str, column: sa.Column[Any]) -> tuple[int, int]:
    """``(bytes, alignment)`` one value of ``column`` takes in a heap tuple."""
    kind = _base_type(column)
    for cls, width in _FIXED.items():
        if isinstance(kind, cls):
            return width
    if isinstance(kind, sa.Numeric):
        return (8, 4)
    hint = WIDTH_HINTS.get((table, column.name))
    if hint is not None and hint == 0:
        return (0, 1)  # usually NULL: costs a bit in the null bitmap only
    if isinstance(kind, sa.JSON | sa.LargeBinary):
        size = hint if hint is not None else 64
    else:
        size = hint if hint is not None else _default_text_width(column)
    # Short varlena (< 127 bytes) has a 1-byte header and no alignment;
    # longer values a 4-byte header, int-aligned.
    return (size + 1, 1) if size < 127 else (size + 4, 4)


def _tuple_bytes(table: str, columns: list[sa.Column[Any]], header: int) -> int:
    offset = header
    for column in columns:
        width, alignment = column_width(table, column)
        if width == 0:
            continue
        offset = _align(offset, alignment) + width
    return _align(offset, 8)


def _index_column_sets(table: sa.Table) -> list[list[sa.Column[Any]]]:
    sets: list[list[sa.Column[Any]]] = []
    if table.primary_key.columns:
        sets.append(list(table.primary_key.columns))
    for constraint in table.constraints:
        if isinstance(constraint, sa.UniqueConstraint):
            sets.append(list(constraint.columns))
    for index in table.indexes:
        sets.append([c for c in index.columns if isinstance(c, sa.Column)])
    return [s for s in sets if s]


def estimate(table: sa.Table) -> RowSize:
    columns = list(table.columns)
    bitmap = math.ceil(len(columns) / 8) if any(c.nullable for c in columns) else 0
    heap_header = _align(HEAP_HEADER + bitmap, 8)
    heap = _tuple_bytes(table.name, columns, heap_header) + LINE_POINTER
    heap = math.ceil(heap * PAGE / (PAGE - PAGE_HEADER))
    indexes = 0
    for key in _index_column_sets(table):
        entry = _tuple_bytes(table.name, key, INDEX_TUPLE_HEADER) + LINE_POINTER
        indexes += math.ceil(entry / LEAF_FILL)
    return RowSize(table=table.name, heap=heap, indexes=indexes, churn=CHURN.get(table.name, 1.0))


def estimate_all(metadata: sa.MetaData, names: list[str]) -> dict[str, RowSize]:
    missing = [name for name in names if name not in metadata.tables]
    if missing:
        raise KeyError(f"tables not in the models: {', '.join(sorted(missing))}")
    return {name: estimate(metadata.tables[name]) for name in names}


async def measure(dsn: str, names: list[str]) -> dict[str, RowSize]:
    """Bytes per live row from a PostgreSQL database, for tables with enough rows."""
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(dsn, pool_size=1, max_overflow=0)
    try:
        async with engine.connect() as connection:
            rows = (
                await connection.execute(
                    sa.text(
                        "SELECT c.relname, pg_total_relation_size(c.oid), s.n_live_tup "
                        "FROM pg_class c JOIN pg_stat_user_tables s ON s.relid = c.oid "
                        "WHERE c.relname = ANY(:names)"
                    ),
                    {"names": names},
                )
            ).all()
    finally:
        await engine.dispose()
    measured: dict[str, RowSize] = {}
    for name, total, live in rows:
        if live is None or live < MIN_MEASURED_ROWS:
            continue
        per_row = math.ceil(int(total) / int(live))
        measured[str(name)] = RowSize(table=str(name), heap=per_row, indexes=0, measured=True)
    return measured
