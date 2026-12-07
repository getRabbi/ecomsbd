"""V6 WP-H1.3: portfolio, rate card, media kit, public channel profile (spec §3.1).

Verified views only in medians, each number with its source label; CPM packages
only with a proven channel; the nightly sync on the fake adapter; nothing private
in any public answer, at any depth; unpublished choices stay private; the flag
hides the whole channel profile at once.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient

from app.creator_profiles.jobs import portfolio_sync, sync_channel
from app.creator_profiles.models import PROFILE_TABLES
from app.creator_profiles.stats import Reading, engagement_bps, median, median_views
from app.db.session import system_session
from app.market.projections import sync_creator
from app.realtime.topics import TABLE_TOPICS
from app.social.fakes import FakePlatform
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_market_supply import _creator, _onboard, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")
NOW = datetime(2026, 12, 7, tzinfo=UTC)


def _reading(views: int | None, level: str = "L1", days: int = 0, likes: int = 10) -> Reading:
    return Reading(views, likes, 0, level, NOW - timedelta(days=days))


def test_median_uses_the_last_ten_verified_videos() -> None:
    assert median([]) is None and median([1, 2, 3, 10]) == 2
    old = [_reading(1_000_000, days=100 + n) for n in range(5)]
    recent = [_reading(1000 * (n + 1), days=n) for n in range(10)]
    assert median_views([*old, *recent]) == 5500
    # Two verified videos say nothing; creator-reported ones never count.
    assert median_views([_reading(10), _reading(20)]) is None
    assert median_views([_reading(10), _reading(20), _reading(9_000, "L0")]) is None
    assert engagement_bps([_reading(1000, likes=50)] * 3) == 500
    assert engagement_bps([_reading(0)] * 3) is None


def test_every_profile_table_is_mapped_for_realtime() -> None:
    assert all(table in TABLE_TOPICS for table in PROFILE_TABLES)


async def _ready(
    client: AsyncClient, fakes: dict[str, FakePlatform], *, videos: int = 4
) -> tuple[dict[str, Any], str, str]:
    """An onboarded creator with a proven YouTube channel."""
    tail = uuid.uuid4().hex
    channel = "UC" + tail[:22]
    handle = f"ch{tail[:8]}"
    creator = await _creator(client)
    await _onboard(client, creator, handle)
    yt = fakes["youtube"]
    yt.add_channel(channel, title="Rima Styles", handle=f"@{handle}", followers=12000)
    for n in range(videos):
        yt.add_video(
            f"{tail[:9]}{n:02d}",
            channel,
            views=1000 * (n + 1),
            likes=50,
            title=f"Video {n}",
            published_at=datetime.now(UTC) - timedelta(days=n),
        )
    headers = auth_header(creator)
    added = await client.post(
        "/v1/social/channels",
        json={"platform": "youtube", "url": f"https://www.youtube.com/channel/{channel}"},
        headers=headers,
    )
    assert added.status_code == 201, added.text
    row = added.json()
    yt.add_channel(
        channel,
        title="Rima Styles",
        handle=f"@{handle}",
        followers=12000,
        description=row["ownership_code"],
    )
    ok = await client.post(
        f"/v1/social/channels/{row['id']}/verify-ownership", json={}, headers=headers
    )
    assert ok.status_code == 200, ok.text
    return {**creator, "channel_row": row["id"], "channel": channel}, handle, tail


async def _project(creator: dict[str, Any]) -> None:
    async with system_session("test: project the creator") as db:
        await sync_creator(db, uuid.UUID(str(creator["tenant_id"])))


def _cpm(**kw: Any) -> dict[str, Any]:
    return {
        "format": "MIDROLL_SEGMENT",
        "platform": "youtube",
        "terms": {"model": "CPM", "rate_per_1000_paisa": 15_000, "cap_paisa": 800_000},
        "delivery_days": 10,
        **kw,
    }


FLAT = {
    "format": "SHORT_VIDEO",
    "platform": "youtube",
    "title": "One Short",
    "terms": {"model": "FLAT", "price_paisa": 300_000},
    "delivery_days": 7,
    "extras": {"rush_days": 3, "rush_paisa": 50_000},
}


async def test_rate_card_is_checked_and_keeps_package_ids(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    plain = await _creator(client, "No channel yet")
    refused = await client.put(
        "/v1/rate-card", json={"packages": [_cpm()]}, headers=auth_header(plain)
    )
    assert refused.status_code == 422 and refused.json()["code"] == "HIRE_CPM_NOT_ALLOWED"

    creator, _, _ = await _ready(client, hire_fakes)
    headers = auth_header(creator)
    empty = await client.put("/v1/rate-card", json={"published": True}, headers=headers)
    assert empty.status_code == 422
    for bad in (
        {**FLAT, "format": "NOPE"},
        {**FLAT, "platform": "whatsapp"},
        {**FLAT, "terms": {"model": "FLAT", "price_paisa": 0}},
        {**FLAT, "terms": {"model": "CPC", "rate_per_click_paisa": 5, "cap_paisa": 50}},
        _cpm(format="OVERLAY_CORNER", platform="facebook_profile"),
        _cpm(format="SHORT_VIDEO", platform="tiktok"),  # no verified views there yet
    ):
        response = await client.put("/v1/rate-card", json={"packages": [bad]}, headers=headers)
        assert response.status_code == 422, bad

    saved = await client.put(
        "/v1/rate-card", json={"published": True, "packages": [FLAT, _cpm()]}, headers=headers
    )
    assert saved.status_code == 200, saved.text
    first = saved.json()["packages"][0]
    assert first["extras"] == {"rush_days": 3, "rush_paisa": 50_000}
    kept = await client.put(
        "/v1/rate-card",
        json={"published": True, "packages": [{**FLAT, "id": first["id"], "title": "New name"}]},
        headers=headers,
    )
    assert [(p["id"], p["title"]) for p in kept.json()["packages"]] == [(first["id"], "New name")]
    await set_flags(["hire_cpm_enabled"], enabled=False)
    off = await client.put("/v1/rate-card", json={"packages": [_cpm()]}, headers=headers)
    assert off.json()["code"] == "HIRE_CPM_NOT_ALLOWED"


async def test_sync_fills_the_portfolio_and_the_public_page(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator, handle, tail = await _ready(client, hire_fakes)
    headers = auth_header(creator)
    assert await sync_channel(uuid.UUID(creator["channel_row"])) == 4
    assert await sync_channel(uuid.UUID(creator["channel_row"])) == 4  # upsert, no duplicates
    items = (await client.get("/v1/portfolio", headers=headers)).json()["items"]
    assert len(items) == 4 and {i["source_level"] for i in items} == {"L1"}

    hidden = next(i for i in items if i["views"] == 4000)
    featured = next(i for i in items if i["views"] == 1000)
    await client.patch(f"/v1/portfolio/{hidden['id']}", json={"hidden": True}, headers=headers)
    await client.patch(f"/v1/portfolio/{featured['id']}", json={"featured": True}, headers=headers)
    await client.put("/v1/rate-card", json={"published": True, "packages": [FLAT]}, headers=headers)
    await _project(creator)

    page = await client.get(f"/v1/public/creators/{handle}")
    assert page.status_code == 200, page.text
    channel = page.json()["channel"]
    youtube = next(s for s in channel["stats"] if s["platform"] == "youtube")
    assert (youtube["followers"], youtube["source"], youtube["median_views"]) == (12000, "L1", 2000)
    declared = next(s for s in channel["stats"] if s["platform"] == "facebook_page")
    assert (declared["source"], declared["median_views"]) == ("L0", None)
    assert channel["rate_from_paisa"] == 300_000
    assert [v["views"] for v in channel["videos"]] == [1000]
    videos = (await client.get(f"/v1/public/creators/{handle}/videos")).json()["items"]
    assert 4000 not in [v["views"] for v in videos] and len(videos) == 3
    web = await client.get(f"/v1/public/market/creators/{handle}/videos")  # the web's base
    assert web.json()["items"] == videos
    me = (await client.get("/v1/me", headers=headers)).json()
    assert me["hire_available"] is True

    # A removed video leaves the public page at the next sync; its row stays.
    hire_fakes["youtube"].videos[f"{tail[:9]}01"].available = False
    await client.post(
        "/v1/portfolio",
        json={"platform": "youtube", "url": f"https://youtu.be/{tail[:9]}02"},
        headers=headers,
    )
    report = await portfolio_sync()
    assert report["channels"] >= 1
    await _project(creator)
    after = (await client.get(f"/v1/public/creators/{handle}/videos")).json()["items"]
    assert f"{tail[:9]}01" not in [v["content_id"] for v in after]
    mine = (await client.get("/v1/portfolio", headers=headers)).json()["items"]
    gone = next(i for i in mine if i["content_id"] == f"{tail[:9]}01")
    assert gone["available"] is False and gone["views"] == 2000  # the last reading is kept


async def test_only_the_creators_own_videos_can_be_added(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator, _, _ = await _ready(client, hire_fakes)
    other = uuid.uuid4().hex
    hire_fakes["youtube"].add_channel("UC" + other[:22], title="Someone else")
    hire_fakes["youtube"].add_video(other[:11], "UC" + other[:22], views=9_000_000)
    stolen = await client.post(
        "/v1/portfolio",
        json={"platform": "youtube", "url": f"https://youtu.be/{other[:11]}"},
        headers=auth_header(creator),
    )
    assert stolen.status_code == 409 and stolen.json()["code"] == "SOCIAL_OWNERSHIP_UNPROVEN"


def _keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, inner in value.items():
            yield str(key)
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


async def test_media_kit_is_private_until_published_and_nothing_private_leaks(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator, handle, _ = await _ready(client, hire_fakes)
    headers = auth_header(creator)
    await sync_channel(uuid.UUID(creator["channel_row"]))
    kit = {"brands": ["Secret Brand"], "style_tags": ["Bangla voiceover"], "headline_en": "Fashion"}
    assert (await client.put("/v1/media-kit", json=kit, headers=headers)).status_code == 200
    await _project(creator)
    assert (await client.get(f"/v1/public/creators/{handle}/media-kit")).status_code == 404

    await client.put("/v1/media-kit", json={**kit, "published": True}, headers=headers)
    await client.put("/v1/rate-card", json={"published": True, "packages": [FLAT]}, headers=headers)
    await _project(creator)
    shown = await client.get(f"/v1/public/creators/{handle}/media-kit")
    assert shown.status_code == 200
    assert shown.json()["about"]["style_tags"] == ["Bangla voiceover"]
    assert "Secret Brand" not in shown.text  # brands are opt-in
    await client.put(
        "/v1/media-kit", json={**kit, "published": True, "show_brands": True}, headers=headers
    )
    await _project(creator)
    assert "Secret Brand" in (await client.get(f"/v1/public/creators/{handle}/media-kit")).text

    # §1.5 item 10, at every depth of every V6 public answer.
    forbidden = (
        "cost",
        "margin",
        "phone",
        "address",
        "customer",
        "payout",
        "account",
        "tenant",
        "token",
        "ownership",
        "connection",
        "attested",
        "user_id",
    )
    for path in ("", "/videos", "/media-kit"):
        answer = (await client.get(f"/v1/public/creators/{handle}{path}")).json()
        for key in _keys(answer):
            assert not any(word in key for word in forbidden), (path, key)
        assert str(creator["tenant_id"]) not in json.dumps(answer)
        assert "ECOMSBD-" not in json.dumps(answer)


async def test_the_flag_hides_the_channel_profile_at_once(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator, handle, _ = await _ready(client, hire_fakes)
    await _project(creator)
    assert (await client.get(f"/v1/public/creators/{handle}")).json()["channel"] is not None
    await set_flags(["hire_enabled"], enabled=False)
    page = await client.get(f"/v1/public/creators/{handle}")
    assert page.status_code == 200 and page.json()["channel"] is None  # the V5 storefront stays
    assert (await client.get(f"/v1/public/creators/{handle}/videos")).status_code == 404


async def test_hire_settings(client: AsyncClient) -> None:
    creator = await _creator(client)
    headers = auth_header(creator)
    start = (await client.get("/v1/hire-settings", headers=headers)).json()
    assert (start["max_active_hires"], start["availability_status"]) == (3, "OPEN")
    assert start["adult_attested_at"] is None
    busy = await client.patch(
        "/v1/hire-settings", json={"availability_status": "BUSY"}, headers=headers
    )
    assert busy.status_code == 422  # until when?
    ok = await client.patch(
        "/v1/hire-settings",
        json={
            "max_active_hires": 5,
            "adult_attested": True,
            "availability_status": "BUSY",
            "available_from": "2027-01-10T00:00:00Z",
        },
        headers=headers,
    )
    assert ok.status_code == 200 and ok.json()["adult_attested_at"] is not None
    undo = await client.patch("/v1/hire-settings", json={"adult_attested": False}, headers=headers)
    assert undo.status_code == 422
    other = await _creator(client, "Other")
    mine = (await client.get("/v1/hire-settings", headers=auth_header(other))).json()
    assert mine["max_active_hires"] == 3  # one creator's settings are their own
