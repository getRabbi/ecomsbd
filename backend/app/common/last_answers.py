"""The last answers of both Homes, kept next to the API for a short time.

A Home costs a dozen round trips to a database far away, and the creator's is a dozen calls
as well. Somebody who logs in again, reloads the page or opens the phone app sees what these
calls answered last, at once (``POST /v1/app/last``), and the new answers replace it when they
land: the screens always ask for both, so nothing here is ever the last word.

What keeps that honest:

*   only the reads in :data:`PATHS`: lists and figures of a Home, nothing a form is filled from;
*   one person in one workspace, with the role it was read with;
*   every change made in the workspace drops all of it, also an answer that was still being
    read when the change was saved, so nobody sees their own change undone;
*   it goes after :data:`KEEP_SECONDS`, before its picture links (an hour) stop working.

Kept as the text that was sent: nothing is parsed, here or on the way back.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlencode, urlsplit

from app.common.cache import get_cache
from app.core.config import Settings
from app.core.logging import get_logger

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

    from app.api.deps import Principal

__all__ = ["KEEP_SECONDS", "PATHS", "SIGNALS", "KeepLastAnswers", "as_object", "changed", "read"]

log = get_logger(__name__)

KEEP_SECONDS = 45 * 60
#: A bigger answer is not worth its place in a small cache.
MAX_BYTES = 100_000
PATHS = frozenset(
    {
        "/v1/market/seller-home",
        # The creator's Home (``app/(studio)/studio/page.tsx``, ``studio_phone_home.dart``).
        "/v1/discovery/feed",
        "/v1/market/contracts",
        "/v1/market/creator/counts",
        "/v1/market/creator/profile",
        "/v1/market/earnings/summary",
        "/v1/market/reviews/count",
        "/v1/market/today",
        "/v1/market/trust",
        "/v1/network/access",
        "/v1/network/profile-views",
        "/v1/opportunities",
    }
)
#: Sent as a POST and no change: "this card was seen" (as in ``lib/api.ts``), and the question
#: for these answers itself.
SIGNALS = frozenset(
    {
        "/v1/app/last",
        "/v1/discovery/events",
        "/v1/discovery/seller/events",
        "/v1/hire/events",
    }
)


def _of_a_home(path: str, query: str) -> bool:
    """A Home asks for the first page of a list, without a filter: only that is worth keeping."""
    return path in PATHS and {name for name, _ in parse_qsl(query)} <= {"surface", "platform"}


def _key(who: Principal, path: str, query: str) -> str:
    asked = f"{path}?{urlencode(sorted(parse_qsl(query, keep_blank_values=True)))}"
    digest = hashlib.sha256(asked.encode()).hexdigest()[:32]
    return f"last:{who.tenant_id}:{who.user_id}:{who.role}:{digest}"


def _changed_key(tenant: uuid.UUID) -> str:
    return f"last:{tenant}:changed"


async def read(settings: Settings, who: Principal, asked: list[str]) -> dict[str, str]:
    """The kept text of each of ``asked`` (a path with its query) that there is one of."""
    wanted = [(a, urlsplit(a)) for a in asked]
    wanted = [(a, url) for a, url in wanted if _of_a_home(url.path, url.query)]
    if settings.read_cache_ttl <= 0 or who.tenant_id is None or not wanted:
        return {}
    try:
        since, *kept = await get_cache(settings).get_many(
            [_changed_key(who.tenant_id), *(_key(who, url.path, url.query) for _, url in wanted)]
        )
    except Exception:
        log.warning("the last answers cannot be read", exc_info=True)
        return {}
    out: dict[str, str] = {}
    for (question, _), entry in zip(wanted, kept, strict=True):
        began, _, text = (entry or "").partition("\n")
        if text and float(began) > float(since or 0):
            out[question] = text
    return out


async def changed(settings: Settings, tenant: uuid.UUID) -> None:
    """Somebody changed something in this workspace: what was read before it is not shown."""
    if settings.read_cache_ttl <= 0:
        return
    try:
        await get_cache(settings).set(
            _changed_key(tenant), repr(time.time()), ttl_seconds=KEEP_SECONDS
        )
    except Exception:
        log.warning("the last answers cannot be dropped", exc_info=True)


class KeepLastAnswers:
    """Keeps the text of a good answer to one of :data:`PATHS`, once it has been sent."""

    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        self._app = app
        self._settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "GET"
            or not _of_a_home(scope["path"], scope["query_string"].decode("latin-1"))
            or self._settings.read_cache_ttl <= 0
        ):
            await self._app(scope, receive, send)
            return
        began, status, body = time.time(), 0, bytearray()

        async def note(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body":
                body.extend(message.get("body", b""))
            await send(message)

        await self._app(scope, receive, note)
        who: Any = scope.get("state", {}).get("ecomsbd_principal")
        if status != 200 or who is None or who.tenant_id is None or len(body) > MAX_BYTES:
            return
        try:
            await get_cache(self._settings).set(
                _key(who, scope["path"], scope["query_string"].decode("latin-1")),
                f"{began!r}\n{body.decode()}",
                ttl_seconds=KEEP_SECONDS,
            )
        except Exception:
            log.warning("an answer cannot be kept", exc_info=True)


def as_object(kept: dict[str, str]) -> str:
    """``{"/v1/market/today": <its answer>, ...}`` without reading the answers."""
    return "{" + ",".join(f"{json.dumps(q)}:{text}" for q, text in kept.items()) + "}"
