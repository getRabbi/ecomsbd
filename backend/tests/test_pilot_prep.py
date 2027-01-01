"""Pilot prep: early-access approval without restarts, and test workspaces.

* A creator joins the waitlist with channel links (http(s) only); support lists
  the request (name, email, links, date), approves it, and the same user can
  create a Studio on the next request. Nothing restarts: ``creator_signup_open``
  reads the row. The approval is audited and emailed once.
* Decline keeps sign-up closed; seller-feature rows are listed, not decided.
* ``admin.pilot_manage`` belongs to SUPPORT; a seller session is worth nothing here.
* ``tenants.is_test`` (audited) leaves a workspace out of the admin funnel, the
  public counts and discovery training, and deletes nothing.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.admin.models import AdminPermission, PlatformAdminRole, admin_permissions_for
from app.auth.identities import AuthIdentity, AuthProvider
from app.common.audit import AuditAction, AuditLog
from app.common.feature_flags import FeatureFlag, FlagKey
from app.core.clock import business_date, utc_now
from app.creators.models import CreatorProfile
from app.db.session import session_scope, system_session
from app.discovery.models import DiscoverySample
from app.market.models import MarketPublicCreator
from app.notifications.transport import MockEmailTransport
from app.product_events.models import ProductEventName
from app.product_events.service import ProductEventService
from app.site.models import EarlyAccessRequest
from app.tenants.models import Tenant
from tests.conftest_commerce import signed_in_shop
from tests.hire_support import set_flags
from tests.test_admin import _provision_admin, admin_client, admin_header  # noqa: F401
from tests.test_auth_flow import auth_header, sign_in
from tests.test_market_supply import _phone

pytestmark = pytest.mark.usefixtures("admin_client")


@pytest.fixture(autouse=True)
async def _events_on() -> AsyncIterator[None]:
    # The flag row is committed, so it is removed again: later modules expect it off.
    await set_flags([str(FlagKey.PRODUCT_EVENTS_ENABLED)])
    try:
        yield
    finally:
        async with system_session("test cleanup: product events flag") as db:
            await db.execute(
                sa.delete(FeatureFlag).where(FeatureFlag.key == str(FlagKey.PRODUCT_EVENTS_ENABLED))
            )


@pytest.fixture
def email(monkeypatch: pytest.MonkeyPatch) -> Iterator[MockEmailTransport]:
    from app.api import deps

    transport = MockEmailTransport()
    monkeypatch.setattr(deps, "_email_transport", transport)
    yield transport


async def _join(client: AsyncClient, links: list[str] | None = None) -> dict[str, Any]:
    session = await sign_in(client, _phone())
    body: dict[str, Any] = {"feature": "creator"}
    if links is not None:
        body["channel_links"] = links
    response = await client.post("/v1/early-access", json=body, headers=auth_header(session))
    assert response.status_code == 200, response.text
    return session


async def _give_email(user_id: str, address: str) -> None:
    async with system_session("test: an email identity") as db:
        db.add(
            AuthIdentity(
                user_id=uuid.UUID(user_id),
                provider=str(AuthProvider.SUPABASE),
                provider_subject=str(uuid.uuid4()),
                normalized_email=address,
                email_verified=True,
            )
        )


async def _request_id(user_id: str, feature: str = "creator") -> str:
    async with system_session("test: request id") as db:
        row = await db.scalar(
            sa.select(EarlyAccessRequest.id).where(
                EarlyAccessRequest.user_id == uuid.UUID(user_id),
                EarlyAccessRequest.feature == feature,
            )
        )
    assert row is not None
    return str(row)


async def _queue(client: AsyncClient, **params: str) -> list[dict[str, Any]]:
    response = await client.get("/v1/admin/early-access", params=params, headers=admin_header())
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def _signup_open(client: AsyncClient, session: dict[str, Any]) -> bool:
    me = await client.get("/v1/me", headers=auth_header(session))
    assert me.status_code == 200, me.text
    return bool(me.json()["market_creator_signup"])


# ------------------------------------------------------------- waitlist ---


async def test_the_waitlist_keeps_http_links_only(client: AsyncClient) -> None:
    session = await _join(client, ["youtube.com/@pilot.creator", " https://facebook.com/pilot "])
    listed = (await client.get("/v1/early-access", headers=auth_header(session))).json()["items"]
    assert listed[0]["channel_links"] == [
        "https://youtube.com/@pilot.creator",
        "https://facebook.com/pilot",
    ]
    assert listed[0]["status"] == "PENDING"
    for bad in ("javascript:alert(1)", "ftp://files.example.com/x", "not a link", "x" * 400):
        response = await client.post(
            "/v1/early-access",
            json={"feature": "creator", "channel_links": [bad]},
            headers=auth_header(session),
        )
        assert response.status_code == 422, bad
    too_many = [f"https://example.com/{n}" for n in range(6)]
    response = await client.post(
        "/v1/early-access",
        json={"feature": "creator", "channel_links": too_many},
        headers=auth_header(session),
    )
    assert response.status_code == 422


# -------------------------------------------------------------- decide ---


async def test_approval_opens_the_studio_at_once(
    client: AsyncClient, email: MockEmailTransport
) -> None:
    session = await _join(client, ["https://tiktok.com/@pilot"])
    address = f"pilot-{uuid.uuid4().hex[:8]}@example.com"
    await _give_email(session["user_id"], address)
    request_id = await _request_id(session["user_id"])

    # WP "Two personas": sign-up is always open; the waitlist decides the starting status.
    assert await _signup_open(client, session) is True

    row = next(r for r in await _queue(client, status="PENDING") if r["id"] == request_id)
    assert row["email"] == address
    assert row["channel_links"] == ["https://tiktok.com/@pilot"]
    assert row["decidable"] is True and row["workspaces"] == []

    approved = await client.post(
        f"/v1/admin/early-access/{request_id}/approve",
        json={"reason": "pilot creator"},
        headers=admin_header(),
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "APPROVED" and body["changed"] is True
    assert body["notice"] == {"email": "SENT", "in_app": True}
    assert body["decided_by"].startswith("bootstrap:")
    assert [m.to_address for m in email.sent] == [address]
    assert "/sign-in" in email.sent[0].text_body

    # No restart: the next request reads the approval, and the Studio starts APPROVED.
    listed = (await client.get("/v1/early-access", headers=auth_header(session))).json()["items"]
    assert listed[0]["status"] == "APPROVED"
    created = await client.post(
        "/v1/creators", json={"display_name": "Pilot"}, headers=auth_header(session)
    )
    assert created.status_code == 201, created.text
    me = (await client.get("/v1/me", headers=auth_header(session))).json()
    assert me["network_status"] == "APPROVED"

    again = await client.post(
        f"/v1/admin/early-access/{request_id}/approve", json={}, headers=admin_header()
    )
    assert again.json()["changed"] is False
    assert len(email.sent) == 1
    row = next(r for r in await _queue(client, status="APPROVED") if r["id"] == request_id)
    assert [w["kind"] for w in row["workspaces"]] == ["CREATOR"]

    async with system_session("test: audit") as db:
        audits = (
            await db.scalars(
                sa.select(AuditLog).where(
                    AuditLog.action == str(AuditAction.ADMIN_EARLY_ACCESS_DECIDED),
                    AuditLog.entity_id == request_id,
                )
            )
        ).all()
    assert len(audits) == 1
    assert audits[0].reason == "pilot creator"


async def test_a_user_without_an_email_is_approved_in_the_app(
    client: AsyncClient, email: MockEmailTransport
) -> None:
    session = await _join(client)
    request_id = await _request_id(session["user_id"])
    approved = await client.post(
        f"/v1/admin/early-access/{request_id}/approve", json={}, headers=admin_header()
    )
    assert approved.json()["notice"] == {"email": "NO_EMAIL", "in_app": True}
    assert email.sent == []
    assert await _signup_open(client, session) is True


async def test_decline_keeps_signup_closed_and_seller_rows_are_not_decided(
    client: AsyncClient,
) -> None:
    session = await _join(client)
    request_id = await _request_id(session["user_id"])
    declined = await client.post(
        f"/v1/admin/early-access/{request_id}/decline", json={}, headers=admin_header()
    )
    assert declined.status_code == 200, declined.text
    assert declined.json()["status"] == "DECLINED"
    # WP "Two personas": the Studio can still be made; it starts DECLINED (ask again).
    made = await client.post(
        "/v1/creators", json={"display_name": "Declined"}, headers=auth_header(session)
    )
    assert made.status_code == 201, made.text
    me = (await client.get("/v1/me", headers=auth_header(session))).json()
    assert me["network_status"] == "DECLINED"

    shop = await signed_in_shop(client, _phone())
    await client.post("/v1/early-access", json={"feature": "campaign"}, headers=auth_header(shop))
    seller_row = await _request_id(shop["user_id"], "campaign")
    listed = await _queue(client, feature="campaign")
    assert next(r for r in listed if r["id"] == seller_row)["decidable"] is False
    refused = await client.post(
        f"/v1/admin/early-access/{seller_row}/approve", json={}, headers=admin_header()
    )
    assert refused.status_code == 422
    missing = await client.post(
        f"/v1/admin/early-access/{uuid.uuid4()}/approve", json={}, headers=admin_header()
    )
    assert missing.status_code == 404


async def test_support_decides_and_a_seller_session_cannot(
    client: AsyncClient,
    admin_client: Any,  # noqa: F811 - the imported fixture
) -> None:
    assert AdminPermission.PILOT_MANAGE in admin_permissions_for(PlatformAdminRole.SUPPORT)
    token = "support-pilot-" + "s" * 40
    await _provision_admin(PlatformAdminRole.SUPPORT, token, admin_client, label="pilot-support")
    session = await _join(client)
    request_id = await _request_id(session["user_id"])

    seller = await client.post(
        f"/v1/admin/early-access/{request_id}/approve", json={}, headers=auth_header(session)
    )
    assert seller.status_code == 401
    approved = await client.post(
        f"/v1/admin/early-access/{request_id}/approve", json={}, headers=admin_header(token)
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["decided_by"] == "pilot-support"


# ------------------------------------------------------------ is_test ---


async def _mark(client: AsyncClient, tenant_id: str, is_test: bool) -> dict[str, Any]:
    response = await client.put(
        f"/v1/admin/tenants/{tenant_id}/test",
        json={"is_test": is_test, "reason": "release test account"},
        headers=admin_header(),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _funnel_count(client: AsyncClient, step: str) -> int:
    today = business_date().isoformat()
    response = await client.get(
        "/v1/admin/ops/funnel", params={"from": today, "to": today}, headers=admin_header()
    )
    assert response.status_code == 200, response.text
    return next(s["shops"] for s in response.json()["steps"] if s["name"] == step)


async def test_a_test_shop_leaves_the_funnel_and_keeps_its_data(client: AsyncClient) -> None:
    shop = await signed_in_shop(client, _phone(), shop_name="Pilot Test Shop")
    tenant_id = shop["tenant_id"]
    async with system_session("test: an event") as db:
        await ProductEventService(db).record(
            ProductEventName.FIRST_LISTING, tenant_id=uuid.UUID(tenant_id), dedupe_key="once"
        )
    step = str(ProductEventName.FIRST_LISTING)
    before = await _funnel_count(client, step)
    assert before >= 1

    marked = await _mark(client, tenant_id, True)
    assert marked["is_test"] is True and marked["changed"] is True
    assert await _funnel_count(client, step) == before - 1
    listed = await client.get("/v1/admin/tenants", params={"q": tenant_id}, headers=admin_header())
    assert listed.json()[0]["is_test"] is True
    # The shop still works for its owner.
    assert (await client.get("/v1/me", headers=auth_header(shop))).status_code == 200

    assert (await _mark(client, tenant_id, True))["changed"] is False
    await _mark(client, tenant_id, False)
    assert await _funnel_count(client, step) == before
    async with system_session("test: audit") as db:
        audits = (
            await db.scalars(
                sa.select(AuditLog)
                .where(
                    AuditLog.action == str(AuditAction.ADMIN_TENANT_TEST_MARKED),
                    AuditLog.entity_id == tenant_id,
                )
                # No ORDER BY = any order on PostgreSQL (CI saw [False, True]).
                .order_by(AuditLog.created_at, AuditLog.id)
            )
        ).all()
    assert [a.context["is_test"] for a in audits] == [True, False]

    missing = await client.put(
        f"/v1/admin/tenants/{uuid.uuid4()}/test",
        json={"is_test": True, "reason": "release test account"},
        headers=admin_header(),
    )
    assert missing.status_code == 404


async def test_public_counts_leave_test_creators_out(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.site import config as site_config

    monkeypatch.setattr(site_config, "K_ANON", 0)
    session = await _join(client)
    request_id = await _request_id(session["user_id"])
    await client.post(
        f"/v1/admin/early-access/{request_id}/approve", json={}, headers=admin_header()
    )
    created = await client.post(
        "/v1/creators", json={"display_name": "Pilot"}, headers=auth_header(session)
    )
    assert created.status_code == 201, created.text
    studio = created.json()["tenant_id"]
    async with system_session("test: a public creator") as db:
        profile = await db.scalar(
            sa.select(CreatorProfile.id).where(CreatorProfile.tenant_id == uuid.UUID(studio))
        )
        db.add(
            MarketPublicCreator(
                id=profile, handle=f"p{uuid.uuid4().hex[:10]}", display_name="Pilot"
            )
        )

    async def creators() -> int | None:
        # A tenant-less session, like the public endpoint's.
        async with session_scope() as db:
            return (await site_config._counts(db, True))[0]["creators"]

    before = await creators()
    assert before is not None and before >= 1
    await _mark(client, studio, True)
    assert await creators() == before - 1


async def test_discovery_training_skips_test_viewers(client: AsyncClient) -> None:
    from app.discovery.train import _readiness

    shop = await signed_in_shop(client, _phone())
    real, test = uuid.uuid4(), uuid.UUID(shop["tenant_id"])
    head = f"p{uuid.uuid4().hex[:6]}"
    now = utc_now()
    async with system_session("test: samples") as db:
        for viewer in (real, test, test):
            db.add(
                DiscoverySample(
                    head=head,
                    viewer_tenant_id=viewer,
                    listing_id=uuid.uuid4(),
                    feature_ids=[],
                    label=1,
                    served_at=now,
                )
            )
    window = (now - timedelta(days=1), now + timedelta(days=1))
    assert (await _readiness(head, *window))[0] == 3
    await _mark(client, str(test), True)
    assert (await _readiness(head, *window))[0] == 1
    async with system_session("test: nothing deleted") as db:
        kept = await db.scalar(
            sa.select(sa.func.count())
            .select_from(DiscoverySample)
            .where(DiscoverySample.head == head)
        )
        tenant = await db.get(Tenant, test)
    assert kept == 3 and tenant is not None and tenant.is_test is True
