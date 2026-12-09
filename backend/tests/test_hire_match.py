"""V6 WP-H5.4: Opportunities, recommended creators and Explore on the V5 discovery
ports (spec §4.4), and the hiring simulator with its gate (§8)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.core.config import Settings
from app.creator_profiles.explore import _diverse, _value, similar
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.discovery.embeddings import creator_text
from app.discovery.hire import sim
from app.discovery.hire.match import FIT, WHY, opportunities, recommended, score_opening
from app.discovery.models import DiscoveryEmbedding, EmbeddingEntity
from app.discovery.scoring import Viewer
from app.discovery.vectors import fallback_sketch, pack_f16
from app.hire_campaigns.bids import Opening
from app.hire_campaigns.models import HireCampaign, HireCampaignItem
from app.social.fakes import FakePlatform
from tests.conftest_commerce import grant_plan
from tests.hire_support import hire_fakes_fixture  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import FLAT, _project, _ready
from tests.test_creator_explore import _row, _stat
from tests.test_hire_bids import open_campaign, ready_creator, submit
from tests.test_hire_campaigns import _post
from tests.test_hire_prices import drop_cells, set_cell
from tests.test_hire_swarm import PRICE, swarm
from tests.test_hire_value import _hires, _model, _uid
from tests.test_market_supply import _seller, market_flags  # noqa: F401

# --------------------------------------------------------------- simulator ---


def test_the_value_score_buys_more_than_price_or_followers() -> None:
    results = sim.run(sim.HireSimConfig.ci())
    assert sim.gate_problems(results) == []
    value = results["VALUE"].delivered
    assert value >= 1.10 * results["PRICE"].delivered
    assert value >= 1.10 * results["FOLLOWERS"].delivered
    # The truth is the ceiling: a ranker above it would be reading hidden data.
    assert value < results["ORACLE"].delivered
    assert sim.run(sim.HireSimConfig.ci()) == results  # one seed, one answer


def test_the_gate_holds_for_other_seeds_and_can_fail() -> None:
    for seed in (1, 2, 3):
        config = sim.HireSimConfig(seed=seed, creators=250, briefs=200)
        assert sim.gate_problems(sim.run(config)) == [], seed
    results = sim.run(sim.HireSimConfig.ci())
    poor = {**results, "VALUE": results["RANDOM"]}
    assert len(sim.gate_problems(poor)) >= 1


# ----------------------------------------------------------- opportunities ---

NOW = datetime(2026, 12, 9, 6, 0, tzinfo=UTC)


def _opening(**changes: Any) -> Opening:
    bids = changes.pop("bids", 0)
    campaign = SimpleNamespace(
        **{
            "id": uuid.uuid4(),
            "tenant_id": uuid.uuid4(),
            "category": "kids",
            "pricing_mode": "BIDDING",
            "brief": {},
            "budget_paisa": 1_000_000,
            "per_creator_max_paisa": 500_000,
            "slots": None,
            "slots_filled": 0,
            "published_at": NOW - timedelta(days=10),
            "created_at": NOW,
            **changes,
        }
    )
    return Opening(campaign, None, [], bids, False, False)  # type: ignore[arg-type]


def _score(opening: Opening, **kw: Any) -> float:
    viewer = Viewer(id="me", niches=("kids",), interest=fallback_sketch("kids"))
    values: dict[str, Any] = {"fair": 300_000, "seller_lb": None, "hired": 0, "decided": 0}
    return score_opening(viewer, opening, now=NOW, **{**values, **kw}).score


def test_what_moves_a_brief_up_and_down() -> None:
    base = _score(_opening())
    assert _score(_opening(category="gadgets-accessories")) < base  # not their niche
    assert _score(_opening(), hired=9, decided=10) > base  # a shop that hires
    assert _score(_opening(), hired=0, decided=40) < base
    assert _score(_opening(), seller_lb=0.95) > _score(_opening(), seller_lb=0.2)
    assert _score(_opening(published_at=NOW)) > base  # fresh
    # Two places, ten bids a place wanted five: crowded briefs give way.
    assert _score(_opening(bids=10)) == pytest.approx(base / 2)
    # Earnings: the fair price up to the brief's maximum, or the brief's own price.
    assert _score(_opening(), fair=900_000) == pytest.approx(base * 5 / 3)
    fixed = {"fixed_terms": {"model": "FLAT", "price_paisa": 600_000}}
    assert _score(_opening(brief=fixed)) == pytest.approx(base * 2)
    # A swarm hires whoever joins.
    joined = _opening(brief=fixed, pricing_mode="SWARM", slots=2)
    assert _score(joined) == pytest.approx(base * 2 * 4)


async def _set(creator: dict[str, Any], **values: Any) -> None:
    async with system_session("test: the creator's profile") as db:
        await db.execute(
            sa.update(CreatorProfile)
            .where(CreatorProfile.tenant_id == _uid(creator))
            .values(**values)
        )


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_the_feed_ranks_for_the_creator(client: AsyncClient, settings: Settings) -> None:
    creator = await ready_creator(client, "Feed")
    await _set(creator, niches=["kids"])
    await _model(creator, 10_000)
    # Thirty market prices at ৳150 per 1,000 views (spec §4.2: no seed table).
    await drop_cells(("youtube", "DEDICATED_VIDEO"))
    await set_cell("youtube", "DEDICATED_VIDEO", 30, 10_000, 15_000, 22_000)
    shops = {}
    for name, changes in {
        "other": {"category": "gadgets-accessories"},
        "fit": {"category": "kids"},
        "answered": {"category": "kids"},
        "closed": {"category": "kids", "requirements": {"min_level": 4}},
        "invited": {"category": "gadgets-accessories", "visibility": "INVITE_ONLY"},
    }.items():
        shop = await _seller(client)
        shops[name] = (shop, await open_campaign(client, shop, **changes))
    shop, private = shops["invited"]
    await client.post(
        f"/v1/hire/campaigns/{private['id']}/invites",
        json={"handles": [creator["handle"]]},
        headers=auth_header(shop),
    )
    made = await submit(client, creator, shops["answered"][1])
    assert made.status_code == 201, made.text

    got = await client.get("/v1/opportunities", headers=auth_header(creator))
    assert got.status_code == 200, got.text
    first = got.json()["items"][0]
    assert first["id"] == private["id"] and first["invited"] is True
    assert set(first["fit"]) <= set(FIT)
    # The exact number of bids and the seller's budget stay out (H2, §2.5).
    assert "budget_paisa" not in first["brief"] and first["bids"] == "<5"

    async with system_session("test: the whole feed") as db:
        rows = await opportunities(db, settings, _uid(creator), limit=500)
        again = await opportunities(db, settings, _uid(creator), limit=500)
    order = [str(o.campaign.id) for o, _fit in rows]
    assert order == [str(o.campaign.id) for o, _fit in again]  # the same all day
    ids = {name: campaign["id"] for name, (_shop, campaign) in shops.items()}
    place = {name: order.index(ident) for name, ident in ids.items()}
    assert place["invited"] < place["fit"] < place["answered"] < place["closed"]
    assert place["other"] < place["answered"]
    fits = {str(o.campaign.id): fit for o, fit in rows}
    # 10,000 typical views at the market's CPM is about ৳1,500; the brief pays up to ৳10,000.
    assert fits[ids["fit"]] == ["NICHE", "GOOD_PAY", "NEW"]
    assert fits[ids["other"]] == ["GOOD_PAY", "NEW"]
    closed = next(o for o, _f in rows if str(o.campaign.id) == ids["closed"])
    assert closed.reasons == ["LEVEL"]
    # Without 30 market prices there is no fair price, so no "good pay" either.
    await drop_cells(("youtube", "DEDICATED_VIDEO"))
    async with system_session("test: the feed without a cell") as db:
        thin = await opportunities(db, settings, _uid(creator), limit=500)
    assert {str(o.campaign.id): fit for o, fit in thin}[ids["fit"]] == ["NICHE", "NEW"]


# ---------------------------------------------------- recommended creators ---


async def _hireable(
    client: AsyncClient,
    fakes: dict[str, FakePlatform],
    district: str,
    *,
    price: int | None = None,
    adult: bool = True,
) -> dict[str, Any]:
    creator, handle, _tail = await _ready(client, fakes)
    headers = auth_header(creator)
    if adult:
        await client.patch("/v1/hire-settings", json={"adult_attested": True}, headers=headers)
    if price is not None:
        package = {
            **FLAT,
            "format": "DEDICATED_VIDEO",
            "platform": "youtube",
            "terms": {"model": "FLAT", "price_paisa": price},
        }
        card = await client.put(
            "/v1/rate-card", json={"published": True, "packages": [package]}, headers=headers
        )
        assert card.status_code == 200, card.text
    await _set(creator, audience_districts=[district])
    await _project(creator)
    return {**creator, "handle": handle}


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_recommended_creators_and_invite_top(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform], settings: Settings
) -> None:
    here = f"T{uuid.uuid4().hex[:10]}"  # only this test's creators meet the brief
    shop, worked_with = await _seller(client), await _seller(client)
    strong = await _hireable(client, hire_fakes, here, price=300_000)
    weak = await _hireable(client, hire_fakes, here, price=600_000)
    unpriced = await _hireable(client, hire_fakes, here)
    unproven = await _hireable(client, hire_fakes, here)
    dear = await _hireable(client, hire_fakes, here, price=5_000_000)
    minor = await _hireable(client, hire_fakes, here, adult=False)
    bidder = await _hireable(client, hire_fakes, here)
    elsewhere = await _hireable(client, hire_fakes, "Sylhet")
    for creator, views in ((strong, 60_000), (weak, 20_000), (unpriced, 20_000), (dear, 60_000)):
        await _model(creator, views)
    await _hires(worked_with, strong, ["ok"] * 20)

    campaign = await open_campaign(client, shop, requirements={"districts": [here]})
    assert (await submit(client, bidder, campaign)).status_code == 201
    path, headers = f"/v1/hire/campaigns/{campaign['id']}", auth_header(shop)
    # No benchmark cell with 30 data points: no fair price is invented (spec §4.2).
    await drop_cells(("youtube", "DEDICATED_VIDEO"))
    thin = await client.get(f"{path}/recommended-creators", headers=headers)
    assert thin.status_code == 200, thin.text
    unknown = {p["handle"]: p for p in thin.json()["items"]}[unpriced["handle"]]
    assert unknown["price_paisa"] is None and unknown["value"] is None
    # Thirty market prices at ৳150 per 1,000 views: the fair price answers.
    await set_cell("youtube", "DEDICATED_VIDEO", 30, 10_000, 15_000, 22_000)
    got = await client.get(f"{path}/recommended-creators", headers=headers)
    assert got.status_code == 200, got.text
    people = {p["handle"]: p for p in got.json()["items"]}
    wanted = {strong["handle"], weak["handle"], unpriced["handle"], unproven["handle"]}
    assert set(people) == wanted  # not: too dear, under 18, already bidding, another district
    assert {dear["handle"], minor["handle"], elsewhere["handle"]} & set(people) == set()
    assert got.json()["items"][0]["handle"] == strong["handle"] and got.json()["can_invite"]
    best = people[strong["handle"]]
    assert (best["price_paisa"], best["price_source"]) == (300_000, "RATE_CARD")
    assert {"DISTRICT", "VERIFIED", "RELIABLE"} <= set(best["why"]) <= set(WHY)
    assert best["value"]["badges"] == [] and best["prediction"]["median"] == 60_000
    fair = people[unpriced["handle"]]
    # 20,000 typical views × the market's ৳150 per 1,000.
    assert (fair["price_paisa"], fair["price_source"]) == (300_000, "FAIR")
    bare = people[unproven["handle"]]
    assert bare["value"] is None and bare["price_paisa"] is None and "NEW_CREATOR" in bare["why"]
    for creator in (strong, weak, unpriced, unproven):
        assert str(creator["tenant_id"]) not in got.text

    # Inviting the top is a STARTER feature (V5) and goes through the ordinary invite.
    locked = await client.post(f"{path}/invite-top", json={"count": 2}, headers=headers)
    assert locked.status_code == 402, locked.text
    await grant_plan(str(shop["tenant_id"]), "starter")
    sent = await client.post(f"{path}/invite-top", json={"count": 2}, headers=headers)
    assert sent.status_code == 200, sent.text
    invited = {i["handle"] for i in sent.json()["sent"]}
    assert len(invited) == 2 and strong["handle"] in invited
    left = await client.get(f"{path}/recommended-creators", headers=headers)
    assert {p["handle"] for p in left.json()["items"]} == wanted - invited
    rest = await client.post(f"{path}/invite-top", json={}, headers=headers)
    assert {i["handle"] for i in rest.json()["sent"]} == wanted - invited
    assert (
        await client.post(f"{path}/invite-top", json={"count": 11}, headers=headers)
    ).status_code == 422

    capped = settings.model_copy(update={"market_auto_invites_per_listing_daily": 4})
    async with system_session("test: the daily cap of a brief") as db:
        from app.core.errors import ConflictError
        from app.discovery.hire.match import invite_top

        row = await db.get(HireCampaign, uuid.UUID(campaign["id"]))
        assert row is not None
        with pytest.raises(ConflictError) as stopped:
            await invite_top(db, capped, row, [], count=1)
        assert stopped.value.details == {"reason": "auto_invite_cap", "limit": 4}

    # Other people's business: a creator and another shop.
    for who, status in ((strong, 403), (worked_with, 404)):
        shut = await client.get(f"{path}/recommended-creators", headers=auth_header(who))
        assert shut.status_code == status
        post = await client.post(f"{path}/invite-top", json={}, headers=auth_header(who))
        assert post.status_code == status
    await client.post(f"{path}/close", headers=headers)
    over = await client.post(f"{path}/invite-top", json={}, headers=headers)
    assert over.status_code == 409
    await drop_cells(("youtube", "DEDICATED_VIDEO"))  # the nightly job's rows, not ours


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_a_swarm_team_is_who_to_invite(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform], settings: Settings
) -> None:
    here = f"T{uuid.uuid4().hex[:10]}"
    shop = await _seller(client)
    big = await _hireable(client, hire_fakes, here)
    small = await _hireable(client, hire_fakes, here)
    third = await _hireable(client, hire_fakes, here)
    for creator, views in ((big, 50_000), (small, 5_000), (third, 20_000)):
        await _model(creator, views)
    made = await _post(
        client,
        shop,
        swarm(
            2,
            requirements={"districts": [here]},
            items=[{"format": "DEDICATED_VIDEO", "platforms": ["youtube"]}],
        ),
    )
    path, headers = f"/v1/hire/campaigns/{made['id']}", auth_header(shop)
    got = await client.get(f"{path}/team-suggestion", headers=headers)
    assert got.status_code == 200, got.text
    team = got.json()
    price = PRICE
    assert team["source"] == "CREATORS" and team["budget_paisa"] == 2 * price
    # Two slots at one price: the two with the most expected views.
    assert {m["handle"] for m in team["members"]} == {big["handle"], third["handle"]}
    assert all(m["bid_id"] is None and m["funding_paisa"] == price for m in team["members"])
    one = await client.get(f"{path}/team-suggestion", params={"budget": price}, headers=headers)
    assert [m["handle"] for m in one.json()["members"]] == [big["handle"]]
    async with system_session("test: the brief's price") as db:
        row = await db.get(HireCampaign, uuid.UUID(made["id"]))
        items = await db.scalars(
            sa.select(HireCampaignItem).where(HireCampaignItem.campaign_id == row.id)  # type: ignore[union-attr]
        )
        people = await recommended(db, settings, row, items.all())  # type: ignore[arg-type]
    assert {p.price_source for p in people} == {"BRIEF"}


# ----------------------------------------------------------------- explore ---


def test_explore_best_value_is_conservative_and_the_top_is_mixed() -> None:
    steady = _row(handle="steady", p25={"youtube": 9_000})
    lucky = _row(handle="lucky", stats=[_stat(median_views=10_000)], p25={"youtube": 3_000})
    unknown = _row(handle="unknown", stats=[_stat(median_views=6_000)])
    assert _value(steady, None) > _value(unknown, None) > _value(lucky, None)
    assert _value(steady, "tiktok") == -1.0  # no views there
    same = [_row(handle=f"same{i}", score=3.0 - i / 100) for i in range(4)]
    other = _row(handle="other", niches=["kids"], score=2.9)
    for row in (*same, other):
        row.sketch = fallback_sketch(row.niches[0])
    ordered = [r.handle for r in _diverse([*same, other])]
    assert ordered[:2] == ["same0", "other"] and len(ordered) == 5
    profile = SimpleNamespace(niches=["kids"], bio_bn=None, bio_en="Hi")
    text = creator_text(profile, [], ["Toy review", "Baby food"])
    assert "Baby food · Toy review" in text
    assert creator_text(profile, []) in text


@pytest.mark.usefixtures("market_flags", "hire_fakes")
async def test_similar_creators_follow_what_they_film(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    here = f"T{uuid.uuid4().hex[:10]}"
    me = await _hireable(client, hire_fakes, here)
    twin = await _hireable(client, hire_fakes, here)
    far = await _hireable(client, hire_fakes, here)
    mine = fallback_sketch(here)
    for creator, niche, sketch in (
        (me, "kids", mine),
        (twin, "gadgets-accessories", mine),  # another niche, the same videos
        (far, "gadgets-accessories", fallback_sketch("something else")),
    ):
        await _set(creator, niches=[niche])
        await _project(creator)
        async with system_session("test: a creator's sketch") as db:
            await db.execute(
                sa.delete(DiscoveryEmbedding).where(
                    DiscoveryEmbedding.entity_id == str(creator["tenant_id"])
                )
            )
            db.add(
                DiscoveryEmbedding(
                    entity_type=str(EmbeddingEntity.CREATOR_PROFILE),
                    entity_id=str(creator["tenant_id"]),
                    model="test",
                    dim=len(sketch),
                    sketch=pack_f16(sketch),
                    sketch_version=1,
                )
            )
    async with system_session("test: similar creators") as db:
        near = [r.handle for r in await similar(db, me["handle"], limit=2_000)]
    assert twin["handle"] in near and far["handle"] not in near and me["handle"] not in near
