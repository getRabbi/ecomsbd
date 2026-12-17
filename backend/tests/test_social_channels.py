"""V6 WP-H1.1: creators add channels and prove ownership (ADR 0010).

With the fake YouTube adapter: add by channel or video link → PENDING (L0) with a
code; the code in the channel or a video description → VERIFIED (L1); a channel
proven by another creator is refused; a shop or a third workspace gets nothing;
flags off refuse; realtime mapping.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from httpx import AsyncClient

from app.realtime.topics import TABLE_TOPICS, RealtimeTopic
from app.social.fakes import FakePlatform
from app.social.models import SOCIAL_TABLES
from tests.hire_support import HIRE_GLOBAL, hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_market_supply import _creator, _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")

CHAN = "UC" + "b" * 22
VID = "abcdefghijk"


def _ids() -> tuple[str, str]:
    """Fresh ids per test: the session shares one database."""
    tail = uuid.uuid4().hex
    return "UC" + tail[:22], tail[:11]


def _youtube(fakes: dict[str, FakePlatform], description: str = "") -> FakePlatform:
    global CHAN, VID
    CHAN, VID = _ids()
    yt = fakes["youtube"]
    yt.add_channel(
        CHAN,
        title="Rima Styles",
        handle="@rimastyles",
        followers=12000,
        video_count=80,
        view_count=990_000,
        description=description,
    )
    yt.add_video(VID, CHAN, views=5000, description="")
    return yt


async def _add(client: AsyncClient, creator: dict[str, Any], url: str) -> Any:
    return await client.post(
        "/v1/social/channels",
        json={"platform": "youtube", "url": url},
        headers=auth_header(creator),
    )


def test_every_social_table_is_mapped_for_realtime() -> None:
    for table in SOCIAL_TABLES:
        assert TABLE_TOPICS[table] == RealtimeTopic.HIRE


async def test_add_and_verify_through_the_channel_description(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = _youtube(hire_fakes)
    creator = await _creator(client)
    added = await _add(client, creator, f"https://youtu.be/{VID}")
    assert added.status_code == 201, added.text
    row = added.json()
    assert (row["status"], row["verified_level"], row["channel_id"]) == ("PENDING", "L0", CHAN)
    assert row["followers"] == 12000 and row["ownership_code"].startswith("ECOMSBD-")
    assert row["ownership_how_to"]["bn"]

    again = await _add(client, creator, f"https://www.youtube.com/channel/{CHAN}")
    assert again.json()["id"] == row["id"]  # one row per channel

    path = f"/v1/social/channels/{row['id']}/verify-ownership"
    refused = await client.post(path, json={}, headers=auth_header(creator))
    assert refused.status_code == 409 and refused.json()["code"] == "SOCIAL_OWNERSHIP_UNPROVEN"

    yt.add_channel(
        CHAN, title="Rima Styles", followers=12500, description=f"Business: {row['ownership_code']}"
    )
    ok = await client.post(path, json={}, headers=auth_header(creator))
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert (body["status"], body["verified_level"], body["ownership_method"]) == (
        "VERIFIED",
        "L1",
        "CHANNEL_DESCRIPTION",
    )
    assert body["ownership_code"] is None and body["followers"] == 12500

    listed = await client.get("/v1/social/channels", headers=auth_header(creator))
    assert [c["id"] for c in listed.json()["items"]] == [row["id"]]


async def test_verify_through_a_video_of_the_channel_only(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = _youtube(hire_fakes)
    creator = await _creator(client)
    row = (await _add(client, creator, f"https://www.youtube.com/channel/{CHAN}")).json()
    other = "UC" + "c" * 22
    yt.add_channel(other, title="Someone else")
    yt.add_video("zzzzzzzzzzz", other, description=row["ownership_code"])
    path = f"/v1/social/channels/{row['id']}/verify-ownership"
    wrong = await client.post(
        path, json={"video_url": "https://youtu.be/zzzzzzzzzzz"}, headers=auth_header(creator)
    )
    assert wrong.status_code == 409  # the code sits on another channel's video
    yt.videos[VID].description = f"sponsor code {row['ownership_code']}"
    ok = await client.post(
        path, json={"video_url": f"https://youtu.be/{VID}"}, headers=auth_header(creator)
    )
    assert ok.status_code == 200 and ok.json()["ownership_method"] == "VIDEO_DESCRIPTION"


async def test_a_channel_proven_elsewhere_is_refused_and_rows_are_private(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = _youtube(hire_fakes)
    first = await _creator(client, "First")
    row = (await _add(client, first, f"https://youtu.be/{VID}")).json()
    yt.add_channel(CHAN, description=row["ownership_code"])
    assert (
        await client.post(
            f"/v1/social/channels/{row['id']}/verify-ownership", json={}, headers=auth_header(first)
        )
    ).status_code == 200

    second = await _creator(client, "Second")
    copy = (await _add(client, second, f"https://youtu.be/{VID}")).json()
    assert copy["id"] != row["id"]
    yt.add_channel(CHAN, description=copy["ownership_code"])
    claimed = await client.post(
        f"/v1/social/channels/{copy['id']}/verify-ownership", json={}, headers=auth_header(second)
    )
    assert claimed.status_code == 409 and claimed.json()["code"] == "SOCIAL_CHANNEL_CLAIMED"

    # A third workspace cannot see or touch another creator's row.
    assert (
        await client.post(
            f"/v1/social/channels/{row['id']}/verify-ownership",
            json={},
            headers=auth_header(second),
        )
    ).status_code == 404
    assert (
        await client.delete(f"/v1/social/channels/{row['id']}", headers=auth_header(second))
    ).status_code == 404
    # A shop has no social routes.
    shop = await _seller(client)
    assert (await client.get("/v1/social/channels", headers=auth_header(shop))).status_code in (
        403,
        404,
    )

    removed = await client.delete(f"/v1/social/channels/{row['id']}", headers=auth_header(first))
    assert removed.status_code == 204
    listed = await client.get("/v1/social/channels", headers=auth_header(first))
    assert listed.json()["items"] == []


async def test_links_and_platform_errors(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    _youtube(hire_fakes)
    creator = await _creator(client)
    bad = await _add(client, creator, "https://vimeo.com/12345")
    assert bad.status_code == 422 and bad.json()["code"] == "SOCIAL_URL_UNSUPPORTED"
    missing = await _add(client, creator, "https://youtu.be/missingvid1")
    assert missing.status_code == 422 and missing.json()["details"]["reason"] == "not_found"
    platforms = await client.get("/v1/social/platforms", headers=auth_header(creator))
    by_code = {p["code"]: p for p in platforms.json()["items"]}
    assert by_code["youtube"]["available"] is True and by_code["youtube"]["verified_views"]
    assert by_code["tiktok"]["verified_views"] is False


async def test_flags_off_refuse(client: AsyncClient, hire_fakes: dict[str, FakePlatform]) -> None:
    _youtube(hire_fakes)
    creator = await _creator(client)
    await set_flags(["social_youtube_enabled"], enabled=False)
    off = await _add(client, creator, f"https://youtu.be/{VID}")
    assert off.status_code == 503 and off.json()["details"]["reason"] == "FLAG_OFF"
    # Not open yet is not an outage: nobody is told to try again.
    assert off.json()["retryable"] is False and "not open" in off.json()["message_en"]
    await set_flags(["hire_enabled"], enabled=False)
    # WP "Two personas": a creator connects channels before approval (``hire_enabled``).
    hire_off = await client.get("/v1/social/channels", headers=auth_header(creator))
    assert hire_off.status_code == 200, hire_off.text
    await set_flags(HIRE_GLOBAL)
