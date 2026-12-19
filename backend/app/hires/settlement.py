"""``settle()`` and ``recheck()``: every hire amount (V6 spec §2.3, invariant 5).

Pure functions of (frozen terms, metric snapshots, click counts, CPA commissions,
context). No I/O, no clock, integers only; a correction is a new adjustment row,
never an edited amount.

Views (``V_settle``) come only from API snapshots (levels L1/L2, invariant 1):
the newest one read inside the ``reading_window_hours`` before the settle day,
else the first one after it (never interpolated); none yet = ``AWAITING_READING``.

| Model | Gross |
|---|---|
| FLAT | ``price`` if still live at the settle day (UGC: on approval, no holdback) |
| CPM | ``min(cap, floor(rate × V / 1000))`` |
| FLAT_PLUS_CPM | ``base + min(cap − base, floor(rate × max(0, V − threshold) / 1000))`` |
| CPC | ``min(cap, rate × (clicks − bot clicks))`` |
| CPA | 0 here: the hire's V5 contract pays commissions (reported as ``cpa_paisa``) |
| HYBRID | the base part here + ``cpa_paisa`` |

FLAT and CPM-family amounts hold ``holdback_bps`` (20 %; 50 % while a
``VIEW_SPIKE`` integrity hold is on) to the recheck. Content removed before the
settle day pays no FLAT part and CPM on the last API views before removal, with
no holdback (the dispute decides the rest). Fees: the seller fee on the amount
actually paid (``fee_seller``; the fee funded on the unused cap goes back), the
creator fee on each released amount.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.fees.quote import discount_of, fee_of
from app.hires.terms import (
    AnyTerms,
    CpaTerms,
    CpcTerms,
    CpmTerms,
    FlatPlusCpmTerms,
    FlatTerms,
    HybridTerms,
    funding_paisa,
)

__all__ = [
    "API_LEVELS",
    "AWAITING_READING",
    "Clicks",
    "Recheck",
    "SettleContext",
    "Settlement",
    "Snapshot",
    "fee_paisa",
    "recheck",
    "recheck_due",
    "seller_fee",
    "settle",
    "settle_due",
    "views_at",
]

#: Snapshot source levels that can settle money by views (spec §2.4: L1 public API, L2 connected).
API_LEVELS = frozenset({"L1", "L2"})
AWAITING_READING = "AWAITING_READING"
_BPS = 10_000


@dataclass(frozen=True, slots=True)
class Snapshot:
    """One append-only metric reading (``metric_snapshots``)."""

    read_at: datetime
    views: int
    source_level: str = "L1"

    @property
    def verified(self) -> bool:
        return self.source_level in API_LEVELS


@dataclass(frozen=True, slots=True)
class Clicks:
    """``/go`` clicks for the hire's link up to the settle day, and those judged bots."""

    total: int = 0
    bots: int = 0

    @property
    def verified(self) -> int:
        return max(0, self.total - max(0, self.bots))


@dataclass(frozen=True, slots=True)
class SettleContext:
    published_at: datetime | None
    seller_fee_bps: int
    creator_fee_bps: int
    holdback_bps: int = 2_000
    #: ``VIEW_SPIKE`` (spec §2.4) extends the holdback to this share, bounded.
    integrity_holdback_bps: int = 5_000
    integrity_hold: bool = False
    #: When the content was found removed (live check), if it was.
    removed_at: datetime | None = None
    #: ``UGC_ASSET`` ends at approval: full price then, no publish and no holdback.
    ugc: bool = False
    reading_window_hours: int = 24
    recheck_days: int = 30
    recheck_drop_bps: int = 1_000
    #: A promotion on the seller fee: the rate it leaves and the most it takes off.
    promo_to_bps: int | None = None
    promo_cap_paisa: int = 0

    def seller_fee(self, amount_paisa: int) -> int:
        return seller_fee(
            amount_paisa, self.seller_fee_bps, self.promo_to_bps, self.promo_cap_paisa
        )[0]


@dataclass(slots=True)
class Settlement:
    state: str
    gross_paisa: int = 0
    fee_seller_paisa: int = 0
    fee_creator_paisa: int = 0
    holdback_paisa: int = 0
    payable_now_paisa: int = 0
    funded_paisa: int = 0
    fee_funded_paisa: int = 0
    refund_seller_paisa: int = 0
    fee_seller_refund_paisa: int = 0
    cpa_paisa: int = 0
    views_settle: int | None = None
    clicks_verified: int | None = None
    removed_early: bool = False
    explain: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "gross_paisa": self.gross_paisa,
            "fee_seller_paisa": self.fee_seller_paisa,
            "fee_creator_paisa": self.fee_creator_paisa,
            "holdback_paisa": self.holdback_paisa,
            "payable_now_paisa": self.payable_now_paisa,
            "funded_paisa": self.funded_paisa,
            "fee_funded_paisa": self.fee_funded_paisa,
            "refund_seller_paisa": self.refund_seller_paisa,
            "fee_seller_refund_paisa": self.fee_seller_refund_paisa,
            "cpa_paisa": self.cpa_paisa,
            "views_settle": self.views_settle,
            "clicks_verified": self.clicks_verified,
            "removed_early": self.removed_early,
            "explain": list(self.explain),
        }


@dataclass(slots=True)
class Recheck:
    #: RELEASED | REDUCED | REFUNDED | AWAITING_READING | HELD_FOR_DISPUTE
    state: str
    released_paisa: int = 0
    refund_seller_paisa: int = 0
    fee_creator_paisa: int = 0
    fee_seller_refund_paisa: int = 0
    views_recheck: int | None = None
    explain: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "released_paisa": self.released_paisa,
            "refund_seller_paisa": self.refund_seller_paisa,
            "fee_creator_paisa": self.fee_creator_paisa,
            "fee_seller_refund_paisa": self.fee_seller_refund_paisa,
            "views_recheck": self.views_recheck,
            "explain": list(self.explain),
        }


def fee_paisa(amount_paisa: int, bps: int) -> int:
    """Every hire fee: the one rounding of :func:`app.fees.quote.fee_of`."""
    return fee_of(amount_paisa, bps)


def seller_fee(
    amount_paisa: int, bps: int, promo_to_bps: int | None, promo_cap_paisa: int
) -> tuple[int, int]:
    """``(the seller's fee, what a promotion took off it)``."""
    gross = fee_paisa(amount_paisa, bps)
    if promo_to_bps is None:
        return gross, 0
    off = discount_of(amount_paisa, bps, promo_to_bps, promo_cap_paisa)
    return gross - off, off


def share_paisa(amount_paisa: int, bps: int) -> int:
    """``floor(amount × bps / 10000)``: a holdback, TDS or kill fee, not ecomsbd's fee."""
    return max(0, amount_paisa) * max(0, bps) // _BPS


def views_at(
    snapshots: Sequence[Snapshot], due: datetime, *, window_hours: int = 24
) -> Snapshot | None:
    """The API reading for ``due``: newest in ``[due − window, due]``, else first after."""
    verified = sorted((s for s in snapshots if s.verified), key=lambda s: s.read_at)
    start = due - timedelta(hours=window_hours)
    inside = [s for s in verified if start <= s.read_at <= due]
    if inside:
        return inside[-1]
    after = [s for s in verified if s.read_at > due]
    return after[0] if after else None


def _last_before(snapshots: Sequence[Snapshot], moment: datetime) -> Snapshot | None:
    verified = [s for s in snapshots if s.verified and s.read_at <= moment]
    return max(verified, key=lambda s: s.read_at) if verified else None


def settle_due(terms: AnyTerms, published_at: datetime) -> datetime:
    return published_at + timedelta(days=terms.settle_days)


def _min_live_days(terms: AnyTerms) -> int | None:
    base = terms.base if isinstance(terms, HybridTerms) else terms
    if isinstance(base, FlatTerms | FlatPlusCpmTerms):
        return base.min_live_days
    return None


def recheck_due(terms: AnyTerms, published_at: datetime, *, recheck_days: int = 30) -> datetime:
    """Day ``recheck_days`` after publish (A.1's "V30"); after a settle day at or past it,
    ``recheck_days`` after the settle day; never before a FLAT part's ``min_live_days``."""
    days = recheck_days if terms.settle_days < recheck_days else terms.settle_days + recheck_days
    live = _min_live_days(terms)
    if live is not None:
        days = max(days, live)
    return published_at + timedelta(days=days)


def _cpm_amount(rate: int, views: int, cap: int) -> int:
    return min(cap, rate * max(0, views) // 1000)


def settle(
    terms: AnyTerms,
    snapshots: Sequence[Snapshot],
    clicks: Clicks,
    orders: Sequence[int],
    *,
    context: SettleContext,
) -> Settlement:
    """Settle one hire's own money on its settle day (or at approval for UGC)."""
    explain: list[dict[str, Any]] = []
    base: AnyTerms = terms.base if isinstance(terms, HybridTerms) else terms
    cpa_paisa = 0
    if isinstance(terms, HybridTerms | CpaTerms):
        cpa_paisa = sum(max(0, int(o)) for o in orders)
        explain.append(
            {
                "step": "cpa",
                "orders": len(orders),
                "paid_by": "V5_COMMISSION",
                "amount_paisa": cpa_paisa,
            }
        )

    funded = funding_paisa(terms)
    fee_funded = context.seller_fee(funded)
    removed_early = False
    gross = 0
    holdback_able = False
    views: int | None = None
    clicks_verified: int | None = None

    if context.ugc:
        if not isinstance(base, FlatTerms):
            raise ValueError("a UGC asset is priced FLAT")
        gross = base.price_paisa
        explain.append({"step": "flat", "on": "APPROVAL", "price_paisa": gross})
    elif isinstance(base, CpaTerms):
        explain.append({"step": "cpa_only"})
    else:
        if context.published_at is None:
            raise ValueError("a published hire needs published_at")
        due = settle_due(terms, context.published_at)
        removed = context.removed_at
        removed_early = removed is not None and removed < due
        explain.append({"step": "settle_day", "due": due.isoformat(), "days": terms.settle_days})
        if removed_early:
            explain.append(
                {
                    "step": "removed",
                    "at": removed.isoformat() if removed else None,
                    "reason": "REMOVED_EARLY",
                }
            )

        if isinstance(base, CpmTerms | FlatPlusCpmTerms):
            reading = (
                _last_before(snapshots, removed)
                if removed_early and removed is not None
                else views_at(snapshots, due, window_hours=context.reading_window_hours)
            )
            if reading is None and not removed_early:
                return Settlement(
                    state=AWAITING_READING,
                    funded_paisa=funded,
                    fee_funded_paisa=fee_funded,
                    cpa_paisa=cpa_paisa,
                    explain=[*explain, {"step": "views", "reading": None}],
                )
            views = reading.views if reading is not None else 0
            explain.append(
                {
                    "step": "views",
                    "views": views,
                    "source": reading.source_level if reading else None,
                    "read_at": reading.read_at.isoformat() if reading else None,
                }
            )
            if isinstance(base, CpmTerms):
                gross = _cpm_amount(base.rate_per_1000_paisa, views, base.cap_paisa)
                explain.append(
                    {
                        "step": "cpm",
                        "rate_per_1000_paisa": base.rate_per_1000_paisa,
                        "cap_paisa": base.cap_paisa,
                        "amount_paisa": gross,
                    }
                )
                if base.min_guarantee_views is not None:
                    met = views >= base.min_guarantee_views
                    explain.append(
                        {
                            "step": "guarantee",
                            "views": base.min_guarantee_views,
                            "met": met,
                            "shortfall_views": 0 if met else base.min_guarantee_views - views,
                        }
                    )
            else:
                flat_part = 0 if removed_early else base.base_paisa
                above = max(0, views - base.threshold_views)
                cpm_part = min(
                    base.cap_paisa - base.base_paisa, base.rate_per_1000_paisa * above // 1000
                )
                gross = flat_part + cpm_part
                explain.append({"step": "flat", "price_paisa": flat_part})
                explain.append(
                    {
                        "step": "cpm",
                        "threshold_views": base.threshold_views,
                        "views_above": above,
                        "amount_paisa": cpm_part,
                        "cap_paisa": base.cap_paisa,
                    }
                )
            holdback_able = True
        elif isinstance(base, FlatTerms):
            gross = 0 if removed_early else base.price_paisa
            explain.append({"step": "flat", "price_paisa": gross})
            holdback_able = True
        elif isinstance(base, CpcTerms):
            clicks_verified = clicks.verified
            gross = min(base.cap_paisa, base.rate_per_click_paisa * clicks_verified)
            explain.append(
                {
                    "step": "cpc",
                    "clicks": clicks.total,
                    "bots": clicks.bots,
                    "verified": clicks_verified,
                    "rate_per_click_paisa": base.rate_per_click_paisa,
                    "cap_paisa": base.cap_paisa,
                    "amount_paisa": gross,
                }
            )

    holdback = 0
    if holdback_able and not removed_early and gross > 0:
        bps = context.integrity_holdback_bps if context.integrity_hold else context.holdback_bps
        holdback = share_paisa(gross, bps)
        explain.append(
            {
                "step": "holdback",
                "bps": bps,
                "amount_paisa": holdback,
                "integrity_hold": context.integrity_hold,
            }
        )
    payable_now = gross - holdback
    fee_seller = context.seller_fee(gross)
    fee_creator = fee_paisa(payable_now, context.creator_fee_bps)
    refund = max(0, funded - gross)
    fee_refund = max(0, fee_funded - fee_seller)
    explain.append(
        {
            "step": "fees",
            "seller_bps": context.seller_fee_bps,
            "seller_paisa": fee_seller,
            "creator_bps": context.creator_fee_bps,
            "creator_paisa": fee_creator,
        }
    )
    if refund or fee_refund:
        explain.append({"step": "refund", "amount_paisa": refund, "fee_paisa": fee_refund})
    return Settlement(
        state="SETTLED",
        gross_paisa=gross,
        fee_seller_paisa=fee_seller,
        fee_creator_paisa=fee_creator,
        holdback_paisa=holdback,
        payable_now_paisa=payable_now,
        funded_paisa=funded,
        fee_funded_paisa=fee_funded,
        refund_seller_paisa=refund,
        fee_seller_refund_paisa=fee_refund,
        cpa_paisa=cpa_paisa,
        views_settle=views,
        clicks_verified=clicks_verified,
        removed_early=removed_early,
        explain=explain,
    )


def recheck(
    terms: AnyTerms,
    settled: Settlement,
    snapshots: Sequence[Snapshot],
    *,
    context: SettleContext,
) -> Recheck:
    """Release, reduce or refund the holdback at the recheck (spec H4, §2.3).

    FLAT-family parts removed before ``min_live_days`` refund the holdback to the
    seller. CPM-family: ``V_recheck < (1 − drop) × V_settle`` reduces the holdback
    to ``floor(holdback × V_recheck / V_settle)``; otherwise it is released. CPM
    content removed before the recheck stays held for the dispute.
    """
    holdback = settled.holdback_paisa
    if holdback <= 0:
        return Recheck(state="RELEASED", explain=[{"step": "nothing_held"}])
    if context.published_at is None:
        raise ValueError("a recheck needs published_at")
    base: AnyTerms = terms.base if isinstance(terms, HybridTerms) else terms
    due = recheck_due(terms, context.published_at, recheck_days=context.recheck_days)
    explain: list[dict[str, Any]] = [{"step": "recheck_day", "due": due.isoformat()}]
    removed = context.removed_at
    live_days = _min_live_days(terms)

    def _done(state: str, released: int, views: int | None) -> Recheck:
        refund = holdback - released
        fee_before = settled.fee_seller_paisa
        fee_after = context.seller_fee(settled.gross_paisa - refund)
        result = Recheck(
            state=state,
            released_paisa=released,
            refund_seller_paisa=refund,
            fee_creator_paisa=fee_paisa(released, context.creator_fee_bps),
            fee_seller_refund_paisa=max(0, fee_before - fee_after),
            views_recheck=views,
            explain=explain,
        )
        explain.append(
            {"step": "result", "state": state, "released_paisa": released, "refund_paisa": refund}
        )
        return result

    if (
        live_days is not None
        and removed is not None
        and removed < context.published_at + timedelta(days=live_days)
    ):
        explain.append(
            {
                "step": "removed",
                "reason": "REMOVED_BEFORE_MIN_LIVE_DAYS",
                "min_live_days": live_days,
            }
        )
        return _done("REFUNDED", 0, None)

    if isinstance(base, FlatTerms):
        return _done("RELEASED", holdback, None)

    if isinstance(base, CpmTerms | FlatPlusCpmTerms):
        if removed is not None and removed < due:
            explain.append({"step": "removed", "reason": "REMOVED_BEFORE_RECHECK"})
            return Recheck(state="HELD_FOR_DISPUTE", explain=explain)
        reading = views_at(snapshots, due, window_hours=context.reading_window_hours)
        if reading is None:
            return Recheck(
                state=AWAITING_READING, explain=[*explain, {"step": "views", "reading": None}]
            )
        v_settle = settled.views_settle or 0
        v_now = reading.views
        explain.append(
            {
                "step": "views",
                "settle": v_settle,
                "recheck": v_now,
                "source": reading.source_level,
                "read_at": reading.read_at.isoformat(),
            }
        )
        if v_settle > 0 and v_now * _BPS < (_BPS - context.recheck_drop_bps) * v_settle:
            reduced = holdback * max(0, v_now) // v_settle
            explain.append(
                {
                    "step": "drop",
                    "rule": "RECHECK_DROP",
                    "drop_bps": (v_settle - v_now) * _BPS // v_settle,
                }
            )
            return _done("REDUCED", reduced, v_now)
        return _done("RELEASED", holdback, v_now)

    return _done("RELEASED", holdback, None)
