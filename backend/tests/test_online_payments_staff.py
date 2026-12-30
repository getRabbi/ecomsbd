"""The staff's list of online payments, and writing down refunds that EPS has made."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.admin.models import PlatformAdminRole
from app.billing.models import BillingTransaction
from app.common.audit import AuditLog
from app.core.clock import business_date, ensure_utc, utc_now
from app.credits.models import SmsCreditPack
from app.db.session import system_session
from app.entitlements.models import Subscription
from app.market_ledger.models import MarketFeeInvoice
from tests.conftest_commerce import grant_plan
from tests.conftest_online import (
    BUYER,
    HISTORY,
    PAGE,
    STAFF,
    Clock,
    Eps,
    change,
    clock,
    eps_server,
    market_on,
    pay_env,
    payment,
    rows,
    web,
    web_shop,
)
from tests.test_admin import _provision_admin, admin_header
from tests.test_online_payments_delivery import (
    PRICE,
    an_invoice,
    begun,
    packs_of,
    staff_check,
    tenant_of,
)
from tests.test_plans import plans_book

__all__ = ["clock", "eps_server", "market_on", "pay_env"]

REF = "EPS-REFUND-0001"


async def paid(client: AsyncClient, shop: dict[str, Any], server: Eps, **changes: Any) -> str:
    """Started, paid, and seen by the buyer."""
    number = await begun(client, shop, **changes)
    server.pays(number, changes.get("expected_total_paisa", PRICE))
    seen = await client.get(f"{HISTORY}/{number}", headers=web(shop))
    assert seen.json()["state"] == "PAID", seen.text
    return number


async def act(client: AsyncClient, number: str, action: str, token: str = "", **body: Any) -> Any:
    row = await payment(number)
    headers = admin_header(token) if token else admin_header()
    return await client.post(f"{STAFF}/{row.id}/{action}", json=body, headers=headers)


async def refund(client: AsyncClient, number: str, amount: int = PRICE, **changes: Any) -> Any:
    body = {
        "reference": REF + number[:6],
        "amount_paisa": amount,
        "reason": "Asked for by the shop",
        "confirmed": True,
        **changes,
    }
    return await act(client, number, "refunded", **body)


async def test_the_list_shows_reviews_first_and_nothing_private(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone, shop_name="Listed Shop")
    review = await begun(client, shop)
    eps_server.pays(review, PRICE + 100)
    await staff_check(client, review)
    clock.forward(minutes=1)
    good = await paid(client, shop, eps_server)
    clock.forward(minutes=1)
    waits = await begun(client, shop)

    async def listed(**params: Any) -> list[dict[str, Any]]:
        params = {"tenant_id": shop["tenant_id"], **params}
        answer = await client.get(STAFF, params=params, headers=admin_header())
        assert answer.status_code == 200, answer.text
        return answer.json()

    everything = await listed()
    assert [p["merchant_txn_id"] for p in everything] == [review, waits, good]
    assert everything[0]["shop_name"] == "Listed Shop" and everything[0]["item"]
    assert [p["merchant_txn_id"] for p in await listed(state="PAID")] == [good]
    assert await listed(purpose="PLAN") == []
    today = str(business_date())
    assert len(await listed(**{"from": today, "to": today})) == 3
    assert await listed(to=str(business_date() - timedelta(days=1))) == []

    row = await payment(good)
    detail = await client.get(f"{STAFF}/{row.id}", headers=admin_header())
    events = [entry["event"] for entry in detail.json()["timeline"]]
    assert events[0] == "started" and "paid" in events
    for text in (detail.text, str(everything)):
        for private in (PAGE, "inventedsignedvalue", BUYER["email"], BUYER["phone"]):
            assert private not in text
    home = (await client.get("/v1/admin/home", headers=admin_header())).json()
    assert "online_payments" in str(home)


@pytest.mark.usefixtures("eps_server")
async def test_who_on_the_staff_may_do_what(
    client: AsyncClient, unique_phone: str, settings: Any
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    row = await payment(number)
    tokens = {}
    for role in (PlatformAdminRole.OPS, PlatformAdminRole.SUPPORT):
        tokens[role] = f"online-{role}-{uuid.uuid4().hex}"
        await _provision_admin(role, tokens[role], settings)
    for path in (STAFF, f"{STAFF}/days", f"{STAFF}/{row.id}"):
        assert (await client.get(path)).status_code in (401, 403)
    for token in tokens.values():
        for action, body in (
            ("check", {}),
            ("close", {"note": "nothing there"}),
            ("refund-requested", {"note": "asked today"}),
        ):
            refused = await act(client, number, action, token, **body)
            assert refused.status_code == 403, (action, refused.text)
    assert (await payment(number)).checks == 0
    # A shop's own session is no staff session.
    assert (await client.get(STAFF, headers=web(shop))).status_code in (401, 403)


async def test_a_partly_used_pack_is_taken_back_once(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await paid(client, shop, eps_server)
    clock.forward(minutes=1)
    other = await paid(client, shop, eps_server)
    row = await payment(number)
    async with system_session("test: 30 were sent") as db:
        await db.execute(
            sa.update(SmsCreditPack)
            .where(SmsCreditPack.payment_submission_id == row.id)
            .values(remaining=170)
        )

    asked = await act(client, number, "refund-requested", note="Asked in the EPS panel")
    assert asked.status_code == 200 and asked.json()["state"] == "PAID"
    assert asked.json()["refund_requested_at"] and not asked.json()["refunded_at"]

    for wrong, code in (
        ({"confirmed": False}, "REFUND_NOT_CONFIRMED"),
        ({"amount_paisa": PRICE - 1}, "NOT_THE_FULL_AMOUNT"),
        ({"reference": "x   y"}, None),
        ({"reason": ""}, None),
    ):
        refused = await refund(client, number, **wrong)
        assert refused.status_code == 422, refused.text
        assert code is None or refused.json()["details"]["code"] == code

    done = await refund(client, number)
    assert done.status_code == 200, done.text
    seen = done.json()
    assert (seen["state"], seen["refund_result"]) == (
        "REFUNDED",
        {"kind": "PACK", "taken_back": 170, "already_used": 30},
    )
    assert seen["refunded_by"] and seen["paid_at"]  # what came in stays on the books
    again = await refund(client, number)
    assert again.status_code == 200 and again.json()["refunded_at"] == seen["refunded_at"]
    second = await refund(client, number, reference="ANOTHER-REF-1")
    assert second.status_code == 409
    shared = await refund(client, other, reference=REF + number[:6])
    assert shared.status_code == 409 and shared.json()["details"]["code"] == "REFERENCE_USED"

    left = {str(p.payment_submission_id): p.remaining for p in await packs_of(shop)}
    assert left == {str(row.id): 0, str((await payment(other)).id): 200}
    log = await rows(AuditLog, AuditLog.entity_id == str(row.id))
    assert [e.action for e in log].count("billing.online_payment_refunded") == 1
    # Nothing can deliver it again.
    clock.forward(minutes=1)
    assert (await staff_check(client, number))["state"] == "REFUNDED"
    mine = (await client.get("/v1/billing/manual-payments", headers=web(shop))).json()
    assert {p["trx_id"]: bool(p["refunded_at"]) for p in mine} == {number: True, other: False}


PLAN = {
    "pack_code": None,
    "plan_code": "starter",
    "period": "MONTHLY",
    "expected_total_paisa": 49_900,
}


async def _plan(shop: dict[str, Any]) -> Subscription:
    found = await rows(Subscription, Subscription.tenant_id == tenant_of(shop))
    return max(found, key=lambda s: s.created_at)


async def test_a_refunded_plan_ends_when_nothing_else_holds_it(
    client: AsyncClient, unique_phone: str, eps_server: Eps, monkeypatch: pytest.MonkeyPatch
) -> None:
    plans_book(monkeypatch)
    shop = await web_shop(client, unique_phone)
    number = await paid(client, shop, eps_server, **PLAN)
    done = await refund(client, number, 49_900)
    assert done.json()["refund_result"] == {"kind": "PLAN_ENDED"}, done.text
    plan = await _plan(shop)
    assert plan.status == "REFUNDED" and not plan.is_current(at=utc_now())
    money = await rows(BillingTransaction, BillingTransaction.tenant_id == tenant_of(shop))
    assert sorted(m.kind for m in money).count("REFUND") == 1
    # The original purchase is still there next to it.
    assert len(money) == 2
    # The same plan can be bought again, as a new order.
    row = await payment(number)
    new = await begun(client, shop, **PLAN, retry_of=number)
    assert (await payment(new)).order_id != row.order_id


@pytest.mark.parametrize("later", ["paid_again", "given", "time_before"])
async def test_a_refund_never_ends_a_plan_that_something_else_holds(
    client: AsyncClient,
    unique_phone: str,
    eps_server: Eps,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
    later: str,
) -> None:
    plans_book(monkeypatch)
    shop = await web_shop(client, unique_phone)
    first = await paid(client, shop, eps_server, **PLAN)
    why = "CHANGED_SINCE"
    refunded = first
    if later == "given":
        await grant_plan(shop["tenant_id"], "pro", days=90)
    else:
        clock.forward(minutes=1)
        second = await paid(client, shop, eps_server, **PLAN)
        if later == "time_before":
            refunded, why = second, "EARLIER_TIME_LEFT"
    before = await _plan(shop)
    done = await refund(client, refunded, 49_900)
    assert done.status_code == 200, done.text
    assert done.json()["refund_result"] == {"kind": "PLAN_KEPT", "why": why}
    after = await _plan(shop)
    assert (after.id, after.status) == (before.id, before.status)
    assert ensure_utc(after.current_period_end) == ensure_utc(before.current_period_end)


@pytest.mark.usefixtures("market_on")
async def test_a_refunded_invoice_stays_as_it_was(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    invoice_id = await an_invoice(shop)
    number = await paid(
        client, shop, eps_server, pack_code=None, invoice_id=str(invoice_id),
        expected_total_paisa=12_345,
    )  # fmt: skip
    done = await refund(client, number, 12_345)
    assert done.json()["refund_result"] == {"kind": "INVOICE_KEPT"}
    assert (await rows(MarketFeeInvoice, MarketFeeInvoice.id == invoice_id))[0].state == "PAID"


async def test_an_extra_charge_is_refunded_without_touching_the_purchase(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    first = await begun(client, shop)
    second = await begun(client, shop, retry_of=first)
    for number in (first, second):
        eps_server.pays(number, PRICE)
        await staff_check(client, number)
    assert (await payment(second)).reason == "PAID_TWICE"
    closing = await act(client, second, "close", note="never mind")
    assert closing.status_code == 409  # real money is not waved away
    done = await refund(client, second)
    assert done.json()["refund_result"]["kind"] == "NOT_DELIVERED"
    assert [p.remaining for p in await packs_of(shop)] == [200]
    assert (await payment(first)).state == "PAID"


async def test_a_mismatch_is_refunded_for_what_came_in_or_closed(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    short, strange, open_ = [await begun(client, shop) for _ in range(3)]
    eps_server.pays(short, 5_000)
    eps_server.pays(strange, PRICE, MerchantTransactionId="9" * 20)
    for number in (short, strange, open_):
        await staff_check(client, number)
    assert (await refund(client, short)).status_code == 422  # not what we asked for
    done = await refund(client, short, 5_000)
    assert done.status_code == 200, done.text
    assert done.json()["refund_result"] == {"kind": "NOT_DELIVERED", "received_paisa": 5_000}

    assert (await refund(client, strange)).status_code == 409
    assert (await act(client, open_, "close", note="not needed")).status_code == 409
    closed = await act(client, strange, "close", note="The EPS panel shows no such money")
    assert closed.status_code == 200 and closed.json()["closed_at"]
    assert closed.json()["state"] == "REVIEW"
    params = {"tenant_id": shop["tenant_id"]}
    listed = (await client.get(STAFF, params=params, headers=admin_header())).json()
    assert listed[0]["merchant_txn_id"] == open_ or listed[0]["closed_at"] is None


async def test_the_day_totals_keep_what_came_in(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    async def day(when: Any) -> dict[str, Any]:
        answer = await client.get(
            f"{STAFF}/days", params={"from": str(when), "to": str(when)}, headers=admin_header()
        )
        assert answer.status_code == 200, answer.text
        [found] = answer.json()
        return found

    # A day no other test uses, on Bangladesh's calendar.
    clock.now = utc_now() - timedelta(days=200)
    shop = await web_shop(client, unique_phone)
    number = await paid(client, shop, eps_server)
    await begun(client, shop)
    when = business_date(at=clock.now)
    before = await day(when)
    assert (before["paid_count"], before["paid_paisa"]) == (1, PRICE)
    assert (before["unresolved_count"], before["unresolved_paisa"]) == (1, PRICE)
    assert (await refund(client, number)).status_code == 200
    assert await day(when) == before
    today = await day(business_date())
    assert today["refunded_count"] >= 1 and today["refunded_paisa"] >= PRICE
    too_long = await client.get(
        f"{STAFF}/days", params={"from": "2026-01-01", "to": "2026-12-31"}, headers=admin_header()
    )
    assert too_long.status_code == 422


async def test_a_failed_delivery_can_be_refunded_instead(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    number = await begun(client, shop)
    proof = {"status_word": "Success", "amount_paisa": PRICE}
    await change(
        number, state="REVIEW", reason="GRANT_FAILED", paid_at=clock.now, evidence=proof,
        next_check_at=None,
    )  # fmt: skip
    assert (await refund(client, number)).status_code == 200
    eps_server.pays(number, PRICE)
    clock.forward(minutes=1)
    assert (await staff_check(client, number))["state"] == "REFUNDED"
    assert not await packs_of(shop)
