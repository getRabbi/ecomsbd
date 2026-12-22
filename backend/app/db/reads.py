"""Several small reads in one round trip.

The API is ~180 ms from its database, so ten counts one after the other are two seconds.
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["together"]


async def together(db: AsyncSession, *statements: sa.Select[Any]) -> tuple[Any, ...]:
    """The one value of each statement (``None`` for no row), read at once.

    Each becomes a scalar subquery of one ORM ``SELECT``, so the shop filter of
    ``app.db.tenancy`` reaches every one of them, as it does alone.
    """
    columns = [s.scalar_subquery().label(f"v{i}") for i, s in enumerate(statements)]
    return tuple((await db.execute(sa.select(*columns))).one())
