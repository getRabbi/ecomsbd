"""A short process cache of "who is this token" (P1 speed work, 2026-12-15).

Resolving a Supabase token costs five reads (identity, user, session and the
memberships join) before the endpoint runs, and production runs the API far
from its database, so each read is a long round trip. A page load sends about
a dozen calls at once with the same token, and each did all five reads.

What is kept, per Supabase session id: the user and session rows as column
values, and the memberships list. A hit rebuilds the two rows as clean,
persistent objects in the request's own session (no SQL; a handler that changes
them still flushes a normal UPDATE). An entry is used only when:

*   it is younger than ``read_cache_seconds``,
*   no write to users, sessions, identities, memberships, shops or flags has
    happened in this process since it was read (``app.core.perf`` generation),
*   the token's subject is the one it was read for, and the token does not
    outlive what the session row says (a refreshed token is a miss once).

So a revoked session, a removed member, a renamed shop or a workspace switch
made through this API is seen by the next request; one made outside it (the
worker, another pod, a manual SQL change) within the TTL.

Concurrent misses for one session wait for the first one (single flight), so a
cold page load resolves the token once, not twelve times.
"""

from __future__ import annotations

import asyncio
import copy
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import make_transient_to_detached
from sqlalchemy.orm.attributes import set_committed_value

from app.auth.models import AuthSession
from app.auth.service import TenantSummary
from app.core.perf import generation
from app.users.models import User

__all__ = ["Resolved", "clear", "resolve"]

_MAX_ENTRIES = 10_000


@dataclass(frozen=True, slots=True)
class _Entry:
    subject: uuid.UUID
    user: dict[str, Any]
    session: dict[str, Any]
    memberships: tuple[TenantSummary, ...]
    generation: int
    at: float


@dataclass(frozen=True, slots=True)
class Resolved:
    user: User
    session: AuthSession
    memberships: tuple[TenantSummary, ...]
    hit: bool


_CACHE: dict[uuid.UUID, _Entry] = {}
_INFLIGHT: dict[uuid.UUID, asyncio.Future[None]] = {}


def clear() -> None:
    _CACHE.clear()


def _columns(obj: object) -> dict[str, Any]:
    state: Any = inspect(obj)
    loaded = state.dict
    return {
        attr.key: copy.deepcopy(loaded[attr.key])
        for attr in state.mapper.column_attrs
        if attr.key in loaded
    }


def _rebuild(db: AsyncSession, cls: type, values: dict[str, Any]) -> Any:
    existing = db.identity_map.get(inspect(cls).identity_key_from_primary_key([values["id"]]))
    if existing is not None:
        return existing
    obj: Any = inspect(cls).class_manager.new_instance()
    for key, value in values.items():
        set_committed_value(obj, key, copy.deepcopy(value))
    make_transient_to_detached(obj)
    db.add(obj)
    return obj


def _usable(entry: _Entry, subject: uuid.UUID, expires_at: Any, ttl: int) -> bool:
    return (
        entry.generation == generation()
        and time.monotonic() - entry.at < ttl
        and entry.subject == subject
        and expires_at <= entry.session["expires_at"]
    )


def note_touch(session_id: uuid.UUID, values: dict[str, Any]) -> None:
    """The quiet ``last_seen_at``/``expires_at`` write is on its way: no other request sends
    it again, and one with the same new token finds the entry usable instead of reading."""
    entry = _CACHE.get(session_id)
    if entry is not None:
        entry.session.update(values)


async def resolve(
    db: AsyncSession,
    *,
    session_id: uuid.UUID,
    subject: uuid.UUID,
    expires_at: Any,
    ttl: int,
    load: Callable[[], Awaitable[tuple[User, AuthSession, list[TenantSummary], bool]]],
) -> Resolved:
    """A cached principal, or ``load()`` (which returns user, session, memberships
    and whether it changed the session row, e.g. the automatic workspace pick)."""
    if not ttl:
        user, row, memberships, _changed = await load()
        return Resolved(user, row, tuple(memberships), hit=False)

    for waited in range(3):
        entry = _CACHE.get(session_id)
        if entry is not None and _usable(entry, subject, expires_at, ttl):
            return Resolved(
                _rebuild(db, User, entry.user),
                _rebuild(db, AuthSession, entry.session),
                entry.memberships,
                hit=True,
            )
        waiting = _INFLIGHT.get(session_id)
        if waiting is None or waited == 2:
            break
        # Another request with this session is reading it now: use its answer. A write
        # meanwhile makes that answer too old, so there may be a second one to wait for.
        await asyncio.shield(waiting)

    future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
    _INFLIGHT[session_id] = future
    try:
        seen = generation()
        user, row, memberships, changed = await load()
        if not changed:
            if len(_CACHE) >= _MAX_ENTRIES:
                _CACHE.clear()
            _CACHE[session_id] = _Entry(
                subject=subject,
                user=_columns(user),
                session=_columns(row),
                memberships=tuple(memberships),
                generation=seen,
                at=time.monotonic(),
            )
        return Resolved(user, row, tuple(memberships), hit=False)
    finally:
        _INFLIGHT.pop(session_id, None)
        future.set_result(None)
