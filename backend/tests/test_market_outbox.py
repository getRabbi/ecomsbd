"""V5 WP-M0.4: outbox hardening and the market fan-out.

* ``register_handler`` refuses a second, different handler for a topic.
* ``common.outbox.enqueue`` fans an attributed order's order/parcel change out
  to exactly one ``market.order_outcome`` (dedupe key
  ``mkt:{order_id}:{consignment_id}:{new_status}``); an order nobody attributed
  adds nothing, a replay adds nothing, any other topic costs no query.
* The ``market.order_outcome`` handler hands the outcome to the commission
  consumer and refuses (retry, never DONE) while none is installed.

The attribution table is WP-M3.1; a fake lookup stands in for it here.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

# Every module that registers handlers, as the worker imports them.
import app.automation.jobs
import app.billing.jobs
import app.confirmations.jobs
import app.feedback.jobs
import app.integrations.outbound
import app.market.jobs
import app.promotions.jobs
import app.voice.jobs
from app.common.outbox import OutboxEvent, OutboxTopic, enqueue
from app.market import hooks
from app.market.hooks import CREATED, NO_CONSIGNMENT, OrderOutcome, set_attribution_lookup
from app.market.jobs import OutcomeNotConsumedError, set_outcome_consumer
from app.worker.jobs import HANDLERS, DuplicateHandlerError, register_handler

MARKET = str(OutboxTopic.MARKET_ORDER_OUTCOME)


class FakeAttributions:
    """Orders with an ACTIVE attribution; counts lookups."""

    def __init__(self) -> None:
        self.orders: set[uuid.UUID] = set()
        self.calls = 0

    async def __call__(self, _session: AsyncSession, _tenant: uuid.UUID, order: uuid.UUID) -> bool:
        self.calls += 1
        return order in self.orders


@pytest_asyncio.fixture
async def attributions() -> AsyncIterator[FakeAttributions]:
    fake = FakeAttributions()
    previous = set_attribution_lookup(fake)
    try:
        yield fake
    finally:
        set_attribution_lookup(previous)


@contextmanager
def count_statements(session: AsyncSession) -> Iterator[list[str]]:
    statements: list[str] = []
    engine = session.sync_session.get_bind()

    def _record(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        statements.append(statement)

    sa.event.listen(engine, "before_cursor_execute", _record)
    try:
        yield statements
    finally:
        sa.event.remove(engine, "before_cursor_execute", _record)


def _parcel_change(
    order: uuid.UUID, consignment: uuid.UUID, new: str = "DELIVERED"
) -> dict[str, Any]:
    return {
        "order_id": str(order),
        "consignment_id": str(consignment),
        "old_status": "IN_TRANSIT",
        "new_status": new,
    }


async def _market_rows(session: AsyncSession, order: uuid.UUID) -> list[OutboxEvent]:
    rows = (await session.scalars(sa.select(OutboxEvent).where(OutboxEvent.topic == MARKET))).all()
    return [row for row in rows if row.payload.get("order_id") == str(order)]


# --------------------------------------------------------------- registry ---


def test_a_second_handler_for_a_topic_is_refused() -> None:
    topic = f"test.m04.{uuid.uuid4().hex}"

    async def first(_session: AsyncSession, _event: OutboxEvent) -> None:
        return None

    async def second(_session: AsyncSession, _event: OutboxEvent) -> None:
        return None

    try:
        register_handler(topic)(first)
        register_handler(topic)(first)  # the same definition again is not a second consumer
        with pytest.raises(DuplicateHandlerError, match=topic):
            register_handler(topic)(second)
        assert HANDLERS[topic] is first, "the first registration stays the winner"
    finally:
        HANDLERS.pop(topic, None)


def test_every_handler_module_imports_without_a_duplicate() -> None:
    # The imports at the top of this file ran every register_handler under the
    # guard; reaching here means no topic has two handlers.
    assert HANDLERS[MARKET] is app.market.jobs.on_order_outcome
    for topic in hooks.FAN_OUT_TOPICS:
        assert topic in HANDLERS, topic
        assert HANDLERS[topic].__module__ != "app.market.jobs", "M13: fan out, never re-register"


# ---------------------------------------------------------------- fan-out ---


async def test_other_topics_return_before_any_query(system_db, attributions) -> None:
    event = OutboxEvent(
        id=uuid.uuid4(), tenant_id=uuid.uuid4(), topic=str(OutboxTopic.ORDER_BOOKED), payload={}
    )
    with count_statements(system_db) as statements:
        await hooks.schedule_event(system_db, event)
    assert statements == []
    assert attributions.calls == 0


async def test_without_an_attribution_lookup_nothing_is_queried(system_db) -> None:
    previous = set_attribution_lookup(None)
    try:
        event = OutboxEvent(
            id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            topic=str(OutboxTopic.CONSIGNMENT_STATUS_CHANGED),
            payload=_parcel_change(uuid.uuid4(), uuid.uuid4()),
        )
        with count_statements(system_db) as statements:
            await hooks.schedule_event(system_db, event)
        assert statements == []
    finally:
        set_attribution_lookup(previous)


async def test_a_parcel_change_of_an_unattributed_order_adds_nothing(
    system_db, attributions
) -> None:
    tenant, order = uuid.uuid4(), uuid.uuid4()
    await enqueue(
        system_db,
        OutboxTopic.CONSIGNMENT_STATUS_CHANGED,
        _parcel_change(order, uuid.uuid4()),
        tenant_id=tenant,
    )
    await system_db.flush()
    assert attributions.calls == 1
    assert await _market_rows(system_db, order) == []


async def test_an_attributed_parcel_change_adds_exactly_one_and_a_replay_none(
    system_db, attributions
) -> None:
    tenant, order, parcel = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    attributions.orders.add(order)

    source = await enqueue(
        system_db,
        OutboxTopic.CONSIGNMENT_STATUS_CHANGED,
        _parcel_change(order, parcel),
        tenant_id=tenant,
    )
    # A replay in the same transaction, before anything is flushed.
    await enqueue(
        system_db,
        OutboxTopic.CONSIGNMENT_STATUS_CHANGED,
        _parcel_change(order, parcel),
        tenant_id=tenant,
    )
    await system_db.flush()
    # And one after the first is written.
    await enqueue(
        system_db,
        OutboxTopic.CONSIGNMENT_STATUS_CHANGED,
        _parcel_change(order, parcel),
        tenant_id=tenant,
    )
    await system_db.flush()

    rows = await _market_rows(system_db, order)
    assert len(rows) == 1
    row = rows[0]
    assert row.tenant_id == tenant
    assert row.dedupe_key == f"mkt:{order}:{parcel}:DELIVERED"
    assert row.payload == {
        "order_id": str(order),
        "consignment_id": str(parcel),
        "source_topic": str(OutboxTopic.CONSIGNMENT_STATUS_CHANGED),
        "source_event_id": str(source.id),
        "old_status": "IN_TRANSIT",
        "new_status": "DELIVERED",
    }

    # The next status of the same parcel is a new outcome.
    await enqueue(
        system_db,
        OutboxTopic.CONSIGNMENT_STATUS_CHANGED,
        _parcel_change(order, parcel, new="RETURNED"),
        tenant_id=tenant,
    )
    await system_db.flush()
    keys = sorted(row.dedupe_key or "" for row in await _market_rows(system_db, order))
    assert keys == sorted([f"mkt:{order}:{parcel}:DELIVERED", f"mkt:{order}:{parcel}:RETURNED"])


async def test_order_level_changes_use_the_no_parcel_key(system_db, attributions) -> None:
    tenant, order = uuid.uuid4(), uuid.uuid4()
    attributions.orders.add(order)
    await enqueue(
        system_db,
        OutboxTopic.ORDER_CREATED,
        {"order_id": str(order), "order_number": "A-1"},
        tenant_id=tenant,
    )
    await enqueue(
        system_db,
        OutboxTopic.ORDER_STATUS_CHANGED,
        {"order_id": str(order), "from": "CONFIRMED", "to": "CANCELLED"},
        tenant_id=tenant,
    )
    await system_db.flush()
    keys = sorted(row.dedupe_key or "" for row in await _market_rows(system_db, order))
    assert keys == sorted(
        [f"mkt:{order}:{NO_CONSIGNMENT}:{CREATED}", f"mkt:{order}:{NO_CONSIGNMENT}:CANCELLED"]
    )


async def test_an_event_without_an_order_or_tenant_is_ignored(system_db, attributions) -> None:
    await enqueue(
        system_db,
        OutboxTopic.CONSIGNMENT_STATUS_CHANGED,
        {"consignment_id": str(uuid.uuid4()), "new_status": "DELIVERED"},
        tenant_id=uuid.uuid4(),
    )
    event = OutboxEvent(
        id=uuid.uuid4(),
        tenant_id=None,
        topic=str(OutboxTopic.ORDER_CREATED),
        payload={"order_id": str(uuid.uuid4())},
    )
    await hooks.schedule_event(system_db, event)
    assert attributions.calls == 0


# ---------------------------------------------------------------- handler ---


def _outcome_event(order: uuid.UUID, payload: dict[str, Any] | None = None) -> OutboxEvent:
    outcome = OrderOutcome(
        order_id=order,
        consignment_id=uuid.uuid4(),
        source_topic=str(OutboxTopic.CONSIGNMENT_STATUS_CHANGED),
        old_status="IN_TRANSIT",
        new_status="DELIVERED",
    )
    return OutboxEvent(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        topic=MARKET,
        payload=payload if payload is not None else outcome.to_payload(uuid.uuid4()),
    )


async def test_the_handler_refuses_while_no_consumer_is_installed(system_db) -> None:
    previous = set_outcome_consumer(None)
    try:
        with pytest.raises(OutcomeNotConsumedError):
            await HANDLERS[MARKET](system_db, _outcome_event(uuid.uuid4()))
    finally:
        set_outcome_consumer(previous)


async def test_the_handler_hands_the_outcome_to_the_consumer(system_db) -> None:
    seen: list[OrderOutcome] = []

    async def consumer(_session: AsyncSession, outcome: OrderOutcome) -> None:
        seen.append(outcome)

    order = uuid.uuid4()
    previous = set_outcome_consumer(consumer)
    try:
        await HANDLERS[MARKET](system_db, _outcome_event(order))
        # A malformed payload is logged and acknowledged, never handed over.
        await HANDLERS[MARKET](system_db, _outcome_event(order, payload={"order_id": "x"}))
    finally:
        set_outcome_consumer(previous)
    assert [(o.order_id, o.new_status) for o in seen] == [(order, "DELIVERED")]
