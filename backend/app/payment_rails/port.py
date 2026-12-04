"""The ``PaymentRail`` port and its capability manifest (V5 spec §6.5, WP-M4.3).

Mirrors the courier and voice manifests: ``app/payment_rails/manifests/<rail>.yaml``
lists each capability (deposit, hold, release, refund, payout, statement,
webhook signature, KYC) with a state and a dated source. A capability is used
only when its state is ``true``; anything else is unsupported (V4 §1.2: an
unverified provider capability is unsupported).

A real partner ships only with ``docs/providers/payment_rails/<partner>/CONTRACT.md``
(operator-supplied docs). Until then only :class:`~app.payment_rails.fake.FakeRail`
exists, for local and test: ``BLOCKED: PAYMENT_PARTNER_CONTRACT_REQUIRED``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

import yaml

__all__ = [
    "MANIFEST_DIR",
    "RAIL_CAPABILITIES",
    "PaymentRail",
    "RailEvent",
    "RailManifest",
    "RailResult",
    "RailStatementLine",
    "RailStatus",
    "load_rail_manifest",
]

MANIFEST_DIR = Path(__file__).parent / "manifests"
RAIL_CAPABILITIES = (
    "deposit",
    "hold",
    "release",
    "refund",
    "payout",
    "statement",
    "webhook_signature",
    "kyc",
)


class RailStatus(StrEnum):
    SUCCEEDED = "SUCCEEDED"
    PROCESSING = "PROCESSING"
    FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class RailResult:
    status: RailStatus
    provider_ref: str | None = None
    redirect_url: str | None = None
    failure_reason: str | None = None


@dataclass(frozen=True, slots=True)
class RailEvent:
    """One verified webhook notice about an operation."""

    provider_ref: str
    status: RailStatus
    failure_reason: str | None = None


@dataclass(frozen=True, slots=True)
class RailStatementLine:
    provider_ref: str
    kind: str
    amount_paisa: int
    status: RailStatus


@dataclass(frozen=True, slots=True)
class RailManifest:
    rail: str
    display_name: str
    documentation_source: str
    capabilities: dict[str, bool] = field(default_factory=dict)
    #: Payouts need the recipient's KYC at the rail when ``kyc`` is true.
    kyc_required: bool = False

    def supports(self, capability: str) -> bool:
        return bool(self.capabilities.get(capability))


def load_rail_manifest(rail: str, *, directory: Path | None = None) -> RailManifest | None:
    path = (directory or MANIFEST_DIR) / f"{rail}.yaml"
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as handle:
        raw: dict[str, Any] = yaml.safe_load(handle) or {}
    capabilities: dict[str, bool] = {}
    for name in RAIL_CAPABILITIES:
        entry = (raw.get("capabilities") or {}).get(name) or {}
        # A capability is true only with a dated source.
        capabilities[name] = entry.get("state") is True and bool(entry.get("verified_at"))
    return RailManifest(
        rail=str(raw.get("rail") or rail),
        display_name=str(raw.get("display_name") or rail),
        documentation_source=str(raw.get("documentation_source") or ""),
        capabilities=capabilities,
        kyc_required=capabilities.get("kyc", False),
    )


class PaymentRail(Protocol):
    """A licensed partner's wallet: deposits in, payouts out, refunds back."""

    name: str
    manifest: RailManifest

    async def create_deposit(
        self, *, idempotency_key: str, tenant_id: uuid.UUID, amount_paisa: int
    ) -> RailResult: ...

    async def payout(
        self,
        *,
        idempotency_key: str,
        tenant_id: uuid.UUID,
        amount_paisa: int,
        destination: dict[str, str],
    ) -> RailResult: ...

    async def refund(
        self, *, idempotency_key: str, tenant_id: uuid.UUID, amount_paisa: int
    ) -> RailResult: ...

    async def kyc_status(self, tenant_id: uuid.UUID) -> str: ...

    async def statement(self, day: date) -> list[RailStatementLine]: ...

    def parse_webhook(self, body: bytes) -> list[RailEvent]: ...
