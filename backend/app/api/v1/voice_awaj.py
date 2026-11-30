"""AwajDigital's survey webhook (launch run 19, docs/providers/voice/awajdigital/CONTRACT.md §4).

``POST /v1/webhooks/voice/awajdigital/{token}``: unauthenticated by necessity,
and AwajDigital documents no signature. So the body is never trusted: the path
token (``AWAJ_WEBHOOK_SECRET``) only keeps strangers from making us fetch, the
body only names a survey, and the outcome applied is the one fetched from
AwajDigital's result API with our own token (:mod:`app.voice.awaj_flow`).

A wrong token, or a deployment where AwajDigital is not a transport, is a 404;
the reply never says anything about a call.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.voice import awaj_flow

router = APIRouter(prefix="/webhooks/voice/awajdigital", tags=["webhooks"])


@router.post("/{token}", include_in_schema=False)
async def awaj_webhook(token: str, request: Request) -> Response:
    body = await request.body()
    status_code = await awaj_flow.webhook_hint(token[:200], body)
    return Response(status_code=status_code)


__all__ = ["router"]
