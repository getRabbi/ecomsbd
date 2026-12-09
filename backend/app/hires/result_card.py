"""Result cards (V6 WP-H4, spec §5): "This Short sold 47 orders", for the creator
to share — opt-in by the creator, and only with the seller's consent.

``request`` (creator, once the post is measured) → ``REQUESTED``; the seller answers
``ALLOWED`` or ``REFUSED`` (and may withdraw a yes later). Only an ALLOWED card has
numbers: verified views (L1/L2 readings only), human clicks on the hire's link and
the orders through it. The image is drawn on the device (web canvas, Flutter
painter), as Overlay Studio's PNGs; the server keeps no picture.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, ErrorCode
from app.db.tenancy import allow_cross_tenant
from app.hires.models import Hire, HireState
from app.market.deal_models import Party

__all__ = ["CARD_STATES", "CardState", "ResultCards"]

#: The post is up and measured (or settled): there is something to show.
CARD_STATES = (HireState.MEASURING, HireState.SETTLED)
_VERIFIED = ("L1", "L2")


class CardState(StrEnum):
    REQUESTED = "REQUESTED"
    ALLOWED = "ALLOWED"
    REFUSED = "REFUSED"


def _error(reason: str, en: str, bn: str) -> ConflictError:
    return ConflictError(
        en, code=ErrorCode.HIRE_INVALID_STATE, details={"reason": reason}, message_bn=bn
    )


class ResultCards:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def _note(self, hire: Hire, event: str, actor: Party) -> None:
        from app.hires.service import HireService

        await HireService(self.db, self.settings)._note(hire, event, actor)

    async def request(self, hire: Hire, side: Party) -> Hire:
        if side is not Party.CREATOR:
            raise _error(
                "creator_only",
                "Only the creator asks for a result card",
                "শুধু ক্রিয়েটর রেজাল্ট কার্ড চাইতে পারেন",
            )
        if hire.state not in CARD_STATES:
            raise _error("not_measured", "The post has no results yet", "পোস্টের এখনো কোনো ফলাফল নেই")
        if hire.result_card == CardState.ALLOWED:
            return hire
        if hire.result_card == CardState.REFUSED:
            raise _error(
                "refused", "The seller said no to a result card", "সেলার রেজাল্ট কার্ডে রাজি হননি"
            )
        hire.result_card = CardState.REQUESTED
        hire.result_card_at = utc_now()
        await self.db.flush()
        await self._note(hire, "RESULT_CARD_REQUESTED", Party.CREATOR)
        return hire

    async def consent(self, hire: Hire, side: Party, *, allow: bool) -> Hire:
        """The seller's yes or no; a yes may be withdrawn, a no stays a no."""
        if side is not Party.SELLER:
            raise _error(
                "seller_only",
                "The seller decides about the result card",
                "রেজাল্ট কার্ডের সিদ্ধান্ত সেলারের",
            )
        if hire.result_card not in (CardState.REQUESTED, CardState.ALLOWED):
            raise _error(
                "not_requested", "The creator has not asked for a card", "ক্রিয়েটর কার্ড চাননি"
            )
        wanted = CardState.ALLOWED if allow else CardState.REFUSED
        if hire.result_card == wanted:
            return hire
        hire.result_card = wanted
        hire.result_card_at = utc_now()
        await self.db.flush()
        await self._note(hire, f"RESULT_CARD_{wanted}", Party.SELLER)
        return hire

    async def card(self, hire: Hire) -> dict[str, Any]:
        """The numbers for the image; nothing but the state until the seller agrees."""
        out: dict[str, Any] = {"state": hire.result_card, "hire_id": hire.id}
        if hire.result_card != CardState.ALLOWED:
            return out
        from app.hires.dashboard import campaign_dashboard
        from app.market.notify import _creator_name, _seller_name

        with allow_cross_tenant("result card: this hire's own numbers and both names"):
            (row,) = (await campaign_dashboard(self.db, [hire], {}))["items"]
            shop = await _seller_name(self.db, hire.seller_tenant_id)
            creator = await _creator_name(self.db, hire.creator_tenant_id)
        verified = row["views_level"] in _VERIFIED
        return out | {
            "title": hire.title,
            "format": hire.format,
            "platform": hire.platform,
            "views": row["views"] if verified else None,
            "clicks": row["clicks_human"],
            "orders": row["orders"],
            "shop": shop,
            "creator": creator,
            "started_at": hire.started_at,
        }
