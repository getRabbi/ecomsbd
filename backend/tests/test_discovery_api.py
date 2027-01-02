"""V5 Phase M5: discovery engine against the database and the API.

* WP-M5.1 rollup: a 60,000-impression day keeps every positive and ≈ 5% of
  negatives (≤ 3,300); the HARD size state keeps no sample rows; counters per
  listing and surface; retention prune.
* WP-M5.2 embeddings: fake provider, unchanged text skipped, provider down and
  neuron budget spent → category fallback (degraded mode).
* WP-M5.3/5.4 feed, save, hide (with reason), follow, preferences, events.
* WP-M5.7 recommended creators and "Invite top N" (entitlement, daily cap);
  the market push cap is per person across workspaces.
* WP-M5.6 admin: models (allowed moves, audited), experiments, budgets.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.cache import get_cache
from app.core.clock import business_date, utc_now
from app.creator_profiles.models import PortfolioItem
from app.db.session import system_session
from app.discovery import embeddings
from app.discovery.events import BUFFER_KEY, Event
from app.discovery.feed import invalidate_viewer
from app.discovery.models import (
    DiscoveryEmbedding,
    DiscoveryInteraction,
    DiscoveryItemDaily,
    DiscoveryModel,
    DiscoverySample,
    EmbeddingEntity,
    ModelStatus,
)
from app.discovery.rollup import fold
from app.tenants.models import Tenant
from tests.test_admin import admin_client, admin_header  # noqa: F401  (fixture)
from tests.test_auth_flow import auth_header
from tests.test_market_deals import _live, _ready
from tests.test_market_supply import (  # noqa: F401  (fixture)
    _project,
    _seller,
    market_flags,
)

pytestmark = pytest.mark.usefixtures("market_flags")


async def _deal(client: AsyncClient, shop: dict[str, Any]) -> dict[str, Any]:
    """A live deal with its public projection (the outbox handler's job in production)."""
    listing = await _live(client, shop)
    await _project(listing["id"])
    return listing


# ----------------------------------------------------------------- rollup ---


def _day_of_events(listing_id: str, *, impressions: int, opens: int, takes: int) -> list[Event]:
    viewers = [str(uuid.uuid4()) for _ in range(30)]
    now = time.time()
    events = [
        Event(
            type="impression",
            kind="c",
            at=now - i * 0.5,
            viewer=viewers[i % 30],
            listing=listing_id,
            surface="for_you",
            request_id=f"r{i}",
            position=1 + i % 20,
            id=f"imp{i}",
        )
        for i in range(impressions)
    ]
    events += [
        Event(
            type="open",
            kind="c",
            at=now - i,
            viewer=viewers[i % 30],
            listing=listing_id,
            surface="for_you",
            request_id=f"o{i}",
            position=2,
            id=f"open{i}",
        )
        for i in range(opens)
    ]
    events += [
        Event(type="take", kind="a", at=now, viewer=viewers[i], listing=listing_id)
        for i in range(takes)
    ]
    return events


async def _samples(listing_id: str) -> dict[tuple[str, int], int]:
    async with system_session("test: samples") as db:
        rows = (
            await db.execute(
                sa.select(DiscoverySample.head, DiscoverySample.label, sa.func.count())
                .where(DiscoverySample.listing_id == uuid.UUID(listing_id))
                .group_by(DiscoverySample.head, DiscoverySample.label)
            )
        ).all()
    return {(head, label): count for head, label, count in rows}


async def _workspace(kind: str = "CREATOR") -> uuid.UUID:
    """A real tenant: PostgreSQL enforces the tenant foreign keys SQLite skips."""
    from app.tenants.models import Tenant

    async with system_session("test: workspace") as db:
        tenant = Tenant(name=f"Test workspace {uuid.uuid4().hex[:6]}", kind=kind)
        db.add(tenant)
        await db.flush()
        return tenant.id


async def test_a_60k_impression_day_keeps_positives_and_five_percent(
    client: AsyncClient, settings
) -> None:
    shop = await _seller(client)
    listing = await _deal(client, shop)
    events = _day_of_events(listing["id"], impressions=60_000, opens=600, takes=20)
    async with system_session("test: rollup") as db:
        result = await fold(db, settings, events, rate=0.05)
    counts = await _samples(listing["id"])
    assert counts[("open", 1)] == 600  # every positive
    assert counts[("take", 1)] == 20
    assert 2_700 <= counts[("open", 0)] <= 3_300  # 60,000 × w = 0.05
    assert counts.get(("take", 0), 0) <= 60  # 600 opens without a take × 0.05, ± noise
    assert result.positives == 620
    async with system_session("test: counters") as db:
        rows = (
            await db.execute(
                sa.select(DiscoveryItemDaily.surface, DiscoveryItemDaily.impressions).where(
                    DiscoveryItemDaily.entity_id == uuid.UUID(listing["id"])
                )
            )
        ).all()
    by_surface: dict[str, int] = {}
    for surface, impressions in rows:
        by_surface[surface] = by_surface.get(surface, 0) + impressions
    # Takes come from their endpoints (surface ``other``): no impressions there.
    assert {k: v for k, v in by_surface.items() if v} == {"for_you": 60_000, "all": 60_000}
    async with system_session("test: weights") as db:
        weight = await db.scalar(
            sa.select(DiscoverySample.weight_milli).where(
                DiscoverySample.listing_id == uuid.UUID(listing["id"]),
                DiscoverySample.label == 0,
            )
        )
    assert weight == 20_000  # 1/w


async def test_hard_size_state_writes_no_samples_but_counts(client: AsyncClient, settings) -> None:
    shop = await _seller(client)
    listing = await _deal(client, shop)
    events = _day_of_events(listing["id"], impressions=500, opens=20, takes=2)
    async with system_session("test: rollup HARD") as db:
        await fold(db, settings, events, rate=0.0)
    assert await _samples(listing["id"]) == {}
    async with system_session("test: counters") as db:
        total = await db.scalar(
            sa.select(sa.func.sum(DiscoveryItemDaily.impressions)).where(
                DiscoveryItemDaily.entity_id == uuid.UUID(listing["id"]),
                DiscoveryItemDaily.surface == "all",
            )
        )
    assert total == 500


async def test_retention_prune_drops_old_samples_and_interactions(
    client: AsyncClient, settings
) -> None:
    from app.market.jobs import market_retention_prune

    shop = await _seller(client)
    listing = await _deal(client, shop)
    viewer = await _workspace()
    old = utc_now() - timedelta(days=settings.discovery_sample_retention_days + 2)
    async with system_session("test: old rows") as db:
        for served_at in (old, utc_now()):
            db.add(
                DiscoverySample(
                    head="open",
                    viewer_tenant_id=viewer,
                    listing_id=uuid.UUID(listing["id"]),
                    feature_ids=[1, 2],
                    label=1,
                    weight_milli=1000,
                    base_milli=0,
                    served_at=served_at,
                )
            )
        for occurred_at in (utc_now() - timedelta(days=181), utc_now()):
            db.add(
                DiscoveryInteraction(
                    tenant_id=viewer,
                    kind="SHARE",
                    listing_id=uuid.UUID(listing["id"]),
                    occurred_at=occurred_at,
                )
            )
    report = await market_retention_prune({}, dry_run=False)
    assert report["samples"] >= 1 and report["interactions"] >= 1
    async with system_session("test: left") as db:
        samples = await db.scalar(
            sa.select(sa.func.count()).where(DiscoverySample.listing_id == uuid.UUID(listing["id"]))
        )
        interactions = await db.scalar(
            sa.select(sa.func.count()).where(DiscoveryInteraction.tenant_id == viewer)
        )
    assert samples == 1 and interactions == 1


# ------------------------------------------------------------- embeddings ---


async def test_embeddings_fake_provider_unchanged_and_degraded(
    client: AsyncClient, settings, monkeypatch
) -> None:
    shop = await _seller(client)
    listing = await _deal(client, shop)
    key = [(str(EmbeddingEntity.LISTING), listing["id"])]
    fake = embeddings.FakeEmbeddingClient()
    async with system_session("test: embed") as db:
        first = await embeddings.embed_entities(db, settings, key, client=fake)
    async with system_session("test: embed again") as db:
        again = await embeddings.embed_entities(db, settings, key, client=fake)
    assert first["embedded"] == 1 and again["unchanged"] == 1 and len(fake.calls) == 1
    async with system_session("test: stored") as db:
        row = await db.scalar(
            sa.select(DiscoveryEmbedding).where(DiscoveryEmbedding.entity_id == listing["id"])
        )
    assert row is not None and row.model == "fake-embed" and row.vector is not None

    # Provider down: the category's sketch stands in, and the day counts as degraded.
    down = embeddings.FakeEmbeddingClient(error="HTTP 503")
    async with system_session("test: provider down") as db:
        counts = await embeddings.embed_entities(
            db, settings, [(str(EmbeddingEntity.CATEGORY), "mens-fashion")], client=down
        )
    assert counts["fallback"] == 1

    # Neuron budget spent: no call at all.
    monkeypatch.setattr(settings, "market_embed_daily_neuron_budget", 0)
    spare = embeddings.FakeEmbeddingClient()
    async with system_session("test: budget") as db:
        counts = await embeddings.embed_entities(
            db, settings, [(str(EmbeddingEntity.CATEGORY), "kids")], client=spare
        )
    assert counts["fallback"] == 1 and spare.calls == []


async def test_a_creators_text_leaves_out_tiktok_and_youtube_titles(
    client: AsyncClient, settings
) -> None:
    tenant = uuid.UUID(str((await _ready(client))["tenant_id"]))
    titles = {"instagram": "Jamdani haul", "tiktok": "Secret tik", "youtube": "Secret tube"}
    fake = embeddings.FakeEmbeddingClient()
    async with system_session("test: titles to embed") as db:
        for platform, title in titles.items():
            db.add(
                PortfolioItem(
                    tenant_id=tenant,
                    platform=platform,
                    content_id=f"{platform}-{tenant.hex[:8]}",
                    kind="VIDEO",
                    url=f"https://example.test/{platform}/{tenant.hex[:8]}",
                    title=title,
                    views=9_000,
                    source_level="L1",
                    source="SYNC",
                )
            )
        await db.flush()
        await embeddings.embed_entities(
            db, settings, [(str(EmbeddingEntity.CREATOR_PROFILE), str(tenant))], client=fake
        )
    ((text,),) = fake.calls
    assert "Jamdani haul" in text and "Secret" not in text


async def test_listing_change_queues_embedding_and_new_match(client: AsyncClient) -> None:
    from app.common.outbox import OutboxTopic
    from app.discovery.embeddings import QUEUE_KEY
    from app.discovery.notify import QUEUE_KEY as MATCH_QUEUE
    from tests.test_market_deals import _events, _handle

    shop = await _seller(client)
    listing = await _deal(client, shop)
    for event in await _events(shop["tenant_id"], OutboxTopic.MARKET_LISTING_CHANGED):
        await _handle(event)
    queued = await get_cache().list_pop(QUEUE_KEY, 100)
    assert f"{EmbeddingEntity.LISTING}:{listing['id']}" in queued
    assert listing["id"] in await get_cache().list_pop(MATCH_QUEUE, 100)


# ------------------------------------------------------------ creator API ---


async def test_feed_save_hide_and_events(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _deal(client, shop)
    creator = await _ready(client)
    headers = auth_header(creator)

    feed = await client.get("/v1/discovery/feed?surface=new", headers=headers)
    assert feed.status_code == 200, feed.text
    body = feed.json()
    assert body["request_id"] and body["model_version"]
    ids = [item["id"] for item in body["items"]]
    assert listing["id"] in ids
    item = body["items"][ids.index(listing["id"])]
    assert item["position"] >= 1 and isinstance(item["reason_chips"], list)
    assert await client.get("/v1/discovery/feed?surface=nope", headers=headers) is not None

    where = {"surface": "new", "request_id": body["request_id"], "position": item["position"]}
    saved = await client.post(
        f"/v1/market/listings/{listing['id']}/save", json=where, headers=headers
    )
    assert saved.status_code == 200, saved.text
    mine = (await client.get("/v1/market/saved", headers=headers)).json()["items"]
    assert [row["id"] for row in mine] == [listing["id"]]

    bad = await client.post(
        f"/v1/market/listings/{listing['id']}/hide", json={"reason": "UGLY"}, headers=headers
    )
    assert bad.status_code == 422
    hidden = await client.post(
        f"/v1/market/listings/{listing['id']}/hide",
        json={"reason": "NOT_MY_NICHE", **where},
        headers=headers,
    )
    assert hidden.status_code == 200, hidden.text
    after = (await client.get("/v1/discovery/feed?surface=new", headers=headers)).json()
    assert listing["id"] not in [row["id"] for row in after["items"]]

    events = await client.post(
        "/v1/discovery/events",
        json={
            "events": [
                {
                    "type": "impression",
                    "listing_id": listing["id"],
                    "id": "c-1",
                    "surface": "new",
                    "request_id": body["request_id"],
                    "position": 1,
                },
                {"type": "bogus"},
            ]
        },
        headers=headers,
    )
    assert events.status_code == 200, events.text
    assert events.json() == {"accepted": 1, "duplicate": 0, "rejected": 1}
    async with system_session("test: interactions") as db:
        kinds = set(
            (
                await db.scalars(
                    sa.select(DiscoveryInteraction.kind).where(
                        DiscoveryInteraction.tenant_id == uuid.UUID(str(creator["tenant_id"]))
                    )
                )
            ).all()
        )
    assert {"SAVE", "HIDE"} <= kinds
    assert await get_cache().list_length(BUFFER_KEY) >= 3  # impression + save + hide


async def test_public_events_are_anonymous(client: AsyncClient) -> None:
    response = await client.post(
        "/v1/public/discovery/events",
        json={
            "vid": "visitor-12345678",
            "events": [
                {"type": "impression", "listing_id": str(uuid.uuid4())},
                {"type": "save", "listing_id": str(uuid.uuid4())},
            ],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["accepted"] == 1 and response.json()["rejected"] == 1


async def test_follow_unfollow_and_following_feed(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _deal(client, shop)
    creator = await _ready(client)
    headers = auth_header(creator)
    missing = await client.post("/v1/market/follows", json={}, headers=headers)
    assert missing.status_code == 422
    followed = await client.post(
        "/v1/market/follows", json={"listing_id": listing["id"]}, headers=headers
    )
    assert followed.status_code == 201, followed.text
    twice = await client.post(
        "/v1/market/follows", json={"listing_id": listing["id"]}, headers=headers
    )
    assert twice.json()["id"] == followed.json()["id"]
    listed = (await client.get("/v1/market/follows", headers=headers)).json()["items"]
    assert len(listed) == 1
    following = await client.get("/v1/discovery/feed?surface=following", headers=headers)
    assert following.status_code == 200, following.text
    assert listing["id"] in [row["id"] for row in following.json()["items"]]
    gone = await client.delete(f"/v1/market/follows/{followed.json()['id']}", headers=headers)
    assert gone.status_code == 204
    assert (await client.get("/v1/market/follows", headers=headers)).json()["items"] == []


async def _as_test(*shops: dict[str, Any]) -> None:
    """These shops become test shops; without any, every shop there is so far does."""
    which = [Tenant.id.in_([uuid.UUID(shop["tenant_id"]) for shop in shops])] if shops else []
    async with system_session("test: a test shop") as db:
        await db.execute(
            sa.update(Tenant).where(Tenant.kind == "SELLER", *which).values(is_test=True)
        )


async def test_a_page_is_never_empty_while_there_is_a_deal_behind_it(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.discovery.feed.PAGE_SIZE", 1)
    await _as_test()
    headers = auth_header(await _ready(client))
    shops = [await _seller(client) for _ in range(3)]
    deals = [(await _deal(client, shop))["id"] for shop in shops]
    # Two of the three must not be seen by a real creator; they are taken out after the cut.
    await _as_test(*shops[:2])
    url = "/v1/discovery/feed?surface=new"
    first = (await client.get(url, headers=headers)).json()
    seen = [item["id"] for item in first["items"] if "id" in item]
    assert seen == [deals[2]] and "empty_reason" not in first
    if first["next_cursor"]:
        # Only hidden ones are left: the next page is the last, whatever its place was.
        last = (await client.get(f"{url}&cursor={first['next_cursor']}", headers=headers)).json()
        assert last["items"] == [] and last["next_cursor"] is None


async def test_an_empty_feed_says_why(client: AsyncClient) -> None:
    await _as_test()
    creator = await _ready(client)
    headers = auth_header(creator)

    async def why(surface: str) -> str | None:
        await invalidate_viewer(uuid.UUID(creator["tenant_id"]))
        page = (await client.get(f"/v1/discovery/feed?surface={surface}", headers=headers)).json()
        return page.get("empty_reason")

    assert (await why("for_you"), await why("following")) == ("NO_DEALS", "NOT_FOLLOWING")
    shop = await _seller(client)
    listing = (await _deal(client, shop))["id"]
    assert await why("new") is None
    hidden = await client.post(
        f"/v1/market/listings/{listing}/hide", json={"reason": "NOT_MY_NICHE"}, headers=headers
    )
    assert hidden.status_code == 200 and await why("new") == "HIDDEN"
    # A test shop's deal is not a reason a real creator hears of.
    await _as_test(shop)
    assert await why("new") == "NO_DEALS"


def test_each_rule_that_keeps_a_deal_away_has_its_own_code() -> None:
    from types import SimpleNamespace

    from app.discovery.feed import FeedService

    viewer = SimpleNamespace(level=1, districts=["Dhaka"])
    context: Any = SimpleNamespace(
        contracted={"took"}, hidden={"hid"}, self_sellers={"me"}, viewer=viewer
    )

    def code(**changes: Any) -> str | None:
        free = {
            "id": "x",
            "seller_id": "s",
            "demotion": 1.0,
            "min_level": 1,
            "districts": [],
            "capacity": 0,
            "active_contracts": 0,
        }
        item: Any = SimpleNamespace(**free | changes)
        return FeedService._blocked(context, item)

    assert code() is None and code(districts=["Dhaka", "Khulna"]) is None
    assert code(demotion=0) == "UNAVAILABLE"
    assert (code(id="took"), code(id="hid"), code(seller_id="me")) == ("TAKEN", "HIDDEN", "OWN")
    assert (code(min_level=2), code(districts=["Khulna"])) == ("LEVEL", "AREA")
    assert code(capacity=3, active_contracts=3) == "FULL"


async def test_preferences_mute_known_categories_only(client: AsyncClient) -> None:
    creator = await _ready(client)
    headers = auth_header(creator)
    unknown = await client.patch(
        "/v1/discovery/preferences", json={"muted_categories": ["moon-rocks"]}, headers=headers
    )
    assert unknown.status_code == 422
    ok = await client.patch(
        "/v1/discovery/preferences",
        json={"muted_categories": ["kids", "kids"], "digest_off": True},
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json() == {"muted_categories": ["kids"], "digest_off": True}
    assert (await client.get("/v1/discovery/preferences", headers=headers)).json() == ok.json()


async def test_event_batches_are_rate_limited(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # RateLimiter windows are fixed clock windows: 31 requests on a slow runner
    # (the PostgreSQL CI step) can straddle a boundary and start a fresh count.
    # Pin the window; the cache backend is new for every test (as in
    # test_market_launch).
    from app.common.cache import RateLimiter

    def _key(scope: str, identity: str, window_seconds: int) -> str:
        return f"rl:{scope}:{identity}:test-window"

    monkeypatch.setattr(RateLimiter, "_key", staticmethod(_key))
    creator = await _ready(client)
    headers = auth_header(creator)
    statuses = [
        (
            await client.post("/v1/discovery/events", json={"events": []}, headers=headers)
        ).status_code
        for _ in range(31)
    ]
    assert statuses[:30] == [200] * 30 and statuses[30] == 429


# ------------------------------------------------------------- seller API ---


async def test_recommended_creators_and_invite_top(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _deal(client, shop)
    creator = await _ready(client)
    headers = auth_header(shop)

    recommended = await client.get(
        f"/v1/discovery/creators/recommended?listing_id={listing['id']}", headers=headers
    )
    assert recommended.status_code == 200, recommended.text
    handles = [row["handle"] for row in recommended.json()["items"]]
    assert creator["handle"] in handles
    row = recommended.json()["items"][handles.index(creator["handle"])]
    assert {chip["code"] for chip in row["reason_chips"]} <= {
        "AUDIENCE_MATCH",
        "DISTRICT_MATCH",
        "DELIVERED_80",
        "NEW_CREATOR",
        "TOP_LEVEL",
        "LOOKALIKE",
    }

    sent = await client.post(
        "/v1/discovery/creators/invite-top",
        json={"listing_id": listing["id"], "count": 3},
        headers=headers,
    )
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert body["sent"] >= 1
    assert creator["handle"] in [i["handle"] for i in body["items"] if i["ok"]]


async def test_invite_top_stops_at_the_daily_cap(
    client: AsyncClient, settings, monkeypatch
) -> None:
    from app.discovery.recommend import _auto_key

    shop = await _seller(client)
    listing = await _deal(client, shop)
    await get_cache().set(
        _auto_key(uuid.UUID(listing["id"])),
        str(settings.market_auto_invites_per_listing_daily),
        ttl_seconds=600,
    )
    capped = await client.post(
        "/v1/discovery/creators/invite-top",
        json={"listing_id": listing["id"]},
        headers=auth_header(shop),
    )
    assert capped.status_code == 409, capped.text
    assert capped.json()["details"]["reason"] == "auto_invite_cap"


# ------------------------------------------------------ market push cap ---


async def test_market_push_cap_counts_one_person_across_workspaces(
    client: AsyncClient, settings
) -> None:
    from app.auth.models import Device
    from app.billing.models import hash_provider_token
    from app.notifications.delivery import (
        Channel,
        DeliveryState,
        NotificationDelivery,
        NotificationDispatcher,
    )
    from app.notifications.models import Notification

    shop = await _seller(client)
    creator_workspace = await _workspace()
    user_id = uuid.UUID(str(shop["user_id"]))
    token = f"fcm-{uuid.uuid4().hex}"
    async with system_session("test: deliveries in two workspaces") as db:
        db.add(Device(user_id=user_id, install_id="i-1", platform="android", push_token=token))
        for tenant_id in (uuid.UUID(str(shop["tenant_id"])), creator_workspace):
            for category in ("MARKET", "MONEY"):
                note = Notification(
                    tenant_id=tenant_id,
                    kind="MARKET_DEAL_UPDATE",
                    severity="INFO",
                    category=category,
                    title="t",
                    body="b",
                    business_date=business_date(),
                    created_at=utc_now(),
                    dedupe_key=uuid.uuid4().hex,
                )
                db.add(note)
                await db.flush()
                db.add(
                    NotificationDelivery(
                        tenant_id=tenant_id,
                        notification_id=note.id,
                        channel=str(Channel.PUSH),
                        target_hash=hash_provider_token(token),
                        state=str(DeliveryState.SENT),
                    )
                )
    async with system_session("test: count") as db:
        dispatcher = NotificationDispatcher(
            db,
            settings=settings,
            push=None,  # type: ignore[arg-type]
            sms=None,  # type: ignore[arg-type]
        )
        counted = await dispatcher._market_sent_today({user_id})
    assert counted == {user_id: 2}  # both workspaces' market pushes, not the money ones


# ------------------------------------------------------------------ admin ---


@pytest.mark.usefixtures("admin_client")
async def test_admin_models_experiments_and_budgets(client: AsyncClient) -> None:
    async with system_session("test: a shadow head") as db:
        model = DiscoveryModel(
            head="open",
            version=f"open-test-{uuid.uuid4().hex[:6]}",
            status=str(ModelStatus.SHADOW),
            metrics={"daily": []},
            status_changed_at=utc_now(),
            history=[],
        )
        db.add(model)
        await db.flush()
        model_id = model.id
    listed = await client.get("/v1/admin/market/discovery/models", headers=admin_header())
    assert listed.status_code == 200, listed.text
    assert str(model_id) in [str(row["id"]) for row in listed.json()["items"]]

    wrong = await client.post(
        f"/v1/admin/market/discovery/models/{model_id}/move",
        json={"to": "ACTIVE", "reason": "skip the queue"},
        headers=admin_header(),
    )
    assert wrong.status_code in (409, 422), wrong.text
    moved = await client.post(
        f"/v1/admin/market/discovery/models/{model_id}/move",
        json={"to": "INTERLEAVE", "reason": "operator approval"},
        headers=admin_header(),
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "INTERLEAVE"

    bad = await client.put(
        "/v1/admin/market/discovery/experiments/feed_ranker",
        json={
            "variants": [{"name": "A", "weight": 6000}, {"name": "B", "weight": 3000}],
            "traffic_bps": 1000,
            "status": "DRAFT",
        },
        headers=admin_header(),
    )
    assert bad.status_code == 422
    good = await client.put(
        "/v1/admin/market/discovery/experiments/feed_ranker",
        json={
            "variants": [{"name": "A", "weight": 5000}, {"name": "B", "weight": 5000}],
            "traffic_bps": 1000,
            "status": "RUNNING",
        },
        headers=admin_header(),
    )
    assert good.status_code == 200, good.text
    listed_experiments = await client.get(
        "/v1/admin/market/discovery/experiments", headers=admin_header()
    )
    assert "feed_ranker" in [row["key"] for row in listed_experiments.json()["items"]]
    budgets = await client.get("/v1/admin/market/discovery/budgets", headers=admin_header())
    assert budgets.status_code == 200, budgets.text
    assert {"database", "embeddings", "events_buffer", "exposure"} <= set(budgets.json())


async def test_admin_routes_need_an_admin(client: AsyncClient) -> None:
    response = await client.get("/v1/admin/market/discovery/models")
    assert response.status_code in (401, 403)


# ------------------------------------------------- new matches and digest ---


@pytest_asyncio.fixture
async def digest_on(settings) -> AsyncIterator[None]:
    from app.common.feature_flags import FlagKey
    from tests.conftest import _global_flag_on

    async for _ in _global_flag_on(settings, str(FlagKey.MARKET_DIGEST_ENABLED)):
        yield


async def _kinds(tenant_id: Any) -> list[str]:
    from app.notifications.models import Notification

    async with system_session("test: notifications") as db:
        return list(
            (
                await db.scalars(
                    sa.select(Notification.kind).where(
                        Notification.tenant_id == uuid.UUID(str(tenant_id))
                    )
                )
            ).all()
        )


async def test_new_matches_and_digest_wait_for_their_flag(client: AsyncClient) -> None:
    from app.discovery import notify

    assert (await notify.discovery_new_matches({}))["skipped"]
    assert (await notify.market_digest({}))["skipped"]


@pytest.mark.usefixtures("digest_on")
async def test_new_match_push_and_the_morning_digest(client: AsyncClient, monkeypatch) -> None:
    from app.discovery import notify

    shop = await _seller(client)
    pushed_deal = await _deal(client, shop)
    pooled_deal = await _deal(client, shop)
    creator = await _ready(client)

    monkeypatch.setattr(notify, "decide", lambda *a, **k: "PUSH")
    await notify.queue_new_match(uuid.UUID(pushed_deal["id"]))
    report = await notify.discovery_new_matches({})
    assert report["listings"] == 1 and report["push"] >= 1
    assert "MARKET_NEW_MATCH" in await _kinds(creator["tenant_id"])

    monkeypatch.setattr(notify, "decide", lambda *a, **k: "DIGEST")
    await notify.queue_new_match(uuid.UUID(pooled_deal["id"]))
    report = await notify.discovery_new_matches({})
    assert report["digest"] >= 1
    digest = await notify.market_digest({})
    assert digest["creators"] >= 1
    assert "MARKET_DIGEST" in await _kinds(creator["tenant_id"])


# ------------------------------------------------------------- train/eval ---


async def test_training_waits_for_enough_labels() -> None:
    from app.discovery import train

    report = await train.discovery_train({})
    assert report["heads"] and all(h.get("skipped") == "not ready" for h in report["heads"])
    evaluated = await train.discovery_eval({})
    assert "skipped" not in evaluated or evaluated["skipped"] != "locked"
