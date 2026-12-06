"""V5 Phase M5: discovery engine units (no database).

* WP-M5.1 events: validation, dedupe by client id, anonymous types; the
  deterministic negative keep rate and the DB size states (§1.7).
* WP-M5.3 Stage A re-rank: MMR caps (≤ 2 per seller, ≤ 4 per category in the
  top 10), exploration slots; a 400-candidate feed inside the p95 budget.
* WP-M5.4 search synonyms (Banglish / Bangla / English).
* WP-M5.6 Stage B: sampled-scale offset, recalibration, promotion bar,
  shadow → interleave and rollback rules, team-draft and the sign test.
* WP-M5.7 recommended creators (quality, load, MMR across niches); new-match
  push / digest / drop decisions.
* Index: k-means, sketch and co-take neighbours; memory for 10,000 listings.
"""

from __future__ import annotations

import math
import random
import time
import tracemalloc
import uuid
from datetime import timedelta
from typing import Any

import pytest

from app.core.clock import utc_now
from app.discovery import notify, train
from app.discovery.budget import DbSizeState, classify, sample_rate
from app.discovery.events import (
    BUFFER_KEY,
    MAX_BATCH,
    Event,
    push_client_events,
)
from app.discovery.feed import expand_query
from app.discovery.index import co_take_neighbours, kmeans, sketch_neighbours
from app.discovery.learned import (
    LinearHead,
    Row,
    beats,
    evaluate,
    recalibrate,
    sampled_offset,
    sign_test_p,
    team_draft,
)
from app.discovery.models import DiscoveryModel, ModelStatus
from app.discovery.recommend import CreatorPick, creator_quality, invite_load, mmr_creators
from app.discovery.rerank import CATEGORY_CAP_TOP, EXPLORE_POSITIONS, SELLER_CAP_TOP, rank_feed
from app.discovery.rollup import keep_negative
from app.discovery.scoring import Item, Viewer, score_items
from app.discovery.vectors import normalise, pack_f16, unpack_f16

# ----------------------------------------------------------------- events ---


async def test_client_events_validate_and_dedupe() -> None:
    from app.common.cache import get_cache

    viewer = uuid.uuid4()
    listing = str(uuid.uuid4())
    batch: list[Any] = [
        {"type": "impression", "listing_id": listing, "id": "e1", "surface": "for_you"},
        {"type": "impression", "listing_id": listing, "id": "e1"},  # same client id
        {"type": "open", "listing_id": listing, "id": "e2", "position": 3, "platform": "web"},
        {"type": "take", "listing_id": listing, "id": "e3"},  # actions have endpoints
        {"type": "impression", "listing_id": "not-a-uuid", "id": "e4"},
        {"type": "dwell", "listing_id": listing, "dwell_bucket": "1-3", "id": "e5"},
        {"type": "dwell", "listing_id": listing, "dwell_bucket": "5-15", "id": "e6"},
        {"type": "search", "query_hash": "ab12cd", "id": "e7"},
        {"type": "search", "query_hash": "drop table;", "id": "e8"},
        "not an object",
    ]
    result = await push_client_events(viewer, batch)
    assert result == {"accepted": 4, "duplicate": 1, "rejected": 5}
    lines = await get_cache().list_pop(BUFFER_KEY, 100)
    events = [Event.loads(line) for line in lines]
    assert {e.type for e in events if e} == {"impression", "open", "dwell", "search"}
    opened = next(e for e in events if e and e.type == "open")
    assert opened.position == 3 and opened.platform == "web" and opened.viewer == str(viewer)
    # A replayed batch (the client retried) adds nothing.
    again = await push_client_events(viewer, batch[:1])
    assert again["duplicate"] == 1 and again["accepted"] == 0


async def test_anonymous_events_are_aggregate_only() -> None:
    viewer = uuid.uuid5(uuid.NAMESPACE_URL, "visitor")
    listing = str(uuid.uuid4())
    result = await push_client_events(
        viewer,
        [
            {"type": "impression", "listing_id": listing, "listing_slug": "panjabi-deal"},
            {"type": "dwell", "listing_id": listing, "dwell_bucket": "2-5"},
        ],
        anonymous=True,
    )
    assert result == {"accepted": 1, "duplicate": 0, "rejected": 1}


async def test_batch_is_capped() -> None:
    listing = str(uuid.uuid4())
    many = [{"type": "impression", "listing_id": listing} for _ in range(MAX_BATCH + 25)]
    result = await push_client_events(uuid.uuid4(), many)
    assert result["accepted"] == MAX_BATCH


def test_negative_keep_rate_is_deterministic_and_close_to_w() -> None:
    keys = [f"open:{i}" for i in range(60_000)]
    kept = sum(1 for key in keys if keep_negative(key, 0.05))
    assert 2_700 <= kept <= 3_300  # 60,000 × 0.05 = 3,000 (≈ ±5.6 σ)
    assert [keep_negative(k, 0.05) for k in keys[:500]] == [
        keep_negative(k, 0.05) for k in keys[:500]
    ]
    assert not any(keep_negative(k, 0.0) for k in keys[:100])
    assert all(keep_negative(k, 1.0) for k in keys[:100])


def test_db_size_states_drive_the_sample_rate(settings) -> None:
    soft, hard = settings.discovery_db_soft_limit_mb, settings.discovery_db_hard_limit_mb
    assert classify(soft - 1, settings) is DbSizeState.OK
    assert classify(hard, settings) is DbSizeState.HARD
    w = settings.discovery_neg_sample_rate
    assert sample_rate(settings, DbSizeState.OK) == w
    assert sample_rate(settings, DbSizeState.SOFT) == w
    assert sample_rate(settings, DbSizeState.CUT) == w / 2
    assert sample_rate(settings, DbSizeState.HARD) == 0.0


# ----------------------------------------------------------------- rerank ---


def _sketch(rng: random.Random, dim: int = 128) -> list[float]:
    return list(normalise(rng.gauss(0, 1) for _ in range(dim)))


def _items(n: int, *, sellers: int, categories: int, seed: int = 3) -> list[Item]:
    rng = random.Random(seed)
    return [
        Item(
            id=f"l{i}",
            seller_id=f"s{i % sellers}",
            category=f"cat{i % categories}",
            per_delivered_paisa=rng.randrange(2_000, 30_000),
            margin_paisa=rng.randrange(5_000, 40_000),
            price_paisa=rng.randrange(50_000, 300_000),
            rate_bps=rng.randrange(500, 3_000),
            age_days=rng.uniform(0, 60),
            impressions=rng.randrange(0, 5_000),
            opens=rng.randrange(0, 200),
            takes=rng.randrange(0, 20),
            sketch=_sketch(rng),
        )
        for i in range(n)
    ]


def test_mmr_caps_sellers_and_categories_in_the_top_ten() -> None:
    items = _items(120, sellers=3, categories=5)
    viewer = Viewer(id="v", niches=("cat0",), interest=items[0].sketch)
    ranked = rank_feed(
        viewer,
        score_items(viewer, items),
        k=20,
        rng=random.Random(1),
        min_impressions=150,
        explore=False,
    )
    top = ranked[:10]
    assert max(sum(1 for s in top if s.item.seller_id == f"s{i}") for i in range(3)) <= 4
    # 3 sellers cannot fill 10 slots at 2 each: the cap relaxes, never empties the feed.
    assert len(ranked) == 20
    many = _items(200, sellers=40, categories=6, seed=4)
    ranked = rank_feed(
        viewer, score_items(viewer, many), k=20, rng=random.Random(2), min_impressions=150
    )
    top = ranked[:10]
    for seller in {s.item.seller_id for s in top}:
        assert sum(1 for s in top if s.item.seller_id == seller) <= SELLER_CAP_TOP
    for category in {s.item.category for s in top}:
        assert sum(1 for s in top if s.item.category == category) <= CATEGORY_CAP_TOP
    explored = [s.position for s in ranked if s.explore]
    assert explored and set(explored) <= set(EXPLORE_POSITIONS)
    assert all(0 < s.propensity <= 1 for s in ranked)
    assert len({s.item.id for s in ranked}) == len(ranked)


def test_feed_with_400_candidates_scores_within_budget() -> None:
    """§4.12: p95 ≤ 400 ms on a cache miss with ≤ 400 candidates (pure Python)."""
    items = _items(400, sellers=120, categories=12, seed=9)
    viewer = Viewer(id="v", niches=("cat1", "cat2"), interest=items[5].sketch)
    rng = random.Random(5)
    timings = []
    for _ in range(20):
        started = time.perf_counter()
        rank_feed(viewer, score_items(viewer, items), k=20, rng=rng, min_impressions=150)
        timings.append(time.perf_counter() - started)
    timings.sort()
    assert timings[int(0.95 * len(timings)) - 1] < 0.4


# ----------------------------------------------------------------- search ---


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("punjabi", "পাঞ্জাবি"),
        ("পাঞ্জাবী", "panjabi"),
        ("sari", "শাড়ি"),
        ("3 piece", "থ্রি পিস"),
        ("Borka", "abaya"),
    ],
)
def test_search_expands_banglish_and_bangla(query: str, expected: str) -> None:
    from app.market.taxonomy import fold

    assert fold(expected) in expand_query(query)


def test_search_ignores_empty_queries() -> None:
    assert expand_query("   ") == []


# ---------------------------------------------------------------- stage B ---


def test_zero_head_on_sampled_offset_serves_stage_a_exactly() -> None:
    """A head with no evidence, recalibrated, returns Stage A's own estimate."""
    head = LinearHead("open")
    for p in (0.01, 0.05, 0.3):
        margin = math.log(p / (1 - p))
        sampled = head.predict([], offset=sampled_offset(margin, 0.05))
        assert recalibrate(sampled, 0.05) == pytest.approx(p, rel=1e-9)
    assert recalibrate(0.30, 0.05) == pytest.approx(0.021, abs=5e-4)  # A.9


def test_promotion_bar_needs_one_percent_and_calibration() -> None:
    reference = {"ne": 0.90, "calibration": 1.0}
    assert beats("open", {"ne": 0.88, "calibration": 1.02}, reference)
    assert not beats("open", {"ne": 0.895, "calibration": 1.0}, reference)  # < 1% better
    assert not beats("open", {"ne": 0.80, "calibration": 1.3}, reference)  # miscalibrated
    assert not beats("open", {"ne": float("nan"), "calibration": 1.0}, reference)
    assert beats(
        "sales",
        {"poisson_deviance": 0.5, "calibration": 0.95},
        {"poisson_deviance": 0.6, "calibration": 0.7},
    )


def test_trained_head_learns_a_residual_stage_a_misses() -> None:
    """Stage A says 10% everywhere; the truth is 30% for one niche × category."""
    rng = random.Random(11)
    hot = [101, 202]
    cold = [101, 303]
    base = math.log(0.1 / 0.9)
    rows: list[Row] = []
    for _ in range(6_000):
        ids, p = (hot, 0.3) if rng.random() < 0.5 else (cold, 0.1)
        label = 1.0 if rng.random() < p else 0.0
        rows.append(Row(ids, label, offset=base))
    head = LinearHead("take")
    head.train(lambda: [rows], epochs=3)
    assert head.predict(hot, offset=base) == pytest.approx(0.3, abs=0.04)
    assert head.predict(cold, offset=base) == pytest.approx(0.1, abs=0.03)
    learned = evaluate(head, rows)
    stage_a = evaluate(LinearHead("take"), rows)
    assert beats("take", learned, stage_a)
    restored = LinearHead.from_bytes(head.to_bytes())
    assert restored.predict(hot, offset=base) == pytest.approx(
        head.predict(hot, offset=base), abs=1e-5
    )


def test_team_draft_and_sign_test() -> None:
    merged, team = team_draft(["a", "b", "c"], ["b", "d", "e"], 4, random.Random(0))
    assert len(merged) == 4 and len(set(merged)) == 4
    assert set(team.values()) <= {"A", "B"}
    assert sign_test_p(30, 10) < 0.05
    assert sign_test_p(12, 10) > 0.05


def _model(status: ModelStatus, days: list[dict[str, Any]], *, age_days: float) -> Any:
    return DiscoveryModel(
        head="open",
        version="open-test",
        status=str(status),
        status_changed_at=utc_now() - timedelta(days=age_days),
        metrics={"daily": days},
    )


def test_shadow_promotes_after_seven_days_of_wins() -> None:
    win = {"ne": 0.85, "ref_ne": 0.90, "calibration": 1.0}
    lose = {"ne": 0.91, "ref_ne": 0.90, "calibration": 1.0}
    ready = _model(ModelStatus.SHADOW, [win] * 5 + [lose] * 2, age_days=7.5)
    assert train._shadow_ready(ready) is not None
    assert train._shadow_ready(_model(ModelStatus.SHADOW, [win] * 7, age_days=3)) is None
    four = _model(ModelStatus.SHADOW, [win] * 4 + [lose] * 3, age_days=8)
    assert train._shadow_ready(four) is None
    off = [*([win] * 6), {**win, "calibration": 1.2}]
    assert train._shadow_ready(_model(ModelStatus.SHADOW, off, age_days=8)) is None


def test_active_rolls_back_on_two_bad_days_or_calibration() -> None:
    bad = {"ne": 0.95, "stage_a_ne": 0.90, "calibration": 1.0}
    good = {"ne": 0.88, "stage_a_ne": 0.90, "calibration": 1.0}
    assert train._rollback_reason(_model(ModelStatus.ACTIVE, [bad, bad], age_days=5))
    assert train._rollback_reason(_model(ModelStatus.ACTIVE, [good, bad], age_days=5)) is None
    drift = {**good, "calibration": 1.4}
    assert "calibration" in (
        train._rollback_reason(_model(ModelStatus.ACTIVE, [drift], age_days=5)) or ""
    )


async def test_interleave_credit_counts_per_team() -> None:
    await train.record_interleave("open-x", "candidate")
    await train.record_interleave("open-x", "candidate")
    await train.record_interleave("open-x", "control")
    await train.record_interleave("open-x", "nobody")
    assert await train.interleave_score("open-x") == (2, 1)


# ------------------------------------------------------------- recommend ---


def test_creator_quality_and_invite_load() -> None:
    assert creator_quality(0, 0) == 0.8
    assert 0.6 < creator_quality(40, 2) <= 1.0
    assert creator_quality(40, 2) > creator_quality(4, 2)
    assert invite_load(0) == 1.0
    assert invite_load(10) == pytest.approx(0.5)
    assert invite_load(20) == pytest.approx(0.2)


def test_recommended_creators_spread_across_niches() -> None:
    beauty = [1.0, 0.0, 0.0]
    kids = [0.0, 1.0, 0.0]

    def pick(i: int, niches: list[str], score: float, sketch: list[float]) -> CreatorPick:
        return CreatorPick(
            tenant_id=str(i),
            handle=f"h{i}",
            name="",
            level=1,
            niches=niches,
            districts=[],
            score=score,
            sketch=sketch,
        )

    picks = [pick(i, ["beauty"], 1.0 - i * 0.01, beauty) for i in range(5)]
    picks.append(pick(99, ["kids"], 0.8, kids))
    chosen = mmr_creators(picks, 3)
    assert chosen[0].handle == "h0"
    assert "h99" in [c.handle for c in chosen]  # a different niche beats the 3rd beauty one


# ---------------------------------------------------------------- notify ---


def test_new_match_push_digest_or_drop() -> None:
    assert notify.decide(2_000, muted=False, quiet=False, pushed_today=0) == "PUSH"
    assert notify.decide(2_000, muted=False, quiet=True, pushed_today=0) == "DIGEST"
    cap = notify.MATCH_PUSHES_PER_PERSON_DAY
    assert notify.decide(2_000, muted=False, quiet=False, pushed_today=cap) == "DIGEST"
    assert notify.decide(1_000, muted=False, quiet=False, pushed_today=0) == "DIGEST"
    assert notify.decide(10, muted=False, quiet=False, pushed_today=0) == "DROP"
    assert notify.decide(9_000, muted=True, quiet=False, pushed_today=0) == "DROP"


def test_quiet_hours_are_bdt() -> None:
    noon_utc = utc_now().replace(hour=6, minute=0)  # 12:00 BDT
    assert not notify.in_quiet_hours(noon_utc)
    assert notify.in_quiet_hours(noon_utc.replace(hour=16))  # 22:00 BDT
    assert notify.in_quiet_hours(noon_utc.replace(hour=2))  # 08:00 BDT


# ----------------------------------------------------------------- index ---


def test_kmeans_and_neighbours() -> None:
    rng = random.Random(21)
    centres = [_sketch(rng, 32) for _ in range(4)]
    vectors = [
        list(normalise(c + 0.1 * rng.gauss(0, 1) for c in centres[i % 4])) for i in range(200)
    ]
    ids = [f"l{i}" for i in range(200)]
    centroids, assignment = kmeans(vectors, 4)
    assert len(centroids) == 4
    for cluster in range(4):
        members = {i % 4 for i, a in enumerate(assignment) if a == cluster}
        assert len(members) == 1  # each cluster is one true group
    neighbours = sketch_neighbours(ids, vectors, assignment, centroids, per_item=5)
    assert all(int(n[1:]) % 4 == 0 for n, _ in neighbours["l0"])
    co = co_take_neighbours([("c1", "a"), ("c1", "b"), ("c2", "a"), ("c2", "b"), ("c3", "a")])
    assert co["b"][0][0] == "a" and co["a"][0][0] == "b"


def test_ten_thousand_sketches_stay_far_below_the_memory_budget() -> None:
    """§1.7: the nightly index holds 10,000 sketches and 20 neighbours each in < 200 MB."""
    rng = random.Random(1)
    base = _sketch(rng)
    packed = [pack_f16([x + 0.01 * (i % 7) for x in base]) for i in range(10_000)]
    tracemalloc.start()
    try:
        vectors = [unpack_f16(raw) for raw in packed]
        ids = [str(uuid.UUID(int=i)) for i in range(10_000)]
        neighbours = {
            ids[i]: [(ids[(i + j) % 10_000], 0.5) for j in range(1, 21)] for i in range(10_000)
        }
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(vectors) == len(neighbours) == 10_000
    assert peak < 200 * 1024 * 1024
