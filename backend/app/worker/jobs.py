"""Background jobs.

Phase A ships one real job — the outbox dispatcher — plus the handler registry
that later phases plug into.

The dispatcher is the piece every future side effect depends on: consignment
polling, unknown-booking reconciliation, payout matching, COD aging, the Friday
summary and SMS all become outbox topics with a handler (master spec sections
41, 42). Handlers are looked up by topic, and a topic with no handler is left
``PENDING`` rather than being marked done, so shipping a producer before its
consumer delays the work instead of losing it.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import (
    OutboxEvent,
    OutboxTopic,
    claim_batch,
    mark_done,
    mark_failed,
)
from app.core.config import get_settings
from app.core.context import ActorType, RequestContext, clear_context, set_context
from app.core.logging import get_logger, log_duration
from app.db.session import system_session

__all__ = ["HANDLERS", "DuplicateHandlerError", "dispatch_outbox", "register_handler"]

log = get_logger("app.worker")

Handler = Callable[[AsyncSession, OutboxEvent], Awaitable[None]]

#: topic -> handler. Populated by feature modules as they ship.
HANDLERS: dict[str, Handler] = {}


class DuplicateHandlerError(RuntimeError):
    """A second, different handler was registered for a topic that has one."""


def _same_handler(existing: Handler, func: Handler) -> bool:
    """The same function, or the same definition imported again.

    A module re-import (a reload, a second import path) builds a new function
    object for the very same definition; that is not a second consumer.
    """
    if existing is func:
        return True
    return (getattr(existing, "__module__", None), getattr(existing, "__qualname__", None)) == (
        getattr(func, "__module__", None),
        getattr(func, "__qualname__", None),
    )


def _handler_name(func: Handler) -> str:
    return f"{getattr(func, '__module__', '?')}.{getattr(func, '__qualname__', repr(func))}"


def register_handler(topic: OutboxTopic | str) -> Callable[[Handler], Handler]:
    """Register the one handler for an outbox topic.

    V5 WP-M0.4: a topic has exactly one handler. Registering a *different*
    function for a topic that already has one raises at import, instead of the
    later import silently replacing the earlier consumer (which of two modules
    won depended on import order). A feature that must react to an existing
    topic fans out at enqueue (``app.market.hooks``, locked decision M13).
    """
    key = str(topic)

    def decorator(func: Handler) -> Handler:
        existing = HANDLERS.get(key)
        if existing is not None and not _same_handler(existing, func):
            raise DuplicateHandlerError(
                f"outbox topic {key!r} already has handler {_handler_name(existing)}; "
                f"refusing {_handler_name(func)}. Fan out at enqueue instead."
            )
        HANDLERS[key] = func
        return func

    return decorator


@register_handler(OutboxTopic.TENANT_CREATED)
async def _on_tenant_created(_session: AsyncSession, event: OutboxEvent) -> None:
    """Record shop creation for the activation funnel (master spec section 119).

    Product analytics has no destination configured yet, so this only logs. It
    is a real handler for a real event, not a placeholder for a missing feature.
    """
    log.info(
        "activation: shop created",
        extra={"event": "shop_created", "tenant_id": event.payload.get("tenant_id")},
    )


@register_handler(OutboxTopic.USER_SIGNED_IN)
async def _on_user_signed_in(_session: AsyncSession, event: OutboxEvent) -> None:
    log.info(
        "activation: user signed in",
        extra={
            "event": "otp_verified",
            "is_new_user": event.payload.get("is_new_user"),
        },
    )


@register_handler(OutboxTopic.IMPORT_COMMIT_REQUESTED)
async def _on_import_commit_requested(session: AsyncSession, event: OutboxEvent) -> None:
    """Commit a large import in the worker.

    The request marked the batch COMMITTING and enqueued this inside its own
    transaction, so the job exists if and only if the request committed. The
    commit itself is idempotent — it only ever selects rows still READY or
    WARNING — so a redelivered event finds nothing left to do rather than
    creating a second copy of anything.
    """
    import_id = event.payload.get("import_id")
    if not import_id:
        return

    from app.imports.service import build_import_service

    service = build_import_service(session)
    await service.commit(uuid.UUID(str(import_id)))


@register_handler(OutboxTopic.IMPORT_COMMITTED)
async def _on_import_committed(_session: AsyncSession, event: OutboxEvent) -> None:
    """Tell the uploader when a commit finished with many rejected rows.

    Runs on its own tenant-scoped session: the outbox session is unscoped, and
    an alert lookup must only ever see this shop's notifications. A failure is
    logged rather than retried — the daily smart-alert scan finds the import
    again — so an alert problem can never hold up the outbox.
    """
    import_id = event.payload.get("import_id")
    if not import_id:
        return

    from app.db.session import session_scope
    from app.notifications.smart import SmartAlerts

    try:
        async with session_scope() as session:
            await SmartAlerts(session).import_alert(uuid.UUID(str(import_id)))
    except Exception as exc:
        log.warning(
            "import alert could not be raised",
            extra={"import_id": str(import_id), "error": type(exc).__name__},
        )


async def dispatch_outbox(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Claim and process a batch of outbox events.

    Runs in a system session: the outbox spans tenants by design, and each event
    carries the tenant it belongs to, which is installed into the context before
    its handler runs so handler queries stay scoped.
    """
    settings = get_settings()
    worker_id = str((ctx or {}).get("job_id") or f"worker-{uuid.uuid4().hex[:8]}")

    processed = failed = skipped = released = 0
    started = time.monotonic()

    async with system_session("worker: outbox dispatch") as session:
        events = await claim_batch(
            session, worker_id=worker_id, batch_size=settings.outbox_batch_size
        )

        for index, event in enumerate(events):
            # The whole batch commits at the end. A run the worker cuts off at its
            # job timeout rolls back every DONE mark, and the handlers run again
            # (fee notices, 2026-12-19). Hand the rest back while there is time;
            # the next run, 15 s later, takes them. At least one event always runs.
            if (processed or failed) and (
                time.monotonic() - started >= settings.outbox_time_budget_seconds
            ):
                for rest in events[index:]:
                    rest.status = "PENDING"
                    rest.locked_at = None
                    rest.locked_by = None
                released = len(events) - index
                log.info(
                    "outbox time budget used, rest handed back",
                    extra={"processed": processed, "failed": failed, "released": released},
                )
                break

            handler = HANDLERS.get(event.topic)
            if handler is None:
                # Release it so the handler's own release picks it up, instead
                # of discarding a side effect that was promised to a seller.
                event.status = "PENDING"
                event.locked_at = None
                event.locked_by = None
                skipped += 1
                log.warning(
                    "outbox topic has no handler yet",
                    extra={"topic": event.topic, "outbox_event_id": str(event.id)},
                )
                continue

            token = set_context(
                RequestContext(
                    trace_id=event.trace_id or uuid.uuid4().hex,
                    tenant_id=event.tenant_id,
                    actor_type=ActorType.SYSTEM,
                    job_name=f"outbox:{event.topic}",
                )
            )
            try:
                with log_duration(log, "outbox.handle", topic=event.topic):
                    await handler(session, event)
                await mark_done(session, event)
                processed += 1
            except Exception as exc:
                await mark_failed(
                    session,
                    event,
                    f"{type(exc).__name__}: {exc}",
                    max_attempts=settings.outbox_max_attempts,
                )
                failed += 1
            finally:
                clear_context(token)

    return {"processed": processed, "failed": failed, "skipped": skipped, "released": released}
