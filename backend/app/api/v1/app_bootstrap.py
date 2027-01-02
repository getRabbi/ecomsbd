"""One call for an app shell's first paint, and one for a page's (speed run 2, 2026-12-16).

``GET /v1/app/bootstrap?app=network|studio|workstation``
    The shell's own reads in one request: ``/me``, ``/billing/entitlements``,
    ``/network/access``, the app's unread count and, for the seller app, the
    founding-creators rail.
``POST /v1/app/batch`` ``{"requests": ["/v1/orders?limit=5", ...]}``
    Up to :data:`MAX_PARTS` GETs a page sends at once, in one request.
``POST /v1/app/last`` ``{"requests": ["/v1/market/today", ...]}``
    What the reads of a Home answered last, to show until they answer again.

The first two answer in NDJSON, one line per part **as soon as that part is ready**:
``{"i": 0, "key": "me", "status": 200, "body": {...}}``. A slow part therefore
never holds back a fast one, and the client resolves each read on arrival.

Each part is the real route, called in-process through the whole ASGI stack
with the caller's own headers: the same authentication, permission checks,
tenant scope, rate limits, access-log line and error body as a direct call.
Nothing here can read more than the caller could read with separate requests;
only GETs under ``/v1/`` are allowed, and never these two routes themselves.

Why: the API sits ~265 ms from Bangladesh and every distinct URL costs a CORS
preflight per ten minutes. A seller Home sent 17 calls (entitlements three
times, unread count and ``/me`` twice) and paid a preflight for most of them.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from weakref import WeakValueDictionary

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import SettingsDep, TenantPrincipal
from app.common import last_answers
from app.core.context import current_context
from app.core.errors import AuthenticationError, ValidationError

__all__ = ["MAX_PARTS", "bootstrap_parts", "router"]

router = APIRouter(prefix="/app", tags=["app"])

#: Parts one batch may carry: a page's first paint, not a crawler.
MAX_PARTS = 12
#: Longest part path (with its query) accepted.
MAX_PATH = 512
#: Request headers never copied onto a part (it has no body).
_DROPPED = frozenset(
    {b"content-length", b"content-type", b"transfer-encoding", b"expect", b"accept"}
)
NDJSON = "application/x-ndjson"

AppName = Literal["network", "studio", "workstation"]


def bootstrap_parts(app: str) -> list[tuple[str, str]]:
    """``(key, path)`` for the shell of ``app``; ``me`` first, it gates the page."""
    parts = [
        ("me", "/v1/me"),
        ("entitlements", "/v1/billing/entitlements"),
        ("network_access", "/v1/network/access"),
        ("unread_count", f"/v1/notifications/unread-count?app={app}"),
    ]
    if app == "network":
        parts.append(("founding", "/v1/network/founding"))
    return parts


def _check_path(path: str) -> tuple[str, str]:
    """``(path, query)`` of an allowed part, else a 422."""
    split = urlsplit(path)
    allowed = (
        isinstance(path, str)
        and len(path) <= MAX_PATH
        and not split.scheme
        and not split.netloc
        and split.path.startswith("/v1/")
        and not split.path.startswith("/v1/app/")
        and ".." not in split.path
        and "\\" not in path
    )
    if not allowed:
        raise ValidationError(
            "A batch part must be a /v1/ GET path",
            details={"field": "requests", "reason": "path"},
        )
    return split.path, split.query


async def _call(request: Request, path: str, query: str) -> tuple[int, Any]:
    """Run ``GET path?query`` through the app with the caller's headers."""
    headers = [(k, v) for k, v in request.scope["headers"] if k.lower() not in _DROPPED]
    headers.append((b"accept", b"application/json"))
    trace = current_context().trace_id
    if trace:
        headers = [(k, v) for k, v in headers if k.lower() != b"x-trace-id"]
        headers.append((b"x-trace-id", trace.encode()))
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": request.scope.get("asgi", {"version": "3.0"}),
        "http_version": request.scope.get("http_version", "1.1"),
        "method": "GET",
        "scheme": request.scope.get("scheme", "https"),
        "path": path,
        "raw_path": path.encode(),
        "query_string": query.encode(),
        "root_path": request.scope.get("root_path", ""),
        "headers": headers,
        "client": request.scope.get("client"),
        "server": request.scope.get("server"),
    }
    if "state" in request.scope:
        scope["state"] = dict(request.scope["state"])

    status = 500
    chunks: list[bytes] = []
    sent = False

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        # A GET has nothing more to say; wait like a client that stays connected.
        await asyncio.Event().wait()
        return {"type": "http.disconnect"}  # pragma: no cover

    async def send(message: dict[str, Any]) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = int(message["status"])
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    await request.app(scope, receive, send)
    raw = b"".join(chunks)
    if not raw:
        return status, None
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, None


def _require_bearer(request: Request) -> None:
    # Each part authenticates for itself; this only refuses an anonymous fan-out.
    if not request.headers.get("authorization", "").lower().startswith("bearer "):
        raise AuthenticationError("Please log in again.")


#: One less than the API's database connections: a page never takes them all.
PARTS_AT_ONCE = 4
_slots: WeakValueDictionary[int, asyncio.Semaphore] = WeakValueDictionary()
#: Parts still running for a page that is gone (the event loop keeps no task alive itself).
_finishing: set[asyncio.Task[Any]] = set()


def _slots_of(request: Request) -> asyncio.Semaphore:
    """One caller's parts run in the order they were asked for, a few at a time, over all
    their open calls: a page sends its first screen and the cards below it together, and
    the first screen still goes first."""
    return _slots.setdefault(
        hash(request.headers.get("authorization")), asyncio.Semaphore(PARTS_AT_ONCE)
    )


def _line(part: dict[str, Any]) -> bytes:
    return json.dumps(part, separators=(",", ":"), default=str).encode() + b"\n"


async def _stream(request: Request, parts: list[tuple[str, str]]) -> Response:
    checked = [(key, *_check_path(path)) for key, path in parts]
    slots = _slots_of(request)
    began: set[int] = set()

    async def one(i: int, key: str, path: str, query: str) -> dict[str, Any]:
        try:
            async with slots:
                began.add(i)
                status, body = await _call(request, path, query)
        except Exception:  # pragma: no cover - the stack's own handler answers 500
            status, body = 500, None
        return {"i": i, "key": key, "status": status, "body": body}

    tasks = [asyncio.create_task(one(i, *part)) for i, part in enumerate(checked)]

    def leave() -> None:
        """Nobody reads the rest. A part that has begun still ends by itself, as a direct
        call does: stopped in the middle of a statement it would lose its database
        connection, and the next page waits seconds for new ones."""
        for i, task in enumerate(tasks):
            if i not in began:
                task.cancel()
            elif not task.done():
                _finishing.add(task)
                task.add_done_callback(_finishing.discard)

    pending = asyncio.as_completed(tasks)
    # Every part carries the same credentials: when the first one to finish is
    # refused, they all are, and the whole call answers that 401 itself (a
    # device's ingest key, an expired token) instead of a 200 full of refusals.
    first = await next(pending)
    if first["status"] == 401:
        leave()
        return JSONResponse(first["body"] or {"code": "UNAUTHENTICATED"}, status_code=401)

    async def lines() -> AsyncIterator[bytes]:
        try:
            yield _line(first)
            for done in pending:
                yield _line(await done)
        finally:
            leave()

    return StreamingResponse(lines(), media_type=NDJSON, headers={"cache-control": "no-store"})


@router.get("/bootstrap", summary="The app shell's first reads, in one call (NDJSON)")
async def bootstrap(request: Request, app: Annotated[AppName, Query()] = "network") -> Response:
    _require_bearer(request)
    return await _stream(request, bootstrap_parts(app))


class BatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requests: list[str] = Field(min_length=1, max_length=MAX_PARTS)


@router.post("/batch", summary="Up to 12 GETs of one page, in one call (NDJSON)")
async def batch(request: Request, body: BatchBody) -> Response:
    _require_bearer(request)
    return await _stream(request, [(str(i), path) for i, path in enumerate(body.requests)])


@router.post("/last", summary="What up to 12 GETs of a Home answered last, as far as it is kept")
async def last(principal: TenantPrincipal, settings: SettingsDep, body: BatchBody) -> Response:
    """``{"/v1/market/today": {...}}``; a read without a kept answer is left out. Shown until
    the reads themselves answer, see :mod:`app.common.last_answers`."""
    kept = await last_answers.read(settings, principal, body.requests)
    return Response(
        last_answers.as_object(kept),
        media_type="application/json",
        headers={"cache-control": "no-store"},
    )
