"""Request middleware.

Written as pure ASGI middleware rather than Starlette's ``BaseHTTPMiddleware``
for one specific reason: ``BaseHTTPMiddleware`` runs the downstream application
in a *separate task*, so a ``ContextVar`` set there does not reach the endpoint.
Since tenant isolation reads the ambient context at query time
(:mod:`app.db.tenancy`), that would silently break the guard. Pure ASGI
middleware shares the task, so the context propagates.

Provides:

*   trace/request identifiers on every request and response (section 47);
*   a request duration log line with the outcome;
*   a request body size limit;
*   the minimum-supported-app-version gate (section 110).
"""

from __future__ import annotations

import asyncio
import hmac
import ipaddress
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth.link_signals import INSTALL_ID_HEADER, clean_install_id
from app.core.config import Settings
from app.core.context import RequestContext, clear_context, current_context, set_context
from app.core.ids import uuid7
from app.core.logging import get_logger
from app.core.perf import Timings, use_timings

__all__ = ["BodySizeLimitMiddleware", "RequestContextMiddleware"]

log = get_logger("app.request")

TRACE_HEADER = "x-trace-id"
REQUEST_HEADER = "x-request-id"
APP_VERSION_HEADER = "x-app-version"
#: Set by the Cloudflare Transform Rule on the API host (trusted-origin mode).
ORIGIN_AUTH_HEADER = "x-origin-auth"
_ORIGIN_AUTH_HEADER_RAW = ORIGIN_AUTH_HEADER.encode("latin-1")
CF_CONNECTING_IP_HEADER = "cf-connecting-ip"

#: Paths excluded from access logging to keep probe noise out of the log.
_QUIET_PATHS = frozenset({"/health/live", "/health/ready"})


def _from_trusted_origin(headers: Headers, origin_secret: bytes | None) -> bool:
    """Whether the request carries the Cloudflare Transform Rule's secret.

    Compared in constant time on bytes (Starlette decodes header bytes as
    latin-1, so encoding back is lossless). ``None`` or empty = mode off.
    """
    if not origin_secret:
        return False
    presented = headers.get(ORIGIN_AUTH_HEADER)
    if presented is None:
        return False
    return hmac.compare_digest(presented.encode("latin-1"), origin_secret)


def _edge_client(headers: Headers) -> str | None:
    """``CF-Connecting-IP`` when it is one valid address, else ``None``."""
    value = (headers.get(CF_CONNECTING_IP_HEADER) or "").strip()
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value))[:64]
    except ValueError:
        return None


def _client_ip(
    scope: Scope,
    headers: Headers,
    trusted_hops: int = 1,
    origin_secret: bytes | None = None,
) -> str | None:
    """The client address as the nearest trusted proxy saw it.

    Trusted-origin mode first (``ORIGIN_AUTH_SECRET`` set): a request whose
    ``X-Origin-Auth`` equals the secret came through our Cloudflare zone, which
    overwrites ``CF-Connecting-IP`` with the visitor's address, so that header
    is the client. Without the secret a ``CF-Connecting-IP`` is ignored: anyone
    can send one straight to the origin.

    Otherwise each proxy *appends* the address it received the request from to
    ``X-Forwarded-For``, so the entries a client can write itself are on the
    left. With ``trusted_hops`` proxies in front of the API (``TRUSTED_PROXY_HOPS``)
    the client is the ``trusted_hops``-th entry from the right; the leftmost
    entry is never used (V5 WP-M7.1 follow-up D3: a spoofed header cannot buy
    a fresh rate-limit bucket). With fewer entries than hops, or no trusted hop
    at all, the TCP peer. Used for rate limiting; hashed before it is stored.
    """
    if _from_trusted_origin(headers, origin_secret):
        edge_client = _edge_client(headers)
        if edge_client is not None:
            return edge_client
    client = scope.get("client")
    peer = client[0] if client else None
    if trusted_hops <= 0:
        return peer
    forwarded = headers.get("x-forwarded-for")
    if not forwarded:
        return peer
    entries = [entry.strip() for entry in forwarded.split(",") if entry.strip()]
    if len(entries) < trusted_hops:
        return peer
    return entries[-trusted_hops][:64]


#: The access log's status of a request whose reader left before the answer.
CLIENT_LEFT = 499


class RequestContextMiddleware:
    """Establish trace context, log the outcome, echo correlation headers."""

    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        incoming_trace = headers.get(TRACE_HEADER)
        trace_id = incoming_trace or uuid7().hex
        request_id = uuid7().hex

        secret = self.settings.origin_auth_secret
        client_ip = _client_ip(
            scope,
            headers,
            self.settings.trusted_proxy_hops,
            secret.get_secret_value().encode("utf-8") if secret is not None else None,
        )
        # The origin secret stops here: nothing after this middleware (handlers,
        # error reports, request dumps) can see, log or echo it.
        if ORIGIN_AUTH_HEADER in headers:
            scope["headers"] = [
                (name, value)
                for name, value in scope["headers"]
                if name.lower() != _ORIGIN_AUTH_HEADER_RAW
            ]
            headers = Headers(scope=scope)

        context = RequestContext(
            trace_id=trace_id,
            request_id=request_id,
            app_version=headers.get(APP_VERSION_HEADER),
            client_ip=client_ip,
            install_id=clean_install_id(headers.get(INSTALL_ID_HEADER)),
        )
        token = set_context(context)
        scope["ecomsbd_context"] = context

        started = time.perf_counter()
        status_holder: dict[str, Any] = {"status": 500}
        answered = False
        timings = Timings(started=started)

        async def send_wrapper(message: Message) -> None:
            nonlocal answered
            if message["type"] == "http.response.start":
                answered = True
                status_holder["status"] = message["status"]
                mutable = MutableHeaders(scope=message)
                mutable[TRACE_HEADER] = trace_id
                mutable[REQUEST_HEADER] = request_id
                # P1: the same split as the log line, readable in the browser.
                mutable["server-timing"] = timings.server_timing(
                    (time.perf_counter() - started) * 1000
                )
            await send(message)

        try:
            with use_timings(timings):
                await self.app(scope, receive, send_wrapper)
        except asyncio.CancelledError:
            # The person left before the answer: not a fault, so not the 500 of one.
            if not answered:
                status_holder["status"] = CLIENT_LEFT
            raise
        finally:
            path = scope.get("path", "")
            if path not in _QUIET_PATHS:
                # The final context may carry tenant/user identifiers added by
                # the authentication dependency.
                final = current_context()
                log.info(
                    "http request",
                    extra={
                        "method": scope.get("method"),
                        "path": path,
                        "status": status_holder["status"],
                        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                        **timings.fields(),
                        "tenant_id": str(final.tenant_id) if final.tenant_id else None,
                        "user_id": str(final.user_id) if final.user_id else None,
                    },
                )
            clear_context(token)


class BodySizeLimitMiddleware:
    """Reject oversized request bodies before they are buffered.

    Master spec section 79 requires a request size limit on webhook ingress; the
    same limit is applied everywhere so a single large upload cannot exhaust
    memory on the single VPS the system starts on.
    """

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        declared = headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > self.max_bytes:
            await self._reject(send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _BodyTooLarge
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLarge:
            await self._reject(send)

    async def _reject(self, send: Send) -> None:
        body = b'{"code":"VALIDATION_ERROR","message_en":"Request body too large"}'
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


class _BodyTooLarge(Exception):
    """Internal signal; never surfaces to a handler."""


def enrich_context(**fields: Any) -> None:
    """Add identifiers to the ambient context after authentication."""
    set_context(replace(current_context(), **fields))


AsyncHandler = Callable[..., Awaitable[Any]]
