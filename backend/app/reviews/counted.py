"""The one rule for which reviews count.

Every rating, bar, tag, badge, public record and analytics number reads
:func:`counted`; nobody else spells the rule out (a test greps for it). A review counts
when all of these hold:

1. it is revealed (both sides wrote, or its window closed);
2. staff have not removed it;
3. neither workspace is a test workspace (a test reader's own live view may ask for
   them with ``include_test``; stored numbers never do);
4. it is among the :data:`PAIR_LIMIT` newest from that author about that workspace. The
   place is taken among reviews that pass 1-3, deals and hires together, so a review
   nobody may see yet never pushes an older one out of a number.

The two sides' own lists follow only the reveal rule (:func:`revealed`).
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from datetime import datetime
from typing import Any

import sqlalchemy as sa

from app.market.deal_models import Party
from app.reviews.models import MarketReview, ModerationState
from app.tenants.models import test_tenant_ids

__all__ = ["PAIR_LIMIT", "counted", "revealed", "reviewed"]

#: Reviews of one author about one workspace that count.
PAIR_LIMIT = 3


def revealed(now: datetime) -> sa.ColumnElement[bool]:
    return sa.or_(MarketReview.revealed_at.is_not(None), MarketReview.reveal_due_at <= now)


def reviewed(about: Party | str, table: Any = MarketReview) -> Any:
    """The column of the reviewed workspace when ``about`` is the reviewed side.
    ``table``: the model, or the ``.c`` of :func:`counted`."""
    return table.creator_tenant_id if about == Party.CREATOR else table.seller_tenant_id


def counted(
    now: datetime,
    *,
    about: Party | str | None = None,
    tenants: Collection[uuid.UUID] | None = None,
    author: uuid.UUID | None = None,
    include_test: bool = False,
) -> sa.Subquery:
    """The reviews that count, as a subquery to select from.

    ``about`` keeps the reviews of creators or of sellers, ``tenants`` those of the given
    workspaces (with ``about``), ``author`` those one workspace wrote. The three only
    narrow whole pairs, so they never change which of a pair's reviews count.
    """
    r = MarketReview
    where: list[Any] = [revealed(now), r.moderation_state != str(ModerationState.REMOVED)]
    if not include_test:
        where += [
            r.seller_tenant_id.not_in(test_tenant_ids()),
            r.creator_tenant_id.not_in(test_tenant_ids()),
        ]
    if about is not None:
        where.append(r.author_side != str(about))
        if tenants is not None:
            where.append(reviewed(about).in_(tenants))
        if author is not None:
            other = Party.SELLER if about == Party.CREATOR else Party.CREATOR
            where.append(reviewed(other) == author)
    elif tenants is not None or author is not None:
        raise ValueError("tenants and author need to know which side the reviews are about")
    place = sa.func.row_number().over(
        partition_by=(r.seller_tenant_id, r.creator_tenant_id, r.author_side),
        order_by=(r.submitted_at.desc(), r.id.desc()),
    )
    ranked = (
        sa.select(
            r.id,
            r.seller_tenant_id,
            r.creator_tenant_id,
            r.author_side,
            r.contract_id,
            r.hire_id,
            r.stars,
            r.tags,
            r.text,
            r.moderation_state,
            r.reply_text,
            r.submitted_at,
            place.label("place"),
        )
        .where(*where)
        .subquery("ranked_reviews")
    )
    return sa.select(ranked).where(ranked.c.place <= PAIR_LIMIT).subquery("counted_reviews")
