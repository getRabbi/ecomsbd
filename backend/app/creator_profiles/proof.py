"""What a creator's finished work measured (seller final, D10), as a shop reads it on a card:
the share of orders that arrive and the share of jobs handed in on time.

Below :data:`PROOF_ORDERS` finished orders or :data:`PROOF_JOBS` jobs there is no number: the
apps write "New", never a share of a handful. The count behind a share is a band only.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["PROOF_JOBS", "PROOF_ORDERS", "measured", "proof_view"]

PROOF_ORDERS = 10
PROOF_JOBS = 3


def measured(*, delivered: int, failed: int, jobs: int, late: int) -> dict[str, Any] | None:
    """``{arrive_bps, arrive_of, on_time_bps, on_time_of}`` with only what is known."""
    from app.market.projections import band

    out: dict[str, Any] = {}
    finished = delivered + failed
    if finished >= PROOF_ORDERS:
        out |= {"arrive_bps": delivered * 10_000 // finished, "arrive_of": band(finished)}
    if jobs >= PROOF_JOBS:
        out |= {"on_time_bps": (jobs - late) * 10_000 // jobs, "on_time_of": band(jobs)}
    return out or None


def proof_view(
    proof: Mapping[str, Any] | None, hire_record: Mapping[str, Any] | None
) -> dict[str, Any]:
    """The four values for an answer. A row written before the column says what its record
    of jobs says."""
    own, record = proof or {}, hire_record or {}
    return {
        "arrive_bps": own.get("arrive_bps"),
        "arrive_of": own.get("arrive_of"),
        "on_time_bps": own.get("on_time_bps", record.get("on_time_bps")),
        "on_time_of": own.get("on_time_of", record.get("finished_band")),
    }
