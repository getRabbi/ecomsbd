"""SMS credit, the ad bonus and packs bought in Google Play (fees P3).

What must hold:

*   a message is paid from the monthly benefit, then the ad bonus, promotion grants and the
    oldest pack; all of it or none of it, and it comes back when it was certainly not sent;
*   while the Pricing Book does not meter SMS nothing is refused, and the month is counted;
*   a shop's own connection and a sign-in code are never metered;
*   the ad bonus is ``min(cap, rate × whole ৳1,000)`` of last month's settled deals, once a
    month, and ends with the month;
*   one Play purchase gives one pack, to one shop, and Play is told only after it is given.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

import app.notifications.delivery as delivery
from app.admin.models import SupportCase
from app.billing.models import (
    BillingProviderKind,
    BillingTransaction,
    BillingWebhookEvent,
    PlayPurchaseToken,
)
from app.billing.providers.play_products import GooglePlayProducts
from app.billing.providers.registry import build_registry
from app.billing.service import BillingService
from app.common.feature_flags import FlagKey
from app.core.clock import business_date, utc_now
from app.core.errors import EntitlementRequiredError
from app.credits import jobs, packs, sms
from app.credits.models import PackSource, SmsCreditPack
from app.db.session import system_session
from app.entitlements.catalog import Entitlement
from app.entitlements.usage import UsageCounter
from app.fees.settled import settled_deals, settled_paisa
from app.market_ledger.models import MarketStatement, StatementState
from app.notifications.models import Notification, NotificationKind
from app.notifications.transport import (
    DeliveryOutcome,
    MockPushTransport,
    MockSmsTransport,
    TransportResult,
)
from app.pricing.schema import AdBonus, PackKind
from app.pricing.seed import V2_BODY, V2_ID
from app.pricing.service import reset_pricing_cache
from app.promotions.models import LedgerKind, PromotionLedger
from app.tenants.models import Tenant
from app.voice.models import VoiceCreditPack
from tests.conftest import _global_flag_on
from tests.conftest_billing import (
    PLAY_PACKAGE,
    PLAY_RTDN_SECRET,
    FakePlayProducts,
    billing_settings,
    install_registry,
    meter,
)
from tests.conftest_commerce import signed_in_shop
from tests.test_auth_flow import auth_header
from tests.test_entitlements import _tenant

SMS = str(Entitlement.SMS_SEGMENTS_MONTHLY)
SOURCES = (PackSource.AD_BONUS, PackSource.PROMO, PackSource.PLAY)


async def _pack(
    db: AsyncSession, tenant: uuid.UUID, units: int, source: PackSource, *, age_days: int = 0
) -> uuid.UUID:
    granted = utc_now() - timedelta(days=age_days)
    pack, _ = await packs.grant(
        db,
        PackKind.SMS,
        tenant,
        units=units,
        source=source,
        grant_key=uuid.uuid4().hex,
        reason="test",
        granted_by="test",
        now=granted,
    )
    pack.created_at = granted
    await db.flush()
    return pack.id


async def _left(db: AsyncSession, tenant: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = await db.execute(
        sa.select(SmsCreditPack.id, SmsCreditPack.remaining).where(
            SmsCreditPack.tenant_id == tenant
        )
    )
    return {row.id: row.remaining for row in rows}


async def _used(db: AsyncSession, tenant: uuid.UUID, key: str) -> int:
    return int(
        await db.scalar(
            sa.select(UsageCounter.used).where(
                UsageCounter.tenant_id == tenant, UsageCounter.entitlement_key == key
            )
        )
        or 0
    )


# ----------------------------------------------------------------- meter ---


async def test_benefit_then_bonus_then_promotion_then_the_oldest_pack(
    system_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    meter(monkeypatch, sms_segments=5)
    shop = await _tenant(system_db, "SMS Order Shop")
    newer = await _pack(system_db, shop, 3, PackSource.PLAY, age_days=1)
    older = await _pack(system_db, shop, 2, PackSource.PAYMENT_SUBMISSION, age_days=9)
    promo = await _pack(system_db, shop, 2, PackSource.PROMO)
    bonus = await _pack(system_db, shop, 2, PackSource.AD_BONUS)
    expired = await _pack(system_db, shop, 50, PackSource.PLAY, age_days=91)

    first = await sms.reserve(system_db, shop, 4)
    assert first is not None and (first.benefit, first.packs) == (4, ())
    # One message may be paid from several places.
    second = await sms.reserve(system_db, shop, 6)
    assert second is not None and second.benefit == 1
    assert second.packs == ((bonus, 2), (promo, 2), (older, 1))
    third = await sms.reserve(system_db, shop, 2)
    assert third is not None and third.packs == ((older, 1), (newer, 1))

    # Two left and three needed: refused whole, nothing taken.
    assert await sms.reserve(system_db, shop, 3) is None
    assert await _left(system_db, shop) == {newer: 2, older: 0, promo: 0, bonus: 0, expired: 50}
    assert await _used(system_db, shop, SMS) == 5
    assert await _used(system_db, shop, sms.PACK_USE_KEY) == 7

    await sms.undo(system_db, second)
    assert await _left(system_db, shop) == {newer: 2, older: 1, promo: 2, bonus: 2, expired: 50}
    assert await _used(system_db, shop, SMS) == 4
    assert await _used(system_db, shop, sms.PACK_USE_KEY) == 2


async def test_unmetered_sms_is_never_refused_and_still_counted(system_db: AsyncSession) -> None:
    reset_pricing_cache()
    shop = await _tenant(system_db, "SMS Free Shop")
    pack = await _pack(system_db, shop, 10, PackSource.PLAY)
    spent = await sms.reserve(system_db, shop, 5000)
    assert spent is not None and spent.packs == ()
    assert await _used(system_db, shop, SMS) == 5000
    assert await _left(system_db, shop) == {pack: 10}


class _Scripted(MockSmsTransport):
    outcome = DeliveryOutcome.REJECTED
    asked = 0

    async def send(self, message: Any) -> TransportResult:
        self.asked += 1
        return TransportResult(self.outcome, "mock", detail="no")


@pytest.mark.parametrize(
    ("outcome", "charged"),
    [
        (DeliveryOutcome.SENT, 1),
        (DeliveryOutcome.UNKNOWN, 1),
        (DeliveryOutcome.REJECTED, 0),
        (DeliveryOutcome.NOT_CONFIGURED, 0),
    ],
)
async def test_only_a_certain_non_send_is_given_back(
    system_db: AsyncSession,
    settings: Any,
    monkeypatch: pytest.MonkeyPatch,
    outcome: DeliveryOutcome,
    charged: int,
) -> None:
    meter(monkeypatch, sms_segments=1)
    shop = await _tenant(system_db, f"SMS {outcome}")
    transport = _Scripted()
    transport.outcome = outcome
    dispatcher = delivery.NotificationDispatcher(
        system_db, settings=settings, push=MockPushTransport(), sms=transport
    )
    note = Notification(
        tenant_id=shop,
        kind=str(NotificationKind.AD_BONUS),
        severity="ACTION",
        title="t",
        body="b",
        business_date=business_date(),
        created_at=utc_now(),
    )
    system_db.add(note)
    await system_db.flush()
    await dispatcher.send_sms(
        tenant_id=shop, notification_id=note.id, phone_e164="+8801700000099", body="hello"
    )
    assert transport.asked == 1
    assert await _used(system_db, shop, SMS) == charged
    if charged:
        with pytest.raises(EntitlementRequiredError):
            await dispatcher.send_sms(
                tenant_id=shop, notification_id=note.id, phone_e164="+8801700000098", body="hello"
            )


def test_every_sender_pays_first_and_nothing_else_is_metered() -> None:
    """A shop's own WhatsApp connection and ecomsbd's sign-in codes never reach the meter."""
    root = Path(sms.__file__).parents[1]
    callers = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*.py")
        if "sms.reserve(" in path.read_text(encoding="utf-8")
    }
    assert callers == {"confirmations/links.py", "messaging/jobs.py", "notifications/delivery.py"}
    messages = (root / "messaging/jobs.py").read_text(encoding="utf-8")
    assert 'if row.channel == "SMS":' in messages.split("sms.reserve(")[0]


# -------------------------------------------------------------- ad bonus ---


@pytest.mark.parametrize(
    ("deals", "expected"),
    [
        (0, (0, 0)),
        (99_999, (0, 0)),
        (100_000, (50, 10)),
        (250_000, (100, 20)),
        (10**9, (1000, 200)),
    ],
)
def test_the_bonus_grows_by_whole_thousands_up_to_the_cap(
    deals: int, expected: tuple[int, int]
) -> None:
    bonus = jobs.bonus_for(AdBonus.model_validate(V2_BODY["ad_bonus"]), deals)
    assert (bonus.sms, bonus.calls) == expected


def test_a_month_is_a_dhaka_month() -> None:
    month, start, end, ends = jobs.month_before(datetime(2031, 1, 1).date())
    assert month == "2030-12"
    assert (start, end) == (
        datetime(2030, 11, 30, 18, tzinfo=UTC),
        datetime(2030, 12, 31, 18, tzinfo=UTC),
    )
    assert ends == datetime(2031, 1, 31, 18, tzinfo=UTC)


def _statement(seller: uuid.UUID, creator: uuid.UUID, at: datetime, **money: int) -> Any:
    return MarketStatement(
        seller_tenant_id=seller,
        creator_tenant_id=creator,
        period_start=at - timedelta(days=7),
        period_end=at,
        due_at=at,
        state=str(StatementState.SETTLED),
        confirmed_at=at,
        **money,
    )


async def test_settled_deals_count_the_creators_price_less_what_came_back(
    system_db: AsyncSession,
) -> None:
    start, end = datetime(2033, 1, 1, tzinfo=UTC), datetime(2033, 2, 1, tzinfo=UTC)
    seller = await _tenant(system_db, "Deals Seller")
    creator = await _tenant(system_db, "Deals Creator")
    inside = start + timedelta(days=3)
    open_one = _statement(seller, creator, inside + timedelta(days=1), gross_paisa=7_000_000)
    open_one.state = str(StatementState.OPEN)
    system_db.add_all(
        [
            _statement(
                seller, creator, inside, gross_paisa=90_000, tds_paisa=10_000, clawback_paisa=30_000
            ),
            _statement(seller, creator, start, gross_paisa=5_000),
            _statement(seller, creator, end, gross_paisa=9_000_000),  # the next month's
            open_one,
        ]
    )
    await system_db.flush()
    assert await settled_deals(system_db, start, end) == {seller: (75_000, 2)}
    assert await settled_paisa(system_db, seller, start, end) == 75_000


async def _shop_with_deals(at: datetime, paisa: int) -> uuid.UUID:
    async with system_session("test: settled deals") as db:
        shops = [Tenant(name=name, business_category="CLOTHING") for name in ("Ads", "Creator")]
        db.add_all(shops)
        await db.flush()
        db.add(_statement(shops[0].id, shops[1].id, at, gross_paisa=paisa))
        return shops[0].id


async def _given(tenant: uuid.UUID) -> tuple[list[Any], list[Any], list[Any], list[Any]]:
    async with system_session("test: what the bonus wrote") as db:
        out = []
        for model in (SmsCreditPack, VoiceCreditPack, PromotionLedger, Notification):
            rows = await db.scalars(sa.select(model).where(model.tenant_id == tenant))
            out.append(list(rows.all()))
        return out[0], out[1], out[2], out[3]


async def test_the_bonus_is_given_once_a_month_and_ends_with_it(
    monkeypatch: pytest.MonkeyPatch, settings: Any
) -> None:
    meter(monkeypatch)
    # 00:10 in Dhaka on 1 February 2032.
    now = datetime(2032, 1, 31, 18, 10, tzinfo=UTC)
    shop = await _shop_with_deals(datetime(2032, 1, 15, tzinfo=UTC), 350_000)
    small = await _shop_with_deals(datetime(2032, 1, 16, tzinfo=UTC), 99_000)

    assert await jobs.ad_bonus_monthly(now=now) == {"granted": 1, "failed": 0}
    for later in (now, now + timedelta(days=1)):
        assert (await jobs.ad_bonus_monthly(now=later))["granted"] == 0

    (texts,), (calls,), (row,), (told,) = await _given(shop)
    ends = datetime(2032, 2, 29, 18, tzinfo=UTC)
    assert (texts.units, texts.source, texts.expires_at) == (150, "AD_BONUS", ends)
    assert (calls.units, calls.source, calls.expires_at) == (30, "AD_BONUS", ends)
    cost = V2_BODY["cost_basis"]
    assert (row.kind, row.type, row.sms_segments, row.calls) == ("GRANT", "AD_BONUS", 150, 30)
    assert row.amount_paisa == 150 * cost["sms_paisa"] + 30 * cost["call_paisa"]
    assert (row.pricing_version_id, row.context["deals_paisa"]) == (V2_ID, 350_000)
    assert told.kind == str(NotificationKind.AD_BONUS) and told.audience == "billing.manage"
    assert told.title == "Your ads earned you +150 SMS and +30 calls"
    assert await _given(small) == ([], [], [], [])


async def test_no_bonus_while_unmetered_and_none_after_the_third(
    monkeypatch: pytest.MonkeyPatch, settings: Any
) -> None:
    reset_pricing_cache()
    shop = await _shop_with_deals(datetime(2034, 1, 15, tzinfo=UTC), 350_000)
    first = datetime(2034, 1, 31, 18, 10, tzinfo=UTC)
    assert (await jobs.ad_bonus_monthly(now=first))["granted"] == 0
    meter(monkeypatch)
    assert (await jobs.ad_bonus_monthly(now=first + timedelta(days=3)))["granted"] == 0
    assert await _given(shop) == ([], [], [], [])
    # The 1st did not reach it: the 3rd still does.
    assert (await jobs.ad_bonus_monthly(now=first + timedelta(days=2)))["granted"] == 1


async def test_the_promotion_ledger_takes_no_change(system_db: AsyncSession) -> None:
    shop = await _tenant(system_db, "Ledger Shop")
    row = PromotionLedger(
        tenant_id=shop,
        kind=LedgerKind.GRANT,
        type="AD_BONUS",
        pricing_version_id=V2_ID,
        dedupe_key=uuid.uuid4().hex,
    )
    system_db.add(row)
    await system_db.flush()
    row.calls = 5
    with pytest.raises(ValueError, match="append-only"):
        await system_db.flush()


# ----------------------------------------------------------- Google Play ---


@pytest.fixture
async def play(settings: Any, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FakePlayProducts]:
    meter(monkeypatch)
    api = FakePlayProducts()
    install_registry(monkeypatch, billing_settings(settings), play_products=api)
    async for _ in _global_flag_on(settings, str(FlagKey.PLAY_BILLING_ENABLED)):
        yield api
    async with system_session("test: webhooks are counted by other files") as db:
        await db.execute(sa.delete(BillingWebhookEvent))


def _bought(api: FakePlayProducts, **more: Any) -> str:
    token = uuid.uuid4().hex
    api.purchases[token] = {"purchaseState": 0, "orderId": f"GPA.{token[:12]}", **more}
    return token


async def _verify(client: AsyncClient, shop: dict[str, Any], token: str, **more: Any) -> Any:
    return await client.post(
        "/v1/billing/packs/play-verify",
        json={
            "purchase_token": token,
            "product_id": "calls_100",
            "package_name": PLAY_PACKAGE,
            **more,
        },
        headers={**auth_header(shop), "X-Distribution-Channel": "PLAY"},
    )


async def test_a_play_pack_bought_ahead_starts_when_packs_are_counted(
    client: AsyncClient, unique_phone: str, play: FakePlayProducts, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted_from = utc_now() + timedelta(days=9)

    async def metered_from(_: Any) -> datetime:
        return counted_from

    monkeypatch.setattr("app.pricing.service.metered_from", metered_from)
    shop = await signed_in_shop(client, unique_phone)
    credit = (await _verify(client, shop, _bought(play))).json()["credit"]
    assert datetime.fromisoformat(credit["expires_at"]) == counted_from + timedelta(days=90)


async def test_a_play_purchase_gives_one_pack_to_one_shop(
    client: AsyncClient, unique_phone: str, play: FakePlayProducts
) -> None:
    shop = await signed_in_shop(client, unique_phone)
    headers = {**auth_header(shop), "X-Distribution-Channel": "PLAY"}
    offer = (await client.get("/v1/billing/packs", headers=headers)).json()
    assert (offer["available"], offer["pay_with"], offer["accounts"]) == (True, "PLAY", [])

    token = _bought(play, quantity=2)
    first = await _verify(client, shop, token)
    assert first.status_code == 200, first.text
    body = first.json()
    assert (body["pack_code"], body["kind"], body["credit"]["units"]) == ("CALLS_100", "CALLS", 200)
    assert (body["replayed"], body["consumed"], play.consumed) == (False, True, [token])

    again = (await _verify(client, shop, token)).json()
    assert (again["replayed"], again["credit"]) == (True, body["credit"])
    assert (play.calls, play.consumed) == (1, [token])

    other = await signed_in_shop(client, f"018{uuid.uuid4().int % 10**8:08d}")
    stolen = await _verify(client, other, token)
    assert stolen.status_code == 402
    assert stolen.json()["details"]["verification_result"] == "WRONG_TENANT"

    tenant = uuid.UUID(shop["tenant_id"])
    async with system_session("test: play rows") as db:
        (pack,) = (
            await db.scalars(sa.select(VoiceCreditPack).where(VoiceCreditPack.tenant_id == tenant))
        ).all()
        (paid,) = (
            await db.scalars(
                sa.select(BillingTransaction).where(BillingTransaction.tenant_id == tenant)
            )
        ).all()
        (bound,) = (
            await db.scalars(
                sa.select(PlayPurchaseToken).where(PlayPurchaseToken.tenant_id == tenant)
            )
        ).all()
    assert (pack.source, pack.remaining) == ("PLAY", 200)
    assert (paid.plan_code, paid.provider) == ("credit_pack", str(BillingProviderKind.PLAY))
    assert paid.amount_paisa == 2 * V2_BODY["packs"][2]["price_paisa"]
    assert bound.acknowledged and token not in str(bound.metadata_json)


async def test_play_is_told_again_when_the_first_try_failed(
    client: AsyncClient, unique_phone: str, play: FakePlayProducts
) -> None:
    shop = await signed_in_shop(client, unique_phone)
    token = _bought(play)
    play.consume_raises = TimeoutError()
    first = (await _verify(client, shop, token)).json()
    assert (first["credit"]["units"], first["consumed"]) == (100, False)
    play.consume_raises = None
    second = (await _verify(client, shop, token)).json()
    assert (second["replayed"], second["consumed"], play.consumed) == (True, True, [token])


@pytest.mark.parametrize(
    ("purchase", "more", "result"),
    [
        ({"purchaseState": 1}, {}, "REJECTED"),
        ({"purchaseState": 2}, {}, "UNAVAILABLE"),  # cash not paid in yet: ask again later
        ({}, {}, "REJECTED"),
        (None, {}, "REJECTED"),
        ({"purchaseState": 0}, {"product_id": "calls_7"}, "UNKNOWN_PRODUCT"),
        ({"purchaseState": 0}, {"package_name": "com.someone.else"}, "WRONG_PACKAGE"),
    ],
)
async def test_nothing_is_given_for_anything_but_a_finished_purchase(
    client: AsyncClient,
    unique_phone: str,
    play: FakePlayProducts,
    purchase: dict[str, Any] | None,
    more: dict[str, Any],
    result: str,
) -> None:
    shop = await signed_in_shop(client, unique_phone)
    token = uuid.uuid4().hex
    if purchase is not None:
        play.purchases[token] = purchase
    refused = await _verify(client, shop, token, **more)
    assert refused.status_code == 402, refused.text
    assert refused.json()["details"]["verification_result"] == result
    assert play.consumed == []
    headers = {**auth_header(shop), "X-Distribution-Channel": "PLAY"}
    credit = (await client.get("/v1/billing/packs", headers=headers)).json()["credit"]
    assert [view["packs"] for view in credit] == [[], []]


def _void_notice(token: str, order: str, *, refund_type: int = 1) -> bytes:
    inner = {
        "eventTimeMillis": "1798000000000",
        "voidedPurchaseNotification": {
            "purchaseToken": token,
            "orderId": order,
            "productType": 2,
            "refundType": refund_type,
        },
    }
    data = base64.b64encode(json.dumps(inner).encode()).decode()
    return json.dumps({"message": {"messageId": uuid.uuid4().hex, "data": data}}).encode()


@asynccontextmanager
async def _billing(settings: Any, play: FakePlayProducts) -> AsyncIterator[BillingService]:
    configured = billing_settings(settings)
    registry = build_registry(configured, play_products=play)
    async with system_session("test: play refunds") as db:
        yield BillingService(db, settings=configured, registry=registry)


async def _notify(service: BillingService, body: bytes) -> dict[str, Any]:
    signature = hmac.new(PLAY_RTDN_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return await service.handle_webhook(
        provider_kind=BillingProviderKind.PLAY,
        headers={"x-ecomsbd-signature": signature},
        body=body,
    )


async def _calls_pack(tenant: uuid.UUID) -> VoiceCreditPack:
    async with system_session("test: the pack") as db:
        pack = await db.scalar(
            sa.select(VoiceCreditPack).where(VoiceCreditPack.tenant_id == tenant)
        )
        assert pack is not None
        return pack


async def _refund_rows(tenant: uuid.UUID) -> tuple[list[int], list[str]]:
    async with system_session("test: refund rows") as db:
        refunds = await db.scalars(
            sa.select(BillingTransaction.amount_paisa).where(
                BillingTransaction.tenant_id == tenant, BillingTransaction.kind == "REFUND"
            )
        )
        cases = await db.scalars(
            sa.select(SupportCase.detail).where(SupportCase.tenant_id == tenant)
        )
        return list(refunds), [str(detail) for detail in cases]


async def test_a_refunded_play_pack_is_taken_back_once(
    client: AsyncClient, unique_phone: str, settings: Any, play: FakePlayProducts
) -> None:
    shop = await signed_in_shop(client, unique_phone)
    tenant = uuid.UUID(shop["tenant_id"])
    token = _bought(play)
    order = play.purchases[token]["orderId"]
    assert (await _verify(client, shop, token)).status_code == 200

    async with _billing(settings, play) as service:
        assert (await _notify(service, _void_notice(token, order)))["applied"] == 1
    pack = await _calls_pack(tenant)
    assert (pack.units, pack.remaining) == (100, 0)
    assert pack.expires_at <= utc_now()
    price = V2_BODY["packs"][2]["price_paisa"]
    assert await _refund_rows(tenant) == ([price], [])

    # The same refund again, from Google's list: nothing more happens.
    play.voided = [{"purchaseToken": token, "orderId": order, "voidedTimeMillis": "1798000000000"}]
    async with _billing(settings, play) as service:
        assert await service.apply_voided_purchases() == 0
        again = await _notify(service, _void_notice(token, order))
        assert (again["applied"], again["duplicates"]) == (0, 1)
    assert await _refund_rows(tenant) == ([price], [])
    # Presenting the refunded purchase again gives nothing back.
    replay = (await _verify(client, shop, token)).json()
    assert (replay["replayed"], replay["credit"]["remaining"]) == (True, 0)


async def test_used_units_never_go_below_zero_and_a_person_looks(
    client: AsyncClient, unique_phone: str, settings: Any, play: FakePlayProducts
) -> None:
    shop = await signed_in_shop(client, unique_phone)
    tenant = uuid.UUID(shop["tenant_id"])
    token = _bought(play)
    order = play.purchases[token]["orderId"]
    await _verify(client, shop, token)
    async with system_session("test: 30 calls used") as db:
        await db.execute(
            sa.update(VoiceCreditPack)
            .where(VoiceCreditPack.tenant_id == tenant)
            .values(remaining=70)
        )
    # No notification came: Google's list has it.
    play.voided = [{"purchaseToken": token, "orderId": order, "voidedTimeMillis": "1798000000000"}]
    async with _billing(settings, play) as service:
        assert await service.apply_voided_purchases() == 1
    assert (await _calls_pack(tenant)).remaining == 0
    _refunds, cases = await _refund_rows(tenant)
    assert cases == ["30 units were used before the refund. 70 were taken back."]


async def test_a_part_refund_takes_back_only_its_packs(
    client: AsyncClient, unique_phone: str, settings: Any, play: FakePlayProducts
) -> None:
    shop = await signed_in_shop(client, unique_phone)
    tenant = uuid.UUID(shop["tenant_id"])
    token = _bought(play, quantity=3)
    order = play.purchases[token]["orderId"]
    await _verify(client, shop, token)
    row = {"purchaseToken": token, "orderId": order, "voidedTimeMillis": "1", "voidedQuantity": 1}
    play.voided = [row]
    async with _billing(settings, play) as service:
        # The notification of a part refund does not say how many: it waits for the list.
        waits = await _notify(service, _void_notice(token, order, refund_type=2))
        assert waits["events"] == 0
        assert await service.apply_voided_purchases() == 1
        assert await service.apply_voided_purchases() == 0
    pack = await _calls_pack(tenant)
    assert (pack.units, pack.remaining, pack.expires_at > utc_now()) == (300, 200, True)
    assert await _refund_rows(tenant) == ([V2_BODY["packs"][2]["price_paisa"]], [])


async def test_a_refund_of_something_else_changes_nothing(
    settings: Any, play: FakePlayProducts
) -> None:
    async with _billing(settings, play) as service:
        done = await _notify(service, _void_notice(uuid.uuid4().hex, "GPA.unknown"))
    assert done["applied"] == 1  # kept for support: "no subscription matched this event"


async def test_the_play_client_reads_every_page_of_voided_purchases() -> None:
    class Answer:
        def __init__(self, body: dict[str, Any]) -> None:
            self.body = body

        def raise_for_status(self) -> None: ...

        def json(self) -> dict[str, Any]:
            return self.body

    class Session:
        def __init__(self) -> None:
            self.seen: list[str] = []

        def request(self, method: str, url: str, timeout: int) -> Answer:
            assert method == "GET"
            self.seen.append(url)
            if "token=" in url:
                return Answer({"voidedPurchases": [{"orderId": "2"}]})
            return Answer(
                {"voidedPurchases": [{"orderId": "1"}], "tokenPagination": {"nextPageToken": "n/2"}}
            )

    session = Session()
    api = GooglePlayProducts("", session=session)
    rows = await api.list_voided(package_name="bd.shop", since_ms=1798000000000)
    assert [row["orderId"] for row in rows] == ["1", "2"]
    first = (
        "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/bd.shop"
        "/purchases/voidedpurchases?startTime=1798000000000&type=1"
        "&includeQuantityBasedPartialRefund=true&maxResults=100"
    )
    assert session.seen == [first, f"{first}&token=n%2F2"]


async def test_the_play_client_calls_googles_two_endpoints() -> None:
    class Answer:
        def __init__(self, status: int) -> None:
            self.status_code = status

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

        def json(self) -> dict[str, Any]:
            return {"purchaseState": 0}

    class Session:
        def __init__(self) -> None:
            self.seen: list[tuple[str, str]] = []
            self.status = 200

        def request(self, method: str, url: str, timeout: int) -> Answer:
            self.seen.append((method, url))
            return Answer(self.status)

    session = Session()
    api = GooglePlayProducts("", session=session)
    key = {"package_name": "bd.shop", "product_id": "sms_200", "token": "a/b:c"}
    assert await api.get_product(**key) == {"purchaseState": 0}
    await api.consume(**key)
    base = (
        "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/bd.shop"
        "/purchases/products/sms_200/tokens/a%2Fb%3Ac"
    )
    assert session.seen == [("GET", base), ("POST", f"{base}:consume")]
    session.status = 404
    assert await api.get_product(**key) is None
    session.status = 503
    with pytest.raises(RuntimeError):
        await api.get_product(**key)
