"""WP "Two personas, one key": network access per workspace (brief B2-B5).

Browsing needs no approval; acting does. A shop that is not approved explores,
opens full profiles and saves shortlists, but inviting and hiring answer
MARKET_DISABLED until support approves it; approval writes the shop's own flag
rows and takes effect on the next request. A creator always gets a workspace,
builds the profile while REQUESTED and is never public until approved. One admin
queue for both kinds; the invite link fast-tracks; the global
``creator_explore_enabled`` row off closes browsing.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.audit import AuditAction
from app.common.feature_flags import FeatureFlag, FlagKey
from app.db.session import system_session
from app.network.service import invite_shop, invite_token, strength_bucket
from app.product_events.models import FUNNEL_STEPS, NETWORK_EVENTS, ProductEvent
from app.tenants.models import NetworkStatus, Tenant
from tests.conftest_commerce import signed_in_shop
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_admin import _provision_admin, admin_client, admin_header  # noqa: F401
from tests.test_auth_flow import auth_header, sign_in
from tests.test_channel_profile import FLAT, _project, _ready
from tests.test_market_supply import _phone, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("admin_client", "market_flags", "hire_fakes", "events_on")


@pytest_asyncio.fixture(name="events_on")
async def events_on_fixture() -> AsyncIterator[None]:
    """First-party events are written only while ``product_events_enabled`` is on."""
    await set_flags([str(FlagKey.PRODUCT_EVENTS_ENABLED)], enabled=True)
    try:
        yield
    finally:
        async with system_session("test cleanup: events flag") as db:
            await db.execute(
                sa.delete(FeatureFlag).where(
                    FeatureFlag.key == str(FlagKey.PRODUCT_EVENTS_ENABLED),
                    FeatureFlag.tenant_id.is_(None),
                )
            )


async def _status(tenant_id: Any) -> str:
    async with system_session("test: network status") as db:
        return str(
            await db.scalar(
                sa.select(Tenant.network_status).where(Tenant.id == uuid.UUID(str(tenant_id)))
            )
        )


async def _events(tenant_id: Any, name: str) -> list[dict[str, Any]]:
    async with system_session("test: events") as db:
        rows = (
            await db.scalars(
                sa.select(ProductEvent.props).where(
                    ProductEvent.tenant_id == uuid.UUID(str(tenant_id)), ProductEvent.name == name
                )
            )
        ).all()
    return [dict(r) for r in rows]


async def _hireable_requested(client: AsyncClient, fakes: Any) -> tuple[dict[str, Any], str]:
    """A creator who signed up with sign-up closed: REQUESTED, profile, channel, rate card."""
    await set_flags([str(FlagKey.MARKET_CREATOR_SIGNUP_ENABLED)], enabled=False)
    try:
        creator, handle, _ = await _ready(client, fakes)
    finally:
        await set_flags([str(FlagKey.MARKET_CREATOR_SIGNUP_ENABLED)], enabled=True)
    card = await client.put(
        "/v1/rate-card", json={"published": True, "packages": [FLAT]}, headers=auth_header(creator)
    )
    assert card.status_code == 200, card.text  # building needs no approval
    await _project(creator)
    return creator, handle


async def _finish_checklist(tenant_id: Any) -> None:
    """R2 R3: the creator items _ready() leaves open (photo, niche, city, receive method)."""
    from app.creators.models import CreatorProfile

    async with system_session("test: finish the verification checklist") as db:
        profile = await db.scalar(
            sa.select(CreatorProfile).where(CreatorProfile.tenant_id == uuid.UUID(str(tenant_id)))
        )
        assert profile is not None
        profile.avatar_key = profile.avatar_key or "market/test/face.jpg"
        profile.niches = profile.niches or ["fashion"]
        profile.audience_districts = profile.audience_districts or ["Dhaka"]
        profile.receive_method_kind = profile.receive_method_kind or "BKASH"
        await db.commit()


async def _decide(client: AsyncClient, tenant_id: Any, verb: str, **body: Any) -> Any:
    return await client.post(
        f"/v1/admin/access-requests/{tenant_id}/{verb}", json=body, headers=admin_header()
    )


def test_network_events_stay_out_of_the_shop_funnel_and_buckets() -> None:
    assert not set(NETWORK_EVENTS) & set(FUNNEL_STEPS)
    assert [strength_bucket(n) for n in (0, 24, 25, 50, 74, 75, 100)] == [
        "0-24",
        "0-24",
        "25-49",
        "50-74",
        "50-74",
        "75-100",
        "75-100",
    ]


def test_invite_tokens_say_which_shop_and_cannot_be_forged(settings: Any) -> None:
    shop = uuid.uuid4()
    token = invite_token(settings, shop)
    assert invite_shop(settings, token) == shop
    other = uuid.uuid4().hex
    assert invite_shop(settings, f"{other}.{token.split('.')[1]}") is None
    assert invite_shop(settings, token[:-1] + ("0" if token[-1] != "0" else "1")) is None
    assert invite_shop(settings, "nonsense") is None and invite_shop(settings, None) is None


async def test_a_creator_waits_for_support_and_then_is_public(
    client: AsyncClient, hire_fakes: Any
) -> None:
    creator, handle = await _hireable_requested(client, hire_fakes)
    async with system_session("test: no photo yet") as db:
        from app.creators.models import CreatorProfile

        await db.execute(
            sa.update(CreatorProfile)
            .where(CreatorProfile.tenant_id == uuid.UUID(str(creator["tenant_id"])))
            .values(avatar_key=None)
        )
    headers = auth_header(creator)
    # R2 R3: a new Studio is not submitted; it submits once the checklist is done.
    assert await _status(creator["tenant_id"]) == NetworkStatus.NONE
    access = (await client.get("/v1/network/access", headers=headers)).json()
    assert access["status"] == "NONE" and access["approved"] is False
    assert access["verification"]["state"] == "NOT_SUBMITTED"
    missing = access["verification"]["missing"]
    # Marketplace V2, D11: a creator submits with a photo.
    assert "photo" in missing and set(missing) <= {
        "photo",
        "name",
        "handle",
        "niche",
        "city",
        "channel",
        "receive_method",
    }
    early = await client.post("/v1/network/verification/submit", headers=headers)
    assert early.status_code == 422, early.text
    assert early.json()["details"]["missing"] == missing
    # Four answers that used to look like one: each says what is missing for itself.
    asked = (await client.get("/v1/network/access", headers=auth_header(creator))).json()
    assert asked["visibility"]["shown"] is False
    # The channel is there already, so it is not asked for.
    assert {"photo", "blue_tick"} <= set(asked["visibility"]["missing"])
    assert "channel" not in asked["visibility"]["missing"]
    assert asked["matching"]["total"] == 6 and "posts" in asked["matching"]["missing"]
    await _finish_checklist(creator["tenant_id"])
    sent = await client.post("/v1/network/verification/submit", headers=headers)
    assert sent.status_code == 200, sent.text
    assert sent.json()["verification"] == {"state": "IN_REVIEW", "missing": [], "reason": None}
    assert await _status(creator["tenant_id"]) == NetworkStatus.REQUESTED

    access = (await client.get("/v1/network/access", headers=headers)).json()
    assert access["status"] == "REQUESTED" and access["approved"] is False
    assert access["checklist"] == {
        "profile_complete": True,
        "channel_connected": True,
        "rate_card": True,
    }
    assert access["strength"]["score"] >= 50 and "photo" not in access["strength"]["missing"]
    assert await _events(creator["tenant_id"], "profile_strength")

    # Not public, and not in Explore, while it waits.
    shop = await signed_in_shop(client, _phone(), shop_name="Waiting Shop")
    explore = await client.get(f"/v1/creators/explore?q={handle}", headers=auth_header(shop))
    assert explore.status_code == 200, explore.text
    assert explore.json()["items"] == []
    public = await client.get(f"/v1/public/market/creators/{handle}")
    assert public.status_code == 404
    opportunities = await client.get("/v1/opportunities", headers=headers)
    assert opportunities.status_code == 200, opportunities.text  # browsing briefs is open
    # Acting towards a shop waits for support: take a deal, message, bid.
    for path in (f"/v1/market/listings/{uuid.uuid4()}/take", "/v1/market/threads"):
        refused = await client.post(path, json={}, headers=headers)
        assert refused.status_code == 403 and refused.json()["code"] == "MARKET_DISABLED", path
    bid = await client.post(f"/v1/opportunities/{uuid.uuid4()}/bids", json={}, headers=headers)
    assert bid.status_code == 403 and bid.json()["code"] == "HIRE_DISABLED"

    approved = await _decide(client, creator["tenant_id"], "verify", reason="good channel")
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED" and approved.json()["changed"] is True
    assert approved.json()["notice"]["in_app"] is True
    again = await _decide(client, creator["tenant_id"], "approve")
    assert again.json()["changed"] is False
    # The Studio reads its own notice (the bell and the centre are not seller-only).
    badge = await client.get("/v1/notifications/unread-count", headers=headers)
    assert badge.status_code == 200 and badge.json()["unread"] >= 1, badge.text
    centre = await client.get("/v1/notifications", headers=headers)
    assert centre.status_code == 200 and centre.json()["items"], centre.text

    shown = await client.get(f"/v1/creators/explore?q={handle}", headers=auth_header(shop))
    assert [c["handle"] for c in shown.json()["items"]] == [handle]
    storefront = await client.get(f"/v1/public/market/creators/{handle}")
    assert storefront.status_code == 200, storefront.text
    channel = storefront.json()["channel"]
    # B4: no rate card packages or availability without a session; the "from" price stays.
    assert channel["rate_card"] is None and channel["availability"] is None
    assert channel["rate_from_paisa"] == 300_000
    signed = await client.get(f"/v1/network/creators/{handle}", headers=auth_header(shop))
    assert signed.status_code == 200, signed.text
    assert signed.json()["channel"]["rate_card"]["packages"][0]["terms"]["price_paisa"] == 300_000
    assert signed.json()["channel"]["availability"]["status"] == "OPEN"
    assert str(creator["tenant_id"]) not in json.dumps(signed.json())
    assert await _events(shop["tenant_id"], "explore_profile_viewed")
    assert await _events(creator["tenant_id"], "network_access_approved") == [{"kind": "creator"}]

    # The creator hides follower counts from public pages; signed-in shops still see them.
    hide = await client.put(
        "/v1/network/public-stats",
        json={"followers": False, "median_views": True},
        headers=headers,
    )
    assert hide.status_code == 200, hide.text
    public_stats = (await client.get(f"/v1/public/market/creators/{handle}")).json()["channel"][
        "stats"
    ]
    assert public_stats and all("followers" not in s for s in public_stats)
    full = (await client.get(f"/v1/network/creators/{handle}", headers=auth_header(shop))).json()
    assert any("followers" in s for s in full["channel"]["stats"])

    # Support withdraws it: gone again at once, the flag rows turned off.
    refused = await _decide(client, creator["tenant_id"], "decline")
    assert refused.status_code == 422  # a decline needs a reason
    withdrawn = await _decide(client, creator["tenant_id"], "decline", reason="fake numbers")
    assert withdrawn.json()["status"] == "DECLINED"
    assert (await client.get(f"/v1/public/market/creators/{handle}")).status_code == 404
    view = (await client.get("/v1/network/access", headers=headers)).json()
    assert view["status"] == "DECLINED" and view["reason"] == "fake numbers"
    async with system_session("test: flag rows") as db:
        rows = (
            await db.scalars(
                sa.select(FeatureFlag).where(
                    FeatureFlag.tenant_id == uuid.UUID(str(creator["tenant_id"]))
                )
            )
        ).all()
    assert rows and not any(r.enabled for r in rows)


async def test_a_shop_browses_first_and_acts_after_approval(
    client: AsyncClient, hire_fakes: Any
) -> None:
    creator, handle, _ = await _ready(client, hire_fakes)  # sign-up open: approved at once
    assert await _status(creator["tenant_id"]) == NetworkStatus.APPROVED
    await client.put(
        "/v1/rate-card", json={"published": True, "packages": [FLAT]}, headers=auth_header(creator)
    )
    await _project(creator)

    shop = await signed_in_shop(client, _phone(), shop_name="Sita Test Shop")
    headers = auth_header(shop)
    assert (await client.get("/v1/network/access", headers=headers)).json()["status"] == "NONE"
    me = (await client.get("/v1/me", headers=headers)).json()
    assert me["network_status"] == "NONE" and me["network_browse"] is True
    assert me["market_creator_signup"] is True

    # Browse: Explore (with its niche filter), the full profile, a shortlist, the founding rail.
    niches = await client.get("/v1/market/categories", headers=headers)
    assert niches.status_code == 200 and niches.json()["items"], niches.text
    found = await client.get(f"/v1/creators/explore?q={handle}", headers=headers)
    assert [c["handle"] for c in found.json()["items"]] == [handle]
    profile = await client.get(f"/v1/network/creators/{handle}", headers=headers)
    assert profile.status_code == 200
    made = await client.post("/v1/shortlists", json={"name": "Eid"}, headers=headers)
    assert made.status_code == 201, made.text
    saved = await client.post(
        f"/v1/shortlists/{made.json()['id']}/items", json={"handle": handle}, headers=headers
    )
    assert saved.status_code == 201, saved.text
    assert await _events(shop["tenant_id"], "shortlist_saved")
    # A first save makes the list and its item in one request.
    one = await client.post(
        "/v1/shortlists", json={"name": "Puja", "handle": handle}, headers=headers
    )
    assert one.status_code == 201, one.text
    assert [i["creator"]["handle"] for i in one.json()["items"]] == [handle]
    founding = (await client.get("/v1/network/founding", headers=headers)).json()
    assert founding["approved_creators"] >= 1 and isinstance(founding["invite_panel"], bool)

    # Act: refused until approved.
    hire = await client.get("/v1/hire/campaigns", headers=headers)
    assert hire.status_code == 403 and hire.json()["code"] == "MARKET_DISABLED"

    asked = await client.post(
        "/v1/network/access/request", json={"note": "We sell panjabi"}, headers=headers
    )
    assert asked.status_code == 200, asked.text
    assert asked.json()["status"] == "REQUESTED" and asked.json()["note"] == "We sell panjabi"
    assert await _events(shop["tenant_id"], "network_access_requested") == [{"kind": "seller"}]

    queue = await client.get(
        "/v1/admin/access-requests", params={"kind": "SELLER"}, headers=admin_header()
    )
    assert queue.status_code == 200, queue.text
    row = next(i for i in queue.json()["items"] if i["tenant_id"] == shop["tenant_id"])
    assert row["note"] == "We sell panjabi" and row["status"] == "REQUESTED"
    assert (await client.get("/v1/admin/access-requests", headers=headers)).status_code == 401

    approved = await _decide(client, shop["tenant_id"], "approve")
    assert approved.status_code == 200, approved.text
    hire = await client.get("/v1/hire/campaigns", headers=headers)
    assert hire.status_code == 200, hire.text  # next request, no restart
    me = (await client.get("/v1/me", headers=headers)).json()
    assert me["network_status"] == "APPROVED" and me["market_available"] is True
    async with system_session("test: audit") as db:
        from app.common.audit import AuditLog

        audits = (
            await db.scalars(
                sa.select(AuditLog).where(
                    AuditLog.action == str(AuditAction.ADMIN_NETWORK_ACCESS_DECIDED),
                    AuditLog.entity_id == str(shop["tenant_id"]),
                )
            )
        ).all()
    assert len(audits) == 1


async def test_invite_link_fast_tracks_and_test_creators_stay_with_test_shops(
    client: AsyncClient, hire_fakes: Any
) -> None:
    shop = await signed_in_shop(client, _phone(), shop_name="Inviting Shop")
    link = await client.post("/v1/network/invite-link", headers=auth_header(shop))
    assert link.status_code == 200, link.text
    token = link.json()["token"]
    assert link.json()["url"].endswith(f"/studio?invite={token}")
    assert await _events(shop["tenant_id"], "invite_link_created")

    await set_flags([str(FlagKey.MARKET_CREATOR_SIGNUP_ENABLED)], enabled=False)
    try:
        invited = await sign_in(client, _phone())
        made = await client.post(
            "/v1/creators",
            json={"display_name": "Invited Rima", "invite": token},
            headers=auth_header(invited),
        )
        assert made.status_code == 201, made.text
        plain = await sign_in(client, _phone())
        forged = await client.post(
            "/v1/creators",
            json={"display_name": "Forged Link", "invite": token[:-2] + "zz"},
            headers=auth_header(plain),
        )
        assert forged.status_code == 201  # a bad link records nothing; sign-up goes on
    finally:
        await set_flags([str(FlagKey.MARKET_CREATOR_SIGNUP_ENABLED)], enabled=True)
    invited_id = made.json()["tenant_id"]
    # R2 R3: not submitted until it asks; the old app builds' request still works.
    assert await _status(invited_id) == NetworkStatus.NONE
    asked = await client.post("/v1/network/access/request", json={}, headers=auth_header(invited))
    assert asked.status_code == 200, asked.text
    assert await _status(invited_id) == NetworkStatus.REQUESTED
    assert await _events(invited_id, "invited_creator_signed_up")

    queue = await client.get(
        "/v1/admin/access-requests",
        params={"kind": "CREATOR", "invited": "true"},
        headers=admin_header(),
    )
    ids = [i["tenant_id"] for i in queue.json()["items"]]
    assert invited_id in ids and forged.json()["tenant_id"] not in ids
    row = next(i for i in queue.json()["items"] if i["tenant_id"] == invited_id)
    assert row["invited_by"]["name"] == "Inviting Shop" and row["complete"] is False
    incomplete = await client.get(
        "/v1/admin/access-requests",
        params={"kind": "CREATOR", "complete": "true"},
        headers=admin_header(),
    )
    assert invited_id not in [i["tenant_id"] for i in incomplete.json()["items"]]

    # A test workspace's creator is shown to test shops only.
    creator, handle, _ = await _ready(client, hire_fakes)
    await client.put(
        "/v1/rate-card", json={"published": True, "packages": [FLAT]}, headers=auth_header(creator)
    )
    await _project(creator)
    for tenant_id in (creator["tenant_id"],):
        marked = await client.put(
            f"/v1/admin/tenants/{tenant_id}/test",
            json={"is_test": True, "reason": "release test account"},
            headers=admin_header(),
        )
        assert marked.status_code == 200
    real = await client.get(f"/v1/creators/explore?q={handle}", headers=auth_header(shop))
    assert real.json()["items"] == []
    assert (
        await client.get(f"/v1/network/creators/{handle}", headers=auth_header(shop))
    ).status_code == 404
    await client.put(
        f"/v1/admin/tenants/{shop['tenant_id']}/test",
        json={"is_test": True, "reason": "release test account"},
        headers=admin_header(),
    )
    test_view = await client.get(f"/v1/creators/explore?q={handle}", headers=auth_header(shop))
    assert [c["handle"] for c in test_view.json()["items"]] == [handle]


async def test_brands_for_creators_and_the_kill_switch(
    client: AsyncClient, hire_fakes: Any
) -> None:
    shop = await signed_in_shop(client, _phone(), shop_name="Brand Shop")
    assert (await _decide(client, shop["tenant_id"], "approve")).status_code == 200
    hidden = await signed_in_shop(client, _phone(), shop_name="Unapproved Shop")
    creator, _handle, _ = await _ready(client, hire_fakes)
    headers = auth_header(creator)

    brands = await client.get("/v1/network/brands", headers=headers)
    assert brands.status_code == 200, brands.text
    ids = [b["id"] for b in brands.json()["items"]]
    assert shop["tenant_id"] in ids and hidden["tenant_id"] not in ids
    one = await client.get(f"/v1/network/brands/{shop['tenant_id']}", headers=headers)
    assert one.status_code == 200 and one.json()["name"] == "Brand Shop"
    assert one.json()["delivered_band"] is None  # below k = 5 nothing is shown
    assert (
        await client.get(f"/v1/network/brands/{hidden['tenant_id']}", headers=headers)
    ).status_code == 404
    followed = await client.post(f"/v1/network/brands/{shop['tenant_id']}/follow", headers=headers)
    assert followed.status_code == 204
    again = await client.get(f"/v1/network/brands/{shop['tenant_id']}", headers=headers)
    assert again.json()["following"] is True
    assert (
        await client.get("/v1/network/brands", headers=auth_header(shop))
    ).status_code == 403  # a shop has no Brands

    await set_flags([str(FlagKey.CREATOR_EXPLORE_ENABLED)], enabled=False)
    try:
        closed = await client.get("/v1/creators/explore", headers=auth_header(hidden))
        assert closed.status_code == 403 and closed.json()["code"] == "HIRE_DISABLED"
        assert (await client.get("/v1/network/brands", headers=headers)).status_code == 403
        me = (await client.get("/v1/me", headers=auth_header(hidden))).json()
        assert me["network_browse"] is False
    finally:
        await set_flags([str(FlagKey.CREATOR_EXPLORE_ENABLED)], enabled=True)


async def test_a_shop_verifies_with_its_checklist_and_staff_can_ask_for_changes(
    client: AsyncClient,
) -> None:
    """R2 R3: a new shop builds its profile unverified, submits once the checklist is
    done, and staff verify or ask for changes (with a reason)."""
    from app.market.models import SellerMarketSettings

    shop = await signed_in_shop(client, _phone(), shop_name="Verify Me Shop")
    headers = auth_header(shop)
    view = (await client.get("/v1/network/access", headers=headers)).json()["verification"]
    assert view["state"] == "NOT_SUBMITTED" and view["reason"] is None
    assert "page_or_website" in view["missing"] and "logo" in view["missing"]
    early = await client.post("/v1/network/verification/submit", headers=headers)
    assert early.status_code == 422 and early.json()["details"]["missing"] == view["missing"]

    # The shop profile saves before verification; a public page does not.
    saved = await client.patch(
        "/v1/market/settings",
        json={"facebook_page": "https://facebook.com/verifyme", "whatsapp_number": "01712345678"},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    public = await client.patch(
        "/v1/market/settings", json={"public_page_enabled": True}, headers=headers
    )
    assert public.status_code == 403 and public.json()["code"] == "MARKET_DISABLED"
    async with system_session("test: a logo") as db:
        row = await db.scalar(
            sa.select(SellerMarketSettings).where(
                SellerMarketSettings.tenant_id == uuid.UUID(str(shop["tenant_id"]))
            )
        )
        assert row is not None
        row.logo_key = "test/logo.png"
        await db.commit()

    sent = await client.post("/v1/network/verification/submit", headers=headers)
    assert sent.status_code == 200, sent.text
    assert sent.json()["verification"] == {"state": "IN_REVIEW", "missing": [], "reason": None}
    me = (await client.get("/v1/me", headers=headers)).json()
    assert me["network_features"]["deals"] in ("PENDING", "EARLY_ACCESS")

    no_reason = await _decide(client, shop["tenant_id"], "request-changes")
    assert no_reason.status_code == 422
    changes = await _decide(client, shop["tenant_id"], "request-changes", reason="Add a logo")
    assert changes.status_code == 200 and changes.json()["status"] == "DECLINED", changes.text
    view = (await client.get("/v1/network/access", headers=headers)).json()["verification"]
    assert view == {"state": "NEEDS_CHANGES", "missing": [], "reason": "Add a logo"}

    again = await client.post("/v1/network/verification/submit", headers=headers)
    assert again.json()["verification"]["state"] == "IN_REVIEW"
    verified = await _decide(client, shop["tenant_id"], "verify")
    assert verified.status_code == 200 and verified.json()["status"] == "APPROVED"
    view = (await client.get("/v1/network/access", headers=headers)).json()["verification"]
    assert view["state"] == "VERIFIED" and view["reason"] is None
    queue = await client.get(
        "/v1/admin/access-requests",
        params={"kind": "SELLER", "status": "APPROVED", "test": "false"},
        headers=admin_header(),
    )
    row = next(i for i in queue.json()["items"] if i["tenant_id"] == shop["tenant_id"])
    assert row["missing"] == [] and row["is_test"] is False


async def test_a_verified_creator_without_a_photo_is_told_why_no_shop_sees_them(
    client: AsyncClient,
) -> None:
    """The rule is the lists' own (``shown_to_shops``), so the two cannot say different things."""
    from app.creator_profiles import explore
    from app.creators.models import CreatorProfile
    from app.market.projections import sync_creator
    from tests.test_market_deals import _ready

    creator = await _ready(client, "Has The Tick")
    tenant = uuid.UUID(str(creator["tenant_id"]))

    async def told(**changes: Any) -> tuple[bool, list[str], bool]:
        async with system_session("test: a part of the profile") as db:
            await db.execute(
                sa.update(CreatorProfile)
                .where(CreatorProfile.tenant_id == tenant)
                .values(**({"avatar_key": "market/me.png", "storefront_enabled": True} | changes))
            )
            await sync_creator(db, tenant)
            found = {r.handle for r in await explore.load(db)}
        view = (await client.get("/v1/network/access", headers=auth_header(creator))).json()
        said = view["visibility"]
        return said["shown"], said["missing"], creator["handle"] in found

    assert await told() == (True, [], True)
    assert await told(avatar_key=None) == (False, ["photo"], False)
    assert await told(storefront_enabled=False) == (False, ["public_page"], False)
