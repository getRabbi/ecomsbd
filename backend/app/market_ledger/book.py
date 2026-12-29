"""The market ledger's posting rules, without I/O (V5 spec §6.5, WP-M4.1).

Every flow is a function from the balances it needs to the lines it posts, so
the database service (:mod:`app.market_ledger.service`) and the property test
(:class:`MemoryBook`) run the same rules.

Normal sides (the platform's books; DIRECT accounts are memo accounts):

| Account | Normal | Means |
|---|---|---|
| ``PLATFORM_CLEARING`` | debit | money held at the rail partner (ESCROW); fees received (DIRECT) |
| ``SELLER_WALLET`` | credit | a seller's deposited money, free to reserve |
| ``SELLER_RESERVE`` | credit | a seller's money reserved for PENDING..RELEASABLE commissions |
| ``CREATOR_AVAILABLE`` | credit | a creator's released money, free to withdraw |
| ``CREATOR_PENDING`` | credit | a creator's payout in flight |
| ``CREATOR_RECEIVABLE`` | debit | what a creator owes back (clawback beyond available) |
| ``PLATFORM_FEES`` | credit | platform revenue |
| ``TDS_PAYABLE`` | credit | tax withheld from creators (ESCROW) |
| ``SELLER_PAYABLE`` | debit | DIRECT: what a seller owes (creators' statements, fee invoices) |
| ``CREATOR_DUE`` | credit | DIRECT: what sellers owe a creator |

A balance is always reported on the account's normal side, so every one of
them must stay ``>= 0``; a clawback larger than the creator's available money
puts the rest in ``CREATOR_RECEIVABLE`` instead (paid down first by the next
release or credit).
"""

from __future__ import annotations

import hashlib
import uuid
from collections import defaultdict
from dataclasses import dataclass

from app.market_ledger.models import AccountKind, Direction

__all__ = [
    "DEBIT_NORMAL",
    "LedgerError",
    "Line",
    "MemoryBook",
    "clawback_lines",
    "credit_lines",
    "deposit_lines",
    "digest",
    "fee_invoice_lines",
    "fee_paid_lines",
    "normal_balance",
    "payout_failed_lines",
    "payout_paid_lines",
    "payout_request_lines",
    "promo_credit_lines",
    "refund_failed_lines",
    "refund_lines",
    "release_lines",
    "reserve_lines",
    "statement_lines",
    "statement_settled_lines",
    "unreserve_lines",
    "validate",
]

A = AccountKind
D = Direction.DEBIT
C = Direction.CREDIT

DEBIT_NORMAL = frozenset({A.PLATFORM_CLEARING, A.CREATOR_RECEIVABLE, A.SELLER_PAYABLE})


class LedgerError(ValueError):
    """An entry that must never be posted (unbalanced, empty, negative)."""


@dataclass(frozen=True, slots=True)
class Line:
    tenant_id: uuid.UUID
    kind: AccountKind
    direction: Direction
    amount_paisa: int


def _line(tenant_id: uuid.UUID, kind: AccountKind, direction: Direction, amount: int) -> Line:
    return Line(tenant_id, kind, direction, int(amount))


def _keep(lines: list[Line]) -> list[Line]:
    """Zero lines say nothing: dropped before validation."""
    return [line for line in lines if line.amount_paisa != 0]


def validate(lines: list[Line]) -> list[Line]:
    """Refuse an entry that is empty, has a negative line or does not balance."""
    kept = _keep(lines)
    if not kept:
        raise LedgerError("an entry needs at least one non-zero line")
    for line in kept:
        if line.amount_paisa < 0:
            raise LedgerError("a line amount is never negative")
        if line.direction not in (D, C):
            raise LedgerError("a line is a debit or a credit")
    debits = sum(line.amount_paisa for line in kept if line.direction == D)
    credits = sum(line.amount_paisa for line in kept if line.direction == C)
    if debits != credits:
        raise LedgerError(f"unbalanced entry: debits {debits} != credits {credits}")
    return kept


def digest(lines: list[Line]) -> str:
    """SHA-256 of the canonical (sorted) lines: same lines, same digest."""
    canonical = sorted(
        f"{line.tenant_id}|{line.kind}|{line.direction}|{line.amount_paisa}" for line in lines
    )
    return hashlib.sha256("\n".join(canonical).encode()).hexdigest()


def normal_balance(kind: AccountKind | str, debits: int, credits: int) -> int:
    """The balance on the account's normal side."""
    if AccountKind(kind) in DEBIT_NORMAL:
        return debits - credits
    return credits - debits


# ------------------------------------------------------------------ ESCROW ---


def deposit_lines(seller: uuid.UUID, platform: uuid.UUID, amount: int) -> list[Line]:
    return [
        _line(platform, A.PLATFORM_CLEARING, D, amount),
        _line(seller, A.SELLER_WALLET, C, amount),
    ]


def reserve_lines(seller: uuid.UUID, amount: int) -> list[Line]:
    return [_line(seller, A.SELLER_WALLET, D, amount), _line(seller, A.SELLER_RESERVE, C, amount)]


def unreserve_lines(seller: uuid.UUID, amount: int) -> list[Line]:
    return [_line(seller, A.SELLER_RESERVE, D, amount), _line(seller, A.SELLER_WALLET, C, amount)]


def release_lines(
    seller: uuid.UUID,
    creator: uuid.UUID,
    platform: uuid.UUID,
    *,
    reserved: int,
    net: int,
    tds: int,
    fee: int,
    receivable: int,
) -> list[Line]:
    """Hold over (ESCROW): the seller's cost leaves the reserve (topped up from
    the wallet, or the excess goes back); the creator's net pays down what they
    owe first, the rest becomes available; TDS and the fee go to the platform.

    The caller checks the wallet covers ``cost - reserved`` first.
    """
    cost = net + tds + fee
    paid_down = min(net, receivable)
    lines = [_line(seller, A.SELLER_RESERVE, D, reserved)]
    if cost > reserved:
        lines.append(_line(seller, A.SELLER_WALLET, D, cost - reserved))
    elif reserved > cost:
        lines.append(_line(seller, A.SELLER_WALLET, C, reserved - cost))
    lines += [
        _line(creator, A.CREATOR_RECEIVABLE, C, paid_down),
        _line(creator, A.CREATOR_AVAILABLE, C, net - paid_down),
        _line(platform, A.TDS_PAYABLE, C, tds),
        _line(platform, A.PLATFORM_FEES, C, fee),
    ]
    return lines


def clawback_lines(
    seller: uuid.UUID,
    creator: uuid.UUID,
    platform: uuid.UUID,
    *,
    creator_part: int,
    tds: int,
    fee: int,
    available: int,
) -> list[Line]:
    """A return after release (ESCROW): the seller gets commission + fee back;
    the creator's part comes from their available money, the rest is owed."""
    from_available = min(creator_part, available)
    return [
        _line(creator, A.CREATOR_AVAILABLE, D, from_available),
        _line(creator, A.CREATOR_RECEIVABLE, D, creator_part - from_available),
        _line(platform, A.TDS_PAYABLE, D, tds),
        _line(platform, A.PLATFORM_FEES, D, fee),
        _line(seller, A.SELLER_WALLET, C, creator_part + tds + fee),
    ]


def credit_lines(
    seller: uuid.UUID, creator: uuid.UUID, *, amount: int, receivable: int
) -> list[Line]:
    """A dispute decided in the creator's favour (ESCROW): from the seller's wallet."""
    paid_down = min(amount, receivable)
    return [
        _line(seller, A.SELLER_WALLET, D, amount),
        _line(creator, A.CREATOR_RECEIVABLE, C, paid_down),
        _line(creator, A.CREATOR_AVAILABLE, C, amount - paid_down),
    ]


def promo_credit_lines(seller: uuid.UUID, platform: uuid.UUID, amount: int) -> list[Line]:
    """A fee discount cleared after the full fee was taken (ESCROW): platform revenue
    goes back to the seller's wallet."""
    return [
        _line(platform, A.PLATFORM_FEES, D, amount),
        _line(seller, A.SELLER_WALLET, C, amount),
    ]


def payout_request_lines(creator: uuid.UUID, amount: int) -> list[Line]:
    return [
        _line(creator, A.CREATOR_AVAILABLE, D, amount),
        _line(creator, A.CREATOR_PENDING, C, amount),
    ]


def payout_paid_lines(
    creator: uuid.UUID, platform: uuid.UUID, amount: int, fee: int = 0
) -> list[Line]:
    """The money left the rail: ``amount - fee`` to the creator, ``fee`` stays with ecomsbd."""
    return _keep(
        [
            _line(creator, A.CREATOR_PENDING, D, amount),
            _line(platform, A.PLATFORM_CLEARING, C, amount - fee),
            _line(platform, A.PLATFORM_FEES, C, fee),
        ]
    )


def payout_failed_lines(creator: uuid.UUID, amount: int) -> list[Line]:
    return [
        _line(creator, A.CREATOR_PENDING, D, amount),
        _line(creator, A.CREATOR_AVAILABLE, C, amount),
    ]


def refund_lines(seller: uuid.UUID, platform: uuid.UUID, amount: int) -> list[Line]:
    """A seller takes wallet money back (posted at request, reversed on failure)."""
    return [
        _line(seller, A.SELLER_WALLET, D, amount),
        _line(platform, A.PLATFORM_CLEARING, C, amount),
    ]


def refund_failed_lines(seller: uuid.UUID, platform: uuid.UUID, amount: int) -> list[Line]:
    return [
        _line(platform, A.PLATFORM_CLEARING, D, amount),
        _line(seller, A.SELLER_WALLET, C, amount),
    ]


# ------------------------------------------------------------------ DIRECT ---


def statement_lines(
    seller: uuid.UUID, creator: uuid.UUID, *, gross: int, deducted: int
) -> list[Line]:
    """A weekly statement: the seller owes the creator ``gross``, less what the
    creator owed back (clawbacks), as two visible pairs."""
    return [
        _line(seller, A.SELLER_PAYABLE, D, gross),
        _line(creator, A.CREATOR_DUE, C, gross),
        _line(creator, A.CREATOR_DUE, D, deducted),
        _line(seller, A.SELLER_PAYABLE, C, deducted),
    ]


def statement_settled_lines(seller: uuid.UUID, creator: uuid.UUID, amount: int) -> list[Line]:
    return [_line(creator, A.CREATOR_DUE, D, amount), _line(seller, A.SELLER_PAYABLE, C, amount)]


def fee_invoice_lines(seller: uuid.UUID, platform: uuid.UUID, amount: int) -> list[Line]:
    return [_line(seller, A.SELLER_PAYABLE, D, amount), _line(platform, A.PLATFORM_FEES, C, amount)]


def fee_paid_lines(seller: uuid.UUID, platform: uuid.UUID, amount: int) -> list[Line]:
    return [
        _line(platform, A.PLATFORM_CLEARING, D, amount),
        _line(seller, A.SELLER_PAYABLE, C, amount),
    ]


# -------------------------------------------------------------- reference ---


class MemoryBook:
    """An in-memory ledger with the service's posting rules (tests, simulations)."""

    def __init__(self) -> None:
        self.entries: dict[str, tuple[str, list[Line]]] = {}
        self._totals: dict[tuple[uuid.UUID, AccountKind], list[int]] = defaultdict(lambda: [0, 0])

    def post(self, business_key: str, lines: list[Line]) -> bool:
        """``True`` when written; ``False`` for a replay of the same lines."""
        kept = validate(lines)
        fingerprint = digest(kept)
        if business_key in self.entries:
            if self.entries[business_key][0] != fingerprint:
                raise LedgerError(f"business key {business_key} reused with other lines")
            return False
        self.entries[business_key] = (fingerprint, kept)
        for line in kept:
            totals = self._totals[(line.tenant_id, line.kind)]
            totals[0 if line.direction == D else 1] += line.amount_paisa
        return True

    def balance(self, tenant_id: uuid.UUID, kind: AccountKind) -> int:
        debits, credits = self._totals[(tenant_id, kind)]
        return normal_balance(kind, debits, credits)

    def balances(self) -> dict[tuple[uuid.UUID, AccountKind], int]:
        return {key: normal_balance(key[1], *value) for key, value in self._totals.items()}
