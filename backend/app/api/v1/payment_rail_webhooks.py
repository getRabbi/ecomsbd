"""Payment rail webhooks (V5 §7 ``POST /webhooks/payment-rails/{rail}/{token}``).

Unauthenticated by necessity (a rail calls it), so it is verified instead:
refuses everything while ``PAYMENT_RAIL_WEBHOOK_SECRET`` or the path token is
missing, while ESCROW is off, or when the signature does not check. Only then
are the rail's notices applied, each once (an operation finishes once).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from app.api.deps import SettingsDep
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.errors import AppError, ErrorCode, WebhookSignatureError
from app.core.logging import get_logger
from app.market_ledger.escrow import EscrowService
from app.payment_rails.registry import rail_for
from app.payment_rails.webhooks import verify_webhook

router = APIRouter(prefix="/webhooks/payment-rails", tags=["webhooks"], include_in_schema=False)

log = get_logger(__name__)

MAX_BODY_BYTES = 64_000


@router.post("/{rail}/{token}", summary="Payment rail notices (signed)")
async def rail_webhook(
    rail: str, token: str, request: Request, settings: SettingsDep
) -> dict[str, Any]:
    from app.db.session import system_session

    configured = rail_for(settings)
    if configured is None or configured.name != rail:
        raise AppError(code=ErrorCode.MARKET_RAIL_UNAVAILABLE)
    body = await request.body()
    if len(body) > MAX_BODY_BYTES or not verify_webhook(
        settings, token=token, signature=request.headers.get("X-Rail-Signature"), body=body
    ):
        log.warning("payment rail webhook refused", extra={"rail": rail})
        raise WebhookSignatureError("Signature check failed")
    events = configured.parse_webhook(body)
    # A rail notice names operations across wallets: a system session, like
    # the worker's, never a request's tenant scope.
    async with system_session("market: payment rail webhook") as db:
        if not await FeatureFlagService(db).is_enabled(FlagKey.MARKET_ESCROW_ENABLED):
            raise AppError(code=ErrorCode.MARKET_RAIL_UNAVAILABLE)
        escrow = EscrowService(db, settings, rail=configured)
        applied = 0
        for event in events:
            applied += int(await escrow.apply_rail_event(event))
    return {"applied": applied}


__all__ = ["router"]
