"""V6 WP-H6.3: the 10:00 campaign digest, a workspace's hire exports and account
deletion of the V6 side (spec §2.10.11, §6.5)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.feature_flags import FlagKey
from app.core.clock import utc_now
from app.creator_profiles.models import PortfolioItem
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.discovery.models import DiscoveryItemDaily
from app.hire_campaigns.models import HireCampaign, HireCampaignBid
from app.hires.digest import campaign_digest
from app.hires.models import Hire
from app.notifications.models import Notification, NotificationKind
from app.privacy.models import DeletionRequest
from app.privacy.service import PrivacyService
from app.social.fakes import FakePlatform
from app.social.models import SocialChannel, SocialConnection
from tests.conftest_commerce import grant_plan
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import open_campaign, ready_creator, submit
from tests.test_hire_deliverables import _funded, _prove
from tests.test_hire_settle import CPM, _published
from tests.test_hires import _id, _notices, _offer_body, _system
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_supply import _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")


# ------------------------------------------------------------------ digest ---


async def _digested(tenant_id: uuid.UUID) -> list[str]:
    """The campaign each DIGEST_CAMPAIGNS notice of this workspace leads with (the newest
    one that suits it). Earlier tests leave fresh campaigns in the shared database, so a
    creator may be told about theirs: a test checks only whether it is told about its own."""
    async with system_session("test: digest notices") as db:
        rows = await db.scalars(
            sa.select(Notification).where(
                Notification.tenant_id == tenant_id,
                Notification.kind == str(NotificationKind.HIRE_UPDATE),
            )
        )
        return [
            str(row.entity_id)
            for row in rows.all()
            if row.payload["params"]["event"] == "DIGEST_CAMPAIGNS"
        ]


@pytest.mark.usefixtures("escrow_on")
async def test_the_digest_tells_creators_new_work_and_shops_waiting_bids(
    client: AsyncClient,
) -> None:
    flags = [str(FlagKey.MARKET_DIGEST_ENABLED)]
    assert (await campaign_digest())["skipped"] == "market_digest_enabled off"
    shop = await _seller(client)
    fits, answered = await ready_creator(client, "Fits"), await ready_creator(client, "Answered")
    elsewhere = await ready_creator(client, "Elsewhere")
    for who, niche in ((fits, "mens-fashion"), (answered, "mens-fashion"), (elsewhere, "kids")):
        await _system(
            sa.update(CreatorProfile)
            .where(CreatorProfile.tenant_id == _id(who))
            .values(niches=[niche])
        )
    campaign = await open_campaign(client, shop, category="mens-fashion")
    bid = await submit(client, answered, campaign)
    assert bid.status_code == 201, bid.text
    await _system(
        sa.update(HireCampaignBid)
        .where(HireCampaignBid.id == uuid.UUID(bid.json()["id"]))
        .values(created_at=utc_now() - timedelta(hours=13))
    )
    await set_flags(flags)
    try:
        report = await campaign_digest()
        again = await campaign_digest()
    finally:
        await set_flags(flags, enabled=False)
    assert report["creators"] >= 1 and report["sellers"] >= 1, report
    # The campaign is the newest, so a digest that includes it leads with it.
    assert await _digested(_id(fits)) == [campaign["id"]]
    assert campaign["id"] not in await _digested(_id(answered))  # it bid already
    assert campaign["id"] not in await _digested(_id(elsewhere))  # not its niche
    assert (await _notices(_id(shop))).count("DIGEST_BIDS") == 1  # one a day
    assert again["creators"] >= 0


# ----------------------------------------------------------------- exports ---


async def _export(client: AsyncClient, who: dict[str, Any], kind: str) -> Any:
    return await client.post("/v1/exports", json={"kind": kind}, headers=auth_header(who))


async def _rows(client: AsyncClient, who: dict[str, Any], made: Any) -> list[str]:
    assert made.status_code == 201, made.text
    body = made.json()
    got = await client.get(
        f"/v1/exports/{body['id']}/download?token={body['download_token']}",
        headers=auth_header(who),
    )
    assert got.status_code == 200, got.text
    return got.text.lstrip("﻿").strip().splitlines()


@pytest.mark.usefixtures("escrow_on")
async def test_each_side_exports_its_own_hires(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop = await _seller(client)
    creator = await ready_creator(client)
    await _prove(client, creator, hire_fakes["youtube"])
    hire = await _funded(client, shop, creator)
    hires = await _rows(client, creator, await _export(client, creator, "CREATOR_HIRES"))
    assert hires[0].startswith("record,created_at,title,shop,state")
    assert len(hires) == 2 and hire["title"] in hires[1] and "FUNDED" in hires[1]
    assert "fee_paisa" not in hires[0]  # the shop's fee is the shop's
    channels = await _rows(client, creator, await _export(client, creator, "CREATOR_CHANNELS"))
    assert any(line.startswith("CHANNEL,youtube") for line in channels)

    refused = await _export(client, shop, "HIRES")
    assert refused.status_code in (402, 403)  # a shop dataset: the plan's CSV export
    await grant_plan(str(shop["tenant_id"]), "starter")
    mine = await _rows(client, shop, await _export(client, shop, "HIRES"))
    assert "fee_paisa" in mine[0] and "most_you_get" not in mine[0]
    assert any(line.startswith("HIRE,") and creator["handle"] in line for line in mine)
    wrong = await _export(client, shop, "CREATOR_HIRES")
    assert wrong.status_code == 422


# ---------------------------------------------------------------- deletion ---


async def _delete(client: AsyncClient, who: dict[str, Any]) -> dict[str, Any]:
    asked = await client.post(
        "/v1/account/delete", json={"confirm": "DELETE"}, headers=auth_header(who)
    )
    assert asked.status_code == 200, asked.text
    async with system_session("test: run deletion") as db:
        request = await db.scalar(
            sa.select(DeletionRequest).where(DeletionRequest.tenant_id == _id(who))
        )
        assert request is not None
        return dict((await PrivacyService(db).execute(request)).steps)


@pytest.mark.usefixtures("escrow_on")
async def test_deleting_a_creator_stops_new_work_and_removes_tokens(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop = await _seller(client)
    creator, hire, _video = await _published(client, shop, hire_fakes["youtube"], terms=CPM)
    tenant = _id(creator)
    funded = await _funded(client, shop, creator)
    offered = await client.post(
        "/v1/hires", json=await _offer_body(creator), headers=auth_header(shop)
    )
    assert offered.status_code == 201, offered.text
    campaign = await open_campaign(client, await _seller(client))
    bid = await submit(client, creator, campaign)
    assert bid.status_code == 201, bid.text
    async with system_session("test: a connection, a video, signals") as db:
        db.add(
            SocialConnection(
                tenant_id=tenant,
                platform="tiktok",
                external_account_id="tt-1",
                token_enc="secret-token",
                refresh_token_enc="secret-refresh",
                scopes=["video.list"],
                status="LIVE",
            )
        )
        db.add(
            PortfolioItem(
                tenant_id=tenant,
                platform="youtube",
                content_id="x1",
                kind="VIDEO",
                url="https://youtu.be/x1",
            )
        )
        db.add(
            DiscoveryItemDaily(
                day=utc_now().date(),
                entity_type="HIRE_CREATOR",
                entity_id=tenant,
                surface="all",
                impressions=4,
                opens=1,
                saves=0,
                shares=0,
                takes=0,
                applies=0,
                hides=0,
                clicks=0,
                orders=0,
                delivered=0,
                returns=0,
                delivered_value_paisa=0,
            )
        )
    status = await client.get("/v1/account/privacy", headers=auth_header(creator))
    assert any("sign-in tokens" in line for line in status.json()["anonymised_on_deletion"])
    assert any("settlements" in line for line in status.json()["retained_after_deletion"])

    steps = await _delete(client, creator)
    assert steps["hire_hires_stopped"] == 2  # the offer and the funded hire before a draft
    assert steps["hire_bids_withdrawn"] == 1
    assert steps["hire_social_tokens_deleted"] == 1
    assert steps["hire_hire_signals_deleted"] >= 1
    async with system_session("test: after the creator's deletion") as db:
        states = {
            str(h.id): h.state
            for h in (
                await db.scalars(sa.select(Hire).where(Hire.creator_tenant_id == tenant))
            ).all()
        }
        assert states[funded["id"]] == "CANCELLED"
        assert states[offered.json()["id"]] == "DECLINED"
        assert states[hire["id"]] == "MEASURING"  # under way: settles by its own rules
        for model in (SocialConnection, SocialChannel, PortfolioItem):
            left = await db.scalar(
                sa.select(sa.func.count()).select_from(model).where(model.tenant_id == tenant)
            )
            assert left == 0, model.__tablename__
        row = await db.get(HireCampaignBid, uuid.UUID(bid.json()["id"]))
        assert row is not None and row.state == "WITHDRAWN" and row.pitch == ""
        reserve = await db.get(Hire, uuid.UUID(funded["id"]))
        assert reserve is not None and reserve.reserved_paisa == 0


@pytest.mark.usefixtures("escrow_on")
async def test_deleting_a_shop_calls_off_its_campaigns_and_unstarted_hires(
    client: AsyncClient,
) -> None:
    shop = await _seller(client)
    creator = await ready_creator(client)
    campaign = await open_campaign(client, shop)
    funded = await _funded(client, shop, creator)
    steps = await _delete(client, shop)
    assert steps["hire_campaigns_cancelled"] == 1 and steps["hire_hires_stopped"] == 1
    async with system_session("test: after the shop's deletion") as db:
        row = await db.get(HireCampaign, uuid.UUID(campaign["id"]))
        assert row is not None and row.state == "CANCELLED"
        hire = await db.get(Hire, uuid.UUID(funded["id"]))
        assert hire is not None and hire.state == "CANCELLED" and hire.refunded_paisa > 0


# ---------------------------------------------------------------- webhooks ---


def test_hire_samples_carry_identifiers_only() -> None:
    from app.hires.webhooks import TOPICS
    from app.public_api import webhooks

    assert TOPICS <= webhooks.TOPICS and len(TOPICS) == 9
    for topic in TOPICS:
        sample = webhooks.sample_event(topic)
        assert sample["type"] == topic and sample["data"]
        assert set(sample["data"]) <= {"campaign_id", "bid_id", "hire_id", "status", "reason"}
        assert "paisa" not in str(sample) and "phone" not in str(sample)


@pytest.mark.usefixtures("escrow_on")
async def test_the_shop_hears_its_hires_once_and_without_money(client: AsyncClient) -> None:
    from app.common.outbox import OutboxEvent
    from app.public_api.models import WebhookDelivery, WebhookEndpoint
    from app.worker.jobs import HANDLERS

    shop = await _seller(client)
    async with system_session("test: an endpoint") as db:
        db.add(
            WebhookEndpoint(
                tenant_id=_id(shop),
                url="https://hooks.example.com/ecomsbd",
                topics=["hire.bid.received", "hire.started", "hire.ended"],
                enabled=True,
                secret_enc="not-used-here",
            )
        )
    creator = await ready_creator(client)
    campaign = await open_campaign(client, shop)
    assert (await submit(client, creator, campaign)).status_code == 201
    funded = await _funded(client, shop, creator)

    async def run() -> None:
        async with system_session("test: hire events") as db:
            events = (
                await db.scalars(
                    sa.select(OutboxEvent).where(
                        OutboxEvent.tenant_id == _id(shop), OutboxEvent.topic.like("hire%")
                    )
                )
            ).all()
        for event in events:
            async with system_session("test: hire handler") as db:
                await HANDLERS[event.topic](db, event)

    await run()
    await run()  # at-least-once outbox: one delivery per endpoint all the same
    async with system_session("test: deliveries") as db:
        rows = (
            await db.scalars(
                sa.select(WebhookDelivery).where(WebhookDelivery.tenant_id == _id(shop))
            )
        ).all()
    kinds = sorted(r.payload["type"] for r in rows)
    assert kinds == ["hire.bid.received", "hire.started"], kinds
    started = next(r.payload for r in rows if r.payload["type"] == "hire.started")
    assert started["data"] == {"hire_id": funded["id"], "status": "FUNDED", "reason": "FUNDED"}
    assert "paisa" not in str([r.payload for r in rows])


# ---------------------------------------------------------------- runbooks ---


def test_every_v6_job_adapter_topic_and_flag_has_its_page() -> None:
    import re
    from pathlib import Path

    from app.common.feature_flags import HIRE_FLAGS
    from app.common.outbox import OutboxTopic
    from app.hires.webhooks import TOPICS

    root = Path(__file__).resolve().parents[2]
    runbooks = root / "docs" / "runbooks"
    main = (root / "backend" / "app" / "worker" / "main.py").read_text(encoding="utf-8")
    v6 = set(re.findall(r"# V6[^\n]*\n\s*cron\(\s*([a-z_]+)", main))
    assert len(v6) == 11
    for job in v6:
        page = runbooks / f"v6_{job}.md"
        assert page.exists(), job
        text = page.read_text(encoding="utf-8")
        for part in ("## Detection", "## Containment", "## Flag", "## Recovery", "## Verification"):
            assert part in text, (job, part)
    for adapter in ("youtube", "meta", "tiktok"):
        assert (runbooks / f"v6_adapter_{adapter}.md").exists(), adapter
    switches = (runbooks / "V6_KILL_SWITCHES.md").read_text(encoding="utf-8")
    for flag in HIRE_FLAGS:
        assert f"`{flag}`" in switches, flag
    topics = (runbooks / "v6_outbox_topics.md").read_text(encoding="utf-8")
    for topic in OutboxTopic:
        if str(topic).startswith("hire"):
            assert f"`{topic}`" in topics, topic
    for topic in TOPICS:
        assert f"`{topic}`" in topics, topic


# ------------------------------------------------------------ legal drafts ---


def test_the_legal_drafts_match_the_rules_in_the_code() -> None:
    import re
    from pathlib import Path

    from app.core.config import Settings
    from app.hires.terms import LICENCES

    root = Path(__file__).resolve().parents[2]
    legal = root / "docs" / "legal"
    drafts = {
        name: (legal / f"V6_{name}_DRAFT.md").read_text(encoding="utf-8")
        for name in ("SPONSORSHIP_TERMS", "UGC_LICENCES", "DISCLOSURE_GUIDE", "PRIVACY_ADDENDUM")
    }
    for name, text in drafts.items():
        assert "PENDING LEGAL REVIEW" in text, name
        assert "## English" in text and "## বাংলা" in text, name
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    terms = drafts["SPONSORSHIP_TERMS"]

    def pct(bps: int) -> str:
        return f"{bps // 100} %"

    for bps in (
        settings.hire_fee_seller_bps_free,
        settings.hire_fee_seller_bps_starter,
        settings.hire_fee_seller_bps_pro,
        settings.hire_fee_creator_bps,
        settings.hire_kill_fee_bps,
        settings.hire_cpm_holdback_bps,
        settings.hire_recheck_drop_bps,
    ):
        assert pct(bps) in terms, bps
    assert f"৳{settings.hire_direct_max_paisa // 100:,}" in terms
    assert f"{settings.hire_recheck_days} days" in terms
    assert f"within {settings.hire_review_hours} hours" in terms
    assert f"{settings.hire_live_fix_hours} hours" in terms
    assert f"more than {settings.hire_publish_late_days} days late" in terms
    # The licence table is the code's: code and multiplier.
    table = dict(re.findall(r"\| `([A-Z0-9_]+)` \| base × (\d\.\d) \|", drafts["UGC_LICENCES"]))
    assert table == {code: f"{tenths / 10:.1f}" for code, tenths in LICENCES.items()}
    # The disclosure guide says what the apps say, word for word, in both languages.
    app = (root / "apps" / "web" / "lib" / "hire-deliver.ts").read_text(encoding="utf-8")
    for platform in ("youtube", "facebook", "instagram", "tiktok", "text"):
        lines = re.findall(rf"^  'hire\.d\.disclosureSteps\.{platform}': '(.*)',$", app, re.M)
        assert len(lines) == 2, platform
        for line in lines:
            unescaped = line.replace(chr(92) + "'", "'")
            assert unescaped in drafts["DISCLOSURE_GUIDE"], platform
