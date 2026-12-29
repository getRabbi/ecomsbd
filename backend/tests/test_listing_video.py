"""One optional video per listing: the upload link, the file check, the views, the cleanup."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

from app.common.object_storage import ObjectStorage
from app.core.clock import utc_now
from app.core.errors import ValidationError
from app.market.video import MAX_VIDEO_BYTES, market_video_cleanup, mp4_seconds
from tests.test_auth_flow import auth_header
from tests.test_market_deals import _live, _ready, _take
from tests.test_market_supply import _seller, market_flags  # noqa: F401


def box(kind: bytes, *content: bytes) -> bytes:
    body = b"".join(content)
    return (len(body) + 8).to_bytes(4) + kind + body


def _time(kind: bytes, seconds: float) -> bytes:
    """An ``mvhd``/``mdhd`` of version 0 with 1000 units a second."""
    return box(kind, bytes(12), (1000).to_bytes(4), int(seconds * 1000).to_bytes(4), bytes(4))


def mp4(
    seconds: float = 12.4,
    *,
    codec: bytes = b"avc1",
    brand: bytes = b"isom",
    index_last: bool = True,
    fragmented: bool = False,
    handler: bytes = b"vide",
    place: bool = False,
) -> bytes:
    media = box(
        b"mdia",
        _time(b"mdhd", seconds),
        box(b"hdlr", bytes(8), handler, bytes(12)),
        box(
            b"minf",
            box(b"stbl", box(b"stsd", bytes(4), (1).to_bytes(4), box(codec, bytes(70)))),
        ),
    )
    extra = [box(b"mvex", bytes(8))] if fragmented else []
    if place:
        extra.append(box(b"udta", b"\xa9xyz+00.0000+000.0000/"))
    index = box(
        b"moov", _time(b"mvhd", seconds), box(b"trak", box(b"tkhd", bytes(8)), media), *extra
    )
    pictures = box(b"mdat", bytes(5000))
    head = box(b"ftyp", brand, bytes(4), brand)
    return head + (pictures + index if index_last else index + pictures)


async def _length(content: bytes) -> float:
    async def read(start: int, length: int) -> bytes:
        return content[start : start + length]

    return await mp4_seconds(read, len(content))


async def _refused(content: bytes) -> str:
    with pytest.raises(ValidationError) as caught:
        await _length(content)
    return str(caught.value.details["reason"])


async def test_the_header_says_codec_and_length() -> None:
    assert await _length(mp4(12.4)) == pytest.approx(12.4)
    assert await _length(mp4(12.4, index_last=False)) == pytest.approx(12.4)
    assert await _length(mp4(60.3)) == pytest.approx(60.3)
    # Older pages send it as the phone made it, with where it was filmed.
    assert await _length(mp4(12.4, place=True)) == pytest.approx(12.4)
    assert await _refused(mp4(61)) == "length"
    assert await _refused(mp4(codec=b"hvc1")) == "type"
    assert await _refused(mp4(brand=b"qt  ")) == "type"
    assert await _refused(mp4(fragmented=True)) == "type"
    assert await _refused(mp4(handler=b"soun")) == "type"
    assert await _refused(mp4(0)) == "type"
    whole = mp4()
    for broken in (b"", b"GIF89a" + bytes(100), whole[:-40], whole[:20], b"\x00" * 64):
        assert await _refused(broken) == "type"


class Bucket:
    """Object storage in memory, with the calls the video needs."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.old: set[str] = set()
        self.types: dict[str, str] = {}


@pytest.fixture
def bucket(monkeypatch: pytest.MonkeyPatch) -> Bucket:
    from app.core.config import Settings

    store = Bucket()

    async def head(_self: Any, key: str) -> tuple[int, str] | None:
        return (len(store.files[key]), "etag") if key in store.files else None

    async def get_range(_self: Any, key: str, start: int, length: int, *, etag: str) -> bytes:
        return store.files[key][start : start + length]

    async def copy(_self: Any, source: str, key: str, *, etag: str, content_type: str) -> None:
        store.files[key], store.types[key] = store.files[source], content_type

    async def delete(_self: Any, key: str) -> None:
        store.files.pop(key, None)

    async def put_url(_self: Any, key: str, **_: Any) -> str:
        return f"https://bucket.example.test/{key}"

    async def get_url(
        _self: Any, key: str, *, expires_seconds: int = 600, download_as: str | None = None
    ) -> str:
        return f"https://bucket.example.test/{key}" + (f"?as={download_as}" if download_as else "")

    async def keys_before(_self: Any, prefix: str, _before: Any) -> list[str]:
        return [key for key in store.old if key.startswith(prefix)]

    monkeypatch.setattr(Settings, "r2_configured", property(lambda _self: True))
    for name, call in {
        "head": head,
        "get_range": get_range,
        "copy": copy,
        "delete": delete,
        "presigned_put_url": put_url,
        "presigned_get_url": get_url,
        "keys_before": keys_before,
    }.items():
        monkeypatch.setattr(ObjectStorage, name, call)
    return store


async def _saved(listing_id: str) -> None:
    """What the dispatcher does after the change is committed, for this listing."""
    from app.common.outbox import OutboxEvent, OutboxTopic
    from app.db.session import system_session
    from app.market.jobs import on_listing_changed

    async with system_session("test: listing events") as db:
        events = await db.scalars(
            sa.select(OutboxEvent)
            .where(OutboxEvent.topic == OutboxTopic.MARKET_LISTING_CHANGED)
            .order_by(OutboxEvent.created_at)
        )
        for event in events.all():
            if event.payload.get("listing_id") == listing_id:
                await on_listing_changed(db, event)
        await db.commit()


async def _photo(listing_id: str) -> None:
    from app.db.session import system_session
    from app.market.models import MarketListing

    async with system_session("test: a listing photo") as db:
        row = await db.get(MarketListing, uuid.UUID(listing_id))
        assert row is not None
        row.images = [f"market/{row.tenant_id}/{row.id}/a.jpg"]
        await db.commit()


async def _upload(
    client: AsyncClient, store: Bucket, headers: dict[str, str], listing_id: str, content: bytes
) -> Any:
    url = f"/v1/market/listings/{listing_id}/video"
    link = await client.post(
        url, json={"size": len(content), "content_type": "video/mp4"}, headers=headers
    )
    assert link.status_code == 200, link.text
    start = link.json()
    assert start["headers"] == {"Content-Type": "video/mp4"}
    store.files[start["url"].removeprefix("https://bucket.example.test/")] = content
    return await client.post(
        f"{url}/confirm", json={"upload_id": start["upload_id"]}, headers=headers
    )


@pytest.mark.usefixtures("market_flags")
async def test_a_video_is_checked_shown_replaced_and_removed(
    client: AsyncClient, bucket: Bucket
) -> None:
    shop = await _seller(client)
    headers = auth_header(shop)
    listing = await _live(client, shop)
    url = f"/v1/market/listings/{listing['id']}/video"

    async def start(**body: Any) -> Any:
        asked = {"size": 1000, "content_type": "video/mp4"} | body
        return await client.post(url, json=asked, headers=headers)

    assert (await start()).json()["details"]["reason"] == "photo_first"
    await _photo(listing["id"])
    assert (await start(size=MAX_VIDEO_BYTES + 1)).json()["details"]["reason"] == "size"
    assert (await start(content_type="video/quicktime")).json()["details"]["reason"] == "type"
    never = await client.post(
        f"{url}/confirm", json={"upload_id": str(uuid.uuid4())}, headers=headers
    )
    assert never.json()["details"]["reason"] == "missing"
    refused = await _upload(client, bucket, headers, listing["id"], mp4(90))
    assert refused.status_code == 422 and refused.json()["details"]["reason"] == "length"
    assert "৬০" in refused.json()["message_bn"]

    first = await _upload(client, bucket, headers, listing["id"], mp4(12.4))
    assert first.status_code == 200, first.text
    assert first.json()["video_seconds"] == 12
    shown = first.json()["video_url"].removeprefix("https://bucket.example.test/")
    assert shown.startswith("market/") and bucket.types[shown] == "video/mp4"

    # The creator and the public read it once the projection follows.
    await _saved(listing["id"])
    creator = await _ready(client)
    seen = await client.get(f"/v1/market/deals/{listing['slug']}", headers=auth_header(creator))
    assert seen.json()["video_url"].endswith(shown) and seen.json()["video_seconds"] == 12
    public = (await client.get(f"/v1/public/market/deals/{listing['slug']}")).json()
    assert public["video_url"].endswith(shown)
    cards = (await client.get("/v1/public/market/deals")).json()["items"]
    assert cards[0]["video_seconds"] == 12 and "video_url" not in cards[0]

    # The last photo stays while there is a video; it is the poster.
    bare = await client.patch(
        f"/v1/market/listings/{listing['id']}", json={"images": []}, headers=headers
    )
    assert bare.status_code == 422

    second = await _upload(client, bucket, headers, listing["id"], mp4(30))
    assert second.json()["video_seconds"] == 30
    await _saved(listing["id"])
    assert shown not in bucket.files
    # Only the refused one is left; the nightly job takes it.
    assert len([key for key in bucket.files if key.startswith("market-uploads/")]) == 1

    gone = await client.delete(url, headers=headers)
    assert gone.json()["video_url"] is None and gone.json()["video_seconds"] is None
    await _saved(listing["id"])
    assert not [key for key in bucket.files if key.startswith("market/")]
    public = (await client.get(f"/v1/public/market/deals/{listing['slug']}")).json()
    assert public["video_url"] is None


@pytest.mark.usefixtures("market_flags")
async def test_confirming_twice_is_one_video_and_another_shop_cannot(
    client: AsyncClient, bucket: Bucket
) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    await _photo(listing["id"])
    url = f"/v1/market/listings/{listing['id']}/video"
    done = await _upload(client, bucket, auth_header(shop), listing["id"], mp4())
    upload_id = done.json()["video_url"].rsplit("/", 1)[1].removesuffix(".mp4")
    again = await client.post(
        f"{url}/confirm", json={"upload_id": upload_id}, headers=auth_header(shop)
    )
    assert again.status_code == 200 and again.json()["video_url"] == done.json()["video_url"]
    other = await _seller(client)
    for call in (
        client.post(url, json={"size": 9, "content_type": "video/mp4"}, headers=auth_header(other)),
        client.post(f"{url}/confirm", json={"upload_id": upload_id}, headers=auth_header(other)),
        client.delete(url, headers=auth_header(other)),
    ):
        assert (await call).status_code == 404


@pytest.mark.usefixtures("market_flags")
async def test_a_creator_saves_the_files_of_a_deal_they_took(
    client: AsyncClient, bucket: Bucket
) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    await _photo(listing["id"])
    await _upload(client, bucket, auth_header(shop), listing["id"], mp4())
    creator = await _ready(client)
    taken = await _take(client, creator, listing)
    assert taken.status_code in (200, 201), taken.text
    url = f"/v1/market/contracts/{taken.json()['id']}/media"
    media = (await client.get(url, headers=auth_header(creator))).json()
    assert media["photos"][0].endswith(f"?as={listing['slug']}-1.jpg")
    assert media["video"].endswith(f"?as={listing['slug']}-video-1.mp4")
    stranger = await _ready(client)
    assert (await client.get(url, headers=auth_header(stranger))).status_code == 404


async def test_only_unconfirmed_uploads_are_cleaned(bucket: Bucket) -> None:
    bucket.files = {"market-uploads/t/l/a.mp4": b"1", "market/t/l/b.mp4": b"2"}
    bucket.old = set(bucket.files)
    assert await market_video_cleanup() == {"deleted": 1}
    assert list(bucket.files) == ["market/t/l/b.mp4"]


async def test_the_upload_link_signs_type_and_size(settings: Any) -> None:
    r2 = settings.model_copy(
        update={
            "r2_endpoint_url": "https://account.r2.example.test",
            "r2_bucket": "test-bucket",
            "r2_access_key_id": SecretStr("key"),
            "r2_secret_access_key": SecretStr("secret"),
        }
    )
    link = await ObjectStorage(r2).presigned_put_url(
        "market-uploads/t/l/a.mp4", content_type="video/mp4", size=1234, expires_seconds=900
    )
    signed = parse_qs(urlsplit(link).query)["X-Amz-SignedHeaders"][0].split(";")
    assert signed == ["content-length", "content-type", "host"]


async def test_old_uploads_are_found_by_their_age(settings: Any, monkeypatch: Any) -> None:
    from unittest.mock import MagicMock

    client = MagicMock()
    now = utc_now()
    client.get_paginator.return_value.paginate.return_value = [
        {
            "Contents": [
                {"Key": "market-uploads/old", "LastModified": now - timedelta(hours=25)},
                {"Key": "market-uploads/new", "LastModified": now - timedelta(hours=1)},
            ]
        },
        {},
    ]
    monkeypatch.setattr(ObjectStorage, "_client", lambda _self: client)
    monkeypatch.setattr(ObjectStorage, "__init__", lambda self, s: setattr(self, "_settings", s))
    found = await ObjectStorage(settings).keys_before("market-uploads/", now - timedelta(hours=24))
    assert found == ["market-uploads/old"]
