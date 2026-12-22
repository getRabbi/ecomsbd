"""The outbox dispatcher hands the rest of its batch back when its time is up.

The whole batch commits at the end of a run, so a run the worker cuts off at its
120 s job timeout rolled back every DONE mark and the handlers ran again
(2026-12-19: the fee notices to 72 shops). With a time budget the run stops early,
gives the unstarted events back without counting an attempt, and commits.

The test database is shared by the whole run, so other tests' events may wait in
the outbox. Ours are the oldest and each batch is exactly as big as what is left of
ours: the dispatcher claims only ours and never runs another test's handler.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from app.common.outbox import OutboxEvent, OutboxStatus
from app.core.config import get_settings
from app.core.ids import new_id
from app.worker.jobs import HANDLERS, dispatch_outbox

TOPIC = "test.time_budget"
LONG_AGO = datetime(2000, 1, 1, tzinfo=UTC)


async def _states(system_db, ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple]:
    found = await system_db.execute(
        sa.select(
            OutboxEvent.id,
            OutboxEvent.status,
            OutboxEvent.attempts,
            OutboxEvent.locked_at,
            OutboxEvent.locked_by,
        ).where(OutboxEvent.id.in_(ids))
    )
    states = {row.id: (row.status, row.attempts, row.locked_at, row.locked_by) for row in found}
    await system_db.rollback()  # hold no read lock while the dispatcher writes
    return states


async def test_a_spent_budget_hands_the_rest_back_without_an_attempt(system_db, monkeypatch):
    calls: list[uuid.UUID] = []

    async def handler(_session, event: OutboxEvent) -> None:
        calls.append(event.id)

    HANDLERS[TOPIC] = handler
    settings = get_settings()
    monkeypatch.setattr(settings, "outbox_batch_size", 3)
    try:
        ids = [new_id() for _ in range(3)]
        for event_id in ids:
            system_db.add(OutboxEvent(id=event_id, topic=TOPIC, payload={}, available_at=LONG_AGO))
        await system_db.commit()

        monkeypatch.setattr(settings, "outbox_time_budget_seconds", 0.0)
        result = await dispatch_outbox()

        assert result == {"processed": 1, "failed": 0, "skipped": 0, "released": 2}
        states = await _states(system_db, ids)
        done = [s for s in states.values() if s[0] == OutboxStatus.DONE]
        back = [s for s in states.values() if s[0] == OutboxStatus.PENDING]
        assert len(done) == 1 and len(back) == 2
        assert all(attempts == 0 and at is None and by is None for _, attempts, at, by in back)

        monkeypatch.setattr(settings, "outbox_time_budget_seconds", 60.0)
        monkeypatch.setattr(settings, "outbox_batch_size", 2)  # the two handed back
        result = await dispatch_outbox()

        assert result == {"processed": 2, "failed": 0, "skipped": 0, "released": 0}
        states = await _states(system_db, ids)
        assert all(s[0] == OutboxStatus.DONE for s in states.values())
        assert sorted(calls) == sorted(ids), "each handler ran exactly once"
    finally:
        HANDLERS.pop(TOPIC, None)
