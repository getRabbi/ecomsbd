"""What a creator can switch off one by one ("Tell me when", Studio settings).

A kind such as ``MARKET_DEAL_UPDATE`` carries many different things, so a topic is one or more
events of it. A muted topic is not pushed; the notice stays in the list, like a muted kind.
Topics live in the preference's ``muted_kinds`` as ``TOPIC:<name>``: the installed phone apps
send that list back whole, so the API keeps topics apart from it (``muted_topics``).

A changed payout method belongs to no topic: nobody switches that one off by accident.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from enum import StrEnum
from typing import Any

__all__ = ["Topic", "merge", "topic_of", "topics_in"]

_PREFIX = "TOPIC:"


class Topic(StrEnum):
    #: Money can be withdrawn; while shops pay straight, money is due.
    MONEY_AVAILABLE = "MONEY_AVAILABLE"
    #: A withdrawal was sent, or failed.
    WITHDRAWAL = "WITHDRAWAL"
    WITHDRAW_AGAIN = "WITHDRAW_AGAIN"
    #: An invite, an offer or an answer from a brand.
    BRAND = "BRAND"
    DRAFT_DUE = "DRAFT_DUE"
    NEW_WORK = "NEW_WORK"


_KINDS = {"MARKET_NEW_MATCH": Topic.NEW_WORK, "MARKET_DIGEST": Topic.NEW_WORK}
_EVENTS: dict[tuple[str, str], Topic] = {
    (kind, event): topic
    for kind, topic, events in (
        (
            "MARKET_DEAL_UPDATE",
            Topic.MONEY_AVAILABLE,
            ("MONEY_AVAILABLE", "RELEASABLE", "STATEMENT_READY"),
        ),
        ("MARKET_DEAL_UPDATE", Topic.WITHDRAWAL, ("PAYOUT_PAID", "PAYOUT_FAILED")),
        ("MARKET_DEAL_UPDATE", Topic.WITHDRAW_AGAIN, ("WITHDRAW_AGAIN",)),
        (
            "MARKET_DEAL_UPDATE",
            Topic.BRAND,
            (
                "INVITE_RECEIVED",
                "APPLICATION_DECLINED",
                "STARTED",
                "SAMPLE_APPROVED",
                "SAMPLE_DECLINED",
            ),
        ),
        (
            "HIRE_UPDATE",
            Topic.BRAND,
            (
                "BID_INVITED",
                "BID_COUNTERED",
                "BID_DECLINED",
                "BID_CLOSED",
                "HIRE_OFFERED",
                "HIRE_HIRED",
                "HIRE_WITHDRAWN",
                "HIRE_REVISION_REQUESTED",
                "HIRE_DRAFT_APPROVED",
            ),
        ),
        ("HIRE_UPDATE", Topic.DRAFT_DUE, ("HIRE_DRAFT_DUE", "HIRE_PUBLISH_DUE")),
        ("HIRE_UPDATE", Topic.NEW_WORK, ("DIGEST_CAMPAIGNS",)),
    )
    for event in events
}


def topic_of(kind: str, payload: dict[str, Any] | None) -> Topic | None:
    params = (payload or {}).get("params")
    event = str(params.get("event") or "") if isinstance(params, dict) else ""
    return _KINDS.get(kind) or _EVENTS.get((kind, event))


def topics_in(muted: Iterable[str] | None) -> list[str]:
    """The topics among a preference's ``muted_kinds``."""
    return sorted(m.removeprefix(_PREFIX) for m in muted or [] if m.startswith(_PREFIX))


def merge(
    muted: Iterable[str] | None,
    *,
    kinds: Collection[str] | None = None,
    topics: Collection[str] | None = None,
) -> list[str]:
    """``muted_kinds`` with its kinds or its topics replaced; the other half is kept."""
    old = list(muted or [])
    keep = [m for m in old if not m.startswith(_PREFIX)] if kinds is None else list(kinds)
    names = topics_in(old) if topics is None else sorted({t for t in topics if t in set(Topic)})
    return [*keep, *(f"{_PREFIX}{name}" for name in names)]
