"""V5 WP-M7.2: launch hardening.

* Every V5 cron job and every marketplace outbox topic has a runbook; every
  marketplace flag is in the kill switch list.
* Public endpoints key their rate limits on the visitor's address as the rest
  of the API sees it (not the ingress proxy's): the X-Forwarded-For entry the
  nearest trusted proxy appended, never the leftmost (follow-up D3); landing
  orders only through the web route's signed post, limited per signed address.
* Anonymous public-page events never reach the ranking counters.
* A creator workspace exports its own earnings and deals (and only those); a
  shop cannot export creator datasets.
* Deleting a creator workspace ends its contracts, erases its profile, public
  storefront, channels, feed history and the text it wrote, and keeps the
  records of money.
"""

from __future__ import annotations

import re
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.feature_flags import FlagKey
from app.common.outbox import OutboxTopic
from app.core.clock import utc_now
from app.creators.models import CreatorChannel, CreatorProfile
from app.db.session import system_session
from app.discovery.events import Event
from app.discovery.models import DiscoveryInteraction, DiscoveryItemDaily
from app.discovery.rollup import fold
from app.market.deal_models import (
    ContractStatus,
    MarketContract,
    MarketMessage,
    MarketTrackingLink,
)
from app.market.models import MarketPublicCreator
from app.privacy.models import DeletionRequest
from app.privacy.service import PrivacyService
from tests.test_auth_flow import auth_header
from tests.test_market_deals import _live, _ready, _take
from tests.test_market_supply import (  # noqa: F401  (fixture)
    _seller,
    market_flags,
)

REPO = Path(__file__).resolve().parents[2]
RUNBOOKS = REPO / "docs" / "runbooks"
WORKER_MAIN = REPO / "backend" / "app" / "worker" / "main.py"


# ------------------------------------------------------------- runbooks ---


def test_every_v5_cron_job_has_a_runbook() -> None:
    crons = set(re.findall(r"cron\(\s*([a-z_]+)", WORKER_MAIN.read_text(encoding="utf-8")))
    v5 = sorted(n for n in crons if n.startswith(("market_", "discovery_", "commissions_")))
    assert len(v5) >= 20
    missing = [
        name
        for name in v5
        if not (RUNBOOKS / (name if name.startswith("market_") else f"market_{name}"))
        .with_suffix(".md")
        .exists()
    ]
    assert missing == []


def test_every_market_topic_and_flag_is_documented() -> None:
    topics = (RUNBOOKS / "market_outbox_topics.md").read_text(encoding="utf-8")
    for topic in OutboxTopic:
        if str(topic).startswith(("market.", "discovery.")):
            assert f"`{topic}`" in topics, topic
    switches = (RUNBOOKS / "MARKET_KILL_SWITCHES.md").read_text(encoding="utf-8")
    for flag in FlagKey:
        if str(flag).startswith("market_"):
            assert f"`{flag}`" in switches, flag


# ---------------------------------------------------------- public abuse ---


@pytest.mark.usefixtures("market_flags")
async def test_public_rate_limit_keys_on_the_forwarded_visitor(client: AsyncClient) -> None:
    """The ingress proxy is one peer; each visitor has its own bucket (WP-M7.2)."""
    for _ in range(120):
        response = await client.get(
            "/v1/public/market/categories", headers={"X-Forwarded-For": "198.51.100.7"}
        )
        assert response.status_code == 200, response.text
    limited = await client.get(
        "/v1/public/market/categories", headers={"X-Forwarded-For": "198.51.100.7"}
    )
    assert limited.status_code == 429
    other = await client.get(
        "/v1/public/market/categories", headers={"X-Forwarded-For": "198.51.100.8"}
    )
    assert other.status_code == 200


def test_client_ip_is_the_entry_the_nearest_trusted_proxy_appended() -> None:
    """WP-M7.1 follow-up D3: the rightmost entry (``TRUSTED_PROXY_HOPS`` from the
    right), never the leftmost one a client can write itself."""
    from starlette.datastructures import Headers

    from app.api.middleware import _client_ip

    scope: dict[str, Any] = {"client": ("10.9.8.7", 443)}
    spoofed = Headers({"x-forwarded-for": "1.2.3.4, 198.51.100.7"})
    assert _client_ip(scope, spoofed) == "198.51.100.7"
    assert _client_ip(scope, spoofed, 1) == "198.51.100.7"
    assert _client_ip(scope, spoofed, 2) == "1.2.3.4"
    two_hops = Headers({"x-forwarded-for": "6.6.6.6, 198.51.100.7, 172.70.1.1"})
    assert _client_ip(scope, two_hops, 2) == "198.51.100.7"
    # Fewer entries than trusted hops, no header, or no trusted hop: the peer.
    assert _client_ip(scope, Headers({"x-forwarded-for": "198.51.100.7"}), 2) == "10.9.8.7"
    assert _client_ip(scope, Headers({}), 1) == "10.9.8.7"
    assert _client_ip(scope, spoofed, 0) == "10.9.8.7"


@pytest.mark.usefixtures("market_flags")
async def test_spoofed_forwarded_for_cannot_get_around_the_visitor_limit(
    client: AsyncClient,
) -> None:
    """A new made-up leftmost entry on every request still lands in the bucket of
    the address the proxy appended (D3)."""
    for i in range(120):
        response = await client.get(
            "/v1/public/market/categories",
            headers={"X-Forwarded-For": f"10.0.{i // 250}.{i % 250}, 198.51.100.9"},
        )
        assert response.status_code == 200, response.text
    limited = await client.get(
        "/v1/public/market/categories",
        headers={"X-Forwarded-For": "203.0.113.200, 198.51.100.9"},
    )
    assert limited.status_code == 429


@pytest.fixture
async def landing_on(
    market_flags: None,  # noqa: F811 - the fixture, requested by name
    settings: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> Any:
    """``market_landing_orders_enabled`` on and ``MARKET_LINK_HMAC_KEY`` set."""
    from pydantic import SecretStr

    from app.common.feature_flags import FeatureFlag
    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_link_hmac_key", SecretStr("l" * 40))
    key = str(FlagKey.MARKET_LANDING_ORDERS_ENABLED)
    async with system_session("test: landing flag") as db:
        await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == key))
        db.add(FeatureFlag(key=key, enabled=True, rollout_percentage=100))
    try:
        yield
    finally:
        async with system_session("test: landing flag off") as db:
            await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == key))


_LANDING = {
    "listing_slug": "no-such-deal",
    "name": "Load Test",
    "phone": "01700000052",
    "address": "House 1, Road 2, Test Lane",
    "district": "Dhaka",
    "hp": "bot",  # the honeypot: answered like a success, nothing kept
}


@pytest.mark.usefixtures("landing_on")
async def test_unsigned_landing_post_is_refused(client: AsyncClient) -> None:
    """The order form posts through the web route, which signs it (D3)."""
    import json

    from app.market.links import signature_header

    unsigned = await client.post("/v1/public/market/landing-orders", json=_LANDING)
    assert unsigned.status_code == 403
    assert unsigned.json()["code"] == "FORBIDDEN"
    raw = json.dumps({**_LANDING, "ip": "198.51.100.20"})
    wrong_key = await client.post(
        "/v1/public/market/landing-orders",
        content=raw,
        headers={
            "content-type": "application/json",
            "x-market-signature": signature_header("x" * 40, f"landing.{raw}"),
        },
    )
    assert wrong_key.status_code == 403
    # A signature over another body (the address changed after signing).
    tampered = raw.replace("198.51.100.20", "198.51.100.21")
    moved = await client.post(
        "/v1/public/market/landing-orders",
        content=tampered,
        headers={
            "content-type": "application/json",
            "x-market-signature": signature_header("l" * 40, f"landing.{raw}"),
        },
    )
    assert moved.status_code == 403
    old = await client.post(
        "/v1/public/market/landing-orders",
        content=raw,
        headers={
            "content-type": "application/json",
            "x-market-signature": signature_header(
                "l" * 40, f"landing.{raw}", now=time.time() - 3600
            ),
        },
    )
    assert old.status_code == 403


@pytest.mark.usefixtures("landing_on")
async def test_landing_limit_keys_on_the_signed_address(client: AsyncClient) -> None:
    """Five an hour per signed visitor address, whatever X-Forwarded-For says."""
    from tests.test_market_attribution import _post_landing

    for _ in range(5):
        response = await _post_landing(client, _LANDING, ip="198.51.100.30")
        assert response.status_code == 201, response.text
    spoofed = await client.post(
        "/v1/public/market/landing-orders",
        json=_LANDING,
        headers={"X-Forwarded-For": "198.51.100.31"},
    )
    assert spoofed.status_code == 403
    limited = await _post_landing(client, _LANDING, ip="198.51.100.30")
    assert limited.status_code == 429
    other = await _post_landing(client, _LANDING, ip="198.51.100.32")
    assert other.status_code == 201


@pytest.mark.usefixtures("market_flags")
async def test_anonymous_events_never_reach_the_ranking_counters(
    client: AsyncClient, settings: Any
) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    now = time.time()
    events = [
        Event(type="open", kind="p", at=now, listing=listing["id"], surface="public", id=f"p{i}")
        for i in range(50)
    ]
    async with system_session("test: anonymous fold") as db:
        await fold(db, settings, events, rate=0.05)
    async with system_session("test: counters") as db:
        rows = dict(
            (
                await db.execute(
                    sa.select(DiscoveryItemDaily.surface, DiscoveryItemDaily.opens).where(
                        DiscoveryItemDaily.entity_id == uuid.UUID(listing["id"])
                    )
                )
            )
            .tuples()
            .all()
        )
    assert rows.get("public") == 50
    assert rows.get("all", 0) == 0


# ---------------------------------------------------------------- exports ---


async def _contract(client: AsyncClient) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    taken = await _take(client, creator, listing)
    assert taken.status_code in (200, 201), taken.text
    return shop, creator, taken.json()


@pytest.mark.usefixtures("market_flags")
async def test_a_creator_exports_its_deals_and_earnings_only(client: AsyncClient) -> None:
    shop, creator, _ = await _contract(client)
    deals = await client.post(
        "/v1/exports", json={"kind": "CREATOR_DEALS"}, headers=auth_header(creator)
    )
    assert deals.status_code == 201, deals.text
    assert deals.json()["row_count"] == 1
    download = await client.get(
        f"/v1/exports/{deals.json()['id']}/download?token={deals.json()['download_token']}",
        headers=auth_header(creator),
    )
    assert download.status_code == 200
    text = download.text
    assert "Noor Fashion" in text and "ACTIVE" in text
    assert "phone" not in text.lower() and "address" not in text.lower()

    earnings = await client.post(
        "/v1/exports", json={"kind": "CREATOR_EARNINGS"}, headers=auth_header(creator)
    )
    assert earnings.status_code == 201, earnings.text
    assert earnings.json()["row_count"] == 0

    wrong = await client.post("/v1/exports", json={"kind": "ORDERS"}, headers=auth_header(creator))
    assert wrong.status_code == 422
    assert wrong.json()["details"]["reason"] == "workspace_kind"
    shop_wrong = await client.post(
        "/v1/exports", json={"kind": "CREATOR_DEALS"}, headers=auth_header(shop)
    )
    assert shop_wrong.status_code == 422


# --------------------------------------------------------------- deletion ---


@pytest.mark.usefixtures("market_flags")
async def test_deleting_a_creator_workspace(client: AsyncClient) -> None:
    _, creator, contract = await _contract(client)
    creator_tenant = uuid.UUID(str(creator["tenant_id"]))
    opened = await client.post(
        "/v1/market/threads",
        json={"listing_id": contract["listing_id"]},
        headers=auth_header(creator),
    )
    assert opened.status_code == 200, opened.text
    sent = await client.post(
        f"/v1/market/threads/{opened.json()['id']}/messages",
        json={"body": "Ami ei deal ta Eid er age post korbo"},
        headers=auth_header(creator),
    )
    assert sent.status_code == 201, sent.text
    async with system_session("test: feed history") as db:
        db.add(DiscoveryInteraction(tenant_id=creator_tenant, kind="SAVE", occurred_at=utc_now()))

    status = await client.get("/v1/account/privacy", headers=auth_header(creator))
    assert status.status_code == 200, status.text
    assert any("storefront" in line for line in status.json()["anonymised_on_deletion"])
    assert any("Commissions" in line for line in status.json()["retained_after_deletion"])

    requested = await client.post(
        "/v1/account/delete", json={"confirm": "DELETE"}, headers=auth_header(creator)
    )
    assert requested.status_code == 200, requested.text
    async with system_session("test: run deletion") as db:
        request = await db.scalar(
            sa.select(DeletionRequest).where(DeletionRequest.tenant_id == creator_tenant)
        )
        assert request is not None
        outcome = await PrivacyService(db).execute(request)
    steps = outcome.steps
    assert steps["market_contracts_ended"] == 1
    assert steps["market_creator_profile_anonymised"] == 1
    assert steps["market_messages_erased"] >= 1
    assert steps["market_discovery_rows_deleted"] >= 1

    async with system_session("test: after deletion") as db:
        row = await db.get(MarketContract, uuid.UUID(str(contract["id"])))
        assert row is not None and row.status == ContractStatus.ENDED
        assert row.end_reason == "ACCOUNT_DELETED"
        links = (
            await db.scalars(
                sa.select(MarketTrackingLink).where(MarketTrackingLink.contract_id == row.id)
            )
        ).all()
        assert links and all(link.disabled_at is not None for link in links)
        profile = await db.scalar(
            sa.select(CreatorProfile).where(CreatorProfile.tenant_id == creator_tenant)
        )
        assert profile is not None
        assert profile.handle is None and profile.display_name.startswith("Deleted creator")
        assert profile.receive_method_enc is None and profile.bio_en is None
        assert await db.get(MarketPublicCreator, profile.id) is None
        channels = await db.scalar(
            sa.select(sa.func.count())
            .select_from(CreatorChannel)
            .where(CreatorChannel.tenant_id == creator_tenant)
        )
        assert channels == 0
        bodies = (
            await db.scalars(
                sa.select(MarketMessage.body).where(
                    MarketMessage.sender_tenant_id == creator_tenant
                )
            )
        ).all()
        assert bodies and all(body is None for body in bodies)
        history = await db.scalar(
            sa.select(sa.func.count())
            .select_from(DiscoveryInteraction)
            .where(DiscoveryInteraction.tenant_id == creator_tenant)
        )
        assert history == 0
