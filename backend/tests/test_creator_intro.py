"""A creator's intro video: the file check, who may add and see it, reports, staff, the rule
that a decision cannot be walked around, the switch, and a closed account."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.feature_flags import FlagKey
from app.common.object_storage import ObjectStorage
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.errors import ValidationError
from app.creator_profiles.intro import HIDE_AT, MAX_INTRO_BYTES
from app.creator_profiles.models import CreatorIntroReport, CreatorIntroVideo
from app.db.session import system_session
from app.market.video import mp4_seconds
from app.tenants.models import NetworkStatus, Tenant, TenantRole
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401  (fixture)
from tests.test_admin import admin_client, admin_header  # noqa: F401  (fixture)
from tests.test_auth_flow import auth_header
from tests.test_listing_video import Bucket, box, bucket, mp4  # noqa: F401  (fixture)
from tests.test_market_deals import _ready
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)
from tests.test_team import _member_session

pytestmark = pytest.mark.usefixtures("market_flags", "intro_on")
URL = "/v1/market/creator/profile/intro"
FILES = "https://bucket.example.test/"
WHY = "Checked by the team"


@pytest_asyncio.fixture
async def intro_on(bucket: Bucket) -> AsyncIterator[None]:  # noqa: F811
    await set_flags([str(FlagKey.CREATOR_INTRO_ENABLED)])
    yield
    await set_flags([str(FlagKey.CREATOR_INTRO_ENABLED)], enabled=False)


# ------------------------------------------------------------------ helpers ---


async def _set(tenant: Any, **values: Any) -> None:
    async with system_session("test: a workspace") as db:
        await db.execute(
            sa.update(Tenant).where(Tenant.id == uuid.UUID(str(tenant))).values(**values)
        )


async def _saved(who: dict[str, Any]) -> None:
    """What the dispatcher does after a change of this creator is committed."""
    from app.market.jobs import on_public_profile_changed

    async with system_session("test: profile events") as db:
        events = await db.scalars(
            sa.select(OutboxEvent)
            .where(
                OutboxEvent.topic == str(OutboxTopic.MARKET_PUBLIC_PROFILE_CHANGED),
                OutboxEvent.tenant_id == uuid.UUID(str(who["tenant_id"])),
            )
            .order_by(OutboxEvent.created_at)
        )
        for event in events.all():
            await on_public_profile_changed(db, event)
            await db.delete(event)


async def _creator(client: AsyncClient, *, test: bool = False, approved: bool = True) -> Any:
    creator = await _ready(client)
    status = NetworkStatus.APPROVED if approved else NetworkStatus.REQUESTED
    await _set(creator["tenant_id"], network_status=str(status), is_test=test)
    await _saved(creator)
    return creator


async def _shop(client: AsyncClient, *, test: bool = False) -> dict[str, Any]:
    shop = await _seller(client)
    await _set(shop["tenant_id"], network_status=str(NetworkStatus.APPROVED), is_test=test)
    return shop


async def _upload(client: AsyncClient, store: Bucket, who: dict[str, Any], content: bytes) -> Any:
    headers = auth_header(who)
    link = await client.post(
        URL, json={"size": len(content), "content_type": "video/mp4"}, headers=headers
    )
    assert link.status_code == 200, link.text
    start = link.json()
    store.files[start["url"].removeprefix(FILES)] = content
    done = await client.post(
        f"{URL}/confirm", json={"upload_id": start["upload_id"]}, headers=headers
    )
    if done.status_code == 200:
        await _saved(who)
    return done


async def _add(client: AsyncClient, store: Bucket, who: dict[str, Any], seconds: float = 30) -> str:
    """A new video; returns its state."""
    done = await _upload(client, store, who, mp4(seconds))
    assert done.status_code == 200, done.text
    return str(done.json()["intro"]["state"])


async def _own(client: AsyncClient, who: dict[str, Any]) -> Any:
    answer = await client.get("/v1/market/creator/profile", headers=auth_header(who))
    assert answer.status_code == 200, answer.text
    return answer.json()["intro"]


async def _seen(client: AsyncClient, shop: dict[str, Any], creator: dict[str, Any]) -> Any:
    answer = await client.get(
        f"/v1/network/creators/{creator['handle']}", headers=auth_header(shop)
    )
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert "intro" not in (body["channel"] or {}) and "intro" not in body["profile"]
    return body["intro"]


async def _public(client: AsyncClient, creator: dict[str, Any]) -> Any:
    answer = await client.get(f"/v1/public/market/creators/{creator['handle']}")
    assert answer.status_code == 200, answer.text
    return answer.json()["intro"]


async def _report(
    client: AsyncClient, shop: dict[str, Any], creator: dict[str, Any], reason: str = "FAKE"
) -> int:
    answer = await client.post(
        f"/v1/network/creators/{creator['handle']}/intro/report",
        json={"reason": reason},
        headers=auth_header(shop),
    )
    await _saved(creator)
    return answer.status_code


async def _row(creator: dict[str, Any]) -> CreatorIntroVideo | None:
    async with system_session("test: the row") as db:
        row: CreatorIntroVideo | None = await db.scalar(
            sa.select(CreatorIntroVideo).where(
                CreatorIntroVideo.tenant_id == uuid.UUID(str(creator["tenant_id"]))
            )
        )
        return row


async def _decide(client: AsyncClient, creator: dict[str, Any], decision: str) -> Any:
    row = await _row(creator)
    assert row is not None
    answer = await client.post(
        f"/v1/admin/market/intros/{row.id}/decide",
        json={"decision": decision, "reason": WHY},
        headers=admin_header(),
    )
    await _saved(creator)
    return answer


async def _queue(client: AsyncClient, creator: dict[str, Any]) -> dict[str, Any]:
    """Where this creator is in the staff answer."""
    answer = await client.get("/v1/admin/market/intros", headers=admin_header())
    assert answer.status_code == 200, answer.text
    body, me = answer.json(), str(creator["tenant_id"])
    return {
        key: [row for row in body[key] if row["tenant_id"] == me]
        for key in ("items", "decided", "recent")
    }


# ----------------------------------------------------------------- the file ---


async def _check(content: bytes, **limits: Any) -> str | float:
    async def read(start: int, length: int) -> bytes:
        return content[start : start + length]

    try:
        return await mp4_seconds(read, len(content), **limits)
    except ValidationError as refused:
        return str(refused.details["reason"])


def _with(where: str, kind: bytes) -> bytes:
    """An MP4 with one more box in its index, or in its first track."""
    whole = mp4(12)
    at = whole.index(b"moov") - 4
    head, index = whole[:at], whole[at + 8 :]
    extra = box(kind, b"\xa9xyz+23.8103+090.4125/")
    if where == "trak":
        start = index.index(b"trak") - 4
        size = int.from_bytes(index[start : start + 4])
        track = box(b"trak", index[start + 8 : start + size], extra)
        index = index[:start] + track + index[start + size :]
    else:
        index += extra
    return head + box(b"moov", index)


async def test_the_index_may_not_say_where_it_was_filmed() -> None:
    for where in ("moov", "trak"):
        for kind in (b"udta", b"meta"):
            assert await _check(_with(where, kind), refuse_metadata=True) == "metadata"
            # A listing's video still passes: older pages send it as the phone made it.
            assert await _check(_with(where, kind)) == pytest.approx(12)
            # What the web and the app make of it: the same size, nothing inside.
            assert await _check(_with(where, b"free"), refuse_metadata=True) == pytest.approx(12)
    assert await _check(mp4(60), refuse_metadata=True) == pytest.approx(60)
    assert await _check(mp4(91), max_seconds=90) == "length"


async def test_a_file_is_checked_before_it_is_shown(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
) -> None:
    creator = await _creator(client)
    headers = auth_header(creator)

    async def start(**body: Any) -> Any:
        asked = {"size": 1000, "content_type": "video/mp4"} | body
        return await client.post(URL, json=asked, headers=headers)

    assert (await start(size=MAX_INTRO_BYTES)).status_code == 200
    big = await start(size=MAX_INTRO_BYTES + 1)
    assert big.status_code == 422 and big.json()["details"]["reason"] == "size"
    assert "60 MB" in big.json()["message_en"] and "৬০ MB" in big.json()["message_bn"]
    assert (await start(content_type="video/quicktime")).json()["details"]["reason"] == "type"
    never = await client.post(
        f"{URL}/confirm", json={"upload_id": str(uuid.uuid4())}, headers=headers
    )
    assert never.json()["details"]["reason"] == "missing"
    for content, reason in (
        (mp4(61), "length"),
        (mp4(codec=b"hvc1"), "type"),
        (mp4(brand=b"qt  "), "type"),
        (mp4(fragmented=True), "type"),
        (_with("moov", b"udta"), "metadata"),
    ):
        refused = await _upload(client, bucket, creator, content)
        assert refused.status_code == 422 and refused.json()["details"]["reason"] == reason
    assert await _own(client, creator) is None
    assert not [key for key in bucket.files if key.startswith("market/")]
    done = await _upload(client, bucket, creator, mp4(60))
    assert done.json()["intro"]["seconds"] == 60


async def test_a_file_swapped_after_the_check_is_not_shown(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The upload link works for a while: what is copied must be what was read."""
    creator = await _creator(client)

    def tag(key: str) -> str:
        return hashlib.sha256(bucket.files[key]).hexdigest()

    async def head(_self: Any, key: str) -> tuple[int, str]:
        return len(bucket.files[key]), tag(key)

    async def get_range(_self: Any, key: str, start: int, length: int, *, etag: str) -> bytes:
        if tag(key) != etag:
            raise RuntimeError("R2 object operation failed")
        part = bucket.files[key][start : start + length]
        if len(part) > 100:  # the index was read: now another file takes its place
            bucket.files[key] = mp4(12, codec=b"hvc1")
        return part

    async def copy(_self: Any, source: str, key: str, *, etag: str, content_type: str) -> None:
        if tag(source) != etag:
            raise RuntimeError("R2 object operation failed")
        bucket.files[key] = bucket.files[source]

    for name, call in {"head": head, "get_range": get_range, "copy": copy}.items():
        monkeypatch.setattr(ObjectStorage, name, call)
    swapped = await _upload(client, bucket, creator, mp4(12))
    assert swapped.status_code == 422 and swapped.json()["details"]["reason"] == "missing"
    assert await _own(client, creator) is None


async def test_confirming_twice_replacing_and_removing(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
) -> None:
    creator, shop = await _creator(client), await _shop(client)
    first = await _upload(client, bucket, creator, mp4(12.4))
    intro = first.json()["intro"]
    assert (intro["seconds"], intro["state"]) == (12, "LIVE")
    key = intro["url"].removeprefix(FILES)
    assert key.startswith(f"market/{creator['tenant_id']}/profile/intro-")
    assert bucket.types[key] == "video/mp4"
    # The upload is gone once the change is saved; only the shown file is left.
    assert list(bucket.files) == [key]
    upload_id = key.rsplit("intro-", 1)[1].removesuffix(".mp4")
    again = await client.post(
        f"{URL}/confirm", json={"upload_id": upload_id}, headers=auth_header(creator)
    )
    assert again.status_code == 200 and again.json()["intro"] == intro
    assert await _seen(client, shop, creator) == {"url": FILES + key, "seconds": 12}
    assert await _public(client, creator) == {"url": FILES + key, "seconds": 12}

    second = (await _upload(client, bucket, creator, mp4(45))).json()["intro"]
    assert second["seconds"] == 45 and second["url"] != intro["url"]
    assert list(bucket.files) == [second["url"].removeprefix(FILES)]
    assert (await _seen(client, shop, creator))["seconds"] == 45

    gone = await client.delete(URL, headers=auth_header(creator))
    assert gone.status_code == 200 and gone.json()["intro"] is None
    # Gone at once, before the public row follows; then the file too.
    assert await _public(client, creator) is None
    await _saved(creator)
    assert bucket.files == {} and await _seen(client, shop, creator) is None
    assert (await client.delete(URL, headers=auth_header(creator))).status_code == 200


# ------------------------------------------------------------------ who may ---


async def test_only_the_creator_reaches_their_video(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
) -> None:
    creator, other, shop = await _creator(client), await _creator(client), await _shop(client)
    url = (await _upload(client, bucket, creator, mp4(20))).json()["intro"]["url"]
    upload_id = url.rsplit("intro-", 1)[1].removesuffix(".mp4")
    theirs = await client.post(
        f"{URL}/confirm", json={"upload_id": upload_id}, headers=auth_header(other)
    )
    assert theirs.status_code == 422 and theirs.json()["details"]["reason"] == "missing"
    assert (await client.delete(URL, headers=auth_header(other))).json()["intro"] is None
    assert await _own(client, other) is None and (await _own(client, creator))["url"] == url
    refused = await client.post(
        URL, json={"size": 9, "content_type": "video/mp4"}, headers=auth_header(shop)
    )
    assert refused.status_code == 403


@pytest.mark.parametrize("role", [TenantRole.FINANCE, TenantRole.VIEWER])
async def test_a_role_that_cannot_manage_cannot_upload(
    client: AsyncClient, role: TenantRole
) -> None:
    creator = await _creator(client)
    phone = f"017{uuid.uuid4().int % 10**8:08d}"
    member = await _member_session(client, creator, phone, role)
    headers = auth_header(member)
    for call in (
        client.post(URL, json={"size": 9, "content_type": "video/mp4"}, headers=headers),
        client.post(f"{URL}/confirm", json={"upload_id": str(uuid.uuid4())}, headers=headers),
        client.delete(URL, headers=headers),
    ):
        assert (await call).status_code == 403


async def test_who_sees_it_follows_the_profile(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
) -> None:
    """Hiring is off in these tests: the video does not need it."""
    shop, test_shop = await _shop(client), await _shop(client, test=True)
    waiting = await _creator(client, approved=False)
    assert await _add(client, bucket, waiting) == "LIVE"  # their own Studio shows it
    for path, headers in (
        (f"/v1/network/creators/{waiting['handle']}", auth_header(shop)),
        (f"/v1/public/market/creators/{waiting['handle']}", {}),
    ):
        assert (await client.get(path, headers=headers)).status_code == 404
    await _set(waiting["tenant_id"], network_status=str(NetworkStatus.APPROVED))
    async with system_session("test: approved") as db:
        from app.market.projections import sync_creator

        await sync_creator(db, uuid.UUID(str(waiting["tenant_id"])))
    body = (
        await client.get(f"/v1/network/creators/{waiting['handle']}", headers=auth_header(shop))
    ).json()
    assert body["channel"] is None and body["intro"]["seconds"] == 30

    tester = await _creator(client, test=True)
    await _add(client, bucket, tester)
    assert (await _seen(client, test_shop, tester))["seconds"] == 30
    assert (
        await client.get(f"/v1/network/creators/{tester['handle']}", headers=auth_header(shop))
    ).status_code == 404
    # A shop reports its own kind only.
    assert await _report(client, shop, tester) == 404
    assert await _report(client, test_shop, waiting) == 404
    assert await _report(client, test_shop, tester) == 204


async def test_the_switch_hides_it_and_removing_still_works(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
) -> None:
    creator, shop = await _creator(client), await _shop(client)
    await _add(client, bucket, creator)
    await set_flags([str(FlagKey.CREATOR_INTRO_ENABLED)], enabled=False)
    assert await _seen(client, shop, creator) is None and await _public(client, creator) is None
    assert await _report(client, shop, creator) == 404
    profile = await client.get("/v1/market/creator/profile", headers=auth_header(creator))
    assert profile.json()["intro_enabled"] is False and profile.json()["intro"] is not None
    off = await client.post(
        URL, json={"size": 9, "content_type": "video/mp4"}, headers=auth_header(creator)
    )
    assert off.status_code == 403 and off.json()["code"] == "FEATURE_DISABLED"
    gone = await client.delete(URL, headers=auth_header(creator))
    assert gone.status_code == 200 and gone.json()["intro"] is None


# --------------------------------------------------------- reports and staff ---


@pytest.mark.usefixtures("admin_client")
async def test_three_shops_hide_it_until_staff_decide(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
) -> None:
    creator = await _creator(client)
    shops = [await _shop(client) for _ in range(HIDE_AT + 1)]
    await _add(client, bucket, creator)
    assert not (await _queue(client, creator))["items"]
    assert len((await _queue(client, creator))["recent"]) == 1
    assert await _report(client, shops[0], creator, "WRONG_DEAL") == 422
    assert await _report(client, shops[0], creator, "PRIVATE_INFO") == 204
    # Gone for the reporter, once counted, there for the others.
    assert await _report(client, shops[0], creator) == 204
    assert await _seen(client, shops[0], creator) is None
    assert await _seen(client, shops[1], creator) is not None
    [item] = (await _queue(client, creator))["items"]
    assert item["report_count"] == 1 and item["report_reasons"] == {"PRIVATE_INFO": 1}
    home = await client.get("/v1/admin/home", headers=admin_header())
    assert "intros" in home.text

    for shop in shops[1:HIDE_AT]:
        assert await _report(client, shop, creator) == 204
    assert await _seen(client, shops[-1], creator) is None
    assert await _public(client, creator) is None
    assert (await _own(client, creator))["state"] == "HELD"
    assert await _report(client, shops[-1], creator) == 404

    kept = await _decide(client, creator, "KEEP")
    assert kept.status_code == 200 and kept.json()["state"] == "LIVE"
    assert await _seen(client, shops[0], creator) is None  # still for who reported it
    assert await _seen(client, shops[-1], creator) is not None
    # Decided: one more report hides it for that shop, and nobody else.
    assert await _report(client, shops[-1], creator) == 204
    assert await _public(client, creator) is not None
    assert not (await _queue(client, creator))["items"]


@pytest.mark.usefixtures("admin_client")
async def test_a_removed_video_makes_the_next_one_wait(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
) -> None:
    creator, shop = await _creator(client), await _shop(client)
    await _add(client, bucket, creator)
    assert (await _decide(client, creator, "REMOVE")).json()["state"] == "REMOVED"
    assert await _own(client, creator) == {"url": None, "seconds": None, "state": "REMOVED"}
    assert await _public(client, creator) is None and bucket.files == {}
    assert (await _decide(client, creator, "KEEP")).status_code == 409
    # Removing "nothing" does not wipe it out, nor does one more replacement.
    await client.delete(URL, headers=auth_header(creator))
    assert await _add(client, bucket, creator) == "HELD"
    assert await _add(client, bucket, creator) == "HELD"
    assert await _seen(client, shop, creator) is None
    [item] = (await _queue(client, creator))["items"]
    assert item["hold_reason"] == "CHECK" and item["video_url"]
    # A Keep clears it for good.
    assert (await _decide(client, creator, "KEEP")).json()["state"] == "LIVE"
    assert await _seen(client, shop, creator) is not None
    assert await _add(client, bucket, creator) == "LIVE"


@pytest.mark.usefixtures("admin_client")
@pytest.mark.parametrize("way", ["replace", "delete", "hidden_replace", "hidden_delete"])
async def test_a_report_cannot_be_walked_around(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
    way: str,
) -> None:
    creator = await _creator(client)
    shops = [await _shop(client) for _ in range(HIDE_AT if way.startswith("hidden") else 1)]
    await _add(client, bucket, creator)
    for shop in shops:
        assert await _report(client, shop, creator) == 204
    if way.endswith("delete"):
        gone = await client.delete(URL, headers=auth_header(creator))
        assert gone.json()["intro"] is None
        assert not (await _queue(client, creator))["items"]
    assert await _add(client, bucket, creator) == "HELD"
    row = await _row(creator)
    assert row is not None and row.report_count == 0 and row.needs_check
    async with system_session("test: reports") as db:
        assert not (
            await db.scalars(
                sa.select(CreatorIntroReport).where(CreatorIntroReport.intro_id == row.id)
            )
        ).all()
    assert await _public(client, creator) is None


@pytest.mark.usefixtures("admin_client")
async def test_a_decided_report_does_not_hold_the_next_one(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
) -> None:
    creator, shop = await _creator(client), await _shop(client)
    await _add(client, bucket, creator)
    await _report(client, shop, creator)
    await _decide(client, creator, "KEEP")
    assert await _add(client, bucket, creator) == "LIVE"
    # The new video was not reported: the shop sees it again.
    assert await _seen(client, shop, creator) is not None


# ---------------------------------------------------------- a closed account ---


async def test_a_closed_account_takes_its_video_along(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
    settings: Any,
) -> None:
    from app.privacy.market import close_marketplace

    mine, other, shop = await _creator(client), await _creator(client), await _shop(client)
    for creator in (mine, other):
        await _add(client, bucket, creator)
        assert await _report(client, shop, creator) == 204
    async with system_session("test: close the creator") as db:
        steps = await close_marketplace(db, settings, uuid.UUID(str(mine["tenant_id"])))
        shop_steps = await close_marketplace(db, settings, uuid.UUID(str(shop["tenant_id"])))
    assert steps["intro_videos_deleted"] == 1 and shop_steps["intro_videos_deleted"] == 0
    assert await _row(mine) is None and await _row(other) is not None
    assert [key for key in bucket.files if mine["tenant_id"] in key] == []
    async with system_session("test: reports") as db:
        assert not (
            await db.scalars(
                sa.select(CreatorIntroReport).where(
                    CreatorIntroReport.tenant_id == uuid.UUID(str(shop["tenant_id"]))
                )
            )
        ).all()
