"""Marketplace V2, Today cards (D8): who sees what, what holds a card, limits, reports, staff,
the 48-hour cleanup, the switch, and the privacy of a closed workspace."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.cache import get_cache
from app.common.feature_flags import FeatureFlag, FlagKey, FlagScope
from app.common.object_storage import ObjectStorage
from app.core.clock import utc_now
from app.core.config import Settings
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.market import today
from app.market.listings import image_size
from app.market.today import market_today_cleanup
from app.market.today_models import MarketTodayCard, MarketTodayReport
from app.tenants.models import NetworkStatus, Tenant
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401  (fixture)
from tests.test_admin import admin_client, admin_header  # noqa: F401  (fixture)
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import _project as _project_creator
from tests.test_market_deals import _live, _ready, _take
from tests.test_market_supply import _project, _seller, market_flags  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("market_flags", "today_on")
URL = "/v1/market/today"


def png(width: int = 1080, height: int = 1920) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + width.to_bytes(4) + height.to_bytes(4)


@pytest.fixture
def bucket(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    files: dict[str, bytes] = {}

    async def put(_self: Any, key: str, content: bytes, content_type: str = "") -> None:
        files[key] = content

    async def delete(_self: Any, key: str) -> None:
        if files.get(key) == b"stuck":
            raise RuntimeError("R2 object operation failed")
        files.pop(key, None)

    async def link(_self: Any, key: str, **_: Any) -> str:
        return f"https://img.example.test/{key}"

    monkeypatch.setattr(Settings, "r2_configured", property(lambda _self: True))
    monkeypatch.setattr(ObjectStorage, "put", put)
    monkeypatch.setattr(ObjectStorage, "delete", delete)
    monkeypatch.setattr(ObjectStorage, "presigned_get_url", link)
    return files


@pytest_asyncio.fixture
async def today_on(bucket: dict[str, bytes]) -> AsyncIterator[None]:
    await set_flags([str(FlagKey.MARKET_TODAY_ENABLED)])
    await _fresh_pools()
    yield
    async with system_session("test cleanup: today cards") as db:
        await db.execute(sa.delete(MarketTodayReport))
        await db.execute(sa.delete(MarketTodayCard))
    await set_flags([str(FlagKey.MARKET_TODAY_ENABLED)], enabled=False)
    await _fresh_pools()


async def _fresh_pools() -> None:
    for side in ("SELLER", "CREATOR"):
        for kind in ("test", "real"):
            await get_cache().delete(f"market:today:{side}:{kind}")


async def _set(tenant: Any, **values: Any) -> None:
    async with system_session("test: a workspace") as db:
        await db.execute(
            sa.update(Tenant).where(Tenant.id == uuid.UUID(str(tenant))).values(**values)
        )


async def _shop(client: AsyncClient, *, test: bool = False) -> dict[str, Any]:
    shop = await _seller(client)
    await _set(shop["tenant_id"], network_status=str(NetworkStatus.APPROVED), is_test=test)
    return shop


async def _creator(client: AsyncClient, *, test: bool = False) -> dict[str, Any]:
    creator = await _ready(client)
    await _set(creator["tenant_id"], network_status=str(NetworkStatus.APPROVED), is_test=test)
    await _project_creator(creator)
    return creator


async def _post(client: AsyncClient, who: dict[str, Any], image: bytes = b"", **form: Any) -> Any:
    return await client.post(
        URL,
        files={"image": ("a.png", image or png(), "image/png")},
        data={"line": "Fresh today", **{k: str(v) for k, v in form.items()}},
        headers=auth_header(who),
    )


async def _read(client: AsyncClient, who: dict[str, Any]) -> dict[str, Any]:
    answer = await client.get(URL, headers=auth_header(who))
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _ids(client: AsyncClient, who: dict[str, Any]) -> list[str]:
    return [c["id"] for c in (await _read(client, who))["cards"] if c["source"] == "POST"]


async def _change(card_id: str, **values: Any) -> None:
    async with system_session("test: a card") as db:
        await db.execute(
            sa.update(MarketTodayCard)
            .where(MarketTodayCard.id == uuid.UUID(card_id))
            .values(**values)
        )


async def _row(card_id: str) -> MarketTodayCard | None:
    async with system_session("test: a card") as db:
        return await db.get(MarketTodayCard, uuid.UUID(card_id))


def test_the_photo_size_is_read_from_the_header() -> None:
    assert image_size(png(1080, 1920)) == (1080, 1920)
    frame = b"\xff\xc0\x00\x11\x08" + (1350).to_bytes(2) + (1080).to_bytes(2) + bytes(10)
    exif = b"\xff\xe1" + (10).to_bytes(2) + bytes(8)
    assert image_size(b"\xff\xd8" + exif + frame) == (1080, 1350)
    little = (1079).to_bytes(3, "little") + (1919).to_bytes(3, "little")
    assert image_size(b"RIFF\x00\x00\x00\x00WEBPVP8X" + bytes(8) + little) == (1080, 1920)
    assert image_size(b"\xff\xd8\xff\xe1\x00") is None and image_size(b"hello") is None


@pytest.mark.parametrize(
    ("words", "claim"),
    [
        ("18 sold today", True),
        ("Sold 40 this week", True),
        ("১৮টা বিক্রি হয়েছে", True),
        ("25 orders delivered", True),
        ("Price 500, ready stock", False),
        ("3 new colours", False),
        ("Delivery in 2 days", False),
    ],
)
def test_only_the_system_says_what_sold(words: str, claim: bool) -> None:
    assert (today._SALES_CLAIM.search(words) is not None) is claim


async def test_a_card_reaches_the_other_side_and_only_its_own_kind_of_workspace(
    client: AsyncClient, bucket: dict[str, bytes]
) -> None:
    shop, creator = await _shop(client), await _creator(client)
    other_shop, test_creator = await _shop(client), await _creator(client, test=True)
    listing = await _live(client, shop)
    await _project(listing["id"])

    posted = await _post(client, shop, kind="NEW_PRODUCT", listing_id=listing["id"])
    assert posted.status_code == 201, posted.text
    card = posted.json()
    assert card["mine"] is True and card["state"] == "LIVE"
    assert list(bucket) == [card["image_url"].removeprefix("https://img.example.test/")]
    assert next(iter(bucket)).startswith(f"market/{shop['tenant_id']}/today/")

    seen = next(c for c in (await _read(client, creator))["cards"] if c["id"] == card["id"])
    assert seen["mine"] is False and seen["state"] is None and seen["line"] == "Fresh today"
    assert seen["by"]["side"] == "SELLER" and seen["by"]["name"] == "Noor Fashion"
    assert seen["attachment"]["slug"] == listing["slug"]
    assert seen["attachment"]["per_delivered_paisa"] is not None
    # Not to the same side, and not between test and real workspaces.
    assert await _ids(client, shop) == [card["id"]]
    assert await _ids(client, other_shop) == [] and await _ids(client, test_creator) == []
    refused = await client.post(
        f"{URL}/{card['id']}/report", json={"reason": "FAKE"}, headers=auth_header(test_creator)
    )
    assert refused.status_code == 404
    stolen = await client.post(f"{URL}/{card['id']}/end", headers=auth_header(other_shop))
    assert stolen.status_code == 404

    test_shop = await _shop(client, test=True)
    hidden = (await _post(client, test_shop, kind="OFFER")).json()
    assert hidden["id"] in await _ids(client, test_creator)
    assert hidden["id"] not in await _ids(client, creator)

    # A workspace that is no longer verified, and a creator whose profile is hidden.
    await _set(shop["tenant_id"], network_status=str(NetworkStatus.DECLINED))
    assert card["id"] not in await _ids(client, creator)


async def test_what_a_card_may_say_and_carry(client: AsyncClient, bucket: dict[str, bytes]) -> None:
    shop, creator = await _shop(client), await _creator(client)
    listing = await _live(client, await _shop(client))

    async def reason(who: dict[str, Any], image: bytes = b"", **form: Any) -> str:
        answer = await _post(client, who, image, **form)
        assert answer.status_code == 422, answer.text
        return str(answer.json()["details"].get("reason"))

    assert await reason(shop, kind="FREE_TODAY") == "unknown"
    assert await reason(shop, kind="OFFER", line="   ") == "required"
    assert await reason(shop, kind="OFFER", line="a" * 61) == "length"
    assert await reason(shop, kind="OFFER", text="a" * 141) == "length"
    assert await reason(shop, kind="OFFER", listing_id=listing["id"]) == "not_yours"
    assert await reason(creator, kind="OFFER", listing_id=listing["id"]) == "not_yours"
    assert await reason(creator, kind="OFFER", package_id=uuid.uuid4()) == "not_yours"
    assert await reason(shop, b"GIF89a....", kind="OFFER") == "type"
    assert await reason(shop, png(1081, 1920), kind="OFFER") == "dimensions"
    assert bucket == {}

    await _set(shop["tenant_id"], network_status=str(NetworkStatus.REQUESTED))
    unverified = await _post(client, shop, kind="OFFER")
    assert unverified.status_code == 403 and (await _read(client, shop))["can_post"] is False


async def test_words_that_need_a_look_wait_for_staff(
    client: AsyncClient,
    admin_client: Settings,  # noqa: F811
) -> None:
    shop, creator = await _shop(client), await _creator(client)
    masked = (await _post(client, shop, kind="OFFER", line="Call 01711223344 now")).json()
    assert masked["state"] == "HELD" and "01711223344" not in masked["line"]
    row = await _row(masked["id"])
    assert row is not None and "01711223344" not in row.line and row.hold_reason == "WORDS"
    claim = (await _post(client, shop, kind="OFFER", line="Nice", text="18 sold today")).json()
    assert claim["state"] == "HELD"
    assert await _ids(client, creator) == [] and len(await _ids(client, shop)) == 2

    queue = await client.get("/v1/admin/market/today", headers=admin_header())
    assert queue.status_code == 200, queue.text
    waiting = {c["id"]: c for c in queue.json()["items"]}
    assert waiting[masked["id"]]["hold_reason"] == "WORDS"
    home = await client.get("/v1/admin/home", headers=admin_header())
    assert "today_cards" in home.text

    # Never shown yet, so its day starts when staff keep it.
    await _change(claim["id"], expires_at=utc_now() + timedelta(minutes=5))
    kept = await client.post(
        f"/v1/admin/market/today/{claim['id']}/decide",
        json={"decision": "KEEP", "reason": "true enough for now"},
        headers=admin_header(),
    )
    assert kept.status_code == 200 and kept.json()["state"] == "LIVE"
    row = await _row(claim["id"])
    assert row is not None and row.expires_at > utc_now() + timedelta(hours=23)
    assert await _ids(client, creator) == [claim["id"]]
    gone = await client.post(
        f"/v1/admin/market/today/{masked['id']}/decide",
        json={"decision": "REMOVE", "reason": "contact details"},
        headers=admin_header(),
    )
    assert gone.json()["state"] == "REMOVED"
    mine = {c["id"]: c["state"] for c in (await _read(client, shop))["cards"]}
    assert mine[masked["id"]] == "REMOVED"


async def test_three_at_once_for_24_hours(client: AsyncClient) -> None:
    shop, creator = await _shop(client), await _creator(client)
    cards = [(await _post(client, shop, kind="OFFER")).json()["id"] for _ in range(3)]
    fourth = await _post(client, shop, kind="OFFER")
    assert fourth.status_code == 409 and fourth.json()["code"] == "MARKET_TODAY_LIMIT"
    ended = await client.post(f"{URL}/{cards[0]}/end", headers=auth_header(shop))
    assert ended.status_code == 204
    assert (await _post(client, shop, kind="OFFER")).status_code == 201
    row = await _row(cards[1])
    assert row is not None
    assert timedelta(hours=23) < row.expires_at - utc_now() <= timedelta(hours=24)
    await _change(cards[1], expires_at=utc_now() - timedelta(seconds=1))
    assert cards[1] not in await _ids(client, shop) + await _ids(client, creator)
    assert (await _post(client, shop, kind="OFFER")).status_code == 201


async def test_a_report_hides_it_for_me_and_three_for_everybody(
    client: AsyncClient,
    admin_client: Settings,  # noqa: F811
) -> None:
    shop = await _shop(client)
    people = [await _creator(client) for _ in range(4)]
    card = (await _post(client, shop, kind="NEED_CREATORS")).json()["id"]

    async def report(who: dict[str, Any], reason: str = "FAKE") -> int:
        answer = await client.post(
            f"{URL}/{card}/report", json={"reason": reason}, headers=auth_header(who)
        )
        return answer.status_code

    assert await report(people[0], "WRONG_DEAL") == 422
    assert await report(people[0]) == 204 and await report(people[0]) == 204
    assert await _ids(client, people[0]) == [] and await _ids(client, people[1]) == [card]
    assert await report(people[1]) == 204
    assert await _ids(client, people[3]) == [card]
    assert await report(people[2], "ABUSE") == 204
    assert await _ids(client, people[3]) == []
    row = await _row(card)
    assert row is not None and (row.report_count, row.state, row.hold_reason) == (
        3,
        "HELD",
        "REPORTS",
    )
    # The shop is told it waits, never who reported or why.
    own = (await _read(client, shop))["cards"][0]
    assert own["state"] == "HELD" and "report" not in str(own).lower()

    queue = (await client.get("/v1/admin/market/today", headers=admin_header())).json()
    item = next(c for c in queue["items"] if c["id"] == card)
    assert item["report_reasons"] == {"FAKE": 2, "ABUSE": 1}
    kept = await client.post(
        f"/v1/admin/market/today/{card}/decide",
        json={"decision": "KEEP", "reason": "nothing wrong here"},
        headers=admin_header(),
    )
    assert kept.status_code == 200
    # Staff decided: one more report hides it for that person only.
    assert await _ids(client, people[3]) == [card] and await _ids(client, people[0]) == []
    assert await report(people[3]) == 204
    row = await _row(card)
    assert row is not None and row.state == "LIVE"


async def test_the_night_deletes_two_days_after_the_end(
    client: AsyncClient, bucket: dict[str, bytes]
) -> None:
    shop, creator = await _shop(client), await _creator(client)
    old, reported, stuck = [
        (await _post(client, shop, kind="OFFER")).json()["id"] for _ in range(3)
    ]
    assert (
        await client.post(
            f"{URL}/{reported}/report", json={"reason": "FAKE"}, headers=auth_header(creator)
        )
    ).status_code == 204
    keys = {i: (await _row(i)).image_key for i in (old, reported, stuck)}  # type: ignore[union-attr]
    bucket[keys[stuck]] = b"stuck"
    for card in (old, reported, stuck):
        await _change(card, expires_at=utc_now() - timedelta(hours=47))
    assert await market_today_cleanup() == {"deleted": 0}
    for card in (old, reported, stuck):
        await _change(card, expires_at=utc_now() - timedelta(hours=49))
    assert await market_today_cleanup() == {"deleted": 1}
    assert await _row(old) is None and keys[old] not in bucket
    # Undecided: staff still have to look. A photo that would not go: again tomorrow.
    assert await _row(reported) is not None and await _row(stuck) is not None
    await _change(reported, decided_at=utc_now())
    bucket[keys[stuck]] = b"free"
    assert await market_today_cleanup() == {"deleted": 2} and bucket == {}
    async with system_session("test: reports") as db:
        assert not (await db.scalars(sa.select(MarketTodayReport))).all()


async def test_the_switch_closes_the_cards_and_nothing_else(client: AsyncClient) -> None:
    shop = await _shop(client)
    card = (await _post(client, shop, kind="OFFER")).json()["id"]
    await set_flags([str(FlagKey.MARKET_TODAY_ENABLED)], enabled=False)
    body = await _read(client, shop)
    assert (body["enabled"], body["can_post"], body["cards"]) == (False, False, [])
    assert body["matches"]["next_at"] and isinstance(body["sold"], list)
    for path, sent in ((f"/{card}/end", None), (f"/{card}/report", {"reason": "FAKE"})):
        off = await client.post(URL + path, json=sent, headers=auth_header(shop))
        assert off.status_code == 403 and off.json()["code"] == "FEATURE_DISABLED"
    off = await _post(client, shop, kind="OFFER")
    assert off.status_code == 403 and off.json()["code"] == "FEATURE_DISABLED"


async def test_the_switch_can_be_on_for_single_workspaces(client: AsyncClient) -> None:
    key = str(FlagKey.MARKET_TODAY_ENABLED)
    shop, creator = await _shop(client, test=True), await _creator(client, test=True)
    others = [await _shop(client), await _shop(client, test=True)]
    await set_flags([key], enabled=False)
    async with system_session("test: the switch for two workspaces") as db:
        for who in (shop, creator):
            own = uuid.UUID(str(who["tenant_id"]))
            db.add(FeatureFlag(key=key, scope=FlagScope.TENANT, tenant_id=own, enabled=True))
    card = await _post(client, shop, kind="OFFER")
    assert card.status_code == 201, card.text
    seen = await _read(client, creator)
    assert seen["enabled"] and card.json()["id"] in [c["id"] for c in seen["cards"]]
    for other in others:
        body = await _read(client, other)
        assert (body["enabled"], body["can_post"], body["cards"]) == (False, False, [])
        off = await _post(client, other, kind="OFFER")
        assert off.status_code == 403 and off.json()["code"] == "FEATURE_DISABLED"


async def test_a_closed_workspace_takes_its_cards_and_photos_along(
    client: AsyncClient, bucket: dict[str, bytes], settings: Any
) -> None:
    from app.privacy.market import close_marketplace

    shop, creator = await _shop(client), await _creator(client)
    mine = (await _post(client, shop, kind="OFFER")).json()["id"]
    theirs = (await _post(client, creator, kind="NEW_WORK")).json()["id"]
    for who, card in ((creator, mine), (shop, theirs)):
        await client.post(f"{URL}/{card}/report", json={"reason": "FAKE"}, headers=auth_header(who))
    async with system_session("test: close the shop") as db:
        steps = await close_marketplace(db, settings, uuid.UUID(str(shop["tenant_id"])))
        await db.commit()
    assert steps["today_cards_deleted"] == 1
    assert await _row(mine) is None and await _row(theirs) is not None
    assert all(not key.startswith(f"market/{shop['tenant_id']}/") for key in bucket)
    async with system_session("test: reports") as db:
        assert not (await db.scalars(sa.select(MarketTodayReport))).all()


async def test_automatic_cards_and_videos_that_sold(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """From five deliveries in seven days on, as a band; never the shop or the count."""
    from app.discovery import seller_feed

    shop, creator, viewer = await _shop(client), await _creator(client), await _shop(client)
    listing = await _live(client, shop)
    contract = (await _take(client, creator, listing)).json()
    post = await client.post(
        f"/v1/market/contracts/{contract['id']}/posts",
        json={"platform": "FACEBOOK_PAGE", "url": "facebook.com/rimastyles/posts/1"},
        headers=auth_header(creator),
    )
    assert post.status_code == 201, post.text
    delivered = 4

    async def times(_db: Any, contracts: Any, _since: Any) -> dict[Any, list[Any]]:
        mine = uuid.UUID(contract["id"])
        soon = utc_now() + timedelta(hours=1)
        return {c: [soon] * delivered for c in contracts if c == mine}

    monkeypatch.setattr(seller_feed, "_delivered_times", times)
    # Creators of the other tests are news too: room for them and for this one.
    monkeypatch.setattr(today, "MAX_CARDS", 1_000)
    async with system_session("test: an old, busy creator with a photo") as db:
        await db.execute(
            sa.update(CreatorProfile)
            .where(CreatorProfile.tenant_id == uuid.UUID(str(creator["tenant_id"])))
            .values(avatar_key="market/x/face.jpg", open_since=None, availability_status="PAUSED")
        )
    await _set(creator["tenant_id"], network_decided_at=utc_now() - timedelta(days=30))
    await _project_creator(creator)

    async def about() -> tuple[list[Any], list[Any]]:
        await _fresh_pools()
        body = await _read(client, viewer)
        me = str(creator["tenant_id"])
        return (
            [c for c in body["cards"] if c["by"]["id"] == me],
            [s for s in body["sold"] if s["creator"]["id"] == me],
        )

    assert await about() == ([], [])
    delivered = 18
    [card], [sold] = await about()
    assert card["kind"] == "SOLD" and card["source"] == "AUTO" and card["line"] is None
    assert card["params"]["band"] == sold["band"] and "18" not in str(
        (card["params"], sold["band"])
    )
    assert set(sold) == {"creator", "platform", "band", "days", "posted_at", "rate_from_paisa"}
    assert "Noor" not in str((card, sold)) and card["image_url"].endswith("face.jpg")

    # Available since an hour, and approved yesterday: one card, the stronger news.
    delivered = 0
    await _set(creator["tenant_id"], network_decided_at=utc_now() - timedelta(days=1))
    assert [c["kind"] for c in (await about())[0]] == ["NEW_CREATOR"]
    async with system_session("test: available") as db:
        await db.execute(
            sa.update(CreatorProfile)
            .where(CreatorProfile.tenant_id == uuid.UUID(str(creator["tenant_id"])))
            .values(availability_status="OPEN", open_since=utc_now() - timedelta(hours=1))
        )
    assert [c["kind"] for c in (await about())[0]] == ["AVAILABLE"]
    # A posted card replaces the automatic one, and a creator never sees its own side.
    assert (await _post(client, creator, kind="NEW_WORK")).status_code == 201
    assert [c["source"] for c in (await about())[0]] == ["POST"]
    body = await _read(client, creator)
    assert body["sold"] == [] and all(
        c["mine"] or c["by"]["side"] == "SELLER" for c in body["cards"]
    )


async def test_a_package_card_shows_the_published_price(
    client: AsyncClient, hire_fakes: Any
) -> None:
    from tests.test_creator_explore import _hireable

    creator, _handle = await _hireable(client, hire_fakes)
    shop = await _shop(client)
    package = (await client.get("/v1/rate-card", headers=auth_header(creator))).json()["packages"][
        0
    ]
    posted = await _post(client, creator, kind="FREE_TODAY", package_id=package["id"])
    assert posted.status_code == 201, posted.text
    card = next(c for c in (await _read(client, shop))["cards"] if c["id"] == posted.json()["id"])
    assert card["attachment"]["type"] == "PACKAGE"
    assert card["attachment"]["price_paisa"] == 300_000 and card["by"]["hire_open"] is True
