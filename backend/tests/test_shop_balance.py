"""The shop's balance and a plan that renews from it. EPS is a pretend one; every value is
invented.

What must hold: money is added once and only when it was found; a plan renews once per period,
from its old end, at no more than the price its owner said yes to; when it cannot, nothing is
taken and the shop hears why; what is left can be paid back; and all of it is off by default.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

from app.admin.alerts import alert_staff
from app.admin.models import PlatformAdminRole
from app.billing import balance as shop_balance
from app.billing.balance import BALANCE_METHOD, MAX_HELD_PAISA, balance_renewals, take_out
from app.billing.balance_models import BalanceEntry, BalanceEntryKind, ShopBalance
from app.billing.models import BillingPaymentSubmission, BillingTransaction
from app.billing.online_payments import check_payment
from app.billing.plans import plans_hourly
from app.common.audit import AuditLog
from app.common.feature_flags import FlagKey
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import ensure_utc, utc_now
from app.core.context import use_context
from app.core.errors import ConflictError
from app.db.session import system_session
from app.entitlements.models import Subscription
from app.notifications.models import Notification, NotificationKind
from app.notifications.templates import render
from tests.conftest_online import (
    STAFF,
    START,
    Clock,
    Eps,
    clock,
    eps_server,
    manual_on,
    order,
    pay_env,
    payment,
    rows,
    start,
    web,
    web_shop,
)
from tests.test_admin import _provision_admin, admin_header
from tests.test_auth_flow import auth_header
from tests.test_plans import LATER_BODY, plans_book
from tests.test_team import _member_session

__all__ = ["clock", "eps_server", "manual_on", "pay_env"]

BALANCE = "/v1/billing/balance"
AUTO = f"{BALANCE}/auto-renew"
TOP_UP = f"{BALANCE}/top-up"
HELD = "/v1/admin/balances"
PLANS = {plan["code"]: plan for plan in LATER_BODY["plans"]}
MONTH = PLANS["starter"]["price_monthly_paisa"]
YEAR = PLANS["starter"]["price_yearly_paisa"]


@pytest_asyncio.fixture
async def balance_on(
    settings: Any, pay_env: Any, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[None]:
    from tests.conftest import _global_flag_on

    plans_book(monkeypatch)
    async for _ in _global_flag_on(settings, str(FlagKey.SHOP_BALANCE_ENABLED)):
        yield


def tenant_of(shop: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(shop["tenant_id"])


async def add(shop: dict[str, Any], paisa: int) -> None:
    async with system_session("test: money in the balance") as db:
        await shop_balance.move(
            db, tenant_of(shop), paisa, BalanceEntryKind.TOP_UP, f"test:{uuid.uuid4()}"
        )


async def on_plan(
    shop: dict[str, Any], *, ends: timedelta = timedelta(minutes=30), **changes: Any
) -> datetime:
    """The shop on Growth, paid on the web, ending in ``ends``. Returns that end."""
    end = utc_now() + ends
    values = {
        "plan_code": "starter",
        "status": "ACTIVE",
        "source": "manual_admin",
        "current_period_end": end,
        "grace_until": end + timedelta(days=3),
        **changes,
    }
    async with system_session("test: a plan near its end") as db:
        await db.execute(
            sa.update(Subscription)
            .where(Subscription.tenant_id == tenant_of(shop))
            .values(status="EXPIRED")
        )
        db.add(Subscription(tenant_id=tenant_of(shop), **values))
    return end


async def say_yes(
    client: AsyncClient, shop: dict[str, Any], period: str = "MONTHLY", price: int = MONTH
) -> Any:
    return await client.put(
        AUTO,
        json={"on": True, "period": period, "expected_price_paisa": price},
        headers=web(shop),
    )


async def ready(client: AsyncClient, phone: str, paisa: int, **plan: Any) -> tuple[Any, datetime]:
    """A shop that said yes, with this much in its balance."""
    shop = await web_shop(client, phone)
    end = await on_plan(shop, **plan)
    if paisa:
        await add(shop, paisa)
    agreed = await say_yes(client, shop)
    assert agreed.status_code == 200, agreed.text
    return shop, end


async def seen(client: AsyncClient, shop: dict[str, Any]) -> dict[str, Any]:
    answer = await client.get(BALANCE, headers=web(shop))
    assert answer.status_code == 200, answer.text
    return answer.json()


async def entries(shop: dict[str, Any]) -> list[tuple[str, int]]:
    found = await rows(BalanceEntry, BalanceEntry.tenant_id == tenant_of(shop))
    return [(e.kind, e.amount_paisa) for e in sorted(found, key=lambda e: e.created_at)]


async def renewals(shop: dict[str, Any]) -> list[BillingPaymentSubmission]:
    return await rows(
        BillingPaymentSubmission,
        BillingPaymentSubmission.tenant_id == tenant_of(shop),
        BillingPaymentSubmission.method == BALANCE_METHOD,
    )


async def plan_end(shop: dict[str, Any]) -> tuple[str, datetime]:
    async with system_session("test: the plan now") as db:
        row = await shop_balance.newest_plan(db, tenant_of(shop))
        assert row is not None and row.current_period_end is not None
        return row.plan_code, ensure_utc(row.current_period_end)


async def told(shop: dict[str, Any]) -> list[dict[str, Any]]:
    found = await rows(
        OutboxEvent,
        OutboxEvent.tenant_id == tenant_of(shop),
        OutboxEvent.topic == str(OutboxTopic.PLAN_RENEWAL_DUE),
    )
    return [dict(event.payload) for event in found]


async def set_balance(shop: dict[str, Any], **values: Any) -> None:
    async with system_session("test: change what was agreed") as db:
        await db.execute(
            sa.update(ShopBalance).where(ShopBalance.tenant_id == tenant_of(shop)).values(**values)
        )


# --------------------------------------------------------------------- off by default ---


async def test_nothing_is_offered_while_the_switch_is_off(
    client: AsyncClient, unique_phone: str, eps_server: Eps, manual_on: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    plans_book(monkeypatch)
    shop = await web_shop(client, unique_phone)
    await on_plan(shop)
    now = await seen(client, shop)
    assert (now["enabled"], now["balance_paisa"], now["auto_renew"]) == (False, 0, False)
    assert now["online"]["available"] is False and now["accounts"] == []
    top_up = order(pack_code=None, top_up_paisa=50_000, expected_total_paisa=50_000)
    assert (await client.post(START, json=top_up, headers=web(shop))).status_code == 403
    assert (await say_yes(client, shop)).status_code == 403
    assert eps_server.started == [] and await entries(shop) == []


# --------------------------------------------------------------------------- adding money ---


async def test_money_paid_online_is_added_once_and_is_no_income_yet(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock, balance_on: None
) -> None:
    shop = await web_shop(client, unique_phone)
    begun = await start(
        client, shop, pack_code=None, top_up_paisa=60_000, expected_total_paisa=60_000
    )
    number = begun["payment"]["merchant_txn_id"]
    assert begun["payment"]["purpose"] == "BALANCE" and begun["payment"]["amount_paisa"] == 60_000
    assert (await seen(client, shop))["balance_paisa"] == 0  # started is not paid
    eps_server.pays(number, 60_000)
    row = await payment(number)
    for _ in range(3):
        await check_payment(row.id, staff=True)
    assert (await payment(number)).state == "PAID"
    assert await entries(shop) == [("TOP_UP", 60_000)]
    now = await seen(client, shop)
    assert now["balance_paisa"] == 60_000 and now["room_paisa"] == MAX_HELD_PAISA - 60_000
    assert "note" not in now["entries"][0] and "made_by" not in now["entries"][0]
    assert await rows(BillingTransaction, BillingTransaction.tenant_id == tenant_of(shop)) == []


@pytest.mark.parametrize("paisa", [9_900, 10_050, 2_000_100])
async def test_a_top_up_is_whole_taka_and_within_the_limits(
    client: AsyncClient, unique_phone: str, eps_server: Eps, balance_on: None, paisa: int
) -> None:
    shop = await web_shop(client, unique_phone)
    body = order(pack_code=None, top_up_paisa=paisa, expected_total_paisa=paisa)
    refused = await client.post(START, json=body, headers=web(shop))
    assert refused.status_code == 422 and "TOP_UP_AMOUNT" in refused.text
    assert eps_server.started == []


async def test_a_full_balance_takes_no_more_and_an_app_cannot_add(
    client: AsyncClient, unique_phone: str, eps_server: Eps, balance_on: None
) -> None:
    shop = await web_shop(client, unique_phone)
    body = order(pack_code=None, top_up_paisa=50_000, expected_total_paisa=50_000)
    app = await client.post(START, json=body, headers=auth_header(shop))
    assert app.status_code == 403
    await add(shop, MAX_HELD_PAISA - 10_000)
    full = await client.post(START, json=body, headers=web(shop))
    assert full.status_code == 422 and "BALANCE_FULL" in full.text
    other_total = {**body, "expected_total_paisa": 40_000}
    assert (await client.post(START, json=other_total, headers=web(shop))).status_code in (409, 422)
    assert eps_server.started == []


async def test_a_trxid_adds_money_only_once_staff_found_it(
    client: AsyncClient, unique_phone: str, balance_on: None, manual_on: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    from tests.test_manual_payments import ACCOUNTS, PAYER

    monkeypatch.setattr(pay_settings(), "manual_payment_accounts", ACCOUNTS[:1])
    shop = await web_shop(client, unique_phone)
    assert (await seen(client, shop))["accounts"][0]["number"] == ACCOUNTS[0]["number"]
    body = {
        "amount_paisa": 70_000,
        "method": "BKASH",
        "payer_number": PAYER,
        "trx_id": f"TX{uuid.uuid4().hex[:10].upper()}",
    }
    sent = await client.post(TOP_UP, json=body, headers=web(shop))
    assert sent.status_code == 201, sent.text
    assert (sent.json()["purpose"], sent.json()["state"]) == ("BALANCE", "SUBMITTED")
    assert (await client.post(TOP_UP, json=body, headers=web(shop))).status_code == 200
    changed = await client.post(TOP_UP, json={**body, "amount_paisa": 80_000}, headers=web(shop))
    assert changed.status_code == 409
    assert await entries(shop) == []
    for _ in range(2):
        done = await client.post(
            f"/v1/admin/payments/{sent.json()['id']}/approve", json={}, headers=admin_header()
        )
        assert done.status_code == 200, done.text
    assert await entries(shop) == [("TOP_UP", 70_000)]


def pay_settings() -> Any:
    from app.core.config import get_settings

    return get_settings()


# -------------------------------------------------------------------------------- the yes ---


async def test_the_yes_is_to_one_plan_one_length_and_one_price(
    client: AsyncClient, unique_phone: str, balance_on: None
) -> None:
    shop = await web_shop(client, unique_phone)
    none = await say_yes(client, shop)
    assert none.status_code == 409 and "NO_PLAN_TO_RENEW" in none.text
    end = await on_plan(shop, ends=timedelta(days=20))
    old_price = await say_yes(client, shop, price=MONTH - 100)
    assert old_price.status_code == 409 and "PRICE_CHANGED" in old_price.text
    body = {"on": True, "period": "MONTHLY", "expected_price_paisa": MONTH}
    app = await client.put(AUTO, json=body, headers=auth_header(shop))
    assert app.status_code == 403 and "BALANCE_UNAVAILABLE" in app.text
    assert (await client.put(AUTO, json={"on": True}, headers=web(shop))).status_code == 422
    assert (await seen(client, shop))["auto_renew"] is False

    yes = (await say_yes(client, shop, "YEARLY", YEAR)).json()
    assert (yes["auto_renew"], yes["auto_period"], yes["auto_price_paisa"]) == (
        True, "YEARLY", YEAR,
    )  # fmt: skip
    assert yes["next_renewal"]["state"] == "SHORT" and yes["next_renewal"]["short_paisa"] == YEAR
    assert ensure_utc(datetime.fromisoformat(yes["next_renewal"]["at"])) == end
    assert yes["plan"]["code"] == "starter"

    # Off needs no switch, no web and no price.
    off = await client.put(AUTO, json={"on": False}, headers=auth_header(shop))
    assert off.status_code == 200 and off.json()["auto_renew"] is False
    log = await rows(
        AuditLog,
        AuditLog.tenant_id == tenant_of(shop),
        AuditLog.action == "billing.balance_auto_renew_set",
    )
    assert sorted(entry.context["on"] for entry in log) == [False, True]


@pytest.mark.parametrize(
    "plan",
    [
        {"source": "google_play"},
        {"status": "TRIAL", "trial_end": utc_now() + timedelta(days=5)},
        {"status": "CANCEL_AT_PERIOD_END"},
    ],
)
async def test_only_a_running_plan_paid_on_the_web_can_renew_from_it(
    client: AsyncClient, unique_phone: str, balance_on: None, plan: dict[str, Any]
) -> None:
    shop = await web_shop(client, unique_phone)
    await on_plan(shop, ends=timedelta(days=5), **plan)
    assert (await say_yes(client, shop)).status_code == 409
    assert (await seen(client, shop))["plan"] is None


async def test_only_who_manages_billing_sees_or_changes_it(
    client: AsyncClient, unique_phone: str, balance_on: None
) -> None:
    from tests.test_manual_payments import _another_phone

    shop, _ = await ready(client, unique_phone, 10_000)
    from app.tenants.roles import TenantRole

    packer = await _member_session(client, shop, _another_phone(), TenantRole.PACKER)
    assert (await client.get(BALANCE, headers=auth_header(packer))).status_code == 403
    off = await client.put(AUTO, json={"on": False}, headers=auth_header(packer))
    assert off.status_code == 403
    stranger = await web_shop(client, _another_phone())
    theirs = await seen(client, stranger)
    assert (theirs["balance_paisa"], theirs["entries"]) == (0, [])


# --------------------------------------------------------------------------- the renewal ---


async def test_a_plan_renews_once_from_its_old_end(
    client: AsyncClient, unique_phone: str, balance_on: None
) -> None:
    shop, end = await ready(client, unique_phone, MONTH + 5_000)
    for _ in range(3):
        await plans_hourly()
    assert await entries(shop) == [("TOP_UP", MONTH + 5_000), ("RENEWAL", -MONTH)]
    code, new_end = await plan_end(shop)
    assert code == "starter" and new_end >= end + timedelta(days=30) - timedelta(seconds=1)
    assert new_end < end + timedelta(days=32)
    paid = await renewals(shop)
    assert [(p.state, p.amount_paisa, p.months, p.purpose) for p in paid] == [
        ("APPROVED", MONTH, 1, "PLAN")
    ]
    money = await rows(BillingTransaction, BillingTransaction.tenant_id == tenant_of(shop))
    assert [m.amount_paisa for m in money] == [MONTH]  # income now, not at the top-up
    now = await seen(client, shop)
    assert (now["balance_paisa"], now["next_renewal"]["state"]) == (5_000, "SHORT")


async def test_a_yearly_yes_renews_for_a_year(
    client: AsyncClient, unique_phone: str, balance_on: None
) -> None:
    shop, end = await ready(client, unique_phone, YEAR)
    assert (await say_yes(client, shop, "YEARLY", YEAR)).status_code == 200
    await balance_renewals()
    assert await entries(shop) == [("TOP_UP", YEAR), ("RENEWAL", -YEAR)]
    assert (await plan_end(shop))[1] >= end + timedelta(days=359)


async def test_too_little_money_takes_nothing_and_a_top_up_in_the_grace_renews(
    client: AsyncClient, unique_phone: str, balance_on: None
) -> None:
    shop, end = await ready(client, unique_phone, MONTH - 10_000)
    for _ in range(2):
        await plans_hourly()
    assert await entries(shop) == [("TOP_UP", MONTH - 10_000)] and await renewals(shop) == []
    failed = [n for n in await told(shop) if n["event"] == "AUTO_FAILED"]
    assert len(failed) == 1 and failed[0]["short_paisa"] == 10_000

    # The end passes; the money comes a day later, in the days of grace.
    past = end - timedelta(days=1, minutes=40)
    async with system_session("test: a day after the end") as db:
        row = await shop_balance.newest_plan(db, tenant_of(shop))
        assert row is not None
        row.current_period_end, row.grace_until = past, past + timedelta(days=3)
    await add(shop, 10_000)
    await plans_hourly()
    assert (await entries(shop))[-1] == ("RENEWAL", -MONTH)
    assert (await seen(client, shop))["balance_paisa"] == 0


@pytest.mark.parametrize("change", [{"auto_price_paisa": MONTH - 1}, {"auto_plan_code": "pro"}])
async def test_another_price_or_plan_than_agreed_needs_a_new_yes(
    client: AsyncClient, unique_phone: str, balance_on: None, change: dict[str, Any]
) -> None:
    shop, _ = await ready(client, unique_phone, MONTH * 3)
    await set_balance(shop, **change)
    await balance_renewals()
    assert await renewals(shop) == [] and (await seen(client, shop))["balance_paisa"] == MONTH * 3
    assert [n["event"] for n in await told(shop)] == ["AUTO_CONFIRM"]
    assert (await say_yes(client, shop)).status_code == 200
    await balance_renewals()
    assert len(await renewals(shop)) == 1


async def test_a_lower_price_is_taken_without_a_new_yes(
    client: AsyncClient, unique_phone: str, balance_on: None
) -> None:
    shop, _ = await ready(client, unique_phone, MONTH)
    await set_balance(shop, auto_price_paisa=MONTH + 20_000)
    await balance_renewals()
    assert await entries(shop) == [("TOP_UP", MONTH), ("RENEWAL", -MONTH)]


async def test_turned_off_cancelled_closing_or_not_due_takes_nothing(
    client: AsyncClient, unique_phone: str, balance_on: None
) -> None:
    from app.tenants.models import Tenant
    from tests.test_manual_payments import _another_phone

    off, _ = await ready(client, unique_phone, MONTH)
    await client.put(AUTO, json={"on": False}, headers=web(off))
    cancelled, _ = await ready(client, _another_phone(), MONTH)
    gone = await client.post("/v1/billing/cancel", json={}, headers=web(cancelled))
    assert gone.status_code == 200, gone.text
    assert (await seen(client, cancelled))["auto_renew"] is False
    closing, _ = await ready(client, _another_phone(), MONTH)
    async with system_session("test: a closing shop") as db:
        await db.execute(
            sa.update(Tenant)
            .where(Tenant.id == tenant_of(closing))
            .values(status="PENDING_DELETION")
        )
    early, _ = await ready(client, _another_phone(), MONTH, ends=timedelta(days=2))
    late, _ = await ready(client, _another_phone(), MONTH)
    async with system_session("test: long over") as db:
        row = await shop_balance.newest_plan(db, tenant_of(late))
        assert row is not None
        row.current_period_end = utc_now() - timedelta(days=9)
        row.grace_until = utc_now() - timedelta(days=6)
    await balance_renewals()
    for shop in (off, cancelled, closing, early, late):
        assert await entries(shop) == [("TOP_UP", MONTH)]


async def test_the_switch_off_keeps_what_was_agreed(
    client: AsyncClient, unique_phone: str, balance_on: None
) -> None:
    from app.common.feature_flags import FeatureFlag

    shop, _ = await ready(client, unique_phone, MONTH)
    async with system_session("test: switch off") as db:
        await db.execute(
            sa.update(FeatureFlag)
            .where(FeatureFlag.key == str(FlagKey.SHOP_BALANCE_ENABLED))
            .values(enabled=False)
        )
    await balance_renewals()
    assert len(await renewals(shop)) == 1


async def test_three_workers_at_once_renew_once(
    client: AsyncClient, unique_phone: str, balance_on: None
) -> None:
    shop, _ = await ready(client, unique_phone, MONTH * 3)
    await asyncio.gather(*(balance_renewals() for _ in range(3)))
    assert await entries(shop) == [("TOP_UP", MONTH * 3), ("RENEWAL", -MONTH)]
    assert len(await renewals(shop)) == 1


async def test_one_shop_that_fails_holds_up_nobody_and_loses_nothing(
    client: AsyncClient, unique_phone: str, balance_on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_manual_payments import _another_phone

    bad, _ = await ready(client, unique_phone, MONTH)
    good, _ = await ready(client, _another_phone(), MONTH)
    grant = shop_balance.ManualPaymentReview.approve

    async def approve(self: Any, submission_id: uuid.UUID, **kwargs: Any) -> Any:
        row = await self._db.get(BillingPaymentSubmission, submission_id)
        if row.tenant_id == tenant_of(bad):
            raise RuntimeError("invented failure")
        return await grant(self, submission_id, **kwargs)

    monkeypatch.setattr(shop_balance.ManualPaymentReview, "approve", approve)
    counts = await balance_renewals()
    assert counts["failed"] >= 1 and counts["renewed"] >= 1
    assert await entries(bad) == [("TOP_UP", MONTH)] and await renewals(bad) == []
    assert len(await renewals(good)) == 1
    monkeypatch.setattr(shop_balance.ManualPaymentReview, "approve", grant)
    await balance_renewals()
    assert len(await renewals(bad)) == 1


@pytest.mark.parametrize(
    ("paisa", "event"), [(MONTH, "AUTO_RENEW"), (MONTH - 2_000, "AUTO_SHORT"), (None, "RENEW_DUE")]
)
async def test_the_shop_hears_three_days_before(
    client: AsyncClient, unique_phone: str, balance_on: None, paisa: int | None, event: str
) -> None:
    shop, _ = await ready(client, unique_phone, paisa or 0, ends=timedelta(days=2))
    if paisa is None:
        await client.put(AUTO, json={"on": False}, headers=web(shop))
    await plans_hourly()
    (notice,) = await told(shop)
    assert notice["event"] == event
    if event == "AUTO_SHORT":
        assert notice["short_paisa"] == 2_000
    for locale in ("en", "bn"):
        title, body = render(NotificationKind.PLAN_UPDATE, notice, locale) or ("", "")
        assert title and body and "None" not in title + body and "৳0" not in title + body


@pytest.mark.parametrize("event", ["AUTO_RENEW", "AUTO_SHORT", "AUTO_FAILED", "AUTO_CONFIRM"])
def test_every_notice_names_the_plan_in_both_languages(event: str) -> None:
    params = {
        "event": event, "name_en": "Growth", "name_bn": "গ্রোথ", "date": "2027-02-01",
        "amount_paisa": 49_900, "short_paisa": 9_900,
    }  # fmt: skip
    english, bangla = (
        " ".join(render(NotificationKind.PLAN_UPDATE, params, locale) or ())
        for locale in ("en", "bn")
    )
    assert "Growth" in english and "গ্রোথ" in bangla
    if event in ("AUTO_RENEW", "AUTO_SHORT"):
        assert "৳499" in english and "৳৪৯৯" in bangla
    if event in ("AUTO_SHORT", "AUTO_FAILED"):
        assert "৳99" in english and "৳৯৯" in bangla


async def test_the_shop_is_told_what_was_taken(
    client: AsyncClient, unique_phone: str, balance_on: None
) -> None:
    import app.billing.jobs  # noqa: F401
    from tests.test_market_money import _run_handlers

    shop, _ = await ready(client, unique_phone, MONTH)
    await balance_renewals()
    with use_context(tenant_id=tenant_of(shop)):
        await _run_handlers(OutboxTopic.BILLING_MANUAL_PAYMENT_REVIEWED, tenant_of(shop))
    notes = await rows(
        Notification,
        Notification.tenant_id == tenant_of(shop),
        Notification.kind == str(NotificationKind.BILLING_PAYMENT_REVIEWED),
    )
    assert len(notes) == 1
    assert "renewed" in notes[0].title and f"৳{MONTH // 100:,}" in notes[0].body
    # A shop that uses only the creator network has a plan too: both bells show it.
    for frame in ("network", "workstation"):
        listed = await client.get("/v1/notifications", params={"app": frame}, headers=web(shop))
        assert [n["kind"] for n in listed.json()["items"]] == ["BILLING_PAYMENT_REVIEWED"]


# ---------------------------------------------------------------------------------- staff ---


async def test_staff_write_down_what_they_paid_back(
    client: AsyncClient, unique_phone: str, balance_on: None, settings: Any
) -> None:
    from tests.test_manual_payments import _another_phone

    shop = await web_shop(client, unique_phone)
    await add(shop, 50_000)
    listed = await client.get(HELD, params={"limit": 200}, headers=admin_header())
    assert listed.status_code == 200, listed.text
    assert listed.json()["held_paisa"] >= 50_000
    assert shop["tenant_id"] in [row["tenant_id"] for row in listed.json()["shops"]]

    path, reference = f"{HELD}/{shop['tenant_id']}/take-out", f"BK{uuid.uuid4().hex[:8]}"
    body = {
        "kind": "PAID_BACK", "amount_paisa": 20_000, "reference": reference,
        "note": "asked by phone", "confirmed": True,
    }  # fmt: skip
    planned = await client.post(path, json={**body, "confirmed": False}, headers=admin_header())
    assert planned.status_code == 422
    for _ in range(2):
        done = await client.post(path, json=body, headers=admin_header())
        assert done.status_code == 200, done.text
    assert done.json()["shop"]["balance_paisa"] == 30_000
    assert await entries(shop) == [("TOP_UP", 50_000), ("PAID_BACK", -20_000)]
    much = {**body, "amount_paisa": 30_100, "reference": f"BK{uuid.uuid4().hex[:8]}"}
    refused = await client.post(path, json=much, headers=admin_header())
    assert refused.status_code == 409 and "BALANCE_TOO_LOW" in refused.text

    other = await web_shop(client, _another_phone())
    await add(other, 50_000)
    async with system_session("test: the same reference for another shop") as db:
        with pytest.raises(ConflictError):
            await take_out(
                db, tenant_of(other), kind=BalanceEntryKind.PAID_BACK, amount_paisa=20_000,
                reference=reference, note="wrong shop", admin="test",
            )  # fmt: skip
    assert await entries(other) == [("TOP_UP", 50_000)]
    token = f"support-{uuid.uuid4().hex}"
    await _provision_admin(PlatformAdminRole.SUPPORT, token, settings)
    denied = await client.post(path, json=much, headers=admin_header(token))
    assert denied.status_code == 403
    log = await rows(
        AuditLog,
        AuditLog.tenant_id == tenant_of(shop),
        AuditLog.action == "billing.balance_taken_out",
    )
    assert len(log) == 1 and log[0].context["amount_paisa"] == 20_000


async def test_a_refunded_top_up_takes_back_what_is_left(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock, balance_on: None
) -> None:
    shop = await web_shop(client, unique_phone)
    begun = await start(
        client, shop, pack_code=None, top_up_paisa=60_000, expected_total_paisa=60_000
    )
    number = begun["payment"]["merchant_txn_id"]
    eps_server.pays(number, 60_000)
    row = await payment(number)
    await check_payment(row.id, staff=True)
    await on_plan(shop)
    await say_yes(client, shop)
    await balance_renewals()
    _, end = await plan_end(shop)
    done = await client.post(
        f"{STAFF}/{row.id}/refunded",
        json={
            "reference": "EPS-REF-1",
            "amount_paisa": 60_000,
            "reason": "asked",
            "confirmed": True,
        },
        headers=admin_header(),
    )
    assert done.status_code == 200, done.text
    assert done.json()["refund_result"] == {
        "kind": "BALANCE", "taken_paisa": 60_000 - MONTH, "used_paisa": MONTH,
    }  # fmt: skip
    assert (await seen(client, shop))["balance_paisa"] == 0
    assert await plan_end(shop) == ("starter", end)  # the renewal it paid for stays


async def test_closing_a_shop_with_money_in_it_tells_staff(
    client: AsyncClient, unique_phone: str, balance_on: None
) -> None:
    from app.privacy.service import PrivacyService

    shop = await web_shop(client, unique_phone)
    await add(shop, 12_000)
    async with system_session("test: the owner closes the shop") as db:
        await PrivacyService(db).request_deletion(
            tenant_id=tenant_of(shop), user_id=uuid.UUID(shop["user_id"])
        )
    asked = await rows(
        OutboxEvent,
        OutboxEvent.tenant_id == tenant_of(shop),
        OutboxEvent.topic == str(OutboxTopic.STAFF_ALERT),
    )
    assert [event.payload["kind"] for event in asked] == ["BALANCE_CLOSING"]
    assert await alert_staff("BALANCE_CLOSING", tenant_of(shop)) != "GONE"
    listed = await client.get(HELD, params={"limit": 200}, headers=admin_header())
    first = listed.json()["shops"][0]
    assert first["closing"] is True
    async with system_session("test: paid back") as db:
        await take_out(
            db, tenant_of(shop), kind=BalanceEntryKind.PAID_BACK, amount_paisa=12_000,
            reference=f"BK{uuid.uuid4().hex[:8]}", note="shop closed", admin="test",
        )  # fmt: skip
    assert await alert_staff("BALANCE_CLOSING", tenant_of(shop)) == "GONE"
