"""The outbox dispatcher hands the rest of its batch back when its time is up.

The whole batch commits at the end of a run, so a run the worker cuts off at its
120 s job timeout rolled back every DONE mark and the handlers ran again
(2026-12-19: the fee notices to 72 shops). With a time budget the run stops early,
gives the unstarted events back without counting an attempt, and commits.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa

from app.common.outbox import OutboxEvent, OutboxStatus
from app.core.clock import utc_now
from app.core.config import get_settings
from app.core.ids import new_id
from app.worker.jobs import HANDLERS, dispatch_outbox

TOPIC = "test.time_budget"


async def _drain() -> None:
    for _ in range(40):
        result = await dispatch_outbox()
        if not any(result.values()):
            return


async def _mine(system_db, ids: list[uuid.UUID]) -> list[OutboxEvent]:
    system_db.expire_all()
    found = await system_db.execute(sa.select(OutboxEvent).where(OutboxEvent.id.in_(ids)))
    return list(found.scalars())


async def test_a_spent_budget_hands_the_rest_back_without_an_attempt(system_db, monkeypatch):
    calls: list[uuid.UUID] = []

    async def handler(_session, event: OutboxEvent) -> None:
        calls.append(event.id)

    HANDLERS[TOPIC] = handler
    try:
        await _drain()
        ids = [new_id() for _ in range(3)]
        for event_id in ids:
            system_db.add(OutboxEvent(id=event_id, topic=TOPIC, payload={}, available_at=utc_now()))
        await system_db.commit()

        monkeypatch.setattr(get_settings(), "outbox_time_budget_seconds", 0.0)
        result = await dispatch_outbox()

        assert result["processed"] >= 1, "at least one event always runs"
        assert result["released"] >= 2
        events = await _mine(system_db, ids)
        done = [e for e in events if e.status == OutboxStatus.DONE]
        back = [e for e in events if e.status == OutboxStatus.PENDING]
        assert len(done) == 1 and len(back) == 2
        assert all(e.attempts == 0 and e.locked_at is None and e.locked_by is None for e in back)

        monkeypatch.setattr(get_settings(), "outbox_time_budget_seconds", 60.0)
        await _drain()
        events = await _mine(system_db, ids)
        assert all(e.status == OutboxStatus.DONE for e in events)
        assert sorted(calls) == sorted(ids), "each handler ran exactly once"
    finally:
        HANDLERS.pop(TOPIC, None)
