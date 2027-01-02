"""A shop's wallet for creators, filled on EPS's page (ESCROW).

The shop's own money comes in here first; only from here can a commission be released into a
creator's balance. So what a creator can withdraw was always paid in before.

* **in**: an online payment (``PaymentPurpose.MARKET_WALLET``). EPS's own answer delivers it, by
  the one path every online payment has (:mod:`app.billing.online_payments`).
* **out**: staff refund the payment in EPS and write it down; what is still free in the wallet
  leaves it. Money that is reserved for orders, or already a creator's, stays.

Money that has arrived is always added, also when the shop or the switch changed in between.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ValidationError
from app.market_ledger.models import AccountKind, SettlementMode
from app.market_ledger.modes import settlement_mode_for
from app.market_ledger.service import LedgerService

__all__ = [
    "MAX_TOP_UP",
    "MIN_TOP_UP",
    "WALLET_PLAN_CODE",
    "check_top_up",
    "held_paisa",
    "open_for",
    "receive",
    "take_back",
]

#: The ``plan_code`` of such a payment: the column needs a value.
WALLET_PLAN_CODE = "market_wallet"
#: The rail's name on the wallet's operations. Not a withdrawal rail.
EPS_RAIL = "eps"
MIN_TOP_UP = 100_00
MAX_TOP_UP = 50_000_00


async def open_for(db: AsyncSession, settings: Settings, seller: uuid.UUID) -> bool:
    """Does this shop pay its creators through the wallet?"""
    return await settlement_mode_for(db, settings, seller) == SettlementMode.ESCROW


def check_top_up(paisa: int) -> int:
    if not MIN_TOP_UP <= paisa <= MAX_TOP_UP or paisa % 100:
        raise ValidationError(
            f"Add between ৳{MIN_TOP_UP // 100:,} and ৳{MAX_TOP_UP // 100:,}, in whole taka",
            details={
                "field": "wallet_paisa",
                "code": "WALLET_AMOUNT",
                "min_paisa": MIN_TOP_UP,
                "max_paisa": MAX_TOP_UP,
            },
            message_bn="১০০ থেকে ৫০,০০০ টাকার মধ্যে পুরো টাকার অঙ্ক লিখুন",
        )
    return paisa


async def held_paisa(db: AsyncSession, tenant: uuid.UUID) -> int:
    """Money here that belongs to this shop or creator: the wallet, what is reserved, and what a
    creator can withdraw or has on its way."""
    kinds = (
        AccountKind.SELLER_WALLET,
        AccountKind.SELLER_RESERVE,
        AccountKind.CREATOR_AVAILABLE,
        AccountKind.CREATOR_PENDING,
    )
    return max(0, sum((await LedgerService(db).balances(tenant, kinds=kinds)).values()))


async def receive(
    db: AsyncSession,
    settings: Settings,
    seller: uuid.UUID,
    paisa: int,
    *,
    payment_id: uuid.UUID,
    reference: str,
) -> None:
    """EPS has the money: into the wallet, once for one payment."""
    from app.market_ledger.escrow import EscrowService

    await EscrowService(db, settings, actor="EPS").paid_in(
        seller, paisa, key=f"eps:{payment_id}", rail=EPS_RAIL, reference=reference
    )


async def take_back(
    db: AsyncSession,
    settings: Settings,
    seller: uuid.UUID,
    paisa: int,
    *,
    payment_id: uuid.UUID,
    reference: str,
    by: str,
) -> dict[str, Any]:
    """A refunded payment: what is still free leaves the wallet, the rest is said."""
    from app.market_ledger.escrow import EscrowService

    ledger = LedgerService(db)
    await ledger.lock(seller, AccountKind.SELLER_WALLET)
    free = max(0, await ledger.balance(seller, AccountKind.SELLER_WALLET))
    taken = min(paisa, free)
    if taken:
        await EscrowService(db, settings, actor=by[:120]).paid_back(
            seller, taken, key=f"eps-refund:{payment_id}", rail=EPS_RAIL, reference=reference
        )
    return {"kind": "WALLET", "taken_paisa": taken, "used_paisa": paisa - taken}
