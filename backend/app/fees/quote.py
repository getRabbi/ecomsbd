"""The sum of one deal: what the creator gets, the fee, the VAT inside it, the total.

Pure. Every fee on a creator deal is :func:`fee_of`, rounded half up to the paisa.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.fees.rates import Rates

__all__ = ["DealType", "FeeQuote", "discount_of", "fee_of", "quote", "vat_part"]

_BPS = 10_000


class DealType(StrEnum):
    COMMISSION = "COMMISSION"
    SPONSOR = "SPONSOR"
    HIRE = "HIRE"


def fee_of(amount_paisa: int, bps: int) -> int:
    """``amount × bps / 10000``, half up; nothing on a negative amount or rate."""
    return (max(0, amount_paisa) * max(0, bps) + _BPS // 2) // _BPS


def discount_of(amount_paisa: int, bps: int, to_bps: int, cap_paisa: int) -> int:
    """What a promotion takes off the fee: the fee at ``bps`` less the fee at ``to_bps``,
    never more than ``cap_paisa``. A deal that settles lower keeps the same rule."""
    off = fee_of(amount_paisa, bps) - fee_of(amount_paisa, to_bps)
    return max(0, min(off, cap_paisa))


def vat_part(fee_paisa: int, vat_bps: int) -> int:
    """The VAT already inside a fee: ``fee × v / (1 + v)``, half up."""
    whole = _BPS + vat_bps
    return (fee_paisa * vat_bps + whole // 2) // whole


@dataclass(frozen=True, slots=True)
class FeeQuote:
    creator_paisa: int
    fee_gross_paisa: int
    discount_paisa: int
    fee_paisa: int
    fee_vat_paisa: int
    seller_total_paisa: int
    seller_fee_bps: int
    pricing_version: int
    #: The promotion that gives the discount; only for a signed-in shop.
    promotion: dict[str, Any] | None = None


def quote(
    creator_paisa: int,
    rates: Rates,
    *,
    discount_paisa: int = 0,
    promotion: dict[str, Any] | None = None,
) -> FeeQuote:
    """What a seller pays for ``creator_paisa`` of creator price under these rates."""
    gross = fee_of(creator_paisa, rates.seller_fee_bps)
    fee = gross - discount_paisa
    return FeeQuote(
        creator_paisa=creator_paisa,
        fee_gross_paisa=gross,
        discount_paisa=discount_paisa,
        fee_paisa=fee,
        fee_vat_paisa=vat_part(fee, rates.vat_bps),
        seller_total_paisa=creator_paisa + fee,
        seller_fee_bps=rates.seller_fee_bps,
        pricing_version=rates.number,
        promotion=promotion,
    )
