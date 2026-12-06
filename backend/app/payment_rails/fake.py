"""The fake payment rail: every capability in memory, with failure injection.

Local and test only (``PAYMENT_RAIL=fake`` is refused in deployed environments).
State is per process: tests reset it with :func:`reset_fake_rail`.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import date

from app.core.clock import business_date
from app.payment_rails.port import (
    RailEvent,
    RailManifest,
    RailResult,
    RailStatementLine,
    RailStatus,
    load_rail_manifest,
)

__all__ = ["FakeRail", "fake_rail", "reset_fake_rail"]


@dataclass
class _FakeState:
    #: Operation kind ("DEPOSIT", "PAYOUT", "REFUND") → what to answer next.
    fail_next: dict[str, str] = field(default_factory=dict)
    #: Answer PROCESSING (complete later by webhook) instead of SUCCEEDED.
    asynchronous: bool = False
    kyc: dict[uuid.UUID, str] = field(default_factory=dict)
    #: idempotency key → (provider ref, kind, amount, status, day).
    operations: dict[str, tuple[str, str, int, RailStatus, date]] = field(default_factory=dict)


_STATE = _FakeState()


def reset_fake_rail() -> _FakeState:
    global _STATE
    _STATE = _FakeState()
    return _STATE


class FakeRail:
    name = "fake"

    def __init__(self) -> None:
        manifest = load_rail_manifest("fake")
        if manifest is None:  # pragma: no cover - the manifest ships with the module
            raise RuntimeError("app/payment_rails/manifests/fake.yaml is missing")
        self.manifest: RailManifest = manifest

    @property
    def state(self) -> _FakeState:
        return _STATE

    def _run(self, kind: str, key: str, amount: int) -> RailResult:
        if key in _STATE.operations:
            ref, _kind, _amount, status, _day = _STATE.operations[key]
            return RailResult(status=status, provider_ref=ref)
        reason = _STATE.fail_next.pop(kind, None)
        ref = f"fake_{kind.lower()}_{uuid.uuid4().hex[:12]}"
        if reason:
            status = RailStatus.FAILED
        elif _STATE.asynchronous:
            status = RailStatus.PROCESSING
        else:
            status = RailStatus.SUCCEEDED
        _STATE.operations[key] = (ref, kind, amount, status, business_date())
        return RailResult(
            status=status,
            provider_ref=ref,
            redirect_url=f"https://rail.invalid/pay/{ref}" if kind == "DEPOSIT" else None,
            failure_reason=reason,
        )

    async def create_deposit(
        self, *, idempotency_key: str, tenant_id: uuid.UUID, amount_paisa: int
    ) -> RailResult:
        return self._run("DEPOSIT", idempotency_key, amount_paisa)

    async def payout(
        self,
        *,
        idempotency_key: str,
        tenant_id: uuid.UUID,
        amount_paisa: int,
        destination: dict[str, str],
    ) -> RailResult:
        return self._run("PAYOUT", idempotency_key, amount_paisa)

    async def refund(
        self, *, idempotency_key: str, tenant_id: uuid.UUID, amount_paisa: int
    ) -> RailResult:
        return self._run("REFUND", idempotency_key, amount_paisa)

    async def kyc_status(self, tenant_id: uuid.UUID) -> str:
        return _STATE.kyc.get(tenant_id, "VERIFIED")

    async def statement(self, day: date) -> list[RailStatementLine]:
        return [
            RailStatementLine(provider_ref=ref, kind=kind, amount_paisa=amount, status=status)
            for ref, kind, amount, status, when in _STATE.operations.values()
            if when == day and status == RailStatus.SUCCEEDED
        ]

    def complete(self, provider_ref: str, status: RailStatus) -> None:
        """Test helper: the rail finished an asynchronous operation."""
        for key, (ref, kind, amount, _status, day) in list(_STATE.operations.items()):
            if ref == provider_ref:
                _STATE.operations[key] = (ref, kind, amount, status, day)

    def parse_webhook(self, body: bytes) -> list[RailEvent]:
        data = json.loads(body.decode() or "{}")
        events = data.get("events") if isinstance(data, dict) else None
        out: list[RailEvent] = []
        for item in events or []:
            try:
                out.append(
                    RailEvent(
                        provider_ref=str(item["provider_ref"]),
                        status=RailStatus(str(item["status"])),
                        failure_reason=item.get("failure_reason"),
                    )
                )
            except (KeyError, ValueError):
                continue
        return out


def fake_rail() -> FakeRail:
    return FakeRail()
