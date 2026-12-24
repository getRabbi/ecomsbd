"""V6 WP-H2.2: applications, sealed bids, counters, invites (spec §2.5, H2; gate G-H2).

The isolation test is the gate's: whatever a creator asks for, no answer contains
another creator's bid, price or pitch.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.hire_campaigns.bids import bid_band
from app.hire_campaigns.brief import Brief, Requirements
from app.hire_campaigns.eligibility import REASONS, CreatorFacts, eligible, needs_funding
from app.hire_campaigns.models import HIRE_CAMPAIGN_TABLES, HireCampaignCounter
from app.realtime.topics import TABLE_TOPICS
from app.social.fakes import FakePlatform
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import _ready
from tests.test_hire_campaigns import FIXED, _post, brief
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_supply import _creator, _onboard, _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")

GOOD = CreatorFacts(
    onboarded=True,
    adult=True,
    level=2,
    niches=frozenset({"kids"}),
    districts=frozenset({"Dhaka"}),
    languages=frozenset({"bn"}),
    followers={"youtube": 12_000, "tiktok": 90_000},
    median_views={"youtube": 5_000},
)


@pytest.mark.parametrize(
    ("wants", "expected"),
    [
        ({}, []),
        ({"niches": ["kids", "beauty-skincare"], "districts": ["Dhaka"]}, []),
        ({"niches": ["mens-fashion"]}, ["NICHE"]),
        ({"districts": ["Sylhet"], "languages": ["en"]}, ["DISTRICT", "LANGUAGE"]),
        ({"min_followers": 12_000}, []),
        # The TikTok audience does not count for a YouTube brief.
        ({"min_followers": 12_001}, ["FOLLOWERS"]),
        ({"min_median_views": 5_001, "min_level": 3}, ["LEVEL", "MEDIAN_VIEWS"]),
    ],
)
def test_requirements(wants: dict[str, Any], expected: list[str]) -> None:
    assert eligible(GOOD, Requirements(**wants), {"youtube"}) == expected


def test_paid_work_needs_a_ready_adult_available_creator() -> None:
    assert eligible(CreatorFacts(available=False), Requirements(), set()) == [
        "ONBOARDING",
        "ADULT_ATTESTATION",
        "NOT_AVAILABLE",
    ]
    assert len(set(REASONS)) == len(REASONS)


def test_a_shop_that_pays_directly_needs_level_two() -> None:
    new = replace(GOOD, level=1)
    assert eligible(new, Requirements(), {"youtube"}) == []  # protected payment
    assert eligible(new, Requirements(), {"youtube"}, direct=True) == ["PROTECTED_ONLY"]
    assert eligible(GOOD, Requirements(), {"youtube"}, direct=True) == []
    assert needs_funding(Brief.model_validate(brief()))
    assert needs_funding(Brief.model_validate(brief(**FIXED)))
    assert not needs_funding(Brief.model_validate(brief(pricing_models=["FLAT", "CPA"])))


def test_bid_counts_are_banded_and_tables_mapped() -> None:
    assert [bid_band(n) for n in (0, 4, 5, 24, 50, 900)] == ["<5", "<5", "<10", "<25", "50+", "50+"]
    assert set(HIRE_CAMPAIGN_TABLES) <= set(TABLE_TOPICS)


async def ready_creator(client: AsyncClient, name: str = "Rima", level: int = 2) -> dict[str, Any]:
    """Onboarded and 18+, without a proven channel. Level 2: shops without protected
    payment may hire them."""
    creator = await _creator(client, name)
    handle = f"bid{uuid.uuid4().hex[:8]}"
    await _onboard(client, creator, handle)
    ok = await client.patch(
        "/v1/hire-settings", json={"adult_attested": True}, headers=auth_header(creator)
    )
    assert ok.status_code == 200, ok.text
    await set_level(creator, level)
    return {**creator, "handle": handle}


async def set_level(creator: dict[str, Any], level: int) -> None:
    async with system_session("test: creator level") as db:
        await db.execute(
            sa.update(CreatorProfile)
            .where(CreatorProfile.tenant_id == uuid.UUID(str(creator["tenant_id"])))
            .values(level=level)
        )


async def open_campaign(
    client: AsyncClient, shop: dict[str, Any], **changes: Any
) -> dict[str, Any]:
    made = await _post(client, shop, brief(**changes))
    live = await client.post(f"/v1/hire/campaigns/{made['id']}/publish", headers=auth_header(shop))
    assert live.status_code == 200, live.text
    return made


def bid_body(campaign: dict[str, Any], price: int = 300_000, **kw: Any) -> dict[str, Any]:
    return {
        "item_id": campaign["items"][0]["id"],
        "platform": "youtube",
        "terms": {"model": "FLAT", "price_paisa": price},
        "pitch": "I review panjabis every week for my viewers.",
        "samples": ["https://youtu.be/dQw4w9WgXcQ"],
        **kw,
    }


async def submit(
    client: AsyncClient, creator: dict[str, Any], campaign: dict[str, Any], **kw: Any
) -> Any:
    return await client.post(
        f"/v1/opportunities/{campaign['id']}/bids",
        json=bid_body(campaign, **kw),
        headers=auth_header(creator),
    )


async def test_bids_are_sealed(client: AsyncClient) -> None:
    shop = await _seller(client)
    campaign = await open_campaign(client, shop)
    first, second = await ready_creator(client, "First"), await ready_creator(client, "Second")
    secret = await submit(
        client, first, campaign, price=271_800, pitch="A very particular secret pitch"
    )
    assert secret.status_code == 201, secret.text
    theirs = await submit(client, second, campaign, price=314_100)
    assert theirs.status_code == 201

    bid_id = secret.json()["id"]
    headers = auth_header(second)
    for method, path, body in (
        ("GET", "/v1/opportunities", None),
        ("GET", f"/v1/opportunities/{campaign['id']}", None),
        ("GET", "/v1/opportunities/bids/mine", None),
        ("GET", f"/v1/hire/campaigns/{campaign['id']}/bids", None),
        ("PATCH", f"/v1/opportunities/bids/{bid_id}", {"pitch": "Let me change this one"}),
        ("POST", f"/v1/opportunities/bids/{bid_id}/withdraw", None),
        ("POST", f"/v1/opportunities/bids/{bid_id}/counter", {"accept": True}),
        ("POST", f"/v1/hire/bids/{bid_id}/shortlist", None),
    ):
        answer = await client.request(method, path, json=body, headers=headers)
        assert "secret pitch" not in answer.text and "271800" not in answer.text, path
        assert bid_id not in json.dumps(answer.json()), path
        if bid_id in path:
            assert answer.status_code in (403, 404), path
    mine = (await client.get("/v1/opportunities/bids/mine", headers=headers)).json()["items"]
    assert [b["terms"]["price_paisa"] for b in mine] == [314_100]

    table = await client.get(f"/v1/hire/campaigns/{campaign['id']}/bids", headers=auth_header(shop))
    prices = {b["creator"]["handle"]: b["funding_paisa"] for b in table.json()["items"]}
    assert prices == {first["handle"]: 271_800, second["handle"]: 314_100}
    assert all(b["prediction"] is None for b in table.json()["items"])  # no proven channel
    other = await _seller(client)
    hidden = await client.get(
        f"/v1/hire/campaigns/{campaign['id']}/bids", headers=auth_header(other)
    )
    assert hidden.status_code == 404


async def test_bid_rules(client: AsyncClient) -> None:
    shop = await _seller(client)
    campaign = await open_campaign(client, shop)
    creator = await ready_creator(client)
    tomorrow = (datetime.now(UTC) + timedelta(days=60)).date().isoformat()
    for change, field in (
        ({"platform": "tiktok"}, "platform"),
        ({"terms": None}, "terms"),
        ({"price": 1_000_001}, "terms"),
        (
            {
                "terms": {
                    "model": "FLAT_PLUS_CPM",
                    "base_paisa": 1_000,
                    "rate_per_1000_paisa": 10,
                    "cap_paisa": 5_000,
                }
            },
            "terms.model",
        ),
        ({"delivery_date": tomorrow}, "delivery_date"),
    ):
        refused = await submit(client, creator, campaign, **change)
        assert refused.status_code == 422 and refused.json()["details"]["field"] == field, change
    # CPM without a proven channel: views could never be verified (H3).
    cpm = {"model": "CPM", "rate_per_1000_paisa": 15_000, "cap_paisa": 800_000}
    unproven = await submit(client, creator, campaign, terms=cpm)
    assert unproven.json()["code"] == "HIRE_CPM_NOT_ALLOWED"

    made = await submit(client, creator, campaign, pitch="Call me on 01700000012 for a price")
    assert made.status_code == 201 and "01700000012" not in made.text
    twice = await submit(client, creator, campaign)
    assert twice.status_code == 409 and twice.json()["details"]["reason"] == "bid_exists"

    path = f"/v1/opportunities/bids/{made.json()['id']}"
    headers = auth_header(creator)
    terms = {"model": "FLAT", "price_paisa": 280_000}
    edited = await client.patch(path, json={"terms": terms}, headers=headers)
    assert edited.status_code == 200 and edited.json()["can_edit"] is False
    again = await client.patch(path, json={"terms": terms}, headers=headers)
    assert again.status_code == 409 and again.json()["details"]["reason"] == "edit_used"
    gone = await client.post(f"{path}/withdraw", headers=headers)
    assert gone.json()["state"] == "WITHDRAWN"
    assert (await client.post(f"{path}/withdraw", headers=headers)).status_code == 409


async def test_a_proven_channel_can_bid_cpm(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop = await _seller(client)
    campaign = await open_campaign(client, shop)
    creator, _, _ = await _ready(client, hire_fakes)
    await set_level(creator, 2)
    cpm = {"model": "CPM", "rate_per_1000_paisa": 15_000, "cap_paisa": 800_000}
    blocked = await submit(client, creator, campaign, terms=cpm)
    assert blocked.json()["details"]["reasons"] == ["ADULT_ATTESTATION"]
    await client.patch(
        "/v1/hire-settings", json={"adult_attested": True}, headers=auth_header(creator)
    )
    made = await submit(client, creator, campaign, terms=cpm)
    assert made.status_code == 201 and made.json()["funding_paisa"] == 800_000, made.text


async def test_fixed_price_briefs_take_applications(client: AsyncClient) -> None:
    shop = await _seller(client)
    campaign = await open_campaign(client, shop, **FIXED)
    creator = await ready_creator(client)
    priced = await submit(client, creator, campaign)
    assert priced.status_code == 422 and priced.json()["details"]["reason"] == "fixed"
    applied = await submit(client, creator, campaign, terms=None)
    assert applied.status_code == 201, applied.text
    assert (applied.json()["kind"], applied.json()["funding_paisa"]) == ("APPLICATION", 300_000)
    countered = await client.post(
        f"/v1/hire/bids/{applied.json()['id']}/counter",
        json={"terms": {"model": "FLAT", "price_paisa": 100_000}},
        headers=auth_header(shop),
    )
    assert countered.status_code == 409  # the price is the brief's, for everyone


async def test_shortlist_counter_accept_and_decline(client: AsyncClient) -> None:
    shop = await _seller(client)
    campaign = await open_campaign(client, shop)
    creator = await ready_creator(client)
    bid = (await submit(client, creator, campaign)).json()
    seller, maker = auth_header(shop), auth_header(creator)
    path, mine = f"/v1/hire/bids/{bid['id']}", f"/v1/opportunities/bids/{bid['id']}"
    assert (await client.post(f"{path}/shortlist", headers=seller)).json()["state"] == "SHORTLISTED"
    high = await client.post(
        f"{path}/counter",
        json={"terms": {"model": "FLAT", "price_paisa": 1_000_001}},
        headers=seller,
    )
    assert high.status_code == 422
    for price in (200_000, 250_000):  # the second replaces the first
        offer = await client.post(
            f"{path}/counter",
            json={"terms": {"model": "FLAT", "price_paisa": price}, "message": "Can you do this?"},
            headers=seller,
        )
        assert offer.status_code == 200 and offer.json()["state"] == "COUNTERED", offer.text
    assert offer.json()["counter"]["terms"]["price_paisa"] == 250_000
    agreed = await client.post(f"{mine}/counter", json={"accept": True}, headers=maker)
    assert agreed.json()["funding_paisa"] == 250_000 and agreed.json()["agreed_at"]
    assert (
        await client.post(f"{mine}/counter", json={"accept": True}, headers=maker)
    ).status_code == 409
    no = await client.post(f"{path}/decline", json={"reason": "Budget moved"}, headers=seller)
    assert (no.json()["state"], no.json()["decline_reason"]) == ("DECLINED", "Budget moved")


async def test_an_expired_counter_cannot_be_accepted(client: AsyncClient) -> None:
    shop = await _seller(client)
    campaign = await open_campaign(client, shop)
    creator = await ready_creator(client)
    bid = (await submit(client, creator, campaign)).json()
    await client.post(
        f"/v1/hire/bids/{bid['id']}/counter",
        json={"terms": {"model": "FLAT", "price_paisa": 200_000}},
        headers=auth_header(shop),
    )
    async with system_session("test: let the counter run out") as db:
        await db.execute(
            sa.update(HireCampaignCounter)
            .where(HireCampaignCounter.bid_id == uuid.UUID(bid["id"]))
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    late = await client.post(
        f"/v1/opportunities/bids/{bid['id']}/counter",
        json={"accept": True},
        headers=auth_header(creator),
    )
    assert late.status_code == 409 and late.json()["details"]["state"] == "counter_expired"


@pytest.mark.usefixtures("escrow_on")
async def test_open_bids_are_capped_by_level(client: AsyncClient) -> None:
    creator = await ready_creator(client, level=1)
    campaigns = [await open_campaign(client, await _seller(client)) for _ in range(6)]
    for campaign in campaigns[:5]:
        assert (await submit(client, creator, campaign)).status_code == 201
    over = await submit(client, creator, campaigns[5])
    assert over.status_code == 409 and over.json()["details"] == {"reason": "bid_cap", "cap": 5}
    await set_level(creator, 2)
    assert (await submit(client, creator, campaigns[5])).status_code == 201


async def test_a_new_creator_hears_before_bidding_that_the_shop_cannot_hire_them(
    client: AsyncClient,
) -> None:
    """Without protected payment a hire needs level 2 (§2.10.8). They used to bid, wait,
    and only the shop saw the refusal, when it accepted."""
    shop, creator = await _seller(client), await ready_creator(client, level=1)
    studio, shop_h = auth_header(creator), auth_header(shop)
    campaign = await open_campaign(client, shop)
    feed = (await client.get("/v1/opportunities", headers=studio)).json()["items"]
    assert [i["reasons"] for i in feed if i["id"] == campaign["id"]] == [["PROTECTED_ONLY"]]
    page = (await client.get(f"/v1/opportunities/{campaign['id']}", headers=studio)).json()
    assert page["reasons"] == ["PROTECTED_ONLY"]
    refused = await submit(client, creator, campaign)
    assert refused.json()["code"] == "MARKET_NOT_ELIGIBLE", refused.text
    assert refused.json()["details"]["reasons"] == ["PROTECTED_ONLY"]
    asked = await client.post(
        f"/v1/hire/campaigns/{campaign['id']}/invites",
        json={"handles": [creator["handle"]]},
        headers=shop_h,
    )
    assert asked.json()["skipped"] == [{"handle": creator["handle"], "reason": "creator_level"}]

    # Commission only costs the shop nothing, so it is open to everyone; a price is not.
    both = await open_campaign(client, shop, pricing_models=["FLAT", "CPA"])
    page = (await client.get(f"/v1/opportunities/{both['id']}", headers=studio)).json()
    assert page["reasons"] == []
    priced = await submit(client, creator, both)
    assert priced.json()["details"]["reasons"] == ["PROTECTED_ONLY"], priced.text

    await set_level(creator, 2)
    assert (await submit(client, creator, campaign)).status_code == 201


async def test_invites_open_a_private_brief_and_report_skips(client: AsyncClient) -> None:
    shop = await _seller(client)
    campaign = await open_campaign(client, shop, visibility="INVITE_ONLY")
    creator, stranger = await ready_creator(client), await ready_creator(client, "Stranger")
    minor = await _creator(client, "No attestation")
    handle = f"min{uuid.uuid4().hex[:8]}"
    await _onboard(client, minor, handle)
    hidden = await submit(client, creator, campaign)
    assert hidden.status_code == 404
    body = {"handles": [creator["handle"], handle, "nobody-at-all"], "note": "We like your style"}
    path = f"/v1/hire/campaigns/{campaign['id']}/invites"
    sent = (await client.post(path, json=body, headers=auth_header(shop))).json()
    assert [i["handle"] for i in sent["sent"]] == [creator["handle"]]
    assert {i["reason"] for i in sent["skipped"]} == {"not_ready", "not_found"}
    again = (await client.post(path, json=body, headers=auth_header(shop))).json()
    assert again["sent"] == [] and again["skipped"][0]["reason"] == "already_invited"

    feed = (await client.get("/v1/opportunities", headers=auth_header(creator))).json()["items"]
    assert feed[0]["id"] == campaign["id"] and feed[0]["invited"] is True
    assert feed[0]["bids"] == "<5"
    assert (await submit(client, creator, campaign)).status_code == 201
    unseen = (await client.get("/v1/opportunities", headers=auth_header(stranger))).json()["items"]
    assert campaign["id"] not in [c["id"] for c in unseen]


async def test_a_seller_cannot_bid_on_their_own_brief(client: AsyncClient) -> None:
    """M16: the same person owns both workspaces."""
    creator = await ready_creator(client)
    shop = await _seller(client)
    from app.tenants.models import TenantUser
    from app.tenants.roles import TenantRole

    async with system_session("test: one owner, two workspaces") as db:
        owner = await db.scalar(
            sa.select(TenantUser.user_id).where(
                TenantUser.tenant_id == uuid.UUID(str(creator["tenant_id"]))
            )
        )
        db.add(
            TenantUser(
                tenant_id=uuid.UUID(str(shop["tenant_id"])), user_id=owner, role=TenantRole.OWNER
            )
        )
    campaign = await open_campaign(client, shop)
    own = await submit(client, creator, campaign)
    assert own.status_code == 409 and own.json()["code"] == "MARKET_SELF_DEAL", own.text
