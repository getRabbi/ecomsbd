"""V5 Phase M2: contracts, deal chat, links and ``/go``, samples and posts.

* WP-M2.1 take (OPEN), apply/approve/auto-approve (APPROVAL), invites with
  private terms, custom offers; capacity, eligibility, self-deal, paused
  listing; pause/resume/end by either side; terms propagation (improvement at
  once, reduction after consent or notice); ``market.contract.changed`` →
  notifications, projections, seller webhooks.
* WP-M2.2 masking on write (Bangla digits, spacing, +88, wallet numbers,
  emails, chat links), unread counters, offers (accept/decline/counter).
* WP-M2.3 link and promo codes, signed ``/go`` (bad signature refused, preview
  bots and floods flagged, destination and storefront fallback).
* WP-M2.4 sample → zero-value SEEDING order (not an order count), posts.
* Isolation: a third workspace gets 404 on every party row; realtime mapping.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

import app.market.jobs  # noqa: F401  (registers the market handlers, as the worker does)
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import utc_now
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.market.deal_models import (
    DEAL_TABLES,
    MarketApplication,
    MarketContract,
    MarketInvite,
    MarketLinkClick,
)
from app.market.links import (
    classify_user_agent,
    default_promo_code,
    normalize_link_code,
    normalize_promo_code,
    sign,
    verify_signature,
)
from app.market.masking import MASK, mask_contacts, masked_note
from app.market.notify import recipients_for
from app.notifications.models import Notification
from app.orders.models import Order
from app.realtime.topics import SILENT_TABLES, TABLE_TOPICS
from app.worker.jobs import HANDLERS
from tests.test_auth_flow import auth_header
from tests.test_market_supply import (  # noqa: F401  (fixture)
    _creator,
    _listing,
    _onboard,
    _seller,
    market_flags,
)

pytestmark = pytest.mark.usefixtures("market_flags")


# ----------------------------------------------------------------- helpers ---


async def _live(
    client: AsyncClient,
    shop: dict[str, Any],
    *,
    terms: dict[str, Any] | None = None,
    **changes: Any,
) -> dict[str, Any]:
    listing = await _listing(client, shop)
    headers = auth_header(shop)
    if changes:
        response = await client.patch(
            f"/v1/market/listings/{listing['id']}", json=changes, headers=headers
        )
        assert response.status_code == 200, response.text
    if terms is not None:
        response = await client.put(
            f"/v1/market/listings/{listing['id']}/terms", json=terms, headers=headers
        )
        assert response.status_code == 200, response.text
    live = await client.post(f"/v1/market/listings/{listing['id']}/publish", headers=headers)
    assert live.status_code == 200 and live.json()["status"] == "ACTIVE", live.text
    return live.json()


async def _ready(client: AsyncClient, name: str = "Rima Styles") -> dict[str, Any]:
    creator = await _creator(client, name)
    handle = f"rima{uuid.uuid4().hex[:6]}"
    await _onboard(client, creator, handle)
    return {**creator, "handle": handle}


async def _take(client: AsyncClient, creator: dict[str, Any], listing: dict[str, Any]) -> Any:
    return await client.post(
        f"/v1/market/listings/{listing['id']}/take", headers=auth_header(creator)
    )


async def _events(tenant_id: Any, topic: OutboxTopic) -> list[OutboxEvent]:
    async with system_session("test: outbox") as db:
        return list(
            (
                await db.scalars(
                    sa.select(OutboxEvent)
                    .where(
                        OutboxEvent.topic == str(topic),
                        OutboxEvent.tenant_id == uuid.UUID(str(tenant_id)),
                    )
                    .order_by(OutboxEvent.created_at)
                )
            ).all()
        )


async def _handle(event: OutboxEvent) -> None:
    async with system_session("test: market handler") as db:
        await HANDLERS[event.topic](db, event)


async def _notifications(tenant_id: Any) -> list[Notification]:
    async with system_session("test: notifications") as db:
        return list(
            (
                await db.scalars(
                    sa.select(Notification).where(
                        Notification.tenant_id == uuid.UUID(str(tenant_id)),
                        Notification.kind.in_(["MARKET_DEAL_UPDATE", "MARKET_MESSAGE"]),
                    )
                )
            ).all()
        )


# ----------------------------------------------------------- pure / units ---


@pytest.mark.parametrize(
    "text",
    [
        "call 01712345678",
        "call ০১৭১২৩৪৫৬৭৮ please",
        "number 017 1234 5678",
        "+88 01712-345-678",
        "8801712345678",
        "bkash 0 1 7 1 2 3 4 5 6 7 8",
        "account 1234567890123",
        "mail rima.styles@gmail.com",
        "wa.me/8801712345678",
        "https://m.me/noorfashion",
        "t.me/rima_deals",
        "facebook.com/messages/t/123",
    ],
)
def test_contact_details_are_masked(text: str) -> None:
    result = mask_contacts(text)
    assert result.masked, text
    assert MASK in result.text
    folded = result.text.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    assert not any(seq in folded for seq in ("1712", "5678", "@gmail", "wa.me", "m.me", "t.me"))


def test_ordinary_text_is_kept() -> None:
    for text in ("Price ৳1,200, 10% off", "Order ORD-12345 for 2 panjabi", "Eid 2026 sale!"):
        result = mask_contacts(text)
        assert not result.masked and result.text == text


def test_a_note_is_one_masked_line_that_fits() -> None:
    assert masked_note(None, 10) is None and masked_note("  \n ", 10) is None
    assert masked_note("I sell\n panjabi", 100) == "I sell panjabi"
    # Masked before it is cut: a number at the end does not survive as its first half.
    assert masked_note("x" * 90 + " 01712345678", 98) == "x" * 90 + " " + MASK


#: Latin and Bangla digits, spaced digits, a wallet line.
_NUMBERS = "call 01712345678, ০১৮১২৩৪৫৬৭৯, 0 1 9 1 2 3 4 5 6 7 1 or bKash 01612345672"


def _leaks(text: str) -> bool:
    digits = "".join(
        c for c in text.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")) if c.isdigit()
    )
    return any(n in digits for n in ("1712345678", "1812345679", "1912345671", "1612345672"))


async def test_notes_before_a_deal_carry_no_contacts_either_way(client: AsyncClient) -> None:
    shop, creator = await _seller(client), await _ready(client)
    shop_h, studio = auth_header(shop), auth_header(creator)
    listing = await _live(
        client,
        shop,
        terms={"basis": "PERCENT", "rate_bps": 1000, "samples_allowed": True},
        deal_mode="APPROVAL",
    )
    assert _leaks(_NUMBERS)
    applied = await client.post(
        f"/v1/market/listings/{listing['id']}/apply", json={"note": _NUMBERS}, headers=studio
    )
    assert applied.status_code == 201, applied.text
    invited = await client.post(
        "/v1/market/invites",
        json={"listing_id": listing["id"], "handle": creator["handle"], "note": _NUMBERS},
        headers=shop_h,
    )
    assert invited.status_code == 201, invited.text
    asked = await client.post(
        f"/v1/market/listings/{listing['id']}/sample-requests",
        json={
            "name": "Rima Akter",
            "phone": "01700000012",
            "address": "House 1, Road 2, Dhanmondi",
            "district": "Dhaka",
            "consent": True,
            "note": _NUMBERS,
        },
        headers=studio,
    )
    assert asked.status_code == 201, asked.text

    async def seen() -> None:
        for headers in (shop_h, studio):
            for path in ("applications", "invites", "sample-requests"):
                (row,) = (await client.get(f"/v1/market/{path}", headers=headers)).json()["items"]
                assert MASK in row["note"] and not _leaks(row["note"]), (path, row["note"])
        mine = await client.get(f"/v1/market/listings/{listing['id']}/me", headers=studio)
        assert not _leaks(mine.json()["invite"]["note"])

    await seen()
    # Rows from before the notes were masked: hidden when read, the row itself is left alone.
    async with system_session("test: old rows") as db:
        for model in (MarketApplication, MarketInvite):
            await db.execute(
                sa.update(model)
                .where(model.listing_id == uuid.UUID(listing["id"]))
                .values(note=_NUMBERS)
            )
    await seen()

    declined = await client.post(
        f"/v1/market/applications/{applied.json()['application']['id']}/decline",
        json={"reason": _NUMBERS},
        headers=shop_h,
    )
    assert declined.status_code == 200, declined.text
    no_sample = await client.post(
        f"/v1/market/sample-requests/{asked.json()['id']}/decline",
        json={"reason": _NUMBERS},
        headers=shop_h,
    )
    assert no_sample.status_code == 200, no_sample.text
    for path in ("applications", "sample-requests"):
        (row,) = (await client.get(f"/v1/market/{path}", headers=studio)).json()["items"]
        assert MASK in row["decline_reason"] and not _leaks(row["decline_reason"])


async def test_an_invite_says_when_the_deal_is_full_and_works_again(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop, max_creators=1)
    first, second = await _ready(client, "First"), await _ready(client, "Second")
    for creator in (first, second):
        sent = await client.post(
            "/v1/market/invites",
            json={"listing_id": listing["id"], "handle": creator["handle"]},
            headers=auth_header(shop),
        )
        assert sent.status_code == 201 and sent.json()["deal_full"] is False, sent.text

    async def waiting() -> dict[str, Any]:
        (row,) = (await client.get("/v1/market/invites", headers=auth_header(second))).json()[
            "items"
        ]
        standing = await client.get(
            f"/v1/market/listings/{listing['id']}/me", headers=auth_header(second)
        )
        assert standing.json()["invite"]["deal_full"] is row["deal_full"]
        return row

    row = await waiting()
    assert row["deal_full"] is False
    taken = await _take(client, first, listing)
    assert (await waiting())["deal_full"] is True
    accept = f"/v1/market/invites/{row['id']}/accept"
    refused = await client.post(accept, headers=auth_header(second))
    assert refused.json()["code"] == "MARKET_DEAL_FULL"
    ended = await client.post(
        f"/v1/market/contracts/{taken.json()['id']}/end",
        json={"reason": "Done"},
        headers=auth_header(first),
    )
    assert ended.status_code == 200, ended.text
    assert (await waiting())["deal_full"] is False
    assert (await client.post(accept, headers=auth_header(second))).status_code in (200, 201)


def test_codes_signatures_and_user_agents() -> None:
    assert normalize_link_code("ab1cd2oo") is None  # 8 chars
    assert normalize_link_code("ab1-cd2o") == "AB1CD20"  # dashes ignored
    assert normalize_link_code("ab1cd2o") == "AB1CD20"
    assert normalize_link_code("ab1cdil") == "AB1CD11"
    assert default_promo_code("rima.styles") == "RIMASTYLES"
    assert len(default_promo_code("ab")) == 4
    assert not default_promo_code("ecomsbd_fan").startswith("ECOMSBD")
    assert normalize_promo_code("rima-১০ 10") == "RIMA1010"
    assert classify_user_agent("facebookexternalhit/1.1")[1] == "PREVIEW"
    assert classify_user_agent("WhatsApp/2.23")[1] == "PREVIEW"
    assert classify_user_agent("curl/8.0")[1] == "BOT"
    assert classify_user_agent("")[1] == "BOT"
    assert classify_user_agent("Mozilla/5.0 (Linux; Android 11) [FBAN/FB4A;FBAV/400.0]") == (
        "facebook-app",
        None,
    )

    class _Settings:
        market_link_hmac_key = SecretStr("x" * 40)

    now = time.time()
    header = f"t={int(now)},v1={sign('x' * 40, int(now), 'go.ABC.{}')}"
    assert verify_signature(_Settings(), header, "go.ABC.{}", now=now)  # type: ignore[arg-type]
    assert not verify_signature(_Settings(), header, "go.ABD.{}", now=now)  # type: ignore[arg-type]
    assert not verify_signature(_Settings(), header, "go.ABC.{}", now=now + 400)  # type: ignore[arg-type]


def test_deal_events_reach_the_side_that_did_not_act() -> None:
    assert recipients_for("STARTED", "CREATOR") == ["SELLER"]
    assert recipients_for("STARTED", "SELLER") == ["CREATOR"]
    assert recipients_for("STARTED", "SYSTEM") == ["SELLER", "CREATOR"]
    assert recipients_for("APPLICATION_RECEIVED", "CREATOR") == ["SELLER"]
    assert recipients_for("INVITE_RECEIVED", "SELLER") == ["CREATOR"]
    assert recipients_for("FIRST_CLICK", "SYSTEM") == ["CREATOR"]
    assert recipients_for("LISTING_PAUSED", "SELLER") == ["CREATOR"]
    assert recipients_for("LISTING_LIVE", "SELLER") == ["CREATOR"]


def test_every_deal_table_is_mapped_for_realtime() -> None:
    for table in DEAL_TABLES:
        assert (table in TABLE_TOPICS) != (table in SILENT_TABLES), table
    assert "market_link_clicks" in SILENT_TABLES


# --------------------------------------------------------------- contracts ---


async def test_take_starts_a_contract_with_link_and_code_seen_by_both(
    client: AsyncClient,
) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)

    taken = await _take(client, creator, listing)
    assert taken.status_code == 201, taken.text
    contract = taken.json()
    assert contract["status"] == "ACTIVE" and contract["source"] == "OPEN_TAKE"
    assert contract["terms"]["rate_bps"] == 1000 and contract["per_delivered_paisa"] == 10_000
    assert len(contract["links"][0]["code"]) == 7
    assert contract["promo_code"]["code"] == creator["handle"].upper()
    assert contract["counterpart"]["name"] == "Noor Fashion"

    again = await _take(client, creator, listing)
    assert again.status_code == 409 and again.json()["code"] == "MARKET_CONTRACT_EXISTS"

    seller_view = await client.get(
        f"/v1/market/contracts/{contract['id']}", headers=auth_header(shop)
    )
    assert seller_view.status_code == 200
    assert seller_view.json()["counterpart"]["handle"] == creator["handle"]
    assert "phone" not in json.dumps(seller_view.json())

    # A third workspace sees nothing of it.
    outsider = await _seller(client)
    hidden = await client.get(
        f"/v1/market/contracts/{contract['id']}", headers=auth_header(outsider)
    )
    assert hidden.status_code == 404
    listed = await client.get("/v1/market/contracts", headers=auth_header(outsider))
    assert listed.json()["items"] == []

    # market.contract.changed: the seller hears, the projections follow.
    events = await _events(shop["tenant_id"], OutboxTopic.MARKET_CONTRACT_CHANGED)
    started = [e for e in events if e.payload["event"] == "STARTED"]
    assert len(started) == 1
    await _handle(started[0])
    await _handle(started[0])  # a replay adds nothing
    notes = await _notifications(shop["tenant_id"])
    assert len(notes) == 1 and notes[0].payload["params"]["event"] == "STARTED"
    assert await _notifications(creator["tenant_id"]) == []

    # The handler projected the deal; its content kit unlocks with the contract.
    kit = await client.get(
        f"/v1/market/listings/{listing['id']}/content-kit", headers=auth_header(creator)
    )
    assert kit.status_code == 200, kit.text
    if kit.json()["available"]:
        assert kit.json()["locked"] is False


async def test_capacity_eligibility_paused_listing_and_self_deal(client: AsyncClient) -> None:
    shop = await _seller(client)
    full = await _live(client, shop, max_creators=1)
    first, second = await _ready(client, "First"), await _ready(client, "Second")
    assert (await _take(client, first, full)).status_code == 201
    refused = await _take(client, second, full)
    assert refused.status_code == 409 and refused.json()["code"] == "MARKET_DEAL_FULL"

    picky = await _live(
        client,
        shop,
        terms={"basis": "PERCENT", "rate_bps": 1000, "eligibility": {"min_level": 3}},
    )
    refused = await _take(client, second, picky)
    assert refused.status_code == 403 and refused.json()["code"] == "MARKET_NOT_ELIGIBLE"

    paused = await _live(client, shop)
    await client.post(f"/v1/market/listings/{paused['id']}/pause", headers=auth_header(shop))
    refused = await _take(client, second, paused)
    assert refused.json()["code"] == "MARKET_LISTING_NOT_ACTIVE"

    # Self-deal: the shop's owner opens a creator workspace and takes their own deal.
    own = await _live(client, shop)
    response = await client.post(
        "/v1/creators", json={"display_name": "Me Too"}, headers=auth_header(shop)
    )
    assert response.status_code == 201, response.text
    me = {**shop, **response.json()}
    await _onboard(client, me, f"self{uuid.uuid4().hex[:6]}")
    refused = await _take(client, me, own)
    assert refused.status_code == 409 and refused.json()["code"] == "MARKET_SELF_DEAL"


async def test_a_paused_deal_tells_its_creators_and_a_live_one_again(client: AsyncClient) -> None:
    """The contract stays ACTIVE while the link stops counting, so the creator must hear it."""
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator, gone = await _ready(client, "Still In"), await _ready(client, "Left")
    contract = (await _take(client, creator, listing)).json()
    left = (await _take(client, gone, listing)).json()
    await client.post(
        f"/v1/market/contracts/{left['id']}/end", json={"reason": "Done"}, headers=auth_header(gone)
    )
    url, mine = f"/v1/market/listings/{listing['id']}", auth_header(shop)

    async def moves() -> list[OutboxEvent]:
        events = await _events(shop["tenant_id"], OutboxTopic.MARKET_CONTRACT_CHANGED)
        return [e for e in events if e.payload["event"].startswith("LISTING_")]

    assert await moves() == []  # going live the first time is not news to anyone
    assert (await client.post(f"{url}/pause", headers=mine)).status_code == 200
    (stopped,) = await moves()  # one: the ended contract hears nothing
    assert stopped.payload["event"] == "LISTING_PAUSED"
    assert stopped.payload["contract_id"] == contract["id"]
    card = (
        await client.get(f"/v1/market/contracts/{contract['id']}", headers=auth_header(creator))
    ).json()
    assert (card["status"], card["listing"]["status"]) == ("ACTIVE", "PAUSED")

    # An edit while it is paused changes nothing for the creator.
    edited = await client.patch(url, json={"description_en": "Soft cotton"}, headers=mine)
    assert edited.status_code == 200 and len(await moves()) == 1
    assert (await client.post(f"{url}/resume", headers=mine)).status_code == 200
    assert [e.payload["event"] for e in await moves()] == ["LISTING_PAUSED", "LISTING_LIVE"]

    for event in await moves():
        await _handle(event)
        await _handle(event)  # a replay adds nothing
    told = await _notifications(creator["tenant_id"])
    assert sorted(n.payload["params"]["event"] for n in told) == ["LISTING_LIVE", "LISTING_PAUSED"]
    assert all(n.payload["target"]["route"] == "market_studio" for n in told)


async def test_applications_manual_and_automatic_approval(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop, deal_mode="APPROVAL")
    creator = await _ready(client)
    take = await _take(client, creator, listing)
    assert take.status_code == 409 and take.json()["details"]["reason"] == "approval_required"

    applied = await client.post(
        f"/v1/market/listings/{listing['id']}/apply",
        json={"note": "I post Eid looks"},
        headers=auth_header(creator),
    )
    assert applied.status_code == 201 and applied.json()["contract"] is None
    application = applied.json()["application"]
    assert application["state"] == "PENDING"
    inbox = await client.get("/v1/market/applications", headers=auth_header(shop))
    assert [a["id"] for a in inbox.json()["items"]] == [application["id"]]
    card = inbox.json()["items"][0]["counterpart"]
    assert card["handle"] == creator["handle"]
    assert (card["rating_avg"], card["reviews"]) == (None, 0)  # its reviews, once there are any

    approved = await client.post(
        f"/v1/market/applications/{application['id']}/approve", headers=auth_header(shop)
    )
    assert approved.status_code == 200, approved.text
    contract_id = approved.json()["contract_id"]
    mine = await client.get(f"/v1/market/contracts/{contract_id}", headers=auth_header(creator))
    assert mine.json()["source"] == "APPLICATION"

    # Auto-approve: the rule matches a level-2 creator at once.
    auto = await _live(
        client, shop, deal_mode="APPROVAL", auto_approve={"min_level": 1, "districts": ["Dhaka"]}
    )
    rising = await _ready(client, "Rising")
    async with system_session("test: level") as db:
        await db.execute(
            sa.update(CreatorProfile)
            .where(CreatorProfile.tenant_id == uuid.UUID(str(rising["tenant_id"])))
            .values(level=2)
        )
    applied = await client.post(
        f"/v1/market/listings/{auto['id']}/apply", json={}, headers=auth_header(rising)
    )
    assert applied.json()["application"]["rule"] == "AUTO"
    assert applied.json()["contract"]["status"] == "ACTIVE"
    # A level-1 creator still waits for the seller.
    waiting = await client.post(
        f"/v1/market/listings/{auto['id']}/apply", json={}, headers=auth_header(creator)
    )
    assert waiting.json()["application"]["state"] == "PENDING"


async def test_invites_with_private_terms_and_lifecycle(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    invite = await client.post(
        "/v1/market/invites",
        json={
            "listing_id": listing["id"],
            "handle": creator["handle"],
            "terms": {"basis": "PERCENT", "rate_bps": 1500},
            "note": "Special rate for you",
        },
        headers=auth_header(shop),
    )
    assert invite.status_code == 201, invite.text
    again = await client.post(
        "/v1/market/invites",
        json={"listing_id": listing["id"], "handle": creator["handle"]},
        headers=auth_header(shop),
    )
    assert again.json()["details"]["reason"] == "already_invited"
    received = await client.get("/v1/market/invites", headers=auth_header(creator))
    assert received.json()["items"][0]["counterpart"]["name"] == "Noor Fashion"
    assert received.json()["items"][0]["terms"]["rate_bps"] == 1500
    assert received.json()["items"][0]["per_delivered_paisa"] == 15_000

    # No rate of its own: an open invite shows what accepting gives, the deal's terms.
    other = await _ready(client, "Plain")
    plain = await client.post(
        "/v1/market/invites",
        json={"listing_id": listing["id"], "handle": other["handle"]},
        headers=auth_header(shop),
    )
    assert plain.status_code == 201, plain.text
    (seen,) = (await client.get("/v1/market/invites", headers=auth_header(other))).json()["items"]
    assert seen["terms"]["rate_bps"] == 1000 and seen["per_delivered_paisa"] == 10_000
    assert seen["listing"]["slug"] == listing["slug"]
    declined = await client.post(
        f"/v1/market/invites/{seen['id']}/decline", headers=auth_header(other)
    )
    # An answered one shows its own terms only: the deal's may have changed since.
    assert declined.status_code == 200 and declined.json()["terms"] is None

    accepted = await client.post(
        f"/v1/market/invites/{invite.json()['id']}/accept", headers=auth_header(creator)
    )
    assert accepted.status_code == 200, accepted.text
    contract = accepted.json()
    assert contract["terms_origin"] == "PRIVATE" and contract["terms"]["rate_bps"] == 1500
    path = f"/v1/market/contracts/{contract['id']}"

    # Pause needs a reason; only the side that paused resumes.
    no_reason = await client.post(f"{path}/pause", json={}, headers=auth_header(shop))
    assert no_reason.status_code == 422
    paused = await client.post(
        f"{path}/pause", json={"reason": "Out of stock"}, headers=auth_header(shop)
    )
    assert paused.json()["status"] == "PAUSED" and paused.json()["paused_by"] == "SELLER"
    other = await client.post(f"{path}/resume", headers=auth_header(creator))
    assert other.status_code == 403
    resumed = await client.post(f"{path}/resume", headers=auth_header(shop))
    assert resumed.json()["status"] == "ACTIVE"
    ended = await client.post(
        f"{path}/end", json={"reason": "Campaign over"}, headers=auth_header(creator)
    )
    assert ended.json()["status"] == "ENDED" and ended.json()["ended_by"] == "CREATOR"
    assert not ended.json()["links"][0]["active"] and not ended.json()["promo_code"]["active"]


async def test_terms_changes_reach_contracts_by_the_rule(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    contract = (await _take(client, creator, listing)).json()
    terms_path = f"/v1/market/listings/{listing['id']}/terms"
    path = f"/v1/market/contracts/{contract['id']}"

    better = await client.put(
        terms_path, json={"basis": "PERCENT", "rate_bps": 1200}, headers=auth_header(shop)
    )
    assert better.status_code == 200
    now = (await client.get(path, headers=auth_header(creator))).json()
    assert now["terms"]["rate_bps"] == 1200 and now["pending_terms"] is None
    assert now["version"] == 2

    worse = await client.put(
        terms_path, json={"basis": "PERCENT", "rate_bps": 800}, headers=auth_header(shop)
    )
    assert worse.status_code == 200
    now = (await client.get(path, headers=auth_header(creator))).json()
    assert now["terms"]["rate_bps"] == 1200
    assert now["pending_terms"]["rate_bps"] == 800 and now["pending_effective_at"] is not None

    accepted = await client.post(f"{path}/accept-terms", headers=auth_header(creator))
    assert accepted.json()["terms"]["rate_bps"] == 800 and accepted.json()["pending_terms"] is None

    # Ending the listing ends its contracts.
    await client.post(f"/v1/market/listings/{listing['id']}/end", headers=auth_header(shop))
    after = (await client.get(path, headers=auth_header(creator))).json()
    assert after["status"] == "ENDED" and after["end_reason"] == "LISTING_ENDED"


# --------------------------------------------------------------- deal chat ---


async def test_chat_masks_before_a_contract_and_offers_make_one(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    opened = await client.post(
        "/v1/market/threads", json={"listing_id": listing["id"]}, headers=auth_header(creator)
    )
    assert opened.status_code == 200, opened.text
    thread_id = opened.json()["id"]
    sent = await client.post(
        f"/v1/market/threads/{thread_id}/messages",
        json={"body": "Amar number ০১৭১২ ৩৪৫ ৬৭৮, bkash 01812345678, rima@x.com"},
        headers=auth_header(creator),
    )
    assert sent.status_code == 201, sent.text
    assert sent.json()["body_masked"] is True and sent.json()["notice"]["bn"]
    assert "৬৭৮" not in sent.json()["body"] and "rima@x.com" not in sent.json()["body"]

    threads = (await client.get("/v1/market/threads", headers=auth_header(shop))).json()["items"]
    assert threads[0]["unread"] == 1 and threads[0]["counterpart"]["handle"] == creator["handle"]
    history = await client.get(
        f"/v1/market/threads/{thread_id}/messages", headers=auth_header(shop)
    )
    assert history.json()["masking"] is True and history.json()["items"][0]["from"] == "CREATOR"
    threads = (await client.get("/v1/market/threads", headers=auth_header(shop))).json()["items"]
    assert threads[0]["unread"] == 0

    # The seller offers 15%; the creator counters 18%; the seller accepts.
    offer = await client.post(
        f"/v1/market/threads/{thread_id}/offers",
        json={"terms": {"basis": "PERCENT", "rate_bps": 1500}},
        headers=auth_header(shop),
    )
    assert offer.status_code == 201 and offer.json()["offer_state"] == "OPEN"
    own = await client.post(
        f"/v1/market/messages/{offer.json()['id']}/offer/accept", headers=auth_header(shop)
    )
    assert own.status_code == 409
    counter = await client.post(
        f"/v1/market/messages/{offer.json()['id']}/offer/counter",
        json={"terms": {"basis": "PERCENT", "rate_bps": 1800}},
        headers=auth_header(creator),
    )
    assert counter.status_code == 201
    closed = await client.post(
        f"/v1/market/messages/{offer.json()['id']}/offer/accept", headers=auth_header(creator)
    )
    assert closed.json()["code"] == "MARKET_OFFER_CLOSED"
    accepted = await client.post(
        f"/v1/market/messages/{counter.json()['id']}/offer/accept", headers=auth_header(shop)
    )
    assert accepted.status_code == 200, accepted.text
    contract = await client.get(
        f"/v1/market/contracts/{accepted.json()['contract_id']}", headers=auth_header(creator)
    )
    assert contract.json()["source"] == "CUSTOM_OFFER"
    assert contract.json()["terms"]["rate_bps"] == 1800

    # With an ACTIVE contract, contact details pass.
    free = await client.post(
        f"/v1/market/threads/{thread_id}/messages",
        json={"body": "WhatsApp 01712345678"},
        headers=auth_header(shop),
    )
    assert free.json()["body_masked"] is False and "01712345678" in free.json()["body"]

    # The message event tells the recipient, never the text.
    events = await _events(creator["tenant_id"], OutboxTopic.MARKET_MESSAGE_CREATED)
    assert events
    await _handle(events[-1])
    notes = await _notifications(creator["tenant_id"])
    assert notes and "01712345678" not in notes[-1].body + notes[-1].title

    # A third workspace cannot read the thread.
    outsider = await _seller(client)
    hidden = await client.get(
        f"/v1/market/threads/{thread_id}/messages", headers=auth_header(outsider)
    )
    assert hidden.status_code == 404


async def test_an_offer_keeps_the_exact_percentage_and_names_its_limits(
    client: AsyncClient, settings
) -> None:
    """QA-06: 12.34% is 1234 for both sides, the chat says the limits, and the server holds them."""
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    opened = await client.post(
        "/v1/market/threads", json={"listing_id": listing["id"]}, headers=auth_header(creator)
    )
    thread = f"/v1/market/threads/{opened.json()['id']}"
    low, high = settings.market_min_commission_bps, settings.market_max_commission_bps
    for who in (shop, creator):
        page = (await client.get(f"{thread}/messages", headers=auth_header(who))).json()
        assert page["offer_bounds"] == {"min_bps": low, "max_bps": high}

    async def offer(rate: Any) -> Any:
        return await client.post(
            f"{thread}/offers",
            json={"terms": {"basis": "PERCENT", "rate_bps": rate}},
            headers=auth_header(creator),
        )

    for wrong in (low - 1, high + 1, 12.34, -500, "abc", None):
        refused = await offer(wrong)
        assert refused.status_code == 422, (wrong, refused.text)
    page = (await client.get(f"{thread}/messages", headers=auth_header(shop))).json()
    assert page["items"] == []  # nothing the other side could accept

    sent = await offer(1234)
    assert sent.status_code == 201, sent.text
    for who in (shop, creator):
        page = (await client.get(f"{thread}/messages", headers=auth_header(who))).json()
        assert [row["offer_terms"]["rate_bps"] for row in page["items"]] == [1234]
    accepted = await client.post(
        f"/v1/market/messages/{sent.json()['id']}/offer/accept", headers=auth_header(shop)
    )
    assert accepted.status_code == 200, accepted.text
    for who in (shop, creator):
        contract = (
            await client.get(
                f"/v1/market/contracts/{accepted.json()['contract_id']}", headers=auth_header(who)
            )
        ).json()
        assert contract["terms"]["rate_bps"] == 1234
        assert contract["per_delivered_paisa"] == 12_340


# ----------------------------------------------------------------- /go ---


async def _go(
    client: AsyncClient,
    code: str,
    *,
    ua: str = "Mozilla/5.0 (Linux; Android 11) Chrome/120",
    ip: str = "203.0.113.7",
    key: str = "l" * 40,
) -> Any:
    raw = json.dumps({"ip": ip, "ua": ua, "referrer": "https://m.facebook.com/", "vid": "v1"})
    now = int(time.time())
    header = f"t={now},v1={sign(key, now, f'go.{code}.{raw}')}"
    return await client.post(
        f"/v1/public/market/go/{code}",
        content=raw,
        headers={"X-Market-Signature": header, "Content-Type": "application/json"},
    )


async def test_go_checks_the_signature_records_clicks_and_redirects(
    client: AsyncClient, settings, monkeypatch
) -> None:
    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_link_hmac_key", SecretStr("l" * 40))
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    contract = (await _take(client, creator, listing)).json()
    code = contract["links"][0]["code"]

    forged = await _go(client, code, key="z" * 40)
    assert forged.status_code == 401

    # No WhatsApp, Messenger or landing form yet: the storefront fallback.
    fallback = await _go(client, code)
    assert fallback.status_code == 200, fallback.text
    assert fallback.headers["cache-control"] == "no-store"
    assert fallback.json()["kind"] == "FALLBACK"
    assert fallback.json()["url"] == f"/u/{creator['handle']}"
    assert fallback.json()["promo_code"] == contract["promo_code"]["code"]

    await client.patch(
        "/v1/market/settings", json={"whatsapp_number": "01700000001"}, headers=auth_header(shop)
    )
    redirect = await _go(client, code.lower())
    assert redirect.json()["kind"] == "REDIRECT"
    assert redirect.json()["url"].startswith("https://wa.me/8801700000001?text=")
    assert contract["promo_code"]["code"] in redirect.json()["url"]

    preview = await _go(client, code, ua="facebookexternalhit/1.1")
    assert preview.status_code == 200
    async with system_session("test: clicks") as db:
        clicks = (
            await db.scalars(sa.select(MarketLinkClick).order_by(MarketLinkClick.clicked_at))
        ).all()
        mine = [c for c in clicks if str(c.creator_tenant_id) == str(creator["tenant_id"])]
        assert [c.bot_reason for c in mine] == [None, None, "PREVIEW"]
        assert all(len(c.ip_hash) == 32 and "203.0" not in c.ip_hash for c in mine)

    # The first human click tells the creator, once.
    events = [
        e
        for e in await _events(shop["tenant_id"], OutboxTopic.MARKET_CONTRACT_CHANGED)
        if e.payload["event"] == "FIRST_CLICK"
    ]
    assert len(events) == 1
    await _handle(events[0])
    assert [n.payload["params"]["event"] for n in await _notifications(creator["tenant_id"])] == [
        "FIRST_CLICK"
    ]

    unknown = await _go(client, "ZZZZZZZ")
    assert unknown.json()["kind"] == "NOT_FOUND"

    # An ended contract falls back to the storefront and records nothing.
    await client.post(
        f"/v1/market/contracts/{contract['id']}/end",
        json={"reason": "done"},
        headers=auth_header(shop),
    )
    ended = await _go(client, code)
    assert ended.json()["kind"] == "FALLBACK" and ended.json()["promo_code"] is None


async def test_click_flood_is_flagged(client: AsyncClient, settings, monkeypatch) -> None:
    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_link_hmac_key", SecretStr("l" * 40))
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    code = (await _take(client, creator, listing)).json()["links"][0]["code"]
    async with system_session("test: flood") as db:
        contract = await db.scalar(
            sa.select(MarketContract).where(
                MarketContract.creator_tenant_id == uuid.UUID(str(creator["tenant_id"]))
            )
        )
        assert contract is not None
        from app.market.deal_models import MarketTrackingLink
        from app.market.links import ip_hash

        link = await db.scalar(
            sa.select(MarketTrackingLink).where(MarketTrackingLink.contract_id == contract.id)
        )
        assert link is not None
        hashed = ip_hash(settings, "198.51.100.9")
        for _ in range(20):
            db.add(
                MarketLinkClick(
                    seller_tenant_id=contract.seller_tenant_id,
                    creator_tenant_id=contract.creator_tenant_id,
                    link_id=link.id,
                    clicked_at=utc_now() - timedelta(minutes=5),
                    ip_hash=hashed,
                    ua_family="chrome",
                    is_bot=False,
                )
            )
    await _go(client, code, ip="198.51.100.9")
    async with system_session("test: flood check") as db:
        last = await db.scalar(
            sa.select(MarketLinkClick)
            .where(MarketLinkClick.link_id == link.id)
            .order_by(MarketLinkClick.clicked_at.desc())
            .limit(1)
        )
        assert last is not None and last.bot_reason == "CLICK_FLOOD" and last.is_bot


async def test_storefront_lists_live_deals_with_their_order_link(client: AsyncClient) -> None:
    from app.market.projections import sync_creator
    from app.site import config as site_config

    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    contract = (await _take(client, creator, listing)).json()
    async with system_session("test: projections") as db:
        from app.market.projections import sync_listing

        await sync_listing(db, uuid.UUID(listing["id"]))
        await sync_creator(db, uuid.UUID(str(creator["tenant_id"])))
        # One open deal is enough for the site's link; a closed market has none.
        assert (await site_config._counts(db, True))[1] is True
        assert await site_config._counts(db, False) == (
            {"live_deals": None, "creators": None},
            False,
        )
    page = await client.get(f"/v1/public/market/creators/{creator['handle']}")
    assert page.status_code == 200, page.text
    items = page.json()["items"]
    assert [i["slug"] for i in items] == [listing["slug"]]
    assert items[0]["order_code"] == contract["links"][0]["code"]


# --------------------------------------------------------- samples, posts ---


async def test_sample_becomes_a_zero_value_seeding_order(client: AsyncClient, db) -> None:
    shop = await _seller(client)
    listing = await _live(
        client, shop, terms={"basis": "PERCENT", "rate_bps": 1000, "samples_allowed": True}
    )
    creator = await _ready(client)
    body = {
        "name": "Rima Akter",
        "phone": "01700000012",
        "address": "House 1, Road 2, Dhanmondi",
        "district": "Dhaka",
        "consent": False,
    }
    path = f"/v1/market/listings/{listing['id']}/sample-requests"
    refused = await client.post(path, json=body, headers=auth_header(creator))
    assert refused.status_code == 422
    requested = await client.post(
        path, json={**body, "consent": True}, headers=auth_header(creator)
    )
    assert requested.status_code == 201, requested.text
    received = (await client.get("/v1/market/sample-requests", headers=auth_header(shop))).json()
    assert received["items"][0]["district"] == "Dhaka"
    assert "01700000012" not in json.dumps(received) and "Dhanmondi" not in json.dumps(received)

    approved = await client.post(
        f"/v1/market/sample-requests/{requested.json()['id']}/approve", headers=auth_header(shop)
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["state"] == "APPROVED" and approved.json()["order_number"]
    async with system_session("test: seeding order") as sdb:
        order = await sdb.get(Order, uuid.UUID(approved.json()["order_id"]))
        assert order is not None
        assert order.channel == "SEEDING" and order.cod_amount_paisa == 0
    from app.analytics.service import AnalyticsService
    from app.core.context import use_context

    # Counted in the shop's own session (a system session would count every shop).
    with use_context(tenant_id=order.tenant_id):
        count = await AnalyticsService(db).order_count(
            order.business_date - timedelta(days=1), order.business_date + timedelta(days=1)
        )
    assert count == 0
    creator_view = (
        await client.get("/v1/market/sample-requests", headers=auth_header(creator))
    ).json()
    assert creator_view["items"][0]["order_id"] is None


async def test_posts_are_listed_for_the_seller(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _live(client, shop)
    creator = await _ready(client)
    contract = (await _take(client, creator, listing)).json()
    bad = await client.post(
        f"/v1/market/contracts/{contract['id']}/posts",
        json={"platform": "FACEBOOK_PAGE", "url": "https://evil.example/post"},
        headers=auth_header(creator),
    )
    assert bad.status_code == 422
    post = await client.post(
        f"/v1/market/contracts/{contract['id']}/posts",
        json={"platform": "FACEBOOK_PAGE", "url": "facebook.com/rimastyles/posts/1"},
        headers=auth_header(creator),
    )
    assert post.status_code == 201, post.text
    seen = await client.get(f"/v1/market/contracts/{contract['id']}", headers=auth_header(shop))
    assert [p["url"] for p in seen.json()["posts"]] == [post.json()["url"]]
    edited = await client.patch(
        f"/v1/market/contracts/{contract['id']}/promo-code",
        json={"code": "rima-eid"},
        headers=auth_header(creator),
    )
    assert edited.json()["promo_code"] == {"code": "RIMAEID", "editable": False, "active": True}
    twice = await client.patch(
        f"/v1/market/contracts/{contract['id']}/promo-code",
        json={"code": "RIMA2"},
        headers=auth_header(creator),
    )
    assert twice.json()["details"]["reason"] == "edited_once"


async def test_market_pushes_keep_quiet_hours(settings, monkeypatch) -> None:
    from app.notifications import delivery

    dispatcher = delivery.NotificationDispatcher(
        None,  # type: ignore[arg-type]
        settings=settings,
        push=None,  # type: ignore[arg-type]
        sms=None,  # type: ignore[arg-type]
    )
    note = Notification(category="MARKET", tenant_id=uuid.uuid4())
    late = utc_now().replace(hour=17, minute=0)  # 23:00 BDT
    monkeypatch.setattr(delivery, "utc_now", lambda: late)
    reason = await dispatcher._market_limited(note)
    assert reason is not None and "quiet hours" in reason
    other = Notification(category="MONEY", tenant_id=uuid.uuid4())
    assert await dispatcher._market_limited(other) is None
