"""Courier live verification, recorded in the database (launch run 19).

A courier is *live-verified* once a real booking has shown, end to end, that
its status API answers for parcels it really carries. The manifest can say so
(``live_verified_at`` + ``live_evidence``, a code change); since run 19 the
worker also records it by itself, the first time **any** shop's real booking
gets a status from the poller, so Autopilot can open without a deploy.

The record is one ``feature_flags`` row per courier, key
``courier_live_verified:<provider>``, global, ``enabled`` true, with the
evidence in ``payload``: the order, the consignment, the status and when it was
seen. An operator can withdraw it by setting ``enabled`` false; the job never
writes a second row or overwrites one. No phone, address or name is stored.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.logging import get_logger

__all__ = [
    "KEY_PREFIX",
    "live_verification",
    "live_verified",
    "record_courier_live_verifications",
    "verification_key",
]

log = get_logger("app.couriers.live")

KEY_PREFIX = "courier_live_verified:"


def verification_key(provider: str) -> str:
    return f"{KEY_PREFIX}{provider}"


async def live_verification(db: AsyncSession, provider: str) -> dict[str, Any] | None:
    """The recorded evidence for ``provider``, or ``None`` (none, or withdrawn)."""
    from app.common.feature_flags import FeatureFlag

    row = await db.scalar(
        sa.select(FeatureFlag).where(
            FeatureFlag.key == verification_key(provider), FeatureFlag.tenant_id.is_(None)
        )
    )
    if row is None or not row.enabled:
        return None
    return dict(row.payload or {})


async def live_verified(db: AsyncSession, provider: str) -> bool:
    """The manifest's verification, or the one the worker recorded."""
    from app.couriers.capabilities import load_manifest

    manifest = load_manifest(provider)
    if manifest is not None and manifest.is_live_verified:
        return True
    return await live_verification(db, provider) is not None


async def _first_polled_status(db: AsyncSession, provider: str) -> dict[str, Any] | None:
    """The earliest poller status on a parcel booked through ``provider``."""
    from app.consignments.models import Consignment
    from app.couriers.models import CourierEvent, CourierEventKind, CourierEventSource

    found = (
        await db.execute(
            sa.select(
                CourierEvent.tenant_id,
                Consignment.order_id,
                Consignment.id,
                CourierEvent.raw_status,
                CourierEvent.normalized_status,
                CourierEvent.observed_at,
            )
            .join(Consignment, Consignment.id == CourierEvent.consignment_id)
            .where(
                CourierEvent.provider == provider,
                CourierEvent.kind == str(CourierEventKind.STATUS),
                CourierEvent.source == str(CourierEventSource.POLL),
                CourierEvent.raw_status.is_not(None),
                # A real booking: the courier gave the parcel its own id.
                Consignment.provider == provider,
                Consignment.provider_consignment_id.is_not(None),
            )
            .order_by(CourierEvent.observed_at, CourierEvent.id)
            .limit(1)
        )
    ).first()
    if found is None:
        return None
    tenant_id, order_id, consignment_id, raw, normalized, observed = found
    return {
        "tenant_id": str(tenant_id),
        "order_id": str(order_id),
        "consignment_id": str(consignment_id),
        "status": raw,
        "normalized_status": normalized,
        "observed_at": _iso(observed),
        "source": "POLL",
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


async def record_courier_live_verifications(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Worker job: record each courier's first real polled status, once."""
    from app.common.feature_flags import (
        COURIER_PROVIDER_FLAGS,
        FeatureFlag,
        FlagScope,
    )
    from app.couriers.capabilities import load_manifest
    from app.db.session import system_session

    recorded = 0
    for provider in sorted(COURIER_PROVIDER_FLAGS):
        manifest = load_manifest(provider)
        if manifest is not None and manifest.is_live_verified:
            continue
        async with system_session("couriers: live verification") as db:
            exists = await db.scalar(
                sa.select(FeatureFlag.id).where(
                    FeatureFlag.key == verification_key(provider),
                    FeatureFlag.tenant_id.is_(None),
                )
            )
            if exists is not None:
                continue
            evidence = await _first_polled_status(db, provider)
            if evidence is None:
                continue
            evidence["recorded_at"] = utc_now().isoformat()
            db.add(
                FeatureFlag(
                    id=uuid.uuid4(),
                    key=verification_key(provider),
                    scope=str(FlagScope.GLOBAL),
                    tenant_id=None,
                    enabled=True,
                    rollout_percentage=100,
                    payload=evidence,
                    description=(
                        f"{provider} live-verified by the worker: first real booking "
                        "with a polled courier status (launch run 19)"
                    ),
                )
            )
            recorded += 1
            log.info(
                "courier live-verified",
                extra={
                    "provider": provider,
                    "order_id": evidence["order_id"],
                    "status": evidence["status"],
                },
            )
    return {"recorded": recorded}
