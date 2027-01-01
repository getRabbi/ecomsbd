"""The notice that a creator can withdraw again (Creator Studio final, S6).

Sent once for each withdrawal that was paid, when its days are over and the balance is at
least the minimum. It asks the same view the Withdraw button uses, so it never says "you can"
while the button would refuse.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa

from app.core.clock import utc_now
from app.core.logging import get_logger
from app.market_ledger.models import MarketRailOperation, RailOperationKind, RailOperationStatus

__all__ = ["market_withdraw_again"]

log = get_logger(__name__)

#: A balance that reaches the minimum later than this is told by "money available" alone.
_LOOK_BACK = timedelta(days=60)
_LIMIT = 500


async def market_withdraw_again(
    ctx: dict[str, Any] | None = None, *, now: datetime | None = None
) -> dict[str, Any]:
    from app.common.feature_flags import FeatureFlagService, FlagKey
    from app.core.config import get_settings
    from app.db.session import system_session
    from app.market.notify import _notify
    from app.market_ledger.escrow import EscrowService
    from app.market_ledger.withdrawals import PayoutState
    from app.notifications.models import Notification, NotificationKind
    from app.payment_rails.registry import rail_for

    settings = get_settings()
    now = now or utc_now()
    op = MarketRailOperation
    told = 0
    async with system_session("market: creators who can withdraw again") as db:
        if rail_for(settings) is None or not await FeatureFlagService(db).is_enabled(
            FlagKey.MARKET_ESCROW_ENABLED
        ):
            return {"skipped": "no_balances"}
        # The last paid withdrawal of each creator.
        rows = await db.execute(
            sa.select(op.tenant_id, op.id)
            .where(
                op.kind == RailOperationKind.PAYOUT,
                op.status == RailOperationStatus.SUCCEEDED,
                op.created_at >= now - _LOOK_BACK,
            )
            .order_by(op.created_at)
        )
        last: dict[uuid.UUID, uuid.UUID] = {row.tenant_id: row.id for row in rows}
        keys = {creator: f"mkt-money:WITHDRAW_AGAIN:{row}" for creator, row in last.items()}
        have = set(
            await db.scalars(
                sa.select(Notification.dedupe_key).where(
                    Notification.kind == str(NotificationKind.MARKET_DEAL_UPDATE),
                    Notification.tenant_id.in_(list(last)),
                    Notification.dedupe_key.in_(list(keys.values())),
                )
            )
        )
        waiting = [creator for creator in last if keys[creator] not in have]
        escrow = EscrowService(db, settings)
        for creator in waiting[:_LIMIT]:
            view = await escrow.creator_view(creator)
            if view["paused"]:
                break  # for everyone: nobody can withdraw now
            if view["state"] != PayoutState.READY:
                continue
            await _notify(
                creator,
                kind="MARKET_DEAL_UPDATE",
                params={"event": "WITHDRAW_AGAIN", "amount_paisa": view["available_paisa"]},
                dedupe_key=keys[creator],
                entity_type="market_rail_operation",
                entity_id=last[creator],
                target={"route": "market_studio_earnings", "id": ""},
            )
            told += 1
    if len(waiting) > _LIMIT:
        log.warning("withdraw again: more creators than one run looks at")
    return {"told": told}
