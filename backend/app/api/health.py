"""Health endpoints.

Master spec section 116::

    /health/live    - the process is up
    /health/ready   - required dependencies are reachable and migrations current

Readiness checks the database, the migration revision and Redis when it is
configured. The revision may be this build's head or *ahead* of it (a revision
this build does not know, i.e. a later additive migration already ran): every
migration is additive, so the previous build still works on the newer schema
and a release can migrate first without taking the running pods out. A revision
that is *behind* (an older one in this build's history) or missing is not ready. It deliberately does **not** call any courier: provider health is a
separate concern (section 49), and letting a courier outage mark the app
unhealthy would take the seller's own data offline for a problem that only
affects booking.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Response, status

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.session import system_session

router = APIRouter(prefix="/health", tags=["health"])

log = get_logger(__name__)


@router.get("/live", summary="Liveness probe")
async def live() -> dict[str, str]:
    """Cheap and dependency-free, so a database blip never restarts the process."""
    return {"status": "ok", "service": "ecomsbd"}


@lru_cache(maxsize=1)
def _scripts() -> ScriptDirectory:
    return ScriptDirectory(str(Path(__file__).resolve().parents[2] / "migrations"))


@lru_cache(maxsize=1)
def migration_head() -> str | None:
    return _scripts().get_current_head()


@lru_cache(maxsize=1)
def migration_history() -> frozenset[str]:
    """Every revision this build ships, head included."""
    return frozenset(rev.revision for rev in _scripts().walk_revisions())


def migration_state(revision: str | None) -> str:
    """``at_head``, ``ahead`` (unknown to this build), ``behind`` (older, known) or ``missing``."""
    if not revision:
        return "missing"
    if revision == migration_head():
        return "at_head"
    if revision in migration_history():
        return "behind"
    return "ahead"


READY_STATES = frozenset({"at_head", "ahead"})


@router.get("", summary="Production health")
@router.get("/ready", summary="Readiness probe")
async def ready(response: Response) -> dict[str, Any]:
    """Report whether this instance can serve traffic."""
    settings = get_settings()
    checks: dict[str, Any] = {}
    healthy = True

    try:
        async with system_session("health: readiness probe") as session:
            await session.execute(sa.text("SELECT 1"))
            revision = (
                await session.execute(sa.text("SELECT version_num FROM alembic_version"))
            ).scalar_one_or_none()
        state = migration_state(revision)
        if state in READY_STATES:
            checks["database"] = {"status": "ok", "state": state, "migration": revision}
        else:
            checks["database"] = {"status": "degraded", "state": state, "migration": revision}
            healthy = False
    except Exception as exc:
        log.warning("readiness: database check failed", extra={"error_type": type(exc).__name__})
        checks["database"] = {"status": "error"}
        healthy = False

    if settings.redis_url:
        try:
            from app.common.cache import get_cache

            await get_cache().set("health:ready", "1", ttl_seconds=30)
            checks["redis"] = {"status": "ok"}
        except Exception as exc:
            log.warning("readiness: redis check failed", extra={"error_type": type(exc).__name__})
            checks["redis"] = {"status": "error"}
            healthy = False
    else:
        checks["redis"] = {"status": "not_configured"}

    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {"status": "ok" if healthy else "degraded", "checks": checks}


__all__ = ["router"]
