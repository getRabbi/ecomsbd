"""Which payment rail this deployment uses (``PAYMENT_RAIL``).

``none`` (the default) answers ``None``: ESCROW stays off and DIRECT is used,
whatever the flag says. ``fake`` is local/test only (config refuses it when
deployed). ``manual``: staff send each withdrawal by hand; in production only with
``MARKET_PAYOUT_LEGAL_OK=true``. A real partner:
``BLOCKED: PAYMENT_PARTNER_CONTRACT_REQUIRED``.
"""

from __future__ import annotations

from app.core.config import Settings
from app.payment_rails.port import PaymentRail

__all__ = ["rail_for", "set_rail_override"]

_override: PaymentRail | None = None


def set_rail_override(rail: PaymentRail | None) -> PaymentRail | None:
    """Tests: answer this rail whatever ``PAYMENT_RAIL`` says."""
    global _override
    previous = _override
    _override = rail
    return previous


def rail_for(settings: Settings) -> PaymentRail | None:
    if _override is not None:
        return _override
    if settings.payment_rail == "fake" and not settings.app_env.is_deployed:
        from app.payment_rails.fake import FakeRail

        return FakeRail()
    if settings.payment_rail == "manual" and settings.manual_payouts_allowed:
        from app.payment_rails.manual import ManualRail

        return ManualRail()
    return None
