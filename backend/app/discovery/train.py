"""Stage B: nightly training, daily evaluation and the registry's moves
(V5 spec §4.5, §4.10, WP-M5.6).

* ``discovery_train`` (03:00 BDT): for each head that is ready (≥ 2,000
  positive labels and ≥ 14 days of samples) it streams ``discovery_samples``
  in chunks of 5,000 (a short session per chunk; nothing is computed while a
  connection is held), trains a hashed linear head on days ≤ D−2 with one
  AdaGrad state across chunks and epochs, validates on day D−1, and stores a
  new ``discovery_models`` row: SHADOW when its numbers are sane, REJECTED
  otherwise. Training does not need ``market_learned_ranker_enabled``: a
  SHADOW head is scored offline and never served. Serving needs the flag.
* ``discovery_eval`` (04:00 BDT): scores every SHADOW, INTERLEAVE and ACTIVE
  head on yesterday's samples next to Stage A (the zero head = the base
  margin) and appends one daily row to ``metrics["daily"]``. Then it moves
  heads: SHADOW → INTERLEAVE after 7 days when NE is ≥ 1% better than the
  reference (ACTIVE, else Stage A) on ≥ 5 of the last 7 days and calibration
  is in [0.9, 1.1]; INTERLEAVE → ACTIVE when its team wins takes with a
  one-sided sign test p < 0.05 (or waits for the operator after 14 days with
  no loss); ACTIVE → ROLLED_BACK when NE is > 2% worse than Stage A on two
  days in a row or calibration leaves [0.8, 1.25] (an ERROR log = the ops
  alert). Stage A is always there underneath.

Every move is appended to ``history`` with who made it and why.
"""

from __future__ import annotations

import math
import uuid
from array import array
from collections import Counter
from collections.abc import AsyncIterator, Sequence
from datetime import date, datetime, timedelta
from typing import Any

import sqlalchemy as sa

from app.common.cache import RateLimiter, get_cache
from app.core.clock import business_date, business_day_bounds, utc_now
from app.core.config import get_settings
from app.core.logging import get_logger
from app.discovery.budget import JobBudget
from app.discovery.learned import (
    BUCKETS,
    CALIBRATION_PROMOTE,
    EPOCHS,
    HEADS,
    NE_GAIN,
    POISSON_HEADS,
    SELLER_HEADS,
    LinearHead,
    Row,
    evaluate,
    head_ready,
    one_chunk,
    sampled_offset,
    sign_test_p,
)
from app.discovery.models import DiscoveryModel, DiscoverySample, ModelStatus

__all__ = [
    "INTERLEAVE_KEY",
    "discovery_eval",
    "discovery_train",
    "move_model",
    "record_interleave",
]

log = get_logger(__name__)

CHUNK = 5000
SHADOW_DAYS = 7
SHADOW_WINS_NEEDED = 5
LOW_TRAFFIC_DAYS = 14
ROLLBACK_NE_LOSS = 0.02
CALIBRATION_ROLLBACK = (0.8, 1.25)
DAILY_KEEP = 21
SIGN_TEST_P = 0.05
INTERLEAVE_KEY = "disc:il:{version}:{team}"
INTERLEAVE_TTL = 60 * 86_400
PSI_FEATURES = 10

_LIVE = (ModelStatus.SHADOW, ModelStatus.INTERLEAVE, ModelStatus.ACTIVE)


def _not_test() -> tuple[sa.ColumnElement[bool], ...]:
    """Pilot prep: samples of test creators, or on test shops' listings
    (``tenants.is_test``), never train or validate a head."""
    from app.market.models import MarketListing
    from app.tenants.models import test_tenant_ids

    test_listings = sa.select(MarketListing.id).where(
        MarketListing.tenant_id.in_(test_tenant_ids())
    )
    return (
        DiscoverySample.viewer_tenant_id.not_in(test_tenant_ids()),
        DiscoverySample.listing_id.not_in(test_listings),
        # Seller heads (Analytics M5): the item is a creator workspace.
        DiscoverySample.listing_id.not_in(test_tenant_ids()),
    )


def _tz_day(day: date) -> tuple[datetime, datetime]:
    return business_day_bounds(day, "Asia/Dhaka")


def _row(sample: Any, keep_rate: float, *, sampled: bool) -> Row:
    """One sample; a downsampled (open/take) head trains on the sampled-scale offset."""
    ids, label, weight_milli, exposure, base = sample
    margin = (base or 0) / 1000.0
    return Row(
        ids=[int(i) for i in (ids or [])],
        label=float(label),
        weight=(weight_milli or 1000) / 1000.0,
        exposure_days=float(exposure or 30),
        offset=sampled_offset(margin, keep_rate) if sampled else margin,
    )


async def _chunks(
    head: str, start: datetime, end: datetime, budget: JobBudget | None = None
) -> AsyncIterator[list[Any]]:
    """Samples of one head in ``[start, end)``, keyset-paged, one short session each."""
    from app.db.session import system_session

    after: tuple[datetime, uuid.UUID] | None = None
    while True:
        async with system_session("discovery: training samples") as db:
            stmt = sa.select(
                DiscoverySample.feature_ids,
                DiscoverySample.label,
                DiscoverySample.weight_milli,
                DiscoverySample.exposure_days,
                DiscoverySample.base_milli,
                DiscoverySample.served_at,
                DiscoverySample.id,
            ).where(
                DiscoverySample.head == head,
                DiscoverySample.served_at >= start,
                DiscoverySample.served_at < end,
                *_not_test(),
            )
            if after is not None:
                stmt = stmt.where(sa.tuple_(DiscoverySample.served_at, DiscoverySample.id) > after)
            rows = (
                await db.execute(
                    stmt.order_by(DiscoverySample.served_at, DiscoverySample.id).limit(CHUNK)
                )
            ).all()
        if not rows:
            return
        after = (rows[-1][5], rows[-1][6])
        yield [row[:5] for row in rows]
        if len(rows) < CHUNK or (budget is not None and budget.exhausted()):
            return


async def _readiness(head: str, start: datetime, end: datetime) -> tuple[int, int]:
    """(positive labels, distinct days with samples) for one head in a window."""
    from app.db.session import system_session

    async with system_session("discovery: head readiness") as db:
        positives = int(
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(DiscoverySample)
                .where(
                    DiscoverySample.head == head,
                    DiscoverySample.label > 0,
                    DiscoverySample.served_at >= start,
                    DiscoverySample.served_at < end,
                    *_not_test(),
                )
            )
            or 0
        )
        first, last = (
            await db.execute(
                sa.select(
                    sa.func.min(DiscoverySample.served_at), sa.func.max(DiscoverySample.served_at)
                ).where(
                    DiscoverySample.head == head,
                    DiscoverySample.served_at >= start,
                    DiscoverySample.served_at < end,
                    *_not_test(),
                )
            )
        ).one()
    if first is None or last is None:
        return positives, 0
    return positives, (last - first).days + 1


def _keep_rate(settings: Any) -> float:
    return float(settings.discovery_neg_sample_rate)


def _psi(expected: Counter[int], expected_n: int, actual: Counter[int], actual_n: int) -> float:
    """Population stability over the top features' presence (present / absent bins)."""
    if expected_n <= 0 or actual_n <= 0:
        return 0.0
    total = 0.0
    for feature, count in expected.most_common(PSI_FEATURES):
        for e, a in (
            (count / expected_n, actual.get(feature, 0) / actual_n),
            (1 - count / expected_n, 1 - actual.get(feature, 0) / actual_n),
        ):
            e, a = max(e, 1e-4), max(a, 1e-4)
            total += (a - e) * math.log(a / e)
    return round(total, 4)


async def _validation(head: str, day: date, keep_rate: float) -> tuple[list[Row], Counter[int]]:
    start, end = _tz_day(day)
    rows: list[Row] = []
    features: Counter[int] = Counter()
    async for chunk in _chunks(head, start, end):
        for sample in chunk:
            row = _row(sample, keep_rate, sampled=head not in POISSON_HEADS)
            rows.append(row)
            features.update(set(row.ids))
            if len(rows) >= 50_000:  # one day is far below this at launch scale
                return rows, features
    return rows, features


def _clean(metrics: dict[str, float]) -> dict[str, float | None]:
    return {
        key: (None if isinstance(value, float) and math.isnan(value) else round(value, 5))
        for key, value in metrics.items()
    }


def _sane(head: str, metrics: dict[str, float | None]) -> str | None:
    """Why a freshly trained head must not even shadow, if it must not."""
    if not metrics.get("n"):
        return "no validation rows"
    cal = metrics.get("calibration")
    if cal is None or not (CALIBRATION_ROLLBACK[0] <= cal <= CALIBRATION_ROLLBACK[1]):
        return f"calibration {cal} outside {CALIBRATION_ROLLBACK}"
    if head not in POISSON_HEADS and metrics.get("ne") is None:
        return "normalised entropy undefined (one class only)"
    return None


async def _train_head(head: str, today: date, budget: JobBudget) -> dict[str, Any]:
    from app.db.session import system_session

    settings = get_settings()
    keep_rate = _keep_rate(settings)
    window_start, _ = _tz_day(today - timedelta(days=settings.discovery_sample_retention_days))
    train_end, _ = _tz_day(today - timedelta(days=1))  # days ≤ D−2
    positives, days = await _readiness(head, window_start, train_end)
    if not head_ready(positives, days):
        return {"head": head, "skipped": "not ready", "positives": positives, "days": days}

    model = LinearHead(head)
    acc = array("d", [0.0]) * BUCKETS
    seen = 0
    train_features: Counter[int] = Counter()
    for epoch in range(EPOCHS):
        async for chunk in _chunks(head, window_start, train_end, budget):
            rows = [_row(sample, keep_rate, sampled=head not in POISSON_HEADS) for sample in chunk]
            if epoch == EPOCHS - 1:
                for row in rows:
                    train_features.update(set(row.ids))
            seen += model.train(one_chunk(rows), epochs=1, acc=acc)
            if budget.exhausted():
                return {"head": head, "skipped": "budget", **budget.report()}
    validation, valid_features = await _validation(head, today - timedelta(days=1), keep_rate)
    metrics = _clean(evaluate(model, validation, keep_rate=keep_rate))
    stage_a = _clean(evaluate(LinearHead(head), validation, keep_rate=keep_rate))
    rows_per_epoch = seen // EPOCHS if EPOCHS else seen
    metrics.update(
        {
            "keep_rate": keep_rate,
            "train_rows": rows_per_epoch,
            "positives": positives,
            "psi": _psi(train_features, rows_per_epoch, valid_features, len(validation)),
            "stage_a_ne": stage_a.get("ne"),
            "stage_a_calibration": stage_a.get("calibration"),
        }
    )
    problem = _sane(head, metrics)
    status = ModelStatus.REJECTED if problem else ModelStatus.SHADOW
    version = f"{head}-{today:%Y%m%d}-{uuid.uuid4().hex[:6]}"
    now = utc_now()
    async with system_session("discovery: store a trained head") as db:
        db.add(
            DiscoveryModel(
                head=head,
                version=version,
                status=str(status),
                params=model.to_bytes() if status is ModelStatus.SHADOW else None,
                metrics={**metrics, "daily": []},
                trained_from=(window_start + timedelta(hours=6)).date(),
                trained_to=today - timedelta(days=2),
                status_changed_at=now,
                history=[
                    {
                        "at": now.isoformat(),
                        "from": str(ModelStatus.TRAINING),
                        "to": str(status),
                        "by": "discovery_train",
                        "reason": problem or "trained",
                    }
                ],
            )
        )
    return {"head": head, "version": version, "status": str(status), "reason": problem, **metrics}


async def discovery_train(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Spec §8 (03:00 BDT): train every ready head; ≤ 15 min, ≤ 200 MB."""
    settings = get_settings()
    budget = JobBudget.for_job("discovery_train", settings)
    report: dict[str, Any] = {"heads": []}
    async with RateLimiter().lock("discovery_train", ttl_seconds=1800) as acquired:
        if not acquired:
            return {"skipped": "locked"}
        today = business_date()
        for head in (*HEADS, *SELLER_HEADS):
            if budget.exhausted():
                break
            report["heads"].append(await _train_head(head, today, budget))
    report.update(budget.report())
    log.info("discovery training", extra={"heads": [h.get("status") for h in report["heads"]]})
    return report


# ------------------------------------------------------------- registry ---


def _append(model: DiscoveryModel, to: ModelStatus, *, by: str, reason: str) -> None:
    now = utc_now()
    model.history = [
        *(model.history or []),
        {"at": now.isoformat(), "from": model.status, "to": str(to), "by": by, "reason": reason},
    ][-50:]
    model.status = str(to)
    model.status_changed_at = now


async def move_model(
    db: Any, model: DiscoveryModel, to: ModelStatus, *, by: str, reason: str
) -> DiscoveryModel:
    """Move one head; an ACTIVE promotion retires the head's previous ACTIVE."""
    if to is ModelStatus.ACTIVE:
        current = (
            await db.scalars(
                sa.select(DiscoveryModel).where(
                    DiscoveryModel.head == model.head,
                    DiscoveryModel.status == str(ModelStatus.ACTIVE),
                    DiscoveryModel.id != model.id,
                )
            )
        ).all()
        for previous in current:
            _append(previous, ModelStatus.RETIRED, by=by, reason=f"replaced by {model.version}")
    if to is ModelStatus.INTERLEAVE:
        others = (
            await db.scalars(
                sa.select(DiscoveryModel).where(
                    DiscoveryModel.head == model.head,
                    DiscoveryModel.status == str(ModelStatus.INTERLEAVE),
                    DiscoveryModel.id != model.id,
                )
            )
        ).all()
        for other in others:
            _append(other, ModelStatus.RETIRED, by=by, reason=f"replaced by {model.version}")
    _append(model, to, by=by, reason=reason)
    await db.flush()
    return model


async def record_interleave(version: str, team: str) -> None:
    """One take credited to a team of an interleaved request (the rollup calls this)."""
    if team not in ("candidate", "control"):
        return
    try:
        await get_cache().incr_with_ttl(
            INTERLEAVE_KEY.format(version=version, team=team), ttl_seconds=INTERLEAVE_TTL
        )
    except Exception:
        log.warning("interleave result not counted", exc_info=True)


async def interleave_score(version: str) -> tuple[int, int]:
    cache = get_cache()
    wins = int(await cache.get(INTERLEAVE_KEY.format(version=version, team="candidate")) or 0)
    losses = int(await cache.get(INTERLEAVE_KEY.format(version=version, team="control")) or 0)
    return wins, losses


def _days_in(model: DiscoveryModel, status: ModelStatus) -> float:
    if model.status != status or model.status_changed_at is None:
        return 0.0
    return (utc_now() - model.status_changed_at).total_seconds() / 86_400


def _recent(model: DiscoveryModel, n: int) -> list[dict[str, Any]]:
    return list((model.metrics or {}).get("daily") or [])[-n:]


def _shadow_ready(model: DiscoveryModel) -> str | None:
    """The reason a SHADOW head may interleave, or ``None``."""
    if _days_in(model, ModelStatus.SHADOW) < SHADOW_DAYS:
        return None
    days = _recent(model, SHADOW_DAYS)
    if len(days) < SHADOW_DAYS:
        return None
    key = "deviance" if model.head in POISSON_HEADS else "ne"
    wins = sum(
        1
        for d in days
        if d.get(key) is not None
        and d.get(f"ref_{key}") is not None
        and d[key] <= (1 - NE_GAIN) * d[f"ref_{key}"]
    )
    calibration = days[-1].get("calibration")
    if wins < SHADOW_WINS_NEEDED or calibration is None:
        return None
    if not (CALIBRATION_PROMOTE[0] <= calibration <= CALIBRATION_PROMOTE[1]):
        return None
    return f"{key} ≥ 1% better on {wins} of {SHADOW_DAYS} days, calibration {calibration}"


def _rollback_reason(model: DiscoveryModel) -> str | None:
    days = _recent(model, 2)
    if not days:
        return None
    calibration = days[-1].get("calibration")
    if calibration is not None and not (
        CALIBRATION_ROLLBACK[0] <= calibration <= CALIBRATION_ROLLBACK[1]
    ):
        return f"calibration {calibration} outside {CALIBRATION_ROLLBACK}"
    key = "deviance" if model.head in POISSON_HEADS else "ne"
    if len(days) == 2 and all(
        d.get(key) is not None
        and d.get(f"stage_a_{key}") is not None
        and d[key] > (1 + ROLLBACK_NE_LOSS) * d[f"stage_a_{key}"]
        for d in days
    ):
        return f"{key} > 2% worse than Stage A on 2 consecutive days"
    return None


async def _daily_metrics(
    models: Sequence[DiscoveryModel], day: date, keep_rate: float
) -> dict[str, dict[str, Any]]:
    """Yesterday's numbers per head version, next to Stage A and the reference."""
    from app.discovery.ranker import load_head

    out: dict[str, dict[str, Any]] = {}
    by_head: dict[str, list[DiscoveryModel]] = {}
    for model in models:
        by_head.setdefault(model.head, []).append(model)
    for head, group in by_head.items():
        rows, _features = await _validation(head, day, keep_rate)
        if not rows:
            continue
        stage_a = _clean(evaluate(LinearHead(head), rows, keep_rate=keep_rate))
        scored: dict[str, dict[str, float | None]] = {}
        for model in group:
            loaded = await load_head(model)
            if loaded is not None:
                scored[model.version] = _clean(evaluate(loaded, rows, keep_rate=keep_rate))
        active = next((m for m in group if m.status == str(ModelStatus.ACTIVE)), None)
        key = "poisson_deviance" if head in POISSON_HEADS else "ne"
        short = "deviance" if head in POISSON_HEADS else "ne"
        reference = scored.get(active.version, {}) if active is not None else stage_a
        for version, metrics in scored.items():
            out[version] = {
                "day": day.isoformat(),
                "n": metrics.get("n"),
                short: metrics.get(key),
                "auc": metrics.get("auc"),
                "calibration": metrics.get("calibration"),
                f"stage_a_{short}": stage_a.get(key),
                f"ref_{short}": reference.get(key),
            }
    return out


async def discovery_eval(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Spec §8 (04:00 BDT): daily metrics, then promotion and rollback checks."""
    from app.db.session import system_session

    settings = get_settings()
    keep_rate = _keep_rate(settings)
    day = business_date() - timedelta(days=1)
    report: dict[str, Any] = {"day": day.isoformat(), "moves": []}
    async with RateLimiter().lock("discovery_eval", ttl_seconds=1800) as acquired:
        if not acquired:
            return {"skipped": "locked"}
        async with system_session("discovery: live heads") as db:
            models = list(
                (
                    await db.scalars(
                        sa.select(DiscoveryModel).where(
                            DiscoveryModel.status.in_([str(s) for s in _LIVE])
                        )
                    )
                ).all()
            )
        daily = await _daily_metrics(models, day, keep_rate)
        interleave = {
            m.version: await interleave_score(m.version)
            for m in models
            if m.status == str(ModelStatus.INTERLEAVE)
        }
        async with system_session("discovery: registry moves") as db:
            for stale in models:
                model = await db.get(DiscoveryModel, stale.id)
                if model is None:
                    continue
                entry = daily.get(model.version)
                if entry is not None:
                    history = [
                        d for d in _recent(model, DAILY_KEEP) if d.get("day") != entry["day"]
                    ]
                    model.metrics = {
                        **(model.metrics or {}),
                        "daily": [*history, entry][-DAILY_KEEP:],
                    }
                move = await _decide(db, model, interleave.get(model.version))
                if move is not None:
                    report["moves"].append(move)
    report["scored"] = len(daily)
    log.info("discovery eval", extra={"scored": len(daily), "moves": len(report["moves"])})
    return report


async def _decide(
    db: Any, model: DiscoveryModel, interleave: tuple[int, int] | None
) -> dict[str, Any] | None:
    status = ModelStatus(model.status)
    if status is ModelStatus.SHADOW:
        reason = _shadow_ready(model)
        if reason:
            await move_model(db, model, ModelStatus.INTERLEAVE, by="discovery_eval", reason=reason)
            return {"version": model.version, "to": "INTERLEAVE", "reason": reason}
        return None
    if status is ModelStatus.INTERLEAVE:
        wins, losses = interleave or (0, 0)
        model.metrics = {**(model.metrics or {}), "interleave": {"wins": wins, "losses": losses}}
        if wins > losses and sign_test_p(wins, losses) < SIGN_TEST_P:
            reason = f"won takes {wins}:{losses}, sign test p < {SIGN_TEST_P}"
            await move_model(db, model, ModelStatus.ACTIVE, by="discovery_eval", reason=reason)
            return {"version": model.version, "to": "ACTIVE", "reason": reason}
        if losses > wins and sign_test_p(losses, wins) < SIGN_TEST_P:
            reason = f"lost takes {wins}:{losses}, sign test p < {SIGN_TEST_P}"
            await move_model(db, model, ModelStatus.REJECTED, by="discovery_eval", reason=reason)
            return {"version": model.version, "to": "REJECTED", "reason": reason}
        if _days_in(model, ModelStatus.INTERLEAVE) >= LOW_TRAFFIC_DAYS and wins >= losses:
            # Low traffic: the operator approves in the admin endpoint.
            model.metrics = {**(model.metrics or {}), "awaiting_approval": True}
        return None
    if status is ModelStatus.ACTIVE:
        reason = _rollback_reason(model)
        if reason:
            await move_model(db, model, ModelStatus.ROLLED_BACK, by="discovery_eval", reason=reason)
            log.error(
                "discovery learned head rolled back to Stage A",
                extra={"head": model.head, "version": model.version, "reason": reason},
            )
            return {"version": model.version, "to": "ROLLED_BACK", "reason": reason}
    return None
