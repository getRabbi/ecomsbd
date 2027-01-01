"""Finding out that an online payment was paid, and delivering it exactly once."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

from app.billing import online_payments
from app.billing.models import BillingPaymentSubmission, BillingTransaction
from app.billing.online_models import OnlinePayment
from app.billing.online_payments import check_payment, online_payments_reconcile
from app.common.audit import AuditLog
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import ensure_utc, utc_now
from app.core.ids import new_id
from app.credits.models import SmsCreditPack
from app.db.session import system_session
from app.entitlements.models import Subscription
from app.market_ledger.models import MarketFeeInvoice
from app.notifications.models import Notification
from app.promotions.engine import PACK, Promotions
from app.promotions.models import Promotion, PromotionRedemption
from tests.conftest_online import (
    HISTORY,
    STAFF,
    START,
    Clock,
    Eps,
    change,
    clock,
    eps_server,
    manual_on,
    market_on,
    order,
    pay_env,
    payment,
    rows,
    start,
    web,
    web_shop,
)
from tests.conftest_online import PACK as SMS_PACK
from tests.test_admin import admin_header
from tests.test_plans import LATER_BODY, plans_book
from tests.test_promotions import _claim, _running

__all__ = ["clock", "eps_server", "manual_on", "market_on", "pay_env"]

PRICE = SMS_PACK["price_paisa"]


def tenant_of(shop: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(shop["tenant_id"])


async def packs_of(shop: dict[str, Any]) -> list[SmsCreditPack]:
    return await rows(SmsCreditPack, SmsCreditPack.tenant_id == tenant_of(shop))


async def events(shop: dict[str, Any], topic: OutboxTopic) -> list[OutboxEvent]:
    return await rows(
        OutboxEvent, OutboxEvent.tenant_id == tenant_of(shop), OutboxEvent.topic == str(topic)
    )


async def alerts(row: OnlinePayment) -> list[str]:
    found = await rows(OutboxEvent, OutboxEvent.dedupe_key.like(f"staff.alert:online:{row.id}:%"))
    return [str(event.dedupe_key).split(":")[3] for event in found]


async def begun(client: AsyncClient, shop: dict[str, Any], **changes: Any) -> str:
    return (await start(client, shop, **changes))["payment"]["merchant_txn_id"]


async def staff_check(client: AsyncClient, number: str) -> dict[str, Any]:
    row = await payment(number)
    done = await client.post(f"{STAFF}/{row.id}/check", headers=admin_header())
    assert done.status_code == 200, done.text
    return done.json()["payment"]


async def an_invoice(shop: dict[str, Any], paisa: int = 12_345) -> uuid.UUID:
    """An open fee invoice with its ledger entry, as :class:`FeeInvoiceService` issues one."""
    from app.core.config import get_settings
    from app.market_ledger.book import fee_invoice_lines
    from app.market_ledger.models import EntryKind
    from app.market_ledger.service import LedgerService

    async with system_session("test: a fee invoice") as db:
        row = MarketFeeInvoice(
            tenant_id=tenant_of(shop),
            month="2026-11",
            fees_paisa=paisa,
            amount_paisa=paisa,
            state="OPEN",
            issued_at=utc_now(),
            due_at=utc_now() + timedelta(days=15),
        )
        db.add(row)
        await db.flush()
        await LedgerService(db).post(
            EntryKind.FEE_INVOICE,
            f"fee-invoice:{row.id}",
            fee_invoice_lines(tenant_of(shop), get_settings().market_platform_tenant_id, paisa),
            memo="Platform fee",
            ref_type="market_fee_invoice",
            ref_id=row.id,
        )
        return row.id


# ----------------------------------------------------------------- the three purchases ---


async def test_a_closed_tab_still_gets_its_pack_once(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    eps_server.pays(number, PRICE)
    await online_payments_reconcile()
    assert eps_server.asked(number) == 0  # not its time yet
    clock.forward(minutes=2, seconds=1)
    for _ in range(3):
        await online_payments_reconcile()
        clock.forward(minutes=3)
    assert eps_server.asked(number) == 1

    row = await payment(number)
    assert (row.state, row.reason, row.next_check_at) == ("PAID", None, None)
    assert row.checkout_enc is None and row.lease_id is None and row.paid_at is not None
    assert row.eps_txn_id == f"EPS{number[:12]}" and row.financial_entity == "OKWallet"
    [pack] = await packs_of(shop)
    assert (pack.units, pack.remaining, pack.payment_submission_id) == (200, 200, row.id)

    [paid] = await rows(BillingPaymentSubmission, BillingPaymentSubmission.id == row.id)
    assert row.submission_id == paid.id
    assert (paid.method, paid.trx_id, paid.state) == ("EPS", number, "APPROVED")
    assert (paid.payer_number_masked, paid.payer_key) == ("", None)
    assert (paid.amount_paisa, paid.submitted_by) == (PRICE, uuid.UUID(shop["user_id"]))

    # One notice for the buyer, nothing for the staff, and no invented human in the audit.
    [told] = await events(shop, OutboxTopic.BILLING_MANUAL_PAYMENT_REVIEWED)
    assert told.payload["state"] == "APPROVED"
    assert not await events(shop, OutboxTopic.STAFF_ALERT)
    log = await rows(AuditLog, AuditLog.tenant_id == tenant_of(shop))
    mine = [e for e in log if e.entity_id == str(row.id) and "submitted" not in e.action]
    assert len(mine) >= 3
    for entry in mine:
        if entry.action != "billing.online_payment_started":
            assert (entry.actor_type, entry.actor_id) == ("SYSTEM", None), entry.action

    seen = (await client.get(f"{HISTORY}/{number}", headers=web(shop))).json()
    assert (seen["state"], seen["units"], seen["money_received"]) == ("PAID", 200, True)
    old = (await client.get("/v1/billing/manual-payments", headers=web(shop))).json()
    assert [(p["method"], p["trx_id"], p["refunded_at"]) for p in old] == [("EPS", number, None)]
    assert eps_server.asked(number) == 1  # a finished payment is not asked about again


async def test_a_plan_is_bought_and_then_extended_from_its_end(
    client: AsyncClient,
    unique_phone: str,
    eps_server: Eps,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plans_book(monkeypatch)
    shop = await web_shop(client, unique_phone)
    plan = {"pack_code": None, "plan_code": "starter", "period": "MONTHLY"}
    ends = []
    for _ in range(2):
        number = await begun(client, shop, **plan, expected_total_paisa=49_900)
        eps_server.pays(number, 49_900)
        clock.forward(seconds=20)
        seen = (await client.get(f"{HISTORY}/{number}", headers=web(shop))).json()
        assert (seen["state"], seen["plan_code"], seen["months"]) == ("PAID", "starter", 1)
        ends.append(seen["valid_until"])
    money = await rows(BillingTransaction, BillingTransaction.tenant_id == tenant_of(shop))
    assert [m.amount_paisa for m in money] == [49_900, 49_900]
    [sub] = await rows(Subscription, Subscription.tenant_id == tenant_of(shop))
    assert sub.status == "ACTIVE" and sub.plan_code == "starter"
    left = ensure_utc(sub.current_period_end) - utc_now()
    assert timedelta(days=59) < left <= timedelta(days=60)
    assert ends[0] < ends[1]


async def test_a_change_of_plan_keeps_the_worth_of_the_time_left(
    client: AsyncClient,
    unique_phone: str,
    eps_server: Eps,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plans_book(monkeypatch)
    shop = await web_shop(client, unique_phone)

    async def buys(plan: str, period: str, amount: int) -> None:
        number = await begun(
            client, shop, pack_code=None, plan_code=plan, period=period,
            expected_total_paisa=amount,
        )  # fmt: skip
        eps_server.pays(number, amount)
        clock.forward(seconds=20)
        seen = (await client.get(f"{HISTORY}/{number}", headers=web(shop))).json()
        assert (seen["state"], seen["plan_code"]) == ("PAID", plan)

    async def days_left() -> dict[str, int]:
        options = await client.get("/v1/billing/plan-options", headers=web(shop))
        left: dict[str, int] = options.json()["current"]["left_days"]
        return left

    await buys("starter", "YEARLY", 499_000)
    # What the plans page says before the money is what the payment then does.
    assert await days_left() == {"starter": 360, "pro": 120}
    await buys("pro", "MONTHLY", 149_900)
    [sub] = await rows(Subscription, Subscription.tenant_id == tenant_of(shop))
    assert (sub.status, sub.plan_code) == ("ACTIVE", "pro")
    left = ensure_utc(sub.current_period_end) - utc_now()
    assert timedelta(days=149) < left <= timedelta(days=150)
    # The same plan again: every day stays.
    await buys("pro", "MONTHLY", 149_900)
    assert (await days_left())["pro"] == 180


async def test_what_was_sold_is_what_is_delivered_after_a_price_change(
    client: AsyncClient,
    unique_phone: str,
    eps_server: Eps,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plans_book(monkeypatch)
    shop = await web_shop(client, unique_phone)
    plan = {"pack_code": None, "plan_code": "starter", "period": "MONTHLY"}
    number = await begun(client, shop, **plan, expected_total_paisa=49_900)
    dearer = [
        {**p, "price_monthly_paisa": 59_900} if p["code"] == "starter" else p
        for p in LATER_BODY["plans"]
    ]
    plans_book(monkeypatch, body={**LATER_BODY, "plans": dearer})
    refused = await client.post(
        START, json=order(**plan, expected_total_paisa=49_900), headers=web(shop)
    )
    assert refused.json()["details"] == {"code": "PRICE_CHANGED", "amount_paisa": 59_900}
    # The one started before keeps its price, and is delivered as it was sold.
    eps_server.pays(number, 49_900)
    clock.forward(minutes=3)
    await online_payments_reconcile()
    row = await payment(number)
    assert (row.state, row.amount_paisa) == ("PAID", 49_900)
    [sub] = await rows(Subscription, Subscription.tenant_id == tenant_of(shop))
    assert (sub.status, sub.plan_code) == ("ACTIVE", "starter")


@pytest.mark.usefixtures("market_on")
async def test_a_fee_invoice_is_settled_with_one_notice(
    client: AsyncClient,
    unique_phone: str,
    other_phones: tuple[str, str],
    eps_server: Eps,
    clock: Clock,
) -> None:
    shop = await web_shop(client, unique_phone)
    invoice_id = await an_invoice(shop)
    listed = (await client.get("/v1/market/fee-invoices", headers=web(shop))).json()
    assert listed["online"]["available"] and listed["items"][0]["state"] == "OPEN"
    # No receiving number here: the page then offers no TrxID form.
    assert listed["manual"] == {"available": False}
    invoice = {"pack_code": None, "invoice_id": str(invoice_id), "expected_total_paisa": 12_345}

    stranger = await web_shop(client, other_phones[0])
    foreign = await client.post(START, json=order(**invoice), headers=web(stranger))
    assert foreign.status_code == 404

    number = await begun(client, shop, **invoice)
    # Until it is paid the invoice stays open for a TrxID.
    assert (await rows(MarketFeeInvoice, MarketFeeInvoice.id == invoice_id))[0].state == "OPEN"
    eps_server.pays(number, 12_345)
    clock.forward(minutes=3)
    await online_payments_reconcile()
    [paid] = await rows(MarketFeeInvoice, MarketFeeInvoice.id == invoice_id)
    row = await payment(number)
    assert (paid.state, paid.payment_submission_id, row.state) == ("PAID", row.id, "PAID")
    assert row.order_id == invoice_id

    import app.billing.jobs  # noqa: F401 - registers the handler
    from app.db.session import session_scope
    from app.worker.jobs import HANDLERS

    for event in await events(shop, OutboxTopic.BILLING_MANUAL_PAYMENT_REVIEWED):
        async with session_scope() as db:
            await HANDLERS[event.topic](db, event)
    assert not await rows(Notification, Notification.tenant_id == tenant_of(shop))
    again = await client.post(START, json=order(**invoice), headers=web(shop))
    assert again.status_code == 409


# ---------------------------------------------------------------- not proved, or wrong ---


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ({"TotalAmount": "99.00"}, "OTHER_AMOUNT"),
        ({"MerchantTransactionId": "9" * 20}, "OTHER_PAYMENT"),
        ({"TotalAmount": "1,00.00"}, "AMOUNT_UNREADABLE"),
        ({"ErrorCode": "77"}, "SUCCESS_WITH_ERROR"),
        ({"TransactionType": "Refund"}, "NOT_A_PURCHASE"),
        ({"CurrencyCode": "USD"}, "OTHER_CURRENCY"),
    ],
)
async def test_a_success_that_does_not_fit_goes_to_a_person_and_stays_there(
    client: AsyncClient,
    unique_phone: str,
    eps_server: Eps,
    clock: Clock,
    answer: dict[str, str],
    reason: str,
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    eps_server.pays(number, PRICE, **answer)
    clock.forward(minutes=3)
    await online_payments_reconcile()
    row = await payment(number)
    assert (row.state, row.reason, row.paid_at) == ("REVIEW", reason, None)
    assert await alerts(row) == [reason]
    proof = row.evidence
    # Even a perfect answer later does not deliver it by itself.
    eps_server.pays(number, PRICE)
    clock.forward(hours=5)
    await online_payments_reconcile()
    await staff_check(client, number)
    after = await payment(number)
    assert (after.state, after.reason, after.evidence) == ("REVIEW", reason, proof)
    assert not await packs_of(shop) and await alerts(row) == [reason]
    seen = (await client.get(f"{HISTORY}/{number}", headers=web(shop))).json()
    assert (seen["review"], seen["money_received"]) == ("CHECKING", False)


async def test_the_whole_time_table_and_a_payment_after_it_expired(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    born = clock.now
    expired_at = None
    while (row := await payment(number)).next_check_at is not None:
        clock.now = ensure_utc(row.next_check_at)
        await online_payments_reconcile()
        if expired_at is None and (await payment(number)).state == "EXPIRED":
            expired_at = clock.now - born
    assert abs(expired_at - timedelta(hours=48)) < timedelta(minutes=5)
    assert clock.now - born >= timedelta(days=9) - timedelta(minutes=5)
    # 4 early looks, one every three hours, one at 48 h, seven daily ones.
    assert eps_server.asked(number) == 4 + 15 + 1 + 7
    ended = [e.action for e in await rows(AuditLog, AuditLog.entity_id == str(row.id))]
    assert ended.count("billing.online_payment_expired") == 1
    # Nobody is asked any more, except by a person; and money that came late is still honoured.
    eps_server.pays(number, PRICE)
    clock.forward(hours=1)
    await client.get(f"{HISTORY}/{number}", headers=web(shop))
    assert (await payment(number)).state == "EXPIRED"
    assert (await staff_check(client, number))["state"] == "PAID"
    assert len(await packs_of(shop)) == 1


async def test_looking_is_shared_and_never_moves_the_end(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    due = (await payment(number)).next_check_at
    clock.forward(seconds=5)
    for _ in range(4):
        await client.get(f"{HISTORY}/{number}", headers=web(shop))
    await staff_check(client, number)
    assert eps_server.asked(number) == 1
    clock.forward(seconds=11)
    await client.get(f"{HISTORY}/{number}", headers=web(shop))
    assert eps_server.asked(number) == 2
    assert (await payment(number)).next_check_at == due


async def test_an_outage_loses_nothing(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    eps_server.pays(number, PRICE)
    eps_server.down = True
    for _ in range(3):
        clock.forward(minutes=6)
        await online_payments_reconcile()
    row = await payment(number)
    assert row.state == "PENDING" and row.checks >= 2 and not await alerts(row)
    eps_server.down = False
    clock.forward(hours=1)
    await online_payments_reconcile()
    assert (await payment(number)).state == "PAID"


# ------------------------------------------------------------------ money, no delivery ---


async def test_money_whose_delivery_failed_is_kept_and_delivered_later(
    client: AsyncClient,
    unique_phone: str,
    eps_server: Eps,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    eps_server.pays(number, PRICE)
    clock.forward(minutes=3)
    real = online_payments.ManualPaymentReview.approve

    async def breaks(self: Any, submission_id: uuid.UUID, **kwargs: Any) -> Any:
        await real(self, submission_id, **kwargs)
        raise RuntimeError("invented failure after the grant")

    with monkeypatch.context() as patch:
        patch.setattr(online_payments.ManualPaymentReview, "approve", breaks)
        await online_payments_reconcile()
    row = await payment(number)
    assert (row.state, row.reason, row.submission_id) == ("REVIEW", "GRANT_FAILED", None)
    assert row.paid_at is not None and await alerts(row) == ["GRANT_FAILED"]
    # Not one part of the failed delivery is left.
    assert not await packs_of(shop)
    assert not await rows(BillingPaymentSubmission, BillingPaymentSubmission.id == row.id)
    assert not await events(shop, OutboxTopic.BILLING_MANUAL_PAYMENT_REVIEWED)
    seen = (await client.get(f"{HISTORY}/{number}", headers=web(shop))).json()
    assert (seen["state"], seen["money_received"]) == ("REVIEW", True)
    # The worker does not try by itself; EPS must still say yes when a person does.
    clock.forward(hours=1)
    await online_payments_reconcile()
    eps_server.down = True
    assert (await staff_check(client, number))["state"] == "REVIEW"
    eps_server.down = False
    clock.forward(minutes=1)
    done = await staff_check(client, number)
    assert (done["state"], done["reason"]) == ("PAID", None)
    after = await payment(number)
    assert after.evidence == row.evidence and after.paid_at == row.paid_at
    assert len(await packs_of(shop)) == 1


async def test_two_tries_of_one_purchase_are_delivered_once(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    first = await begun(client, shop)
    second = await begun(client, shop, retry_of=first)
    apart = await begun(client, shop)
    for number in (first, second, apart):
        eps_server.pays(number, PRICE)
    clock.forward(minutes=3)
    await online_payments_reconcile()
    states = {n: await payment(n) for n in (first, second, apart)}
    assert states[apart].state == "PAID"
    pair = sorted([states[first], states[second]], key=lambda p: p.state)
    assert [(p.state, p.reason) for p in pair] == [("PAID", None), ("REVIEW", "PAID_TWICE")]
    extra = pair[1]
    assert extra.paid_at is not None and extra.evidence["other_payment"] == pair[0].merchant_txn_id
    assert len(await packs_of(shop)) == 2  # the purchase, and the separate one
    seen = (await client.get(f"{HISTORY}/{extra.merchant_txn_id}", headers=web(shop))).json()
    assert (seen["review"], seen["money_received"]) == ("PAID_TWICE", True)
    clock.forward(minutes=1)
    assert (await staff_check(client, extra.merchant_txn_id))["reason"] == "PAID_TWICE"
    assert len(await packs_of(shop)) == 2
    more = await client.post(START, json=order(retry_of=first), headers=web(shop))
    assert more.status_code == 409 and more.json()["details"]["code"] == "ALREADY_PAID"


async def test_one_eps_number_never_pays_twice(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    one, two = await begun(client, shop), await begun(client, shop)
    for number in (one, two):
        eps_server.pays(number, PRICE, EpsTransactionId=f"SAME{one[:10]}")
    clock.forward(minutes=3)
    await online_payments_reconcile()
    states = sorted([(p.state, p.reason) for p in (await payment(one), await payment(two))])
    assert states == [("PAID", None), ("REVIEW", "EPS_ID_REUSED")]
    assert len(await packs_of(shop)) == 1


async def test_a_deleted_shop_gets_nothing(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    from app.tenants.models import Tenant

    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    eps_server.pays(number, PRICE)
    async with system_session("test: the shop is gone") as db:
        await db.execute(
            sa.update(Tenant).where(Tenant.id == tenant_of(shop)).values(deleted_at=utc_now())
        )
    clock.forward(minutes=3)
    await online_payments_reconcile()
    row = await payment(number)
    assert (row.state, row.reason) == ("REVIEW", "SHOP_GONE") and row.paid_at is not None


# --------------------------------------------------------------- beside a manual TrxID ---


async def _claim_by_trx_id(client: AsyncClient, shop: dict[str, Any], invoice: uuid.UUID) -> str:
    sent = await client.post(
        f"/v1/market/fee-invoices/{invoice}/pay",
        json={
            "method": "BKASH",
            "payer_number": "01700000077",
            "trx_id": "TX" + uuid.uuid4().hex[:10].upper(),
        },
        headers=web(shop),
    )
    assert sent.status_code == 201, sent.text
    return sent.json()["payment"]["id"]


@pytest.fixture
def one_number(monkeypatch: pytest.MonkeyPatch, pay_env: Any) -> None:
    from tests.test_manual_payments import _env

    _env(
        monkeypatch,
        MANUAL_PAYMENT_ACCOUNTS='[{"method":"BKASH","number":"01700000001","label":"Shop"}]',
    )


@pytest.mark.usefixtures("market_on", "one_number", "manual_on")
@pytest.mark.parametrize("claim_is_real", [False, True])
async def test_an_invoice_paid_online_while_a_trx_id_waits(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock, claim_is_real: bool
) -> None:
    shop = await web_shop(client, unique_phone)
    invoice_id = await an_invoice(shop)
    invoice = {"pack_code": None, "invoice_id": str(invoice_id), "expected_total_paisa": 12_345}
    number = await begun(client, shop, **invoice)
    claim = await _claim_by_trx_id(client, shop, invoice_id)
    eps_server.pays(number, 12_345)
    clock.forward(minutes=3)
    await online_payments_reconcile()
    row = await payment(number)
    assert (row.state, row.reason) == ("REVIEW", "MANUAL_CLAIM_WAITING")
    [held] = await rows(MarketFeeInvoice, MarketFeeInvoice.id == invoice_id)
    assert (held.state, str(held.payment_submission_id)) == ("SUBMITTED", claim)
    detail = await client.get(f"{STAFF}/{row.id}", headers=admin_header())
    assert detail.json()["other_claim"]["id"] == claim
    seen = (await client.get(f"{HISTORY}/{number}", headers=web(shop))).json()
    assert (seen["review"], seen["money_received"]) == ("INVOICE_CLAIM", True)

    decided = "approve" if claim_is_real else "reject"
    body = {} if claim_is_real else {"reason": "No such money"}
    said = await client.post(
        f"/v1/admin/payments/{claim}/{decided}", json=body, headers=admin_header()
    )
    assert said.status_code == 200, said.text
    clock.forward(minutes=1)
    done = await staff_check(client, number)
    [after] = await rows(MarketFeeInvoice, MarketFeeInvoice.id == invoice_id)
    assert after.state == "PAID"
    if claim_is_real:
        assert (done["state"], done["reason"]) == ("REVIEW", "PAID_TWICE")
        assert str(after.payment_submission_id) == claim
    else:
        assert done["state"] == "PAID" and after.payment_submission_id == row.id


@pytest.mark.usefixtures("market_on", "one_number", "manual_on")
async def test_a_trx_id_cannot_settle_what_eps_has_settled(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    """The other order: an old claim is approved after the online payment was delivered."""
    shop = await web_shop(client, unique_phone)
    invoice_id = await an_invoice(shop)
    claim = await _claim_by_trx_id(client, shop, invoice_id)
    async with system_session("test: the claim lost its hold") as db:
        await db.execute(
            sa.update(MarketFeeInvoice)
            .where(MarketFeeInvoice.id == invoice_id)
            .values(state="OPEN", payment_submission_id=None)
        )
    number = await begun(
        client, shop, pack_code=None, invoice_id=str(invoice_id), expected_total_paisa=12_345
    )
    eps_server.pays(number, 12_345)
    clock.forward(minutes=3)
    await online_payments_reconcile()
    assert (await payment(number)).state == "PAID"
    refused = await client.post(
        f"/v1/admin/payments/{claim}/approve", json={}, headers=admin_header()
    )
    assert refused.status_code == 409
    assert refused.json()["details"]["code"] == "INVOICE_ALREADY_PAID"
    # A submission after it is settled is refused as well.
    late = await client.post(
        f"/v1/market/fee-invoices/{invoice_id}/pay",
        json={"method": "BKASH", "payer_number": "01700000077", "trx_id": "TXLATE1234"},
        headers=web(shop),
    )
    assert late.status_code == 409


# ----------------------------------------------------------------------- the discount ---


async def a_pack_code(shop: dict[str, Any], *, budget: int = 1_000_000) -> uuid.UUID:
    async with system_session("test: a pack code") as db:
        promotion = await _running(
            db,
            "COUPON",
            benefit={"kind": "PACK_PERCENT_OFF", "percent": 20, "cap_paisa": 50_000},
            budget_paisa=budget,
        )
        await _claim(db, promotion, tenant_of(shop))
        return promotion.id


async def used(promotion_id: uuid.UUID) -> int:
    return (await rows(Promotion, Promotion.id == promotion_id))[0].used_paisa


async def redemption(number: str) -> PromotionRedemption:
    row = await payment(number)
    [found] = await rows(
        PromotionRedemption,
        PromotionRedemption.deal_type == PACK,
        PromotionRedemption.deal_id == row.id,
    )
    return found


OFF = PRICE // 5


async def test_a_discount_is_kept_aside_settled_and_given_back(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    promotion = await a_pack_code(shop)
    wrong = await client.post(START, json=order(), headers=web(shop))
    assert wrong.json()["details"] == {"code": "PRICE_CHANGED", "amount_paisa": PRICE - OFF}
    assert await used(promotion) == 0  # nothing is held for a start that did not happen

    number = await begun(client, shop, expected_total_paisa=PRICE - OFF)
    assert await used(promotion) == OFF
    # Trying again moves the offer to the new try.
    again = await begun(client, shop, expected_total_paisa=PRICE - OFF, retry_of=number)
    assert await used(promotion) == OFF
    assert (await redemption(number)).state == "RELEASED"
    eps_server.pays(again, PRICE - OFF)
    clock.forward(minutes=3)
    await online_payments_reconcile()
    row = await payment(again)
    assert row.state == "PAID" and "discount_shortfall_paisa" not in row.evidence
    assert (await redemption(again)).state == "CONSUMED" and await used(promotion) == OFF


async def test_a_late_payment_takes_its_discount_again_or_says_that_it_could_not(
    client: AsyncClient,
    unique_phone: str,
    other_phones: tuple[str, str],
    eps_server: Eps,
    clock: Clock,
) -> None:
    shop = await web_shop(client, unique_phone)
    promotion = await a_pack_code(shop, budget=OFF)
    late = await begun(client, shop, expected_total_paisa=PRICE - OFF)
    clock.forward(hours=49)
    await online_payments_reconcile()
    assert (await payment(late)).state == "EXPIRED" and await used(promotion) == 0
    eps_server.pays(late, PRICE - OFF)
    clock.forward(days=1)
    await online_payments_reconcile()
    row = await payment(late)
    assert row.state == "PAID" and "discount_shortfall_paisa" not in row.evidence
    assert await used(promotion) == OFF and (await redemption(late)).state == "CONSUMED"

    # Another shop's late payment, whose budget somebody else has used meanwhile.
    other = await web_shop(client, other_phones[0])
    second = await a_pack_code(other, budget=OFF)
    gone = await begun(client, other, expected_total_paisa=PRICE - OFF)
    clock.forward(hours=49)
    await online_payments_reconcile()
    async with system_session("test: the budget is spent") as db:
        await db.execute(sa.update(Promotion).where(Promotion.id == second).values(used_paisa=OFF))
    eps_server.pays(gone, PRICE - OFF)
    clock.forward(days=1)
    await online_payments_reconcile()
    row = await payment(gone)
    assert row.state == "PAID" and row.evidence["discount_shortfall_paisa"] == OFF
    assert await alerts(row) == ["DISCOUNT_SHORTFALL"]
    assert await used(second) == OFF  # never overdrawn
    assert [p.units for p in await packs_of(other)] == [200]


async def test_a_released_offer_is_taken_again_only_once(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    from app.core.config import get_settings

    shop = await web_shop(client, unique_phone)
    promotion = await a_pack_code(shop)
    number = await begun(client, shop, expected_total_paisa=PRICE - OFF)
    row = await payment(number)
    async with system_session("test: released") as db:
        engine = Promotions(db, get_settings())
        await engine.release(PACK, row.id)
        assert await engine.take_again(PACK, row.id, OFF)
        assert await engine.take_again(PACK, row.id, OFF)
        assert not await engine.take_again(PACK, new_id(), OFF)
    assert await used(promotion) == OFF


# ----------------------------------------------------------- switches, crashes, orders ---


async def test_switched_off_only_stops_new_payments(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    from tests.test_online_payments import _switch

    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    await _switch(False)
    eps_server.pays(number, PRICE)
    clock.forward(minutes=3)
    await online_payments_reconcile()
    assert (await payment(number)).state == "PAID" and len(await packs_of(shop)) == 1
    assert (await client.get(HISTORY, headers=web(shop))).json()[0]["state"] == "PAID"


async def test_lost_settings_are_told_once_a_day_and_lose_nothing(
    client: AsyncClient,
    unique_phone: str,
    eps_server: Eps,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import get_settings

    async def told() -> int:
        found = await rows(OutboxEvent, OutboxEvent.topic == str(OutboxTopic.STAFF_ALERT))
        return sum(event.payload.get("kind") == "ONLINE_STRANDED" for event in found)

    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    eps_server.pays(number, PRICE)
    before = await told()
    without = get_settings().model_copy(update={"eps_base_url": ""})
    with monkeypatch.context() as patch:
        patch.setattr(online_payments, "get_settings", lambda: without)
        clock.forward(minutes=5)
        await online_payments_reconcile()
        assert await told() == before  # a minute's gap is not an incident
        clock.forward(minutes=30)
        for _ in range(3):
            await online_payments_reconcile()
        assert await told() == before + 1
    assert (await payment(number)).state == "PENDING"
    await online_payments_reconcile()
    assert (await payment(number)).state == "PAID"


async def test_a_worker_that_died_only_delays_it(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    eps_server.pays(number, PRICE)
    clock.forward(minutes=3)
    await change(number, lease_id=new_id(), lease_until=clock.now + timedelta(minutes=3))
    await online_payments_reconcile()
    assert (await payment(number)).state == "PENDING" and eps_server.asked(number) == 0
    clock.forward(minutes=3, seconds=1)
    await online_payments_reconcile()
    assert (await payment(number)).state == "PAID"


@pytest.mark.parametrize("meanwhile", ["another_lease", "PAID", "REFUNDED"])
async def test_an_old_answer_changes_nothing(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock, meanwhile: str
) -> None:
    """The answer comes back after somebody else has moved on."""
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    eps_server.pays(number, PRICE)
    ask = online_payments._ask

    async def slow(claim: Any, settings: Any) -> Any:
        found = await ask(claim, settings)
        values = {"state": meanwhile} if meanwhile != "another_lease" else {"lease_id": new_id()}
        await change(number, **values)
        return found

    row = await payment(number)
    clock.forward(minutes=3)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(online_payments, "_ask", slow)
        assert await check_payment(row.id)
    after = await payment(number)
    assert after.state == ("PENDING" if meanwhile == "another_lease" else meanwhile)
    assert after.submission_id is None and not await packs_of(shop)


async def test_the_other_environments_payments_are_left_alone(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    await change(number, environment="LIVE")
    clock.forward(minutes=5)
    await online_payments_reconcile()
    assert not await check_payment((await payment(number)).id, staff=True)
    assert eps_server.asked(number) == 0


async def test_an_online_payment_links_no_shops_and_hides_no_link(
    client: AsyncClient,
    unique_phone: str,
    other_phones: tuple[str, str],
    eps_server: Eps,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two shops that typed one phone at the checkout are not the same people for it. A number
    they both proved still says so."""
    from app.core.config import get_settings
    from app.db.tenancy import allow_cross_tenant
    from app.promotions.people import links
    from tests.test_promotions import _person

    monkeypatch.setattr(get_settings(), "promo_phone_pepper", SecretStr("q" * 40))
    one = await web_shop(client, unique_phone)
    two = await web_shop(client, other_phones[0])
    for shop in (one, two):
        number = await begun(client, shop)
        eps_server.pays(number, PRICE)
        clock.forward(minutes=3)
        await online_payments_reconcile()
        assert (await payment(number)).state == "PAID"

    async def linked() -> list[str]:
        async with system_session("test: are these the same people") as db:
            with allow_cross_tenant("test: compare two shops"):
                return await links(
                    db,
                    get_settings(),
                    tenant_of(one),
                    tenant_of(two),
                    now=utc_now(),
                    network=False,
                )

    assert await linked() == []
    async with system_session("test: both proved one phone") as db:
        for shop in (one, two):
            await _person(db, tenant_of(shop), "01799999999")
    assert await linked() == ["PHONE"]
