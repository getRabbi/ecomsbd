"""Readiness accepts a database that is ahead of this build (release order: migrate, then deploy).

The four states of ``checks.database.state``: at_head and ahead are ready; behind and missing are not.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.api import health


def _older_revision() -> str:
    head = health.migration_head()
    assert head is not None
    revision = health._scripts().get_revision(head)
    assert revision is not None
    older = revision.down_revision
    assert isinstance(older, str), "head should have a single parent"
    return older


def test_head_is_at_head() -> None:
    assert health.migration_state(health.migration_head()) == "at_head"


def test_unknown_revision_is_ahead() -> None:
    assert health.migration_state("zz999999") == "ahead"


def test_older_revision_in_history_is_behind() -> None:
    assert health.migration_state(_older_revision()) == "behind"


@pytest.mark.parametrize("revision", [None, ""])
def test_no_revision_is_missing(revision: str | None) -> None:
    assert health.migration_state(revision) == "missing"


def test_only_head_and_ahead_are_ready() -> None:
    assert {"at_head", "ahead"} == health.READY_STATES


async def test_ready_endpoint_reports_at_head(client: AsyncClient) -> None:
    response = await client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"]["database"]["state"] == "at_head"


async def test_ready_endpoint_is_ready_when_the_database_is_ahead(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Pretend this build is the previous one: it knows nothing past the parent of the real head,
    # so the test database (at the real head) is ahead of it.
    older = _older_revision()
    known = health.migration_history() - {health.migration_head()}
    monkeypatch.setattr(health, "migration_head", lambda: older)
    monkeypatch.setattr(health, "migration_history", lambda: known)
    response = await client.get("/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"]["state"] == "ahead"


async def test_ready_endpoint_is_not_ready_when_the_database_is_behind(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Pretend this build has one more migration than the test database.
    real_head = health.migration_head()
    monkeypatch.setattr(health, "migration_head", lambda: "zz999999")
    monkeypatch.setattr(health, "migration_history", lambda: frozenset({real_head, "zz999999"}))
    response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["database"]["state"] == "behind"
