"""V6 WP-H3.2: Overlay Studio (spec §5, §6.1, §6.4 ``POST /overlays``).

The QR encoder (capacity, structure, the fixture the phone test checks against the
Dart ``qr`` package), template layouts, and kits: a hire's code and link once the
money is secured, either party, a creator's live V5 deal, the photo through the
API, the flag, outsiders.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common import object_storage
from app.common.feature_flags import FeatureFlag, FlagKey
from app.core.config import Settings
from app.db.session import system_session
from app.market.models import MarketListing
from app.overlay_studio.models import OVERLAY_TABLES
from app.overlay_studio.qr import encode
from app.overlay_studio.templates import SIZES, OverlayTemplates, get_templates
from app.realtime.topics import TABLE_TOPICS
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import ready_creator
from tests.test_hire_deliverables import _funded
from tests.test_market_deals import _live, _take
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_supply import _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes", "escrow_on", "studio_on")

FIXTURE = Path(__file__).parent / "fixtures" / "overlay_qr.json"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
async def studio_on() -> Any:
    key = str(FlagKey.OVERLAY_STUDIO_ENABLED)
    await set_flags([key])
    yield
    async with system_session("test cleanup: overlay flag") as db:
        await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == key))


@pytest.fixture
def storage(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    files: dict[str, bytes] = {}

    class FakeStorage:
        def __init__(self, _settings: Any) -> None:
            pass

        async def get(self, key: str) -> bytes:
            return files[key]

        async def presigned_get_url(self, key: str, **_: Any) -> str:
            return f"https://r2.example.test/{key}"

    monkeypatch.setattr(object_storage, "ObjectStorage", FakeStorage)
    monkeypatch.setattr(Settings, "r2_configured", property(lambda _self: True))
    return files


# ------------------------------------------------------------------ QR ---


def test_qr_capacity_structure_and_the_shared_fixture() -> None:
    caps = {}
    for n in range(1, 214):
        caps[encode("a" * n).version] = n
    # ISO/IEC 18004 byte-mode capacity at level M, versions 1-10.
    assert caps == {1: 14, 2: 26, 3: 42, 4: 62, 5: 84, 6: 106, 7: 122, 8: 152, 9: 180, 10: 213}
    with pytest.raises(ValueError):
        encode("z" * 214)

    code = encode("https://ecomsbd.com/go/AB12CD3")
    size = code.size
    assert size == code.version * 4 + 17
    finder = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]
    for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
        assert [code.rows[top + i][left : left + 7] for i in range(7)] == finder
    assert code.rows[6][8 : size - 8] == "".join(
        "1" if x % 2 == 0 else "0" for x in range(8, size - 8)
    )
    assert code.rows[size - 8][8] == "1"  # the dark module
    assert encode("https://ecomsbd.com/go/AB12CD3") == code  # deterministic

    # The phone test (overlay_qr_test.dart) checks these against the Dart qr package.
    fixtures = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert len(fixtures) >= 5
    for text, want in fixtures.items():
        got = encode(text)
        assert (got.version, got.mask, list(got.rows)) == (
            want["version"],
            want["mask"],
            want["rows"],
        )


def test_templates_are_checked_when_loaded() -> None:
    templates = get_templates()
    assert set(templates.codes()) == {
        "LOWER_THIRD_CLASSIC",
        "CORNER_BADGE",
        "TOP_BANNER_SALE",
        "END_CARD_PRODUCT",
    }
    assert templates.for_format("OVERLAY_TOP_BANNER") == ["TOP_BANNER_SALE"]
    assert templates.for_format("PINNED_LINK") == templates.codes()
    for item in templates.as_list():
        assert set(item["layouts"]) == set(SIZES)
    good = {"type": "rect", "x": 0, "y": 0, "w": 10, "h": 10, "fill": "#000000"}

    def load(element: dict[str, Any]) -> None:
        OverlayTemplates(
            {
                "schema": 1,
                "sizes": {"16:9": [1920, 1080], "9:16": [1080, 1920]},
                "templates": [
                    {
                        "code": "T",
                        "kind": "CORNER",
                        "layouts": {"16:9": [element], "9:16": [good]},
                    }
                ],
            }
        )

    load(good)
    for bad in (
        {**good, "x": 1915},
        {**good, "fill": "red"},
        {"type": "text", "slot": "phone", "x": 0, "y": 0, "w": 9, "h": 9, "size": 12},
        {"type": "qr", "x": 0, "y": 0, "w": 100, "h": 90},
        {"type": "video", "x": 0, "y": 0, "w": 9, "h": 9},
    ):
        with pytest.raises(ValueError):
            load(bad)
    assert set(OVERLAY_TABLES) <= set(TABLE_TOPICS)


# ---------------------------------------------------------------- kits ---


async def test_a_hire_kit_for_both_sides_with_the_photo(
    client: AsyncClient, storage: dict[str, bytes]
) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    listing = await _live(client, shop)
    key = f"market/listings/{listing['id']}/{uuid.uuid4().hex}.png"
    storage[key] = PNG
    async with system_session("test: listing photo") as db:
        await db.execute(
            sa.update(MarketListing)
            .where(MarketListing.id == uuid.UUID(listing["id"]))
            .values(images=[key])
        )
    shop_h, studio = auth_header(shop), auth_header(creator)

    offer = await client.post(
        "/v1/hires",
        json={
            "creator_handle": creator["handle"],
            "format": "OVERLAY_LOWER_THIRD",
            "platform": "youtube",
            "terms": {"model": "FLAT", "price_paisa": 200_000},
            "listing_id": listing["id"],
        },
        headers=shop_h,
    )
    # A hire without its code yet gets no kit.
    assert offer.status_code == 201, offer.text
    early = await client.post("/v1/overlays", json={"hire_id": offer.json()["id"]}, headers=shop_h)
    assert early.status_code == 409 and early.json()["details"]["reason"] == "no_code_yet"

    hire = await _funded(client, shop, creator, format="OVERLAY_CORNER", listing_id=listing["id"])
    made = await client.post(
        "/v1/overlays",
        json={"hire_id": hire["id"], "message": "Eid sale — call 01711-223344"},
        headers=studio,
    )
    assert made.status_code == 201, made.text
    kit = made.json()
    assert kit["code"] == hire["promo_code"] and kit["link"].endswith(f"/go/{hire['link_code']}")
    assert kit["link"].startswith("https://ecomsbd.com/go/")
    assert kit["price_paisa"] == listing["display_price_paisa"] and kit["photo"] is True
    assert "223344" not in kit["message"]
    assert kit["suggested"] == ["CORNER_BADGE"] and len(kit["templates"]) == 4
    assert kit["qr"]["rows"] == list(encode(kit["link"]).rows)
    assert kit["made_by"] == "CREATOR" and kit["version"] == 1

    again = await client.post(
        "/v1/overlays", json={"hire_id": hire["id"], "title": "Panjabi"}, headers=shop_h
    )
    assert (again.json()["id"], again.json()["version"], again.json()["made_by"]) == (
        kit["id"],
        2,
        "SELLER",
    )
    assert again.json()["title"] == "Panjabi"
    reopened = await client.post(
        "/v1/overlays", json={"hire_id": hire["id"], "title": "Panjabi"}, headers=studio
    )
    assert (reopened.json()["version"], reopened.json()["made_by"]) == (2, "SELLER")
    seen = await client.get(f"/v1/overlays/{kit['id']}", headers=studio)
    assert seen.json()["title"] == "Panjabi"
    photo = await client.get(f"/v1/overlays/{kit['id']}/photo", headers=studio)
    assert photo.status_code == 200 and photo.content == PNG
    assert photo.headers["content-type"] == "image/png"

    banned = await client.post(
        "/v1/overlays", json={"hire_id": hire["id"], "message": "Buy yaba here"}, headers=studio
    )
    assert banned.status_code == 422, banned.text
    both = await client.post(
        "/v1/overlays", json={"hire_id": hire["id"], "contract_id": hire["id"]}, headers=studio
    )
    assert both.status_code == 422

    outsider = await _seller(client)
    for path in (f"/v1/overlays/{kit['id']}", f"/v1/overlays/{kit['id']}/photo"):
        assert (await client.get(path, headers=auth_header(outsider))).status_code == 404
    stolen = await client.post(
        "/v1/overlays", json={"hire_id": hire["id"]}, headers=auth_header(outsider)
    )
    assert stolen.status_code == 404
    templates = await client.get("/v1/overlays/templates", headers=studio)
    assert set(templates.json()["sizes"]) == {"16:9", "9:16"}


async def test_a_creators_live_deal_and_the_flag(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await ready_creator(client)
    contract = (await _take(client, creator, listing)).json()
    studio = auth_header(creator)
    made = await client.post("/v1/overlays", json={"contract_id": contract["id"]}, headers=studio)
    assert made.status_code == 201, made.text
    kit = made.json()
    assert kit["code"] == contract["promo_code"]["code"]
    assert kit["link"].endswith(f"/go/{contract['links'][0]['code']}")
    assert kit["photo"] is False
    seller = await client.post(
        "/v1/overlays", json={"contract_id": contract["id"]}, headers=auth_header(shop)
    )
    assert seller.json()["details"]["reason"] == "deal_not_live"
    missing = await client.get(f"/v1/overlays/{kit['id']}/photo", headers=studio)
    assert missing.status_code == 404

    await set_flags([str(FlagKey.OVERLAY_STUDIO_ENABLED)], enabled=False)
    off = await client.get("/v1/overlays/templates", headers=studio)
    assert off.status_code == 403 and off.json()["code"] == "FEATURE_DISABLED"
