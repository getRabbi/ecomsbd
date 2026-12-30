"""Real parallel work on one PostgreSQL database: whoever asks, a payment is delivered once.

SQLite runs one writer at a time, so these say nothing there and are skipped.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.billing import online_payments
from app.billing.models import BillingPaymentSubmission
from app.billing.online_payments import check_payment, online_payments_reconcile
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import ensure_utc, utc_now
from app.db.session import system_session
from app.entitlements.models import Subscription
from app.market_ledger.models import MarketFeeInvoice, MarketJournalEntry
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
    web,
    web_shop,
)
from tests.test_admin import admin_header
from tests.test_online_payments_delivery import (
    PRICE,
    _claim_by_trx_id,
    an_invoice,
    begun,
    events,
    one_number,
    packs_of,
    tenant_of,
)
from tests.test_plans import plans_book

__all__ = ["clock", "eps_server", "manual_on", "market_on", "one_number", "pay_env"]


@pytest.fixture(autouse=True)
def _only_postgres(settings: Any) -> None:
    if not settings.database_url.startswith("postgresql"):
        pytest.skip("needs PostgreSQL")


@pytest.fixture
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    """Everybody may ask at the same moment: only the lease and the locks are left."""
    monkeypatch.setattr(online_payments, "MIN_GAP", timedelta(0))


async def test_api_worker_and_staff_at_once_deliver_once(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock, no_waiting: None
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    row = await payment(number)
    eps_server.pays(number, PRICE)
    clock.forward(minutes=3)
    answers = await asyncio.gather(
        *(online_payments_reconcile() for _ in range(3)),
        *(client.get(f"{HISTORY}/{number}", headers=web(shop)) for _ in range(4)),
        *(client.post(f"{STAFF}/{row.id}/check", headers=admin_header()) for _ in range(2)),
        return_exceptions=True,
    )
    assert not [a for a in answers if isinstance(a, BaseException)], answers
    assert (await payment(number)).state == "PAID"
    assert len(await packs_of(shop)) == 1
    assert len(await events(shop, OutboxTopic.BILLING_MANUAL_PAYMENT_REVIEWED)) == 1


async def test_two_answers_for_one_payment_deliver_once(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock, no_waiting: None
) -> None:
    """The first asker is so slow that its lease ran out, and both come back together."""
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    row = await payment(number)
    eps_server.pays(number, PRICE)
    ask, both_have_it, asked = online_payments._ask, asyncio.Barrier(2), asyncio.Event()

    async def slow(claim: Any, settings: Any) -> Any:
        found = await ask(claim, settings)
        asked.set()
        await both_have_it.wait()
        return found

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(online_payments, "_ask", slow)
        first = asyncio.create_task(check_payment(row.id))
        await asked.wait()
        clock.forward(minutes=4)
        await asyncio.gather(first, check_payment(row.id))
    assert (await payment(number)).state == "PAID" and len(await packs_of(shop)) == 1


async def test_two_tries_paid_at_one_moment_are_one_purchase(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    first = await begun(client, shop)
    numbers = [first, *[await begun(client, shop, retry_of=first) for _ in range(3)]]
    ids = []
    for number in numbers:
        eps_server.pays(number, PRICE)
        ids.append((await payment(number)).id)
    clock.forward(minutes=1)
    await asyncio.gather(*(check_payment(one) for one in ids))
    found = sorted([(p.state, p.reason) for p in [await payment(n) for n in numbers]])
    assert found == [("PAID", None), *[("REVIEW", "PAID_TWICE")] * 3]
    assert len(await packs_of(shop)) == 1


async def test_plans_paid_at_one_moment_both_count(
    client: AsyncClient,
    unique_phone: str,
    eps_server: Eps,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Three separate months, all delivered together: ninety days, not thirty."""
    plans_book(monkeypatch)
    shop = await web_shop(client, unique_phone)
    ids = []
    for _ in range(3):
        number = await begun(
            client, shop, pack_code=None, plan_code="starter", period="MONTHLY",
            expected_total_paisa=49_900,
        )  # fmt: skip
        eps_server.pays(number, 49_900)
        ids.append((await payment(number)).id)
    clock.forward(minutes=1)
    await asyncio.gather(*(check_payment(one) for one in ids))
    found = await rows(BillingPaymentSubmission, BillingPaymentSubmission.id.in_(ids))
    ends = sorted(ensure_utc(p.period_end) for p in found)
    assert len(ends) == 3
    for days, end in zip((30, 60, 90), ends, strict=True):
        assert abs(end - utc_now() - timedelta(days=days)) < timedelta(minutes=5)
    [plan] = await rows(Subscription, Subscription.tenant_id == tenant_of(shop))
    assert ensure_utc(plan.current_period_end) == ends[-1]


@pytest.mark.usefixtures("market_on", "one_number", "manual_on")
@pytest.mark.parametrize("round_", range(4))
async def test_an_invoice_paid_both_ways_at_once_has_one_settlement(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock, round_: int
) -> None:
    shop = await web_shop(client, unique_phone)
    invoice_id = await an_invoice(shop)
    number = await begun(
        client, shop, pack_code=None, invoice_id=str(invoice_id), expected_total_paisa=12_345
    )
    row = await payment(number)
    eps_server.pays(number, 12_345)
    clock.forward(minutes=1)
    if round_ % 2:
        # The TrxID was sent before; its approval races the online payment.
        claim = await _claim_by_trx_id(client, shop, invoice_id)
        other = client.post(f"/v1/admin/payments/{claim}/approve", json={}, headers=admin_header())
    else:
        other = client.post(
            f"/v1/market/fee-invoices/{invoice_id}/pay",
            json={
                "method": "BKASH",
                "payer_number": "01700000077",
                "trx_id": "TX" + uuid.uuid4().hex[:10].upper(),
            },
            headers=web(shop),
        )
    answer, asked = await asyncio.gather(other, check_payment(row.id))
    assert asked and answer.status_code in (200, 201, 409), answer.text
    after = await payment(number)
    [invoice] = await rows(MarketFeeInvoice, MarketFeeInvoice.id == invoice_id)
    settled = await rows(
        MarketJournalEntry,
        MarketJournalEntry.ref_id == invoice_id,
        MarketJournalEntry.kind == "FEE_PAID",
    )
    if after.state == "PAID":
        assert (invoice.state, invoice.payment_submission_id) == ("PAID", row.id)
        assert answer.status_code == 409 and len(settled) == 1
    else:
        assert after.state == "REVIEW" and after.paid_at is not None
        assert after.reason in ("PAID_TWICE", "MANUAL_CLAIM_WAITING")
        assert invoice.payment_submission_id != row.id
        assert len(settled) == (1 if invoice.state == "PAID" else 0)


async def test_the_same_click_from_many_tabs_reaches_eps_once(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    body = order()
    answers = await asyncio.gather(
        *(client.post(START, json=body, headers=web(shop)) for _ in range(6))
    )
    assert {a.status_code for a in answers} <= {200, 201}, [a.text for a in answers]
    assert len({a.json()["payment"]["merchant_txn_id"] for a in answers}) == 1
    assert len(eps_server.started) == 1


async def test_a_refund_and_a_late_answer_do_not_cross(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock, no_waiting: None
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    row = await payment(number)
    await change(
        number, state="REVIEW", reason="GRANT_FAILED", paid_at=clock.now, next_check_at=None,
        evidence={"status_word": "Success", "amount_paisa": PRICE},
    )  # fmt: skip
    eps_server.pays(number, PRICE)
    refund = client.post(
        f"{STAFF}/{row.id}/refunded",
        json={
            "reference": f"R-{number[:10]}",
            "amount_paisa": PRICE,
            "reason": "Not delivered",
            "confirmed": True,
        },
        headers=admin_header(),
    )
    done, _ = await asyncio.gather(refund, check_payment(row.id, staff=True))
    assert done.status_code == 200, done.text
    after = await payment(number)
    assert after.state == "REFUNDED"
    left = [pack.remaining for pack in await packs_of(shop)]
    assert left in ([], [0]), left


async def test_two_workers_share_the_due_payments(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    numbers = [await begun(client, shop) for _ in range(7)]
    for number in numbers:
        eps_server.pays(number, PRICE)
    clock.forward(minutes=3)
    await asyncio.gather(*(online_payments_reconcile() for _ in range(3)))
    for number in numbers:
        assert (await payment(number)).state == "PAID" and eps_server.asked(number) == 1
    assert len(await packs_of(shop)) == 7
    async with system_session("test: one notice each") as db:
        told = await db.scalar(
            sa.select(sa.func.count())
            .select_from(OutboxEvent)
            .where(
                OutboxEvent.tenant_id == tenant_of(shop),
                OutboxEvent.topic == str(OutboxTopic.BILLING_MANUAL_PAYMENT_REVIEWED),
            )
        )
    assert told == 7
