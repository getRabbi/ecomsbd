"""Every V5 and V6 cron job in its own process: seconds, peak memory, rows written.

``python -m app.capacity.bench --database-url sqlite+aiosqlite:///bench.db --create-schema --seed``

1. ``--seed`` writes a synthetic market at ``--dac`` daily active creators with
   ``--days`` of discovery history, the rows the nightly jobs read: sellers and
   live listings (with projections), creators with profiles, fp16 embeddings
   for both, daily counters, training samples and interactions, sized by
   :class:`app.capacity.projection.Activity`.
2. Each job then runs in a child process (``--child JOB``) so one job's memory
   never counts against the next. The child reports the process's working set
   before the job (imports), its peak, the seconds, the job's own report, and
   rows written per V5 and V6 table. ``discovery_rollup`` first loads a day of events
   (60 × DAC, the backlog after a long outage) into its in-process buffer.
3. V6 (WP-H6.5): one proven YouTube channel with ten portfolio videos per creator and
   ``--live`` published hires due for a reading. The platform jobs talk to an in-process
   stand-in for YouTube (:class:`BenchYouTube`), never the internet; the quota bucket is
   the real one.

Budgets (§1.7, §4.12): peak ≤ ``DISCOVERY_JOB_MAX_RSS_MB`` (200 MB), ≤ 15 min a
run, and the nightly discovery jobs done between 02:00 and 05:00 BDT.

Local or test databases only: the jobs move commissions, issue statements and
delete old rows, so the bench refuses a deployed ``APP_ENV`` and any database
host other than SQLite or localhost. On SQLite the seconds are indicative; the
memory numbers are what the budget is about.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import os
import random
import subprocess
import sys
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

__all__ = ["JOBS", "NIGHTLY", "check_budgets", "refuse_remote", "seed"]

#: Every V5 and V6 cron in ``app/worker/main.py``, by name.
JOBS: dict[str, str] = {
    "market_projection_sync": "app.market.jobs:market_projection_sync",
    "market_retention_prune": "app.market.jobs:market_retention_prune",
    "commissions_release": "app.commissions.service:commissions_release",
    "market_hold_estimator": "app.commissions.hold:market_hold_estimator",
    "market_video_cleanup": "app.market.video:market_video_cleanup",
    "market_today_cleanup": "app.market.today:market_today_cleanup",
    "market_integrity_scan": "app.commissions.integrity:market_integrity_scan",
    "market_statements_weekly": "app.market_ledger.statements:market_statements_weekly",
    "market_statements_daily": "app.market_ledger.statements:market_statements_daily",
    "market_fee_invoices_monthly": "app.market_ledger.fees:market_fee_invoices_monthly",
    "market_ledger_invariants": "app.market_ledger.service:market_ledger_invariants",
    "market_ledger_recon": "app.market_ledger.escrow:market_ledger_recon",
    "market_payout_watch": "app.market_ledger.payout_desk:market_payout_watch",
    "market_withdraw_again": "app.market_ledger.withdraw_again:market_withdraw_again",
    "market_disputes_sla": "app.disputes.service:market_disputes_sla",
    "market_sponsorships_due": "app.market.sponsorships:market_sponsorships_due",
    "discovery_rollup": "app.discovery.rollup:discovery_rollup",
    "discovery_embed": "app.discovery.jobs:discovery_embed",
    "discovery_new_matches": "app.discovery.notify:discovery_new_matches",
    "discovery_stats_nightly": "app.discovery.stats:discovery_stats_nightly",
    "discovery_neighbors_nightly": "app.discovery.index:discovery_neighbors_nightly",
    "discovery_train": "app.discovery.train:discovery_train",
    "discovery_eval": "app.discovery.train:discovery_eval",
    "market_db_size_guard": "app.discovery.budget:market_db_size_guard",
    "market_digest": "app.discovery.notify:market_digest",
    "reviews_due": "app.reviews.notify:reviews_due",
    # V6 (WP-H6.5).
    "hires_sla": "app.hires.jobs:hires_sla",
    "hires_settle": "app.hires.jobs:hires_settle",
    "campaign_digest": "app.hires.digest:campaign_digest",
    "social_token_refresh": "app.social.connections:social_token_refresh",
    "portfolio_sync": "app.creator_profiles.jobs:portfolio_sync",
    "metrics_snapshot": "app.metrics.jobs:metrics_snapshot",
    "metrics_integrity": "app.metrics.jobs:metrics_integrity",
    "metrics_retention": "app.metrics.jobs:metrics_retention",
    "creator_metric_models": "app.discovery.hire.viewmodels:creator_metric_models",
    "price_benchmarks": "app.discovery.hire.prices:price_benchmarks",
    "creator_growth_nightly": "app.creator_profiles.growth:creator_growth_nightly",
}
#: The V6 jobs that call a platform: the child installs :class:`BenchYouTube`.
SOCIAL_JOBS = ("portfolio_sync", "metrics_snapshot")
#: Run back to back from 02:00; must be done by 05:00 BDT (§4.12).
NIGHTLY = (
    "discovery_stats_nightly",
    "discovery_neighbors_nightly",
    "discovery_train",
    "discovery_eval",
    # V6 nightlies start at fixed times in the same window; counted back to back.
    "creator_metric_models",
    "price_benchmarks",
    "creator_growth_nightly",
)
NIGHTLY_WINDOW_SECONDS = 3 * 3600
MAX_JOB_SECONDS = 15 * 60
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres", "db"}
INSERT_CHUNK = 2000


def refuse_remote(database_url: str, app_env: str) -> None:
    if app_env.lower() in {"staging", "production"}:
        raise RuntimeError(f"APP_ENV={app_env}: the bench runs on a local database only")
    if database_url.startswith("sqlite"):
        return
    host = (urlsplit(database_url).hostname or "").lower()
    if host not in LOCAL_HOSTS:
        raise RuntimeError(f"database host {host!r} is not local: the bench refuses it")


def _job(name: str) -> Any:
    module, _, attr = JOBS[name].partition(":")
    return getattr(importlib.import_module(module), attr)


def _v5_tables() -> list[str]:
    import app.models  # noqa: F401 - registers every table
    from app.db.base import Base

    prefixes = (
        "market_",
        "discovery_",
        "creator_",
        "hire",
        "social_",
        "metric_",
        "portfolio_",
        "rate_card",
        "swarm_",
        "price_benchmarks",
    )
    names = [n for n in Base.metadata.tables if n.startswith(prefixes)]
    return sorted([*names, "outbox_events", "notifications"])


async def _counts(tables: Sequence[str]) -> dict[str, int]:
    import sqlalchemy as sa

    from app.db.session import system_session

    counts: dict[str, int] = {}
    async with system_session("capacity bench: row counts") as db:
        for name in tables:
            counts[name] = int(await db.scalar(sa.text(f'SELECT count(*) FROM "{name}"')) or 0)  # noqa: S608 - names from the models
    return counts


# --------------------------------------------------------------- seeding ---


def _unit(rng: random.Random, dim: int) -> list[float]:
    values = [rng.gauss(0.0, 1.0) for _ in range(dim)]
    norm = sum(v * v for v in values) ** 0.5 or 1.0
    return [v / norm for v in values]


async def _insert(db: Any, table: Any, rows: list[dict[str, Any]]) -> None:
    import sqlalchemy as sa

    for start in range(0, len(rows), INSERT_CHUNK):
        await db.execute(sa.insert(table), rows[start : start + INSERT_CHUNK])


def _bench_youtube() -> Any:
    """YouTube for the bench: every id it is asked about exists and has views."""
    from app.core.clock import utc_now
    from app.social.fakes import FakePlatform
    from app.social.port import ChannelStats, ContentRef, StatsReading

    class BenchYouTube(FakePlatform):
        async def read_stats(
            self, refs: list[ContentRef], *, purpose: str = "snapshots"
        ) -> list[StatsReading]:
            from app.core.config import get_settings
            from app.social.quota import QuotaBucket

            now, out = utc_now(), []
            for start in range(0, len(refs), 50):
                await QuotaBucket("youtube", get_settings()).take(1, purpose=purpose)
                for ref in refs[start : start + 50]:
                    views = 1000 + (hash(ref.content_id) % 50_000)
                    out.append(
                        StatsReading(
                            ref=ref,
                            read_at=now,
                            available=True,
                            views=views,
                            likes=views // 30,
                            comments=views // 300,
                            channel_id=ref.channel_id,
                            privacy="public",
                        )
                    )
            return out

        async def channel_profile(self, conn: Any, channel_id: str) -> ChannelStats:
            from app.core.config import get_settings
            from app.social.quota import QuotaBucket

            await QuotaBucket("youtube", get_settings()).take(1, purpose="portfolio")
            return ChannelStats(platform="youtube", channel_id=channel_id, followers=20_000)

        async def recent_items(self, conn: Any, channel_id: str, limit: int) -> list[ContentRef]:
            from app.core.config import get_settings
            from app.social.quota import QuotaBucket

            await QuotaBucket("youtube", get_settings()).take(1, purpose="portfolio")
            return [
                ContentRef("youtube", f"{channel_id[2:12]}v{n:02d}", "video", f"u{n}", channel_id)
                for n in range(min(limit, 10))
            ]

    return BenchYouTube("youtube")


async def seed_hires(
    creators: Sequence[uuid.UUID], sellers: Sequence[uuid.UUID], live: int, rng: random.Random
) -> list[tuple[Any, list[dict[str, Any]]]]:
    """V6 rows: a proven channel and ten videos per creator, ``live`` hires being read."""
    from app.creator_profiles.models import PortfolioItem
    from app.hires.models import Hire, HireDeliverable
    from app.pricing.seed import V2_BODY
    from app.social.models import SocialChannel

    now = datetime.now(UTC)
    channels, videos, hires, posts = [], [], [], []
    for i, creator in enumerate(creators):
        channel_row, channel_id = uuid.uuid4(), "UC" + uuid.uuid4().hex[:22]
        channels.append(
            {
                "id": channel_row,
                "tenant_id": creator,
                "platform": "youtube",
                "channel_id": channel_id,
                "url": f"https://www.youtube.com/channel/{channel_id}",
                "ownership_code": f"ECOMSBD-B{i:06d}",
                "status": "VERIFIED",
                "verified_level": "L1",
                "followers": rng.randint(1_000, 400_000),
                "stats_read_at": now - timedelta(days=rng.randint(1, 30)),
            }
        )
        for n in range(10):
            published = now - timedelta(days=8 + n * 6)
            views = rng.randint(500, 80_000)
            videos.append(
                {
                    "id": uuid.uuid4(),
                    "tenant_id": creator,
                    "channel_row_id": channel_row,
                    "platform": "youtube",
                    "content_id": f"{channel_id[2:12]}v{n:02d}",
                    "kind": "VIDEO",
                    "url": f"https://youtu.be/{channel_id[2:12]}v{n:02d}",
                    "published_at": published,
                    "views": views,
                    "views_d7": views,
                    "views_d7_at": published + timedelta(days=7),
                    "source_level": "L1",
                }
            )
    flat = {"model": "FLAT", "price_paisa": 200_000, "settle_days": 7}
    for i in range(live):
        creator = creators[i % len(creators)]
        hire_id = uuid.uuid4()
        parties = {"seller_tenant_id": sellers[i % len(sellers)], "creator_tenant_id": creator}
        published = now - timedelta(days=rng.randint(0, 36), hours=rng.randint(0, 23))
        hires.append(
            {
                "id": hire_id,
                **parties,
                "source": "CUSTOM",
                "state": "MEASURING",
                "title": f"Bench hire {i}",
                "format": "DEDICATED_VIDEO",
                "platform": "youtube",
                "brief": {},
                "terms": flat,
                "pricing_model": "FLAT",
                "funding_paisa": 200_000,
                "seller_fee_bps": V2_BODY["seller_fee_bps"],
                "seller_fee_paisa": 20_000,
                "creator_fee_bps": V2_BODY["creator_fee_bps"],
                "protection": "DIRECT_UNPROTECTED",
                "respond_by": published,
                "draft_due_at": published,
                "started_at": published - timedelta(days=5),
            }
        )
        video = f"bh{i:09d}"
        posts.append(
            {
                "id": uuid.uuid4(),
                **parties,
                "hire_id": hire_id,
                "format": "DEDICATED_VIDEO",
                "platform": "youtube",
                "state": "LIVE",
                "draft_images": [],
                "timestamps": [],
                "evidence": [],
                "published_url": f"https://youtu.be/{video}",
                "content_ref": {
                    "platform": "youtube",
                    "content_id": video,
                    "kind": "video",
                    "url": f"https://youtu.be/{video}",
                },
                "published_at": published,
                "live_check": "API",
                "live_checked_at": published + timedelta(hours=1),
                "next_reading_at": now - timedelta(minutes=rng.randint(1, 120)),
            }
        )
    return [
        (SocialChannel.__table__, channels),
        (PortfolioItem.__table__, videos),
        (Hire.__table__, hires),
        (HireDeliverable.__table__, posts),
    ]


async def seed(dac: int, days: int, *, rng_seed: int = 20261206, live: int = 0) -> dict[str, int]:
    """Write the synthetic market. Returns rows written per table."""
    from app.capacity.projection import Activity
    from app.creators.models import CreatorProfile
    from app.db.session import system_session
    from app.discovery.models import (
        DiscoveryEmbedding,
        DiscoveryInteraction,
        DiscoveryItemDaily,
        DiscoverySample,
        EmbeddingEntity,
        InteractionKind,
    )
    from app.discovery.vectors import FULL_DIM, SKETCH_VERSION, pack_f16, sketch_of
    from app.market.models import MarketListing, MarketListingTerms, MarketPublicListing
    from app.market.taxonomy import get_taxonomy
    from app.market.terms import TermsV1
    from app.products.models import Product
    from app.tenants.models import Tenant

    rng = random.Random(rng_seed)  # noqa: S311 - synthetic data
    activity = Activity()
    now = datetime.now(UTC)
    today = now.date()
    categories = [c.slug for c in get_taxonomy().categories]
    sellers = [uuid.uuid4() for _ in range(max(1, dac // 5))]
    creators = [uuid.uuid4() for _ in range(dac)]
    listings = [uuid.uuid4() for _ in range(max(1, int(dac * activity.live_listings_per_creator)))]
    written: dict[str, int] = {}

    tenants = [
        {"id": t, "name": f"Bench shop {i}", "kind": "SELLER"} for i, t in enumerate(sellers)
    ] + [{"id": t, "name": f"Bench creator {i}", "kind": "CREATOR"} for i, t in enumerate(creators)]
    products, market, public, terms = [], [], [], []
    live_terms = TermsV1(rate_bps=1000).model_dump(by_alias=True, mode="json")
    for i, listing_id in enumerate(listings):
        seller = sellers[i % len(sellers)]
        category = categories[i % len(categories)]
        product_id = uuid.uuid4()
        published = now - timedelta(days=rng.randint(0, 60))
        products.append({"id": product_id, "tenant_id": seller, "name": f"Bench product {i}"})
        common = {
            "id": listing_id,
            "slug": f"bench-{i}",
            "title_en": f"Bench deal {i}",
            "category": category,
            "display_price_paisa": 100_000,
            "published_at": published,
        }
        market.append(
            {
                **common,
                "tenant_id": seller,
                "product_id": product_id,
                "status": "ACTIVE",
                "current_terms_version": 1,
            }
        )
        # The feature builder skips a listing without its current terms.
        terms.append(
            {
                "id": uuid.uuid4(),
                "tenant_id": seller,
                "listing_id": listing_id,
                "version": 1,
                "terms": live_terms,
            }
        )
        public.append(
            {**common, "seller_name": f"Bench shop {i % len(sellers)}", "deal_mode": "OPEN"}
        )
    profiles = [
        {
            "id": uuid.uuid4(),
            "tenant_id": creator,
            "display_name": f"Bench creator {i}",
            "handle": f"bench{i}",
            "niches": [categories[i % len(categories)]],
        }
        for i, creator in enumerate(creators)
    ]

    def embedding(entity_type: str, entity_id: uuid.UUID) -> dict[str, Any]:
        vector = _unit(rng, FULL_DIM)
        return {
            "id": uuid.uuid4(),
            "entity_type": entity_type,
            "entity_id": str(entity_id),
            "model": "bench",
            "dim": FULL_DIM,
            "vector": pack_f16(vector),
            "sketch": pack_f16(sketch_of(vector)),
            "sketch_version": SKETCH_VERSION,
            "text_hash": "",
        }

    embeddings = [embedding(str(EmbeddingEntity.LISTING), i) for i in listings]
    embeddings += [embedding(str(EmbeddingEntity.CREATOR_PROFILE), c) for c in creators]

    counters, samples, interactions = [], [], []
    kinds = [k.value for k in InteractionKind if k is not InteractionKind.UNSAVE]
    per_day_samples = int(activity.samples * dac)
    per_day_interactions = int(
        (activity.saves + activity.hides + activity.shares + activity.follows) * dac
    )
    for back in range(days):
        day = today - timedelta(days=back + 1)
        start = datetime(day.year, day.month, day.day, tzinfo=UTC)
        for listing_id in listings:
            for surface in ("for_you", "trending", "new", "all"):
                impressions = rng.randint(5, 400)
                opens = rng.randint(0, max(1, impressions // 50))
                counters.append(
                    {
                        "id": uuid.uuid4(),
                        "day": day,
                        "entity_type": "LISTING",
                        "entity_id": listing_id,
                        "surface": surface,
                        "impressions": impressions,
                        "opens": opens,
                        "saves": rng.randint(0, 2),
                        "shares": rng.randint(0, 2),
                        "takes": rng.randint(0, 1),
                        "applies": 0,
                        "hides": rng.randint(0, 1),
                        "clicks": rng.randint(0, 20),
                        "orders": rng.randint(0, 2),
                        "delivered": rng.randint(0, 1),
                        "returns": 0,
                        "delivered_value_paisa": rng.randint(0, 1) * 100_000,
                    }
                )
        for creator in creators:
            counters.append(
                {
                    "id": uuid.uuid4(),
                    "day": day,
                    "entity_type": "CREATOR",
                    "entity_id": creator,
                    "surface": "all",
                    "impressions": 0,
                    "opens": 0,
                    "saves": 0,
                    "shares": 0,
                    "takes": 0,
                    "applies": 0,
                    "hides": 0,
                    "clicks": rng.randint(0, 40),
                    "orders": rng.randint(0, 2),
                    "delivered": rng.randint(0, 1),
                    "returns": 0,
                    "delivered_value_paisa": 0,
                }
            )
        if back < activity.sample_retention_days:
            for _ in range(per_day_samples):
                head = "open" if rng.random() < 0.9 else "take"
                label = 1 if rng.random() < 0.3 else 0
                samples.append(
                    {
                        "id": uuid.uuid4(),
                        "head": head,
                        "viewer_tenant_id": rng.choice(creators),
                        "listing_id": rng.choice(listings),
                        "feature_ids": sorted(rng.sample(range(1 << 18), 30)),
                        "label": label,
                        "weight_milli": 1000 if label else 20_000,
                        "position": rng.randint(1, 20),
                        "model_version": "stage_a_v1",
                        "propensity_ppm": rng.randint(10_000, 900_000),
                        "served_at": start + timedelta(seconds=rng.randint(0, 86_399)),
                    }
                )
        for _ in range(per_day_interactions):
            interactions.append(
                {
                    "id": uuid.uuid4(),
                    "tenant_id": rng.choice(creators),
                    "kind": rng.choice(kinds),
                    "listing_id": rng.choice(listings),
                    "surface": "for_you",
                    "occurred_at": start + timedelta(seconds=rng.randint(0, 86_399)),
                }
            )

    plan = [
        (Tenant.__table__, tenants),
        (Product.__table__, products),
        (MarketListing.__table__, market),
        (MarketListingTerms.__table__, terms),
        (MarketPublicListing.__table__, public),
        (CreatorProfile.__table__, profiles),
        (DiscoveryEmbedding.__table__, embeddings),
        (DiscoveryItemDaily.__table__, counters),
        (DiscoverySample.__table__, samples),
        (DiscoveryInteraction.__table__, interactions),
        *(await seed_hires(creators, sellers, live, rng) if live else []),
    ]
    async with system_session("capacity bench: synthetic market") as db:
        for table, rows in plan:
            await _insert(db, table, rows)
            written[str(getattr(table, "name", table))] = len(rows)
        # The digest and new-match jobs return early while their flag is off.
        from app.common.feature_flags import FeatureFlag, FlagKey

        on = [FlagKey.MARKET_DIGEST_ENABLED]
        if live:
            on += [
                FlagKey.HIRE_ENABLED,
                FlagKey.HIRE_CAMPAIGNS_ENABLED,
                FlagKey.SOCIAL_YOUTUBE_ENABLED,
            ]
        for flag in on:
            db.add(FeatureFlag(key=str(flag), enabled=True, rollout_percentage=100))
    return written


def _day_of_events(
    dac: int, rng: random.Random, listing_ids: Sequence[str], creators: Sequence[str]
) -> list[Any]:
    from app.capacity.projection import Activity
    from app.discovery.events import Event

    activity = Activity()
    now = time.time()
    events = []
    for i in range(int(activity.impressions * dac)):
        viewer = creators[i % len(creators)]
        listing = rng.choice(listing_ids)
        events.append(
            Event(
                type="impression",
                kind="c",
                at=now - rng.random() * 3600,
                viewer=viewer,
                listing=listing,
                surface="for_you",
                request_id=f"b{i // 20}",
                position=1 + i % 20,
                id=f"bimp{i}",
            )
        )
        if rng.random() < activity.open_rate:
            events.append(
                Event(
                    type="open",
                    kind="c",
                    at=now - rng.random() * 3600,
                    viewer=viewer,
                    listing=listing,
                    surface="for_you",
                    request_id=f"b{i // 20}",
                    position=1 + i % 20,
                    id=f"bopen{i}",
                )
            )
    return events


async def _prepare_rollup(dac: int) -> int:
    import sqlalchemy as sa

    from app.common.cache import get_cache
    from app.db.session import system_session
    from app.discovery.events import BUFFER_KEY
    from app.market.models import MarketPublicListing
    from app.tenants.models import Tenant

    async with system_session("capacity bench: rollup ids") as db:
        listing_ids = [str(i) for i in (await db.scalars(sa.select(MarketPublicListing.id))).all()]
        creators = [
            str(i)
            for i in (await db.scalars(sa.select(Tenant.id).where(Tenant.kind == "CREATOR"))).all()
        ]
    if not listing_ids or not creators:
        return 0
    events = _day_of_events(dac, random.Random(5), listing_ids, creators)  # noqa: S311
    cache = get_cache()
    for start in range(0, len(events), 5000):
        await cache.list_push(
            BUFFER_KEY, [e.dumps() for e in events[start : start + 5000]], ttl_seconds=3600
        )
    return len(events)


async def _child(name: str, dac: int) -> dict[str, Any]:
    from app.discovery.budget import peak_rss_mb, rss_mb

    tables = _v5_tables()
    _job(name)  # import before measuring the baseline
    if name in SOCIAL_JOBS:
        from app.social import registry

        registry.override("youtube", _bench_youtube())
    prepared = await _prepare_rollup(dac) if name == "discovery_rollup" else 0
    before = await _counts(tables)
    baseline = rss_mb()
    started = time.perf_counter()
    error = None
    result: Any = None
    try:
        result = await _job(name)({})
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"[:300]
    seconds = time.perf_counter() - started
    peak = peak_rss_mb()
    after = await _counts(tables)
    delta = {t: after[t] - before[t] for t in tables if after[t] != before[t]}
    return {
        "job": name,
        "seconds": round(seconds, 2),
        "baseline_mb": round(baseline, 1) if baseline is not None else None,
        "peak_mb": round(peak, 1) if peak is not None else None,
        "events_loaded": prepared,
        "rows_changed": delta,
        "error": error,
        "result": result if isinstance(result, dict | list | int | str | None) else str(result),
    }


def check_budgets(results: Sequence[dict[str, Any]], max_rss_mb: float) -> dict[str, Any]:
    over_memory = [r["job"] for r in results if (r.get("peak_mb") or 0) > max_rss_mb]
    over_time = [r["job"] for r in results if r["seconds"] > MAX_JOB_SECONDS]
    failed = [r["job"] for r in results if r.get("error")]
    nightly = sum(r["seconds"] for r in results if r["job"] in NIGHTLY)
    return {
        "max_rss_mb": max_rss_mb,
        "over_memory": over_memory,
        "over_time": over_time,
        "failed": failed,
        "nightly_seconds": round(nightly, 1),
        "nightly_within_window": nightly <= NIGHTLY_WINDOW_SECONDS,
        "pass": not (over_memory or over_time or failed) and nightly <= NIGHTLY_WINDOW_SECONDS,
    }


def render(results: Sequence[dict[str, Any]], verdict: dict[str, Any]) -> str:
    lines = [
        "| job | seconds | baseline MB | peak MB | rows changed | error |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        changed = sum(abs(v) for v in r["rows_changed"].values())
        lines.append(
            f"| {r['job']} | {r['seconds']} | {r['baseline_mb']} | {r['peak_mb']} | "
            f"{changed:,} | {r['error'] or ''} |"
        )
    lines += [
        "",
        f"Peak <= {verdict['max_rss_mb']:.0f} MB: "
        f"{'PASS' if not verdict['over_memory'] else 'FAIL ' + ', '.join(verdict['over_memory'])}",
        f"<= 15 min a run: {'PASS' if not verdict['over_time'] else 'FAIL ' + ', '.join(verdict['over_time'])}",
        f"Nightly discovery jobs: {verdict['nightly_seconds']} s "
        f"({'PASS' if verdict['nightly_within_window'] else 'FAIL'}, window 3 h)",
        f"Jobs that raised: {', '.join(verdict['failed']) or 'none'}",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="V5 and V6 cron jobs: time, memory, rows")
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
    parser.add_argument("--create-schema", action="store_true", help="SQLite: create the tables")
    parser.add_argument("--seed", action="store_true", help="write the synthetic market first")
    parser.add_argument("--dac", type=int, default=1000)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--live", type=int, default=0, help="V6: published hires being read")
    parser.add_argument("--jobs", default=",".join(JOBS))
    parser.add_argument("--child", help=argparse.SUPPRESS)
    parser.add_argument("--out", help="write the JSON results here")
    args = parser.parse_args(argv)
    if not args.database_url:
        print("refused: set --database-url or DATABASE_URL", file=sys.stderr)
        return 2
    os.environ["DATABASE_URL"] = args.database_url
    os.environ.pop("REDIS_URL", None)  # in-process cache: no shared Redis is touched
    try:
        refuse_remote(args.database_url, os.environ.get("APP_ENV", "local"))
    except RuntimeError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    if args.child:
        report = asyncio.run(_child(args.child, args.dac))
        sys.stdout.write("BENCH " + json.dumps(report, default=str) + "\n")
        return 0
    if args.create_schema:
        asyncio.run(_create_schema(args.database_url))
    if args.seed:
        started = time.perf_counter()
        written = asyncio.run(seed(args.dac, args.days, live=args.live))
        print(f"seeded in {time.perf_counter() - started:.0f} s: {written}", file=sys.stderr)
    results = []
    for name in [j.strip() for j in args.jobs.split(",") if j.strip()]:
        if name not in JOBS:
            print(f"unknown job {name}", file=sys.stderr)
            return 2
        completed = subprocess.run(  # noqa: S603 - our own module, fixed arguments
            [
                sys.executable,
                "-m",
                "app.capacity.bench",
                "--child",
                name,
                "--dac",
                str(args.dac),
                "--database-url",
                args.database_url,
            ],
            capture_output=True,
            text=True,
            timeout=MAX_JOB_SECONDS + 120,
            check=False,
        )
        line = next((ln for ln in completed.stdout.splitlines() if ln.startswith("BENCH ")), None)
        if line is None:
            results.append(
                {
                    "job": name,
                    "seconds": 0.0,
                    "baseline_mb": None,
                    "peak_mb": None,
                    "rows_changed": {},
                    "error": (completed.stderr or "no report")[-300:],
                }
            )
        else:
            results.append(json.loads(line[len("BENCH ") :]))
        print(f"{name}: done", file=sys.stderr)
    from app.core.config import get_settings

    verdict = check_budgets(results, float(get_settings().discovery_job_max_rss_mb))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(
                {"dac": args.dac, "days": args.days, "results": results, "verdict": verdict},
                handle,
                indent=2,
                default=str,
            )
    sys.stdout.write(render(results, verdict) + "\n")
    return 0 if verdict["pass"] else 1


async def _create_schema(database_url: str) -> None:
    if not database_url.startswith("sqlite"):
        raise SystemExit("--create-schema is for SQLite; run `alembic upgrade head` on PostgreSQL")
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.models  # noqa: F401
    from app.db.base import Base

    engine = create_async_engine(database_url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    await engine.dispose()
    from app.db.session import system_session
    from app.tenants.models import PLATFORM_TENANT_ID, Tenant

    async with system_session("capacity bench: platform row") as db:
        if await db.get(Tenant, PLATFORM_TENANT_ID) is None:
            db.add(Tenant(id=PLATFORM_TENANT_ID, name="ecomsbd platform", kind="PLATFORM"))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
