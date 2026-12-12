"""V5 WP-M6.2: public webhooks, the Friday summary's creator section, the
marketplace funnel.

* The webhook topics, their samples, ``docs/PUBLIC_API.md`` and the Python,
  JavaScript (+ ``.d.ts``) and PHP SDKs' ``EVENT_TYPES`` name the same topics.
* Funnel: the seller's and the creator's steps through ``product_events``
  (both kinds are tenants), each recorded once by the handlers that follow the
  moment, and the admin funnel split by kind.
* Friday summary: a shop with creator orders gets the week's creator ROI (API,
  notification payload, EN/BN copy); a shop without creators sees no change.
"""

from __future__ import annotations

import importlib.util
import re
import uuid
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.market.jobs  # noqa: F401  (registers the market handlers, as the worker does)
from app.common.outbox import OutboxTopic
from app.consignments.models import ConsignmentStatus
from app.core.clock import business_date
from app.db.session import system_session
from app.market.funnel import commission_step
from app.notifications.models import NotificationKind
from app.notifications.templates import render
from app.product_events.models import (
    CREATOR_FUNNEL_STEPS,
    FUNNEL_STEPS,
    NETWORK_EVENTS,
    ONCE_PER_SHOP,
    SITE_FUNNEL_STEPS,
    ProductEvent,
    ProductEventName,
)
from app.product_events.service import ProductEventService
from app.public_api import webhooks
from tests.conftest_commerce import signed_in_shop
from tests.test_admin import admin_client, admin_header  # noqa: F401  (fixture)
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _commissions, _deal, _order, _ship_and_finish
from tests.test_market_deals import _events, _handle
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[2]
EVENT_TYPES = set(webhooks.TOPICS) | {"webhook.test"}
MARKET_TOPICS = {topic for topic in webhooks.TOPICS if topic.startswith("market.")}

# ================================================================ webhooks


def _quoted(text: str) -> set[str]:
    return set(re.findall(r"['\"]([a-z_]+(?:\.[a-z_]+)+)['\"]", text))


def test_the_sdks_and_the_docs_name_every_webhook_topic() -> None:
    assert {
        "market.contract.started",
        "market.contract.ended",
        "market.order.attributed",
        "market.commission.earned",
        "market.commission.released",
        "market.commission.voided",
    } == MARKET_TOPICS
    spec = importlib.util.spec_from_file_location(
        "ecomsbd_sdk_events", ROOT / "sdk" / "python" / "ecomsbd.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert set(module.EVENT_TYPES) == EVENT_TYPES and len(module.EVENT_TYPES) == len(EVENT_TYPES)

    mjs = (ROOT / "sdk" / "js" / "ecomsbd.mjs").read_text(encoding="utf-8")
    block = mjs[mjs.index("export const EVENT_TYPES") :]
    assert _quoted(block[: block.index("]);")]) == EVENT_TYPES
    dts = (ROOT / "sdk" / "js" / "ecomsbd.d.ts").read_text(encoding="utf-8")
    union = dts[dts.index("export type EventType") :]
    assert _quoted(union[: union.index(";")]) == EVENT_TYPES
    data = dts[dts.index("export interface WebhookEventData") :]
    fields = set(re.findall(r"^\s+([a-z_]+)\?:", data[: data.index("}")], re.M))
    assert fields == set(webhooks.DATA_FIELDS) | {"test"}
    php = (ROOT / "sdk" / "php" / "Ecomsbd.php").read_text(encoding="utf-8")
    consts = php[php.index("public const EVENT_TYPES") :]
    assert _quoted(consts[: consts.index("];")]) == EVENT_TYPES

    docs = (ROOT / "docs" / "PUBLIC_API.md").read_text(encoding="utf-8")
    for topic in EVENT_TYPES:
        assert f"`{topic}`" in docs, topic
    for field in webhooks.DATA_FIELDS:
        assert f"`{field}`" in docs, field


def test_market_samples_carry_identifiers_only() -> None:
    for topic in MARKET_TOPICS:
        sample = webhooks.sample_event(topic)
        assert sample["type"] == topic and sample["data"]
        assert set(sample["data"]) <= {"order_id", "contract_id", "listing_id", "commission_id"}
        assert "paisa" not in str(sample) and "phone" not in str(sample)


# ================================================================== funnel


def test_the_funnels_by_kind() -> None:
    market = [
        ProductEventName.FIRST_CONTRACT,
        ProductEventName.FIRST_ATTRIBUTED_ORDER,
        ProductEventName.FIRST_DELIVERED_COMMISSION,
        ProductEventName.FIRST_SETTLEMENT,
    ]
    # The shop funnel keeps its V4 order and ends with the marketplace.
    assert list(FUNNEL_STEPS[:11]) == [
        ProductEventName.SHOP_CREATED,
        ProductEventName.FIRST_ORDER,
        ProductEventName.FIRST_COURIER_CONNECTED,
        ProductEventName.FIRST_BOOKING,
        ProductEventName.FIRST_PAYOUT_IMPORT,
        ProductEventName.FIRST_RECONCILE,
        ProductEventName.FIRST_CAPTURE,
        ProductEventName.FIRST_CONFIRMATION_CALL,
        ProductEventName.FIRST_AUTOPILOT_ORDER,
        ProductEventName.PLAN_PAID,
        ProductEventName.WEEKLY_ACTIVE,
    ]
    assert list(FUNNEL_STEPS[11:]) == [ProductEventName.FIRST_LISTING, *market]
    assert list(CREATOR_FUNNEL_STEPS) == [
        ProductEventName.CREATOR_CREATED,
        ProductEventName.CREATOR_ONBOARDED,
        *market,
    ]
    # WP-S7: the site and sign-up steps are their own funnel.
    assert set(CREATOR_FUNNEL_STEPS) | set(FUNNEL_STEPS) | set(SITE_FUNNEL_STEPS) | set(
        NETWORK_EVENTS
    ) == set(ProductEventName)
    assert not set(SITE_FUNNEL_STEPS) & (set(CREATOR_FUNNEL_STEPS) | set(FUNNEL_STEPS))
    assert set(CREATOR_FUNNEL_STEPS) <= ONCE_PER_SHOP
    assert ProductEventName.FIRST_LISTING in ONCE_PER_SHOP
    for name in ProductEventName:
        assert len(name.value) <= 40


def test_commission_moves_map_to_steps() -> None:
    assert commission_step(None, "TRACKED") is ProductEventName.FIRST_ATTRIBUTED_ORDER
    assert commission_step("TRACKED", "PENDING") is None
    assert commission_step("PENDING", "EARNED") is ProductEventName.FIRST_DELIVERED_COMMISSION
    assert commission_step("STATEMENTED", "SETTLED") is ProductEventName.FIRST_SETTLEMENT
    assert commission_step("RELEASABLE", "RELEASED") is ProductEventName.FIRST_SETTLEMENT
    assert commission_step("RELEASABLE", "STATEMENTED") is None
    assert commission_step("EARNED", "VOID") is None


async def _steps(tenant_id: Any) -> set[str]:
    async with system_session("test: product events") as db:
        rows = (
            await db.scalars(
                sa.select(ProductEvent.name).where(
                    ProductEvent.tenant_id == uuid.UUID(str(tenant_id))
                )
            )
        ).all()
    return set(rows)


async def _run(tenant_id: Any, topic: OutboxTopic) -> None:
    for event in await _events(tenant_id, topic):
        await _handle(event)


@pytest.mark.usefixtures("market_flags", "product_events_on")
async def test_both_funnels_from_listing_to_delivered(
    client: AsyncClient, db: Any, settings: Any
) -> None:
    deal = await _deal(client)
    shop, creator = deal["shop"]["tenant_id"], deal["creator"]["tenant_id"]
    assert {"creator_created", "creator_onboarded"} <= await _steps(creator)

    await _run(shop, OutboxTopic.MARKET_LISTING_CHANGED)
    await _run(shop, OutboxTopic.MARKET_CONTRACT_CHANGED)
    assert {"first_listing", "first_contract"} <= await _steps(shop)
    assert "first_contract" in await _steps(creator)

    created = await _order(client, deal, code=deal["contract"]["promo_code"]["code"])
    assert created.status_code == 201, created.text
    order_id = created.json()["order"]["id"]
    await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    (earned,) = await _commissions(order_id)
    assert earned.state == "EARNED"
    await _run(shop, OutboxTopic.MARKET_COMMISSION_CHANGED)
    # Replaying every event again adds nothing (once per workspace).
    await _run(shop, OutboxTopic.MARKET_COMMISSION_CHANGED)
    for tenant in (shop, creator):
        steps = await _steps(tenant)
        assert {"first_attributed_order", "first_delivered_commission"} <= steps, tenant
        assert "first_settlement" not in steps
    async with system_session("test: duplicates") as check:
        count = await check.scalar(
            sa.select(sa.func.count())
            .select_from(ProductEvent)
            .where(
                ProductEvent.tenant_id == uuid.UUID(str(creator)),
                ProductEvent.name == "first_delivered_commission",
            )
        )
        assert count == 1

    today = business_date()
    async with system_session("test: admin funnel") as check:
        service = ProductEventService(check)
        creators = {
            s.name: s.shops for s in await service.funnel(start=today, end=today, kind="CREATOR")
        }
        shops = {s.name: s.shops for s in await service.funnel(start=today, end=today)}
    assert list(creators) == [str(s) for s in CREATOR_FUNNEL_STEPS]
    assert creators["first_delivered_commission"] >= 1 and creators["creator_onboarded"] >= 1
    assert list(shops) == [str(s) for s in FUNNEL_STEPS]
    assert shops["first_listing"] >= 1 and shops["first_delivered_commission"] >= 1
    # A creator workspace never counts in the shop funnel, nor a shop in the creator one.
    assert "creator_created" not in shops and "first_order" not in creators


@pytest.mark.usefixtures("admin_client")
async def test_the_admin_funnel_takes_a_kind(client: AsyncClient) -> None:
    for kind, steps in (("SELLER", FUNNEL_STEPS), ("CREATOR", CREATOR_FUNNEL_STEPS)):
        response = await client.get(
            f"/v1/admin/ops/funnel?from=2001-01-01&to=2001-01-31&kind={kind}",
            headers=admin_header(),
        )
        assert response.status_code == 200, response.text
        assert [s["name"] for s in response.json()["steps"]] == [str(s) for s in steps]
    bad = await client.get(
        "/v1/admin/ops/funnel?from=2001-01-01&to=2001-01-31&kind=PLATFORM", headers=admin_header()
    )
    assert bad.status_code == 422


# ========================================================== Friday summary


@pytest.mark.usefixtures("market_flags")
async def test_the_friday_summary_adds_the_week_of_creators(
    client: AsyncClient, db: Any, settings: Any, unique_phone: str
) -> None:
    from app.core.context import use_context
    from app.db.session import session_scope
    from app.notifications.alerts import AlertService
    from app.notifications.models import Notification

    deal = await _deal(client)
    shop = deal["shop"]
    before = (await client.get("/v1/analytics/weekly-summary", headers=auth_header(shop))).json()
    assert before["creators"] is None

    created = await _order(client, deal, code=deal["contract"]["promo_code"]["code"])
    order_id = created.json()["order"]["id"]
    await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    (earned,) = await _commissions(order_id)
    summary = (await client.get("/v1/analytics/weekly-summary", headers=auth_header(shop))).json()
    creators = summary["creators"]
    assert creators["attributed_orders"] == 1 and creators["delivered_orders"] == 1
    assert creators["returned_orders"] == 0
    assert creators["sales_paisa"] == earned.base_paisa
    assert creators["commission_cost_paisa"] == earned.seller_cost_paisa
    assert creators["cost_per_delivered_paisa"] == earned.seller_cost_paisa
    assert creators["top_creator"]["handle"] == deal["creator"]["handle"]
    assert creators["top_creator"]["delivered"] == 1
    assert isinstance(creators["net_contribution_paisa"], int)
    assert "phone" not in str(creators) and "Karim" not in str(creators)

    # The Friday notification carries it, and its copy says so in both languages.
    tenant_id = uuid.UUID(str(shop["tenant_id"]))
    with use_context(tenant_id=tenant_id):
        async with session_scope() as session:
            await AlertService(session).send_weekly_summary()
    async with system_session("test: weekly notification") as check:
        note = await check.scalar(
            sa.select(Notification).where(
                Notification.tenant_id == tenant_id,
                Notification.kind == str(NotificationKind.WEEKLY_SUMMARY),
            )
        )
    assert note is not None and note.payload["creators"]["delivered_orders"] == 1
    assert "Creators: 1 delivered" in note.body
    _, bn = render(NotificationKind.WEEKLY_SUMMARY, note.payload, "bn") or ("", "")
    _, en = render(NotificationKind.WEEKLY_SUMMARY, note.payload, "en") or ("", "")
    assert "ক্রিয়েটর: 1টি ডেলিভারি" in bn and "Creators: 1 delivered" in en

    # A shop without creators sees the summary it always had.
    plain = await signed_in_shop(client, unique_phone)
    plain_summary = (
        await client.get("/v1/analytics/weekly-summary", headers=auth_header(plain))
    ).json()
    assert plain_summary["creators"] is None
    no_creators = {**note.payload, "creators": None}
    assert (
        "Creators"
        not in (render(NotificationKind.WEEKLY_SUMMARY, no_creators, "en") or ("", ""))[1]
    )
