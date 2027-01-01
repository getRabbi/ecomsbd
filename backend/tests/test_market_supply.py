"""V5 Phase M1: creators, listings, terms, moderation, projections, public API.

* WP-M1.1 creator workspace (flag, one per user, session switch), handle rules,
  30-day change limit and 90-day redirect, channels (declared vs verified),
  onboarding steps, creator terms.
* WP-M1.2 taxonomy, listings from products (cost never copied), terms versions
  with bounds and improvement/reduction, publish → moderation → ACTIVE or held,
  admin decisions, ``market_active_listings``.
* WP-M1.3 copilot (fake model, schema violations discarded, cached), content
  kit preview for creators, advisor numbers from Appendix A.
* WP-M1.4 projections (whitelisted columns), public API (flag, key, cache,
  redirects, storefront with no contracts).
* Isolation: another shop gets 404 for a listing; seller and creator routes
  refuse the other kind.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

import app.market.jobs  # noqa: F401  (registers the market handlers, as the worker does)
from app.common.feature_flags import FeatureFlag, FlagKey, FlagScope
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.config import AppEnv, Settings
from app.creators.models import CreatorChannel, CreatorProfile, MarketHandleRedirect
from app.creators.service import CREATOR_TERMS_VERSION
from app.db.base import Base
from app.db.session import system_session
from app.market.advisor import AdviceInputs, advise, break_even, margin_per_delivered
from app.market.ai import FakeMarketAiClient, set_market_ai_client
from app.market.listings import SELLER_TERMS_VERSION, guess_category, slugify
from app.market.models import PUBLIC_PROJECTION_MODELS, MarketListing, MarketPublicListing
from app.market.projections import band, sync_creator, sync_listing, sync_seller
from app.market.taxonomy import get_taxonomy
from app.market.terms import TermsChange, TermsV1, check_bounds, classify
from app.realtime.topics import SILENT_TABLES, TABLE_TOPICS
from app.worker.jobs import HANDLERS
from tests.conftest_commerce import create_product, signed_in_shop
from tests.test_admin import admin_client, admin_header  # noqa: F401  (a fixture)
from tests.test_auth_flow import auth_header, sign_in


def _phone() -> str:
    return f"017{uuid.uuid4().int % 100_000_000:08d}"


# ---------------------------------------------------------------- fixtures ---

_GLOBAL = (
    str(FlagKey.MARKET_CREATOR_SIGNUP_ENABLED),
    str(FlagKey.MARKET_PUBLIC_ENABLED),
    str(FlagKey.MARKET_AI_COPILOT_ENABLED),
)


@pytest_asyncio.fixture
async def market_flags(settings, monkeypatch) -> AsyncIterator[None]:
    """Creator sign-up, the public network and AI on, globally; an IP key set."""
    from app.core.config import get_settings

    # The API reads get_settings(), a new object once any earlier test reset
    # the settings cache (admin and payment fixtures do): patch both.
    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_ip_hash_key", SecretStr("k" * 40))

    async def _remove() -> None:
        async with system_session("test cleanup: market flags") as db:
            await db.execute(
                sa.delete(FeatureFlag).where(
                    FeatureFlag.key.in_([*_GLOBAL, str(FlagKey.MARKET_ENABLED)])
                )
            )

    await _remove()
    async with system_session("test fixture: market flags") as db:
        for key in _GLOBAL:
            db.add(FeatureFlag(key=key, enabled=True, rollout_percentage=100))
    try:
        yield
    finally:
        await _remove()


async def _market_on(tenant_id: str) -> None:
    async with system_session("test fixture: market flag") as db:
        db.add(
            FeatureFlag(
                key=str(FlagKey.MARKET_ENABLED),
                scope=FlagScope.TENANT,
                tenant_id=uuid.UUID(tenant_id),
                enabled=True,
            )
        )


async def _seller(client: AsyncClient, *, join: bool = True) -> dict[str, Any]:
    shop = await signed_in_shop(client, _phone(), shop_name="Noor Fashion")
    await _market_on(str(shop["tenant_id"]))
    if join:
        response = await client.post(
            "/v1/market/settings/join",
            json={"version": SELLER_TERMS_VERSION},
            headers=auth_header(shop),
        )
        assert response.status_code == 200, response.text
    return shop


async def _creator(client: AsyncClient, name: str = "Rima Styles") -> dict[str, Any]:
    session = await sign_in(client, _phone())
    response = await client.post(
        "/v1/creators", json={"display_name": name}, headers=auth_header(session)
    )
    assert response.status_code == 201, response.text
    return {**session, **response.json()}


async def _listing(client: AsyncClient, shop: dict[str, Any], **product: Any) -> dict[str, Any]:
    item = await create_product(
        client,
        shop,
        name=product.pop("name", "Cotton Panjabi"),
        cost_paisa=product.pop("cost_paisa", 55_000),
        price_paisa=product.pop("price_paisa", 100_000),
        description=product.pop("description", "Soft cotton panjabi for Eid"),
    )
    response = await client.post(
        "/v1/market/listings/from-product",
        json={"product_id": item["id"], **product},
        headers=auth_header(shop),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _project(listing_id: str) -> None:
    async with system_session("test: projection") as db:
        await sync_listing(db, uuid.UUID(listing_id))


async def _photo(creator: dict[str, Any]) -> None:
    """A shop meets no creator without a photo in a list (seller final, D7)."""
    async with system_session("test: a creator's photo") as db:
        await db.execute(
            sa.update(CreatorProfile)
            .where(CreatorProfile.tenant_id == uuid.UUID(str(creator["tenant_id"])))
            .values(avatar_key="market/test/face.jpg")
        )


async def _onboard(client: AsyncClient, creator: dict[str, Any], handle: str) -> None:
    await _photo(creator)
    headers = auth_header(creator)
    steps = [
        ("PATCH", "/v1/market/creator/profile", {"handle": handle}),
        (
            "PATCH",
            "/v1/market/creator/profile",
            {"niches": ["mens-fashion", "beauty-skincare", "kids"]},
        ),
        (
            "POST",
            "/v1/market/creator/channels",
            {
                "platform": "FACEBOOK_PAGE",
                "url": "facebook.com/rimastyles",
                "followers_declared": 12000,
            },
        ),
        ("PATCH", "/v1/market/creator/profile", {"audience_districts": ["Dhaka", "Chattogram"]}),
        ("POST", "/v1/market/creator/terms", {"version": CREATOR_TERMS_VERSION}),
    ]
    for method, path, body in steps:
        response = await client.request(method, path, json=body, headers=headers)
        assert response.status_code in (200, 201), response.text


# ----------------------------------------------------------- pure / units ---


def test_taxonomy_has_the_spec_categories_and_prohibited_list() -> None:
    taxonomy = get_taxonomy()
    listable = {c.slug for c in taxonomy.listable()}
    assert {
        "womens-fashion",
        "mens-fashion",
        "kids",
        "beauty-skincare",
        "health-personal-care",
        "gadgets-accessories",
        "home-kitchen",
        "food-groceries",
        "books-stationery",
        "sports-fitness",
        "jewellery-watches",
        "crafts-local",
    } == listable
    prohibited = {c.slug for c in taxonomy.categories if c.prohibited}
    assert {"weapons", "drugs", "prescription-medicines", "counterfeit", "gambling"} <= prohibited
    assert taxonomy.prohibited_hits("Master copy watch, 1st copy") == ["master copy", "1st copy"]
    assert taxonomy.prohibited_hits("ইয়াবা পাওয়া যায়") == ["ইয়াবা"]
    # Whole words only: "gunny bag" is not a gun.
    assert taxonomy.prohibited_hits("Jute gunny bag") == []
    assert guess_category("Cotton Panjabi", None) == "mens-fashion"
    assert guess_category("শাড়ি", None) == "womens-fashion"


def test_slugs_are_url_safe_and_unique_enough() -> None:
    first, second = slugify("Cotton Panjabi — Eid!"), slugify("Cotton Panjabi — Eid!")
    assert first.startswith("cotton-panjabi-eid-") and first != second
    assert slugify("পাঞ্জাবি").startswith("deal-")


def test_terms_shape_bounds_and_change_classification(settings) -> None:
    base = TermsV1.model_validate({"basis": "PERCENT", "rate_bps": 1000})
    assert check_bounds(base, price_paisa=100_000, settings=settings) == []
    assert "rate_bps_out_of_bounds" in check_bounds(
        TermsV1.model_validate({"rate_bps": 300}), price_paisa=100_000, settings=settings
    )
    # 10% of ৳200 is ৳20, below the ৳30 minimum commission.
    assert "commission_below_minimum" in check_bounds(base, price_paisa=20_000, settings=settings)
    with pytest.raises(ValueError):
        TermsV1.model_validate({"basis": "FIXED"})
    with pytest.raises(ValueError):
        TermsV1.model_validate(
            {
                "rate_bps": 1000,
                "tiers": [
                    {"min_delivered_in_month": 20, "rate_bps": 1200},
                    {"min_delivered_in_month": 10, "rate_bps": 1500},
                ],
            }
        )
    with pytest.raises(ValueError):
        TermsV1.model_validate({"rate_bps": 1000, "customer_discount_bps": 3500})
    higher = TermsV1.model_validate({"rate_bps": 1200})
    lower = TermsV1.model_validate({"rate_bps": 800})
    assert classify(None, base, price_paisa=100_000) is TermsChange.NEW
    assert classify(base, higher, price_paisa=100_000) is TermsChange.IMPROVEMENT
    assert classify(base, lower, price_paisa=100_000) is TermsChange.REDUCTION
    mixed = TermsV1.model_validate({"rate_bps": 1500, "attribution_window_days": 3})
    assert classify(base, mixed, price_paisa=100_000) is TermsChange.REDUCTION
    assert classify(base, base, price_paisa=100_000) is TermsChange.NEUTRAL


def test_advisor_reproduces_appendix_a() -> None:
    inputs = AdviceInputs(
        price_paisa=100_000,
        cost_paisa=55_000,
        delivery_charge_paisa=9_000,
        cod_fee_paisa=1_000,
        return_loss_paisa=11_000,
        delivery_rate=0.7,
        fee_share=0.2,
    )
    assert margin_per_delivered(inputs, 1000) == 23_000  # ৳230
    assert round(break_even(inputs, 1000) or 0, 3) == 0.324
    # A.2: M = 0.35, phi = 0.2 → 8.3% / 10.9% / 14.6%.
    advice = advise(inputs, min_bps=500, max_bps=5000)
    assert (advice.suggested_low_bps, advice.suggested_bps, advice.suggested_high_bps) == (
        833,
        1094,
        1458,
    )
    clamped = advise(inputs, min_bps=1000, max_bps=1200)
    assert (clamped.suggested_low_bps, clamped.suggested_high_bps) == (1000, 1200)


def test_bands_hide_counts_below_five() -> None:
    assert [band(n) for n in (None, 0, 4, 5, 9, 10, 30, 60, 200)] == [
        None,
        None,
        None,
        "5+",
        "5+",
        "10+",
        "25+",
        "50+",
        "100+",
    ]


def test_public_projections_have_no_private_columns() -> None:
    """§1.5 item 10: the projection whitelist."""
    forbidden = ("cost", "margin", "phone", "address", "customer", "payout", "account", "tenant")
    for model in PUBLIC_PROJECTION_MODELS:
        for column in model.__table__.columns:
            assert not any(word in column.name for word in forbidden), (
                model.__tablename__,
                column.name,
            )


def test_every_new_table_has_a_realtime_rule() -> None:
    tables = [
        "creator_profiles",
        "creator_channels",
        "market_follows",
        "market_listings",
        "market_listing_terms",
        "seller_market_settings",
        "market_handle_redirects",
        "market_public_listings",
        "market_public_creators",
        "market_public_sellers",
    ]
    for table in tables:
        assert table in Base.metadata.tables, table
        assert table in TABLE_TOPICS or table in SILENT_TABLES, table


def test_the_platform_ai_day_has_a_cap() -> None:
    local = Settings(app_env=AppEnv.LOCAL)
    assert local.market_ai_daily_global_cap == 500


# ------------------------------------------------------- creator workspace ---


async def test_creator_signup_without_the_flag_waits_for_support(client: AsyncClient) -> None:
    # WP "Two personas": sign-up always makes a Studio; without open sign-up it is
    # not verified: not submitted until the creator submits its checklist (R2 R3).
    session = await sign_in(client, _phone())
    response = await client.post(
        "/v1/creators", json={"display_name": "Rima"}, headers=auth_header(session)
    )
    assert response.status_code == 201, response.text
    me = (await client.get("/v1/me", headers=auth_header(session))).json()
    assert me["network_status"] == "NONE"
    assert me["network_features"]["deals"] in ("NEEDS_APPROVAL", "EARLY_ACCESS")


async def test_listed_users_may_sign_up_while_the_flag_is_off(
    client: AsyncClient, settings, monkeypatch
) -> None:
    from app.core.config import get_settings

    listed, other = await sign_in(client, _phone()), await sign_in(client, _phone())

    async def me(session: dict[str, Any]) -> dict[str, Any]:
        return (await client.get("/v1/me", headers=auth_header(session))).json()

    allowed = [uuid.UUID((await me(listed))["user_id"])]
    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_creator_signup_allowlist", allowed)

    # WP "Two personas": both may sign up; the listed user starts APPROVED (read once).
    assert (await me(other))["market_creator_signup"] is True

    body = {"display_name": "Pilot Creator"}
    waiting = await client.post("/v1/creators", json=body, headers=auth_header(other))
    assert waiting.status_code == 201, waiting.text
    assert (await me(other))["network_status"] == "NONE"  # R2 R3: not submitted
    created = await client.post("/v1/creators", json=body, headers=auth_header(listed))
    assert created.status_code == 201, created.text
    assert [t["kind"] for t in (await me(listed))["tenants"]] == ["CREATOR"]
    assert (await me(listed))["network_status"] == "APPROVED"
    # Being listed opens sign-up only: still one workspace, and no shop access.
    again = await client.post("/v1/creators", json=body, headers=auth_header(listed))
    assert again.json()["code"] == "MARKET_CREATOR_EXISTS"


@pytest.mark.usefixtures("market_flags")
async def test_an_allowlist_does_not_close_open_sign_up(
    client: AsyncClient, settings, monkeypatch
) -> None:
    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_creator_signup_allowlist", [uuid.uuid4()])
    assert (await _creator(client))["tenant_id"]


@pytest.mark.usefixtures("market_flags")
async def test_a_creator_workspace_is_created_once_and_switched_to(client: AsyncClient) -> None:
    creator = await _creator(client)
    me = (await client.get("/v1/me", headers=auth_header(creator))).json()
    assert [t["kind"] for t in me["tenants"]] == ["CREATOR"]
    assert me["tenant_id"] == str(creator["tenant_id"])
    assert "market.manage" in me["permissions"] and "order.view" not in me["permissions"]

    again = await client.post(
        "/v1/creators", json={"display_name": "Rima 2"}, headers=auth_header(creator)
    )
    assert again.status_code == 409
    assert again.json()["code"] == "MARKET_CREATOR_EXISTS"
    assert again.json()["details"]["tenant_id"] == str(creator["tenant_id"])

    # Seller routes refuse the creator workspace; creator routes refuse a shop.
    orders = await client.get("/v1/orders", headers=auth_header(creator))
    assert orders.json()["code"] == "MARKET_WRONG_WORKSPACE"
    shop = await _seller(client)
    profile = await client.get("/v1/market/creator/profile", headers=auth_header(shop))
    assert profile.json()["code"] == "MARKET_WRONG_WORKSPACE"


@pytest.mark.usefixtures("market_flags")
async def test_onboarding_walks_the_steps_in_order(client: AsyncClient) -> None:
    creator = await _creator(client)
    headers = auth_header(creator)
    handle = f"rima{uuid.uuid4().hex[:6]}"

    async def step() -> str:
        return (await client.get("/v1/market/creator/onboarding", headers=headers)).json()[
            "next_step"
        ]

    assert await step() == "HANDLE"
    await _onboard(client, creator, handle)
    assert await step() == "DONE"
    profile = (await client.get("/v1/market/creator/profile", headers=headers)).json()
    assert profile["handle"] == handle
    assert profile["onboarding_completed_at"] is not None
    assert profile["terms_accepted_version"] == CREATOR_TERMS_VERSION


@pytest.mark.usefixtures("market_flags")
async def test_handle_rules_limit_and_redirect(client: AsyncClient) -> None:
    creator = await _creator(client)
    headers = auth_header(creator)
    for bad, reason in (
        ("ab", "format"),
        ("Admin", "reserved"),
        ("rima..x", "format"),
        ("ecomsbd_bd", "reserved"),
    ):
        response = await client.patch(
            "/v1/market/creator/profile", json={"handle": bad}, headers=headers
        )
        assert response.status_code == 422, bad
        assert response.json()["details"]["reason"] == reason, bad

    first = f"rima{uuid.uuid4().hex[:6]}"
    assert (
        await client.patch(
            "/v1/market/creator/profile", json={"handle": first.upper()}, headers=headers
        )
    ).json()["handle"] == first

    other = await _creator(client, "Second")
    taken = await client.patch(
        "/v1/market/creator/profile", json={"handle": first}, headers=auth_header(other)
    )
    assert taken.status_code == 409 and taken.json()["details"]["reason"] == "taken"

    # Setting the first handle does not start the 30 days; changing it does.
    second = f"{first}x"
    assert (
        await client.patch("/v1/market/creator/profile", json={"handle": second}, headers=headers)
    ).status_code == 200
    too_soon = await client.patch(
        "/v1/market/creator/profile", json={"handle": f"{first}y"}, headers=headers
    )
    assert too_soon.status_code == 409 and too_soon.json()["details"]["reason"] == "too_soon"

    # The old handle redirects for 90 days and nobody else can take it.
    async with system_session("test: redirect") as db:
        redirect = await db.scalar(
            sa.select(MarketHandleRedirect).where(MarketHandleRedirect.old_handle == first)
        )
        assert redirect is not None
        assert redirect.tenant_id == uuid.UUID(str(creator["tenant_id"]))
    blocked = await client.patch(
        "/v1/market/creator/profile", json={"handle": first}, headers=auth_header(other)
    )
    assert blocked.status_code == 409


@pytest.mark.usefixtures("market_flags")
async def test_a_name_can_be_asked_for_while_it_is_typed(client: AsyncClient) -> None:
    owner = await _creator(client)
    name = f"nila{uuid.uuid4().hex[:6]}"
    await client.patch(
        "/v1/market/creator/profile", json={"handle": name}, headers=auth_header(owner)
    )

    async def ask(raw: str, session: dict[str, Any]) -> dict[str, Any]:
        answer = await client.get(
            "/v1/creators/handle", params={"name": raw}, headers=auth_header(session)
        )
        assert answer.status_code == 200, answer.text
        return answer.json()

    # Before there is a Studio to save it in, and from a shop.
    newcomer = await sign_in(client, _phone())
    assert await ask(f"@{name.upper()}", newcomer) == {"handle": name, "state": "taken"}
    assert (await ask(f"{name}2", newcomer))["state"] == "free"
    assert (await ask("ab", newcomer))["state"] == "format"
    assert (await ask("Support", newcomer))["state"] == "reserved"
    # One's own name is not somebody else's.
    assert (await ask(name, owner))["state"] == "free"
    # A name given up keeps leading to its creator for 90 days: nobody else gets it.
    await client.patch(
        "/v1/market/creator/profile", json={"handle": f"{name}x"}, headers=auth_header(owner)
    )
    assert (await ask(name, newcomer))["state"] == "taken"
    assert (await client.get("/v1/creators/handle", params={"name": name})).status_code == 401


@pytest.mark.usefixtures("market_flags")
async def test_channels_are_declared_until_support_verifies(client: AsyncClient, settings) -> None:
    creator = await _creator(client)
    headers = auth_header(creator)
    wrong = await client.post(
        "/v1/market/creator/channels",
        json={
            "platform": "INSTAGRAM",
            "url": "https://evil.example/rima",
            "followers_declared": 10,
        },
        headers=headers,
    )
    assert wrong.status_code == 422 and wrong.json()["details"]["reason"] == "host"
    added = (
        await client.post(
            "/v1/market/creator/channels",
            json={"platform": "INSTAGRAM", "url": "instagram.com/rima", "followers_declared": 5000},
            headers=headers,
        )
    ).json()
    assert added["verified"] is False and added["url"] == "https://instagram.com/rima"

    from app.creators.service import CreatorService

    async with system_session("test: support review") as db:
        await CreatorService(db).verify_channel(
            uuid.UUID(str(added["id"])), followers_verified=4800, verified_by="support"
        )
    listed = (await client.get("/v1/market/creator/channels", headers=headers)).json()["items"]
    assert listed[0]["verified"] is True and listed[0]["followers_verified"] == 4800
    # A new claim drops the verification.
    changed = (
        await client.patch(
            f"/v1/market/creator/channels/{added['id']}",
            json={"followers_declared": 9000},
            headers=headers,
        )
    ).json()
    assert changed["verified"] is False and changed["followers_verified"] is None


# ---------------------------------------------------------------- listings ---


async def test_seller_market_routes_need_the_shop_flag(client: AsyncClient) -> None:
    shop = await signed_in_shop(client, _phone())
    response = await client.get("/v1/market/listings", headers=auth_header(shop))
    assert response.status_code == 403
    assert response.json()["code"] == "MARKET_DISABLED"


@pytest.mark.usefixtures("market_flags")
async def test_a_listing_from_a_product_copies_words_and_price_never_cost(
    client: AsyncClient,
) -> None:
    shop = await _seller(client)
    listing = await _listing(client, shop)
    assert listing["title_en"] == "Cotton Panjabi"
    assert listing["description_en"] == "Soft cotton panjabi for Eid"
    assert listing["display_price_paisa"] == 100_000
    assert listing["category"] == "mens-fashion"
    assert listing["status"] == "DRAFT"
    assert listing["terms_version"] == 1 and listing["terms"]["rate_bps"] == 1000
    assert "cost" not in str(sorted(listing))
    async with system_session("test: listing row") as db:
        row = await db.get(MarketListing, uuid.UUID(listing["id"]))
        assert row is not None
        assert "cost" not in {c.name for c in MarketListing.__table__.columns}


@pytest.mark.usefixtures("market_flags")
async def test_terms_versions_are_append_only_and_bounded(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _listing(client, shop)
    path = f"/v1/market/listings/{listing['id']}/terms"
    low = await client.put(
        path, json={"basis": "PERCENT", "rate_bps": 200}, headers=auth_header(shop)
    )
    assert low.status_code == 422 and low.json()["details"]["reason"] == "rate_bps_out_of_bounds"
    better = (
        await client.put(
            path, json={"basis": "PERCENT", "rate_bps": 1500}, headers=auth_header(shop)
        )
    ).json()
    worse = (
        await client.put(
            path, json={"basis": "PERCENT", "rate_bps": 900}, headers=auth_header(shop)
        )
    ).json()
    assert worse["terms_version"] == 3
    assert [v["change"] for v in worse["terms_history"]] == ["NEUTRAL", "IMPROVEMENT", "REDUCTION"]
    assert better["terms"]["rate_bps"] == 1500
    from app.market.models import MarketListingTerms

    async with system_session("test: append-only") as db:
        row = await db.scalar(
            sa.select(MarketListingTerms).where(
                MarketListingTerms.listing_id == uuid.UUID(listing["id"]),
                MarketListingTerms.version == 1,
            )
        )
        assert row is not None
        row.terms = {"rate_bps": 9999}
        with pytest.raises(ValueError, match="append-only"):
            await db.flush()
        await db.rollback()


@pytest.mark.usefixtures("market_flags")
async def test_publish_needs_the_network_terms_then_goes_live_and_public(
    client: AsyncClient,
) -> None:
    shop = await _seller(client, join=False)
    listing = await _listing(client, shop)
    path = f"/v1/market/listings/{listing['id']}/publish"
    refused = await client.post(path, headers=auth_header(shop))
    assert refused.status_code == 409 and refused.json()["details"]["reason"] == "seller_terms"
    await client.post(
        "/v1/market/settings/join",
        json={"version": SELLER_TERMS_VERSION},
        headers=auth_header(shop),
    )
    live = (await client.post(path, headers=auth_header(shop))).json()
    assert live["status"] == "ACTIVE" and live["moderation_state"] == "PASSED"
    assert live["published_at"] is not None

    async with system_session("test: outbox") as db:
        events = (
            await db.scalars(
                sa.select(OutboxEvent).where(
                    OutboxEvent.topic == str(OutboxTopic.MARKET_LISTING_CHANGED),
                    OutboxEvent.tenant_id == uuid.UUID(str(shop["tenant_id"])),
                )
            )
        ).all()
        assert events
        await HANDLERS[str(OutboxTopic.MARKET_LISTING_CHANGED)](db, events[-1])
        public = await db.get(MarketPublicListing, uuid.UUID(listing["id"]))
        assert public is not None
        assert public.per_delivered_paisa == 10_000
        assert public.seller_name == "Noor Fashion"
        assert public.seller_slug is None  # no public page opted in

    paused = (
        await client.post(
            f"/v1/market/listings/{listing['id']}/pause",
            json={"reason": "stock"},
            headers=auth_header(shop),
        )
    ).json()
    assert paused["status"] == "PAUSED"
    await _project(listing["id"])
    async with system_session("test: removed") as db:
        assert await db.get(MarketPublicListing, uuid.UUID(listing["id"])) is None


@pytest.mark.usefixtures("market_flags")
async def test_prohibited_words_hold_a_listing_for_review(client: AsyncClient, settings) -> None:
    shop = await _seller(client)
    listing = await _listing(
        client, shop, name="Rolex master copy watch", description="1st copy, looks real"
    )
    held = (
        await client.post(f"/v1/market/listings/{listing['id']}/publish", headers=auth_header(shop))
    ).json()
    assert held["status"] == "PENDING_REVIEW" and held["moderation_state"] == "FLAGGED"
    assert held["moderation_reason"].startswith("keywords:")

    from app.market.listings import ListingService

    async with system_session("test: admin") as db:
        with pytest.raises(Exception, match="reason"):
            await ListingService(db, settings).decide(
                uuid.UUID(listing["id"]), approve=False, reason=""
            )
        rejected = await ListingService(db, settings).decide(
            uuid.UUID(listing["id"]), approve=False, reason="Replica goods are not allowed"
        )
        assert rejected.status == "REJECTED"


@pytest.mark.usefixtures("admin_client", "market_flags")
async def test_staff_take_a_live_listing_down_and_only_staff_let_it_back(
    client: AsyncClient,
) -> None:
    from app.common.audit import AuditAction, AuditLog
    from app.notifications.models import Notification, NotificationKind

    shop = await _seller(client)
    tenant = uuid.UUID(str(shop["tenant_id"]))
    listing = await _listing(client, shop)
    listing_id, mine = uuid.UUID(listing["id"]), auth_header(shop)
    url, admin = f"/v1/market/listings/{listing_id}", f"/v1/admin/market/listings/{listing_id}"
    reason = {"reason": "The pictures belong to another shop"}

    draft = await client.post(f"{admin}/take-down", json=reason, headers=admin_header())
    assert draft.status_code == 409
    assert (await client.post(f"{url}/publish", headers=mine)).json()["status"] == "ACTIVE"
    await _project(listing["id"])

    short = await client.post(f"{admin}/take-down", json={"reason": "no"}, headers=admin_header())
    assert short.status_code == 422
    down = await client.post(f"{admin}/take-down", json=reason, headers=admin_header())
    assert down.status_code == 200, down.text
    assert (down.json()["status"], down.json()["moderation_state"]) == ("REJECTED", "TAKEN_DOWN")
    seen = (await client.get(url, headers=mine)).json()
    assert (seen["status"], seen["moderation_reason"]) == ("REJECTED", reason["reason"])
    assert (await client.post(f"{url}/resume", headers=mine)).status_code == 409

    async with system_session("test: gone, written down and told") as db:
        # Gone without waiting for the worker.
        assert await db.get(MarketPublicListing, listing_id) is None
        written = await db.scalar(
            sa.select(AuditLog).where(
                AuditLog.tenant_id == tenant,
                AuditLog.action == str(AuditAction.ADMIN_MARKET_LISTING_TAKEN_DOWN),
            )
        )
        assert written is not None and written.reason == reason["reason"]
        events = (
            await db.scalars(
                sa.select(OutboxEvent).where(
                    OutboxEvent.tenant_id == tenant,
                    OutboxEvent.topic == str(OutboxTopic.MARKET_LISTING_CHANGED),
                )
            )
        ).all()
        told = [e for e in events if (e.payload or {}).get("event") == "taken_down"]
        assert len(told) == 1
        for _ in range(2):  # a replay tells nobody twice
            await HANDLERS[told[0].topic](db, told[0])
    async with system_session("test: the notice") as db:
        notices = (
            await db.scalars(
                sa.select(Notification).where(
                    Notification.tenant_id == tenant,
                    Notification.kind == str(NotificationKind.MARKET_DEAL_UPDATE),
                )
            )
        ).all()
        assert [n.title for n in notices] == ["Your deal was taken down"]

    # The words pass the rules, and still a person looks: now, and after a second no.
    for _ in range(2):
        again = (await client.post(f"{url}/publish", headers=mine)).json()
        assert (again["status"], again["moderation_reason"]) == ("PENDING_REVIEW", "taken_down")
        no = await client.post(f"{admin}/reject", json=reason, headers=admin_header())
        assert no.json()["status"] == "REJECTED"
    await client.post(f"{url}/publish", headers=mine)
    yes = await client.post(f"{admin}/approve", json={}, headers=admin_header())
    assert yes.json()["status"] == "ACTIVE"
    shown = await client.get(f"/v1/admin/tenants/{tenant}/market", headers=admin_header())
    assert [(row["id"], row["status"]) for row in shown.json()["listings"]] == [
        (str(listing_id), "ACTIVE")
    ]


@pytest.mark.usefixtures("market_flags")
async def test_a_new_shop_may_have_many_live_listings(client: AsyncClient) -> None:
    shop = await _seller(client)
    for index in range(4):
        listing = await _listing(client, shop, name=f"Cotton Panjabi {index}")
        response = await client.post(
            f"/v1/market/listings/{listing['id']}/publish", headers=auth_header(shop)
        )
        assert response.json()["status"] == "ACTIVE"


@pytest.mark.usefixtures("market_flags")
async def test_another_shop_cannot_see_a_listing(client: AsyncClient) -> None:
    owner = await _seller(client)
    listing = await _listing(client, owner)
    outsider = await _seller(client)
    response = await client.get(
        f"/v1/market/listings/{listing['id']}", headers=auth_header(outsider)
    )
    assert response.status_code == 404
    edit = await client.patch(
        f"/v1/market/listings/{listing['id']}",
        json={"title_en": "Mine now"},
        headers=auth_header(outsider),
    )
    assert edit.status_code == 404


@pytest.mark.usefixtures("market_flags")
async def test_a_creator_reads_only_live_deals(client: AsyncClient) -> None:
    shop = await _seller(client)
    draft = await _listing(client, shop)
    creator = await _creator(client)
    hidden = await client.get(f"/v1/market/listings/{draft['id']}", headers=auth_header(creator))
    assert hidden.status_code == 404
    await client.post(f"/v1/market/listings/{draft['id']}/publish", headers=auth_header(shop))
    await _project(draft["id"])
    seen = (
        await client.get(f"/v1/market/listings/{draft['id']}", headers=auth_header(creator))
    ).json()
    assert seen["slug"] == draft["slug"] and "product_id" not in seen and "terms" not in seen


# ----------------------------------------------------------------- AI ---


_DRAFT = {
    "title_en": "Premium Cotton Panjabi",
    "title_bn": "প্রিমিয়াম কটন পাঞ্জাবি",
    "description_en": "Breathable cotton for Eid.",
    "description_bn": "ঈদের জন্য আরামদায়ক কটন।",
    "category": "mens-fashion",
    "tags": ["eid", "panjabi"],
}
_KIT = {
    "captions": [
        {"lang": "bn", "text": "ঈদে আরামের পাঞ্জাবি, এখনই অর্ডার করুন"},
        {"lang": "en", "text": "Eid-ready cotton panjabi, order today"},
        {"lang": "bn", "text": "নরম কটন, দারুণ ফিটিং — লিংকে অর্ডার"},
    ],
    "hooks": [
        "Eid outfit sorted?",
        "Softest panjabi yet",
        "৳1000 only",
        "Cotton that breathes",
        "Gift for abbu",
    ],
    "hashtags": ["#eid", "#panjabi", "#cotton", "#bdfashion"],
    "video_script_20s": "Show the fabric, the fit and the price; end with the order link.",
}


@pytest.mark.usefixtures("market_flags")
async def test_copilot_fills_a_draft_and_discards_a_broken_answer(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _listing(client, shop)
    fake = FakeMarketAiClient(_DRAFT)
    restore = set_market_ai_client(fake)
    try:
        path = f"/v1/market/listings/{listing['id']}/copilot"
        body = (await client.post(path, headers=auth_header(shop))).json()
        assert body["available"] is True and body["draft"]["title_bn"] == _DRAFT["title_bn"]
        # Seller text travels as delimited data, never as instructions.
        assert "<seller_data>" in fake.calls[0][1]
        # Same input: answered from the cache, no second call.
        await client.post(path, headers=auth_header(shop))
        assert len(fake.calls) == 1
    finally:
        restore()

    broken = FakeMarketAiClient({"title_en": "x"})
    restore = set_market_ai_client(broken)
    try:
        other = await _listing(client, shop, name="Silk Saree", description="Katan saree")
        body = (
            await client.post(
                f"/v1/market/listings/{other['id']}/copilot", headers=auth_header(shop)
            )
        ).json()
        assert body == {"available": False}
    finally:
        restore()


@pytest.mark.usefixtures("market_flags")
async def test_content_kit_is_a_preview_for_creators(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _listing(client, shop)
    await client.post(f"/v1/market/listings/{listing['id']}/publish", headers=auth_header(shop))
    await _project(listing["id"])
    creator = await _creator(client)
    restore = set_market_ai_client(FakeMarketAiClient(_KIT))
    try:
        seller_kit = (
            await client.get(
                f"/v1/market/listings/{listing['id']}/content-kit", headers=auth_header(shop)
            )
        ).json()
        creator_kit = (
            await client.get(
                f"/v1/market/listings/{listing['id']}/content-kit", headers=auth_header(creator)
            )
        ).json()
    finally:
        restore()
    assert seller_kit["locked"] is False and len(seller_kit["kit"]["captions"]) == 3
    assert creator_kit["locked"] is True
    assert (
        len(creator_kit["kit"]["captions"]) == 1 and creator_kit["kit"]["video_script_20s"] is None
    )


@pytest.mark.usefixtures("market_flags")
async def test_commission_advice_labels_estimates(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _listing(client, shop)
    advice = (
        await client.get(
            f"/v1/market/listings/{listing['id']}/commission-advice", headers=auth_header(shop)
        )
    ).json()
    assert set(advice["inputs"]["estimated"]) == {"delivery_charge", "delivery_rate"}
    assert advice["suggested_low_bps"] <= advice["suggested_bps"] <= advice["suggested_high_bps"]
    assert advice["profit_per_delivered_paisa"] > 0


# -------------------------------------------------------------- public API ---


async def test_the_public_network_is_404_until_its_flag(client: AsyncClient) -> None:
    response = await client.get("/v1/public/market/deals")
    assert response.status_code == 404


@pytest.mark.usefixtures("market_flags")
async def test_public_api_refuses_without_the_ip_key(
    client: AsyncClient, settings, monkeypatch
) -> None:
    from app.core.config import get_settings

    # The API reads get_settings(), a new object once an earlier test reset
    # the settings cache: patch both (as the market_flags fixture does).
    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_ip_hash_key", None)
    response = await client.get("/v1/public/market/deals")
    assert response.status_code == 503


@pytest.mark.usefixtures("market_flags")
async def test_public_deals_search_detail_and_cache(client: AsyncClient) -> None:
    shop = await _seller(client)
    marker = uuid.uuid4().hex[:8]
    listing = await _listing(client, shop, name=f"Cotton Panjabi {marker}")
    await client.post(f"/v1/market/listings/{listing['id']}/publish", headers=auth_header(shop))
    await _project(listing["id"])

    response = await client.get("/v1/public/market/deals", params={"q": marker})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, s-maxage=60, stale-while-revalidate=300"
    items = response.json()["items"]
    assert [item["slug"] for item in items] == [listing["slug"]]
    card = items[0]
    assert card["per_delivered_paisa"] == 10_000
    assert not any(key in card for key in ("product_id", "tenant_id", "cost_paisa"))

    by_category = (
        await client.get(
            "/v1/public/market/deals", params={"category": "mens-fashion", "q": marker}
        )
    ).json()["items"]
    assert len(by_category) == 1
    none = (
        await client.get("/v1/public/market/deals", params={"category": "kids", "q": marker})
    ).json()["items"]
    assert none == []
    detail = (await client.get(f"/v1/public/market/deals/{listing['slug']}")).json()
    assert detail["description_en"] == "Soft cotton panjabi for Eid"
    missing = await client.get("/v1/public/market/deals/no-such-deal")
    assert missing.status_code == 404


@pytest.mark.usefixtures("market_flags")
async def test_storefront_renders_without_contracts_and_old_handles_redirect(
    client: AsyncClient,
) -> None:
    creator = await _creator(client)
    handle = f"rima{uuid.uuid4().hex[:6]}"
    await _onboard(client, creator, handle)
    async with system_session("test: projection") as db:
        assert await sync_creator(db, uuid.UUID(str(creator["tenant_id"])))
    storefront = (await client.get(f"/v1/public/market/creators/{handle.upper()}")).json()
    assert storefront["handle"] == handle and storefront["items"] == []
    assert storefront["links"] == [
        {"platform": "FACEBOOK_PAGE", "url": "https://facebook.com/rimastyles"}
    ]
    assert "followers_declared" not in str(storefront)

    # The first change is allowed at once (choosing a handle starts no clock).
    new = f"{handle}z"
    changed = await client.patch(
        "/v1/market/creator/profile", json={"handle": new}, headers=auth_header(creator)
    )
    assert changed.status_code == 200
    async with system_session("test: projection") as db:
        await sync_creator(db, uuid.UUID(str(creator["tenant_id"])))
    moved = (await client.get(f"/v1/public/market/creators/{handle}")).json()
    assert moved == {"redirect_to": new}


@pytest.mark.usefixtures("market_flags")
async def test_a_seller_page_is_opt_in(client: AsyncClient) -> None:
    shop = await _seller(client)
    slug = f"noor-{uuid.uuid4().hex[:6]}"
    headers = auth_header(shop)
    needs_slug = await client.patch(
        "/v1/market/settings", json={"public_page_enabled": True}, headers=headers
    )
    assert needs_slug.status_code == 422
    await client.patch(
        "/v1/market/settings",
        json={"public_slug": slug, "public_name": "Noor", "public_page_enabled": True},
        headers=headers,
    )
    async with system_session("test: projection") as db:
        assert await sync_seller(db, uuid.UUID(str(shop["tenant_id"])))
    page = (await client.get(f"/v1/public/market/sellers/{slug}")).json()
    assert page["name"] == "Noor" and page["deals"] == []


async def test_new_rows_follow_tenant_isolation(system_db, db) -> None:
    """A tenant-scoped session never reads another creator's profile or channels."""
    from app.core.context import use_context
    from app.tenants.models import Tenant, TenantKind

    first = Tenant(name="C1", kind=str(TenantKind.CREATOR), onboarding_step="COMPLETE")
    second = Tenant(name="C2", kind=str(TenantKind.CREATOR), onboarding_step="COMPLETE")
    system_db.add_all([first, second])
    await system_db.flush()
    system_db.add(
        CreatorProfile(
            tenant_id=first.id, display_name="One", niches=[], audience_districts=[], languages=[]
        )
    )
    system_db.add(
        CreatorChannel(
            tenant_id=first.id,
            platform="TIKTOK",
            url="https://tiktok.com/@one",
            followers_declared=1,
        )
    )
    await system_db.commit()
    try:
        with use_context(tenant_id=second.id):
            assert (await db.scalars(sa.select(CreatorProfile))).all() == []
            assert (await db.scalars(sa.select(CreatorChannel))).all() == []
        with use_context(tenant_id=first.id):
            assert len((await db.scalars(sa.select(CreatorProfile))).all()) == 1
    finally:
        await system_db.execute(
            sa.delete(CreatorChannel).where(CreatorChannel.tenant_id == first.id)
        )
        await system_db.execute(
            sa.delete(CreatorProfile).where(CreatorProfile.tenant_id == first.id)
        )
        await system_db.execute(sa.delete(Tenant).where(Tenant.id.in_([first.id, second.id])))
        await system_db.commit()
