"""Real-user QA Q-1 (a72001): Settings name/phone, deal defaults, the note on
creator statements, and the shop's first-published date for "New shops" (L10)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.auth.identities import AuthIdentity, AuthProvider
from app.common.audit import AuditAction
from app.db.session import system_session
from app.market.models import MarketListing, MarketPublicListing
from tests.conftest_commerce import signed_in_shop
from tests.test_auth_flow import auth_header
from tests.test_listings import _with_product
from tests.test_market_attribution import _deal
from tests.test_market_deals import _live
from tests.test_market_money import _issue, _released, _statement
from tests.test_market_supply import _phone, _project, _seller, market_flags  # noqa: F401


async def _give_email_identity(user_id: Any) -> None:
    async with system_session("test: an email identity") as db:
        db.add(
            AuthIdentity(
                user_id=uuid.UUID(str(user_id)),
                provider=AuthProvider.GOOGLE,
                provider_subject=f"google-{uuid.uuid4().hex}",
                normalized_email=f"{uuid.uuid4().hex[:10]}@example.com",
                email_verified=True,
            )
        )
        await db.commit()


async def test_name_and_phone_change_from_settings(client: AsyncClient) -> None:
    shop = await signed_in_shop(client, _phone(), shop_name="Name Shop")
    headers = auth_header(shop)

    renamed = await client.patch(
        "/v1/account/profile", json={"display_name": "  রহিম   উদ্দিন "}, headers=headers
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["display_name"] == "রহিম উদ্দিন"
    assert (await client.get("/v1/me", headers=headers)).json()["display_name"] == "রহিম উদ্দিন"
    short = await client.patch("/v1/account/profile", json={"display_name": " a "}, headers=headers)
    assert short.status_code == 422 and short.json()["details"]["field"] == "display_name"

    # An OTP-only account signs in with its phone: Settings cannot move it.
    otp_only = await client.patch(
        "/v1/account/profile", json={"phone": "01711111111"}, headers=headers
    )
    assert otp_only.status_code == 403
    assert otp_only.json()["details"]["reason"] == "sign_in_phone"

    await _give_email_identity(shop["user_id"])
    bad = await client.patch("/v1/account/profile", json={"phone": "12345"}, headers=headers)
    assert bad.status_code == 422 and bad.json()["details"]["field"] == "phone"
    new_number = _phone()
    moved = await client.patch("/v1/account/profile", json={"phone": new_number}, headers=headers)
    assert moved.status_code == 200, moved.text
    assert moved.json()["masked_phone"] == f"*******{new_number[-2:]}"
    assert (
        (await client.get("/v1/me", headers=headers))
        .json()["masked_phone"]
        .endswith(new_number[-2:])
    )

    other = await signed_in_shop(client, _phone(), shop_name="Other Shop")
    await _give_email_identity(other["user_id"])
    taken = await client.patch(
        "/v1/account/profile", json={"phone": new_number}, headers=auth_header(other)
    )
    assert taken.status_code == 409 and taken.json()["details"]["reason"] == "taken"

    async with system_session("test: audit rows") as db:
        from app.common.audit import AuditLog

        rows = (
            await db.scalars(
                sa.select(AuditLog).where(
                    AuditLog.action == AuditAction.USER_PROFILE_CHANGED,
                    AuditLog.entity_id == str(shop["user_id"]),
                )
            )
        ).all()
    assert {field for row in rows for field in row.context["fields"]} == {"display_name", "phone"}
    assert all(new_number not in str(row.context) for row in rows)


@pytest.mark.usefixtures("market_flags")
async def test_deal_defaults_apply_to_new_listings_only(client: AsyncClient) -> None:
    shop = await _seller(client)
    headers = auth_header(shop)
    before = (await _with_product(client, shop)).json()
    assert before["deal_mode"] == "OPEN"
    assert (await client.get("/v1/market/settings", headers=headers)).json()[
        "default_deal_mode"
    ] == "OPEN"

    wrong = await client.patch(
        "/v1/market/settings", json={"default_deal_mode": "MAYBE"}, headers=headers
    )
    assert wrong.status_code == 422
    saved = await client.patch(
        "/v1/market/settings",
        json={"default_deal_mode": "APPROVAL", "payout_note": "  বিকাশে প্রতি রবিবার\nThanks "},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["default_deal_mode"] == "APPROVAL"
    assert saved.json()["payout_note"] == "বিকাশে প্রতি রবিবার\nThanks"

    after = (await _with_product(client, shop)).json()
    assert after["deal_mode"] == "APPROVAL"
    kept = (await client.get(f"/v1/market/listings/{before['id']}", headers=headers)).json()
    assert kept["deal_mode"] == "OPEN"
    long_note = await client.patch(
        "/v1/market/settings", json={"payout_note": "x" * 301}, headers=headers
    )
    assert long_note.status_code == 422


@pytest.mark.usefixtures("market_flags")
async def test_the_payout_note_shows_on_both_sides_of_a_statement(
    client: AsyncClient, db: Any, settings: Any
) -> None:
    deal = await _deal(client)
    await _released(client, db, settings, deal, "01700000071")
    statement_id = await _issue(settings, deal, days=1)
    assert statement_id is not None
    assert (await _statement(client, deal["shop"], statement_id))["payout_note"] is None
    await client.patch(
        "/v1/market/settings",
        json={"payout_note": "bKash every Sunday"},
        headers=auth_header(deal["shop"]),
    )
    for who in (deal["shop"], deal["creator"]):
        assert (await _statement(client, who, statement_id))["payout_note"] == "bKash every Sunday"


@pytest.mark.usefixtures("market_flags")
async def test_public_listings_carry_the_shops_first_published_date(client: AsyncClient) -> None:
    shop = await _seller(client)
    first = await _live(client, shop)
    second = await _live(client, shop)
    for listing in (first, second):
        await _project(listing["id"])
    async with system_session("test: projections") as db:
        published = await db.scalar(
            sa.select(sa.func.min(MarketListing.published_at)).where(
                MarketListing.tenant_id == uuid.UUID(str(shop["tenant_id"]))
            )
        )
        rows = (
            await db.scalars(
                sa.select(MarketPublicListing).where(
                    MarketPublicListing.id.in_([uuid.UUID(first["id"]), uuid.UUID(second["id"])])
                )
            )
        ).all()
    assert published is not None and len(rows) == 2
    assert {row.shop_first_published_at for row in rows} == {published}
