"""Starting an online payment, looking at one, and coming back from EPS.

What must hold: only our own web may start one; one click is one payment; the price the buyer saw
is the price that is charged; nothing a browser says pays for anything; no contact detail and no
checkout link is stored in the open or shown again.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from app.billing import online_payments
from app.billing.models import BillingPaymentSubmission
from app.billing.online_models import OnlinePayment
from app.common.audit import AuditLog
from app.common.feature_flags import FeatureFlag, FlagKey
from app.common.outbox import OutboxEvent
from app.core.config import EPS_SANDBOX_ORIGIN
from app.tenants.roles import TenantRole
from tests.conftest_commerce import signed_in_shop
from tests.conftest_online import (
    BUYER,
    HISTORY,
    PACK,
    PAGE,
    START,
    WEB,
    Clock,
    Eps,
    as_browser,
    clock,
    eps_server,
    key,
    order,
    pay_env,
    payment,
    rows,
    start,
    web,
    web_shop,
)
from tests.test_auth_flow import auth_header
from tests.test_manual_payments import _env
from tests.test_plans import plans_book
from tests.test_team import _member_session

__all__ = ["clock", "eps_server", "pay_env"]


async def _switch(on: bool) -> None:
    import sqlalchemy as sa

    from app.db.session import system_session

    async with system_session("test: the switch") as db:
        await db.execute(
            sa.update(FeatureFlag)
            .where(FeatureFlag.key == str(FlagKey.EPS_PAYMENTS_ENABLED))
            # As the panel writes it: off is off for everyone.
            .values(enabled=on, rollout_percentage=100 if on else 0)
        )


# ------------------------------------------------------------------ is it offered ---


async def test_the_public_site_shows_eps_only_when_every_shop_can_use_it(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    from app.site.config import reset_site_config_cache

    async def shown() -> bool:
        reset_site_config_cache()
        body = (await client.get("/v1/public/site-config")).json()
        return bool(body["money"]["online_payments"])

    try:
        assert await shown() is True
        await _switch(False)
        assert await shown() is False
    finally:
        reset_site_config_cache()


async def test_it_is_offered_on_our_web_without_any_manual_number(
    client: AsyncClient, unique_phone: str, eps_server: Eps, monkeypatch: pytest.MonkeyPatch
) -> None:
    plans_book(monkeypatch)
    shop = await web_shop(client, unique_phone)
    yes = {"available": True, "reason": None, "merchant_name": "Invented Traders"}
    plans = (await client.get("/v1/billing/plan-options", headers=web(shop))).json()
    packs = (await client.get("/v1/billing/packs", headers=web(shop))).json()
    assert plans["online"] == packs["online"] == yes
    # The old fields keep their meaning: no receiving number, so no TrxID.
    assert (plans["pay_with"], plans["available"]) == ("TRX_ID", False)
    assert (packs["pay_with"], packs["available"], packs["accounts"]) == ("TRX_ID", False, [])
    # A batch read carries the caller's own headers, so it says the same.
    batch = await client.post(
        "/v1/app/batch", json={"requests": ["/v1/billing/packs"]}, headers=web(shop)
    )
    assert '"merchant_name":"Invented Traders"' in batch.text
    assert not eps_server.calls


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": ""},
        {"Origin": "https://web.invented.test.evil.example"},
        {"Origin": "null"},
        {"X-Distribution-Channel": "PLAY"},
        {"X-Distribution-Channel": "APP_STORE"},
        {"X-Distribution-Channel": "DIRECT"},
        {"X-App-Version": "2.4.0"},
        {"X-Install-Id": "phone-1"},
    ],
)
async def test_nothing_but_our_web_may_start_one(
    client: AsyncClient, unique_phone: str, eps_server: Eps, headers: dict[str, str]
) -> None:
    shop = await web_shop(client, unique_phone)
    sent = {k: v for k, v in web(shop, **headers).items() if v}
    refused = await client.post(START, json=order(), headers=sent)
    assert refused.status_code == 403, refused.text
    assert refused.json()["details"]["reason"] == "CHANNEL"
    packs = (await client.get("/v1/billing/packs", headers=sent)).json()
    assert packs["online"] == {"available": False, "reason": "CHANNEL", "merchant_name": None}
    assert not eps_server.calls
    assert not await rows(OnlinePayment, OnlinePayment.tenant_id == uuid.UUID(shop["tenant_id"]))


async def test_a_phones_session_cannot_pose_as_the_web(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    """Every header is right, but the session belongs to an installed app."""
    shop = await signed_in_shop(client, unique_phone)
    refused = await client.post(START, json=order(), headers=web(shop))
    assert refused.status_code == 403 and refused.json()["details"]["reason"] == "CHANNEL"


@pytest.mark.usefixtures("eps_server")
async def test_why_it_is_not_offered(
    client: AsyncClient, unique_phone: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop = await web_shop(client, unique_phone)

    async def reason() -> str:
        return (await client.get("/v1/billing/packs", headers=web(shop))).json()["online"]["reason"]

    async def not_metered(_db: Any) -> None:
        return None

    with monkeypatch.context() as patch:
        patch.setattr(online_payments, "metered_from", not_metered)
        assert await reason() == "FREE_NOW"
    # The book of this test sells no plan.
    plans = (await client.get("/v1/billing/plan-options", headers=web(shop))).json()
    assert plans["online"]["reason"] == "FREE_LAUNCH"
    _env(monkeypatch, PUBLIC_BASE_URL="http://api.invented.test")
    assert await reason() == "NOT_CONFIGURED"
    await _switch(False)
    assert await reason() == "FEATURE_OFF"


# ------------------------------------------------------------------------- start ---


async def test_a_pack_is_started_once_and_nothing_private_is_kept(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    body = order()
    first = await client.post(START, json=body, headers=web(shop))
    assert first.status_code == 201, first.text
    assert first.headers["cache-control"] == "no-store"
    seen = first.json()
    assert (seen["action"], seen["redirect_url"]) == ("REDIRECT", PAGE)
    number = seen["payment"]["merchant_txn_id"]
    assert len(number) == 20 and number.isdigit() and number[0] != "0"
    assert seen["payment"]["state"] == "PENDING" and not seen["payment"]["money_received"]

    sent = eps_server.started[0]
    assert sent["totalAmount"] == PACK["price_paisa"] / 100
    assert sent["merchantTransactionId"] == number
    assert sent["customerPhone"] == BUYER["phone"] and sent["customerCountry"] == "BD"
    assert sent["successUrl"] == ("https://api.invented.test/v1/billing/online/return/success")

    # The same click again: the same payment, the same page, and EPS is not asked again.
    again = await client.post(START, json=body, headers=web(shop))
    assert again.status_code == 200
    assert again.json()["payment"]["merchant_txn_id"] == number
    assert again.json()["redirect_url"] == PAGE
    assert len(eps_server.started) == 1
    # The same key for another purchase, or another agreed price.
    for changed in ({"pack_code": "SMS_1000"}, {"expected_total_paisa": 1}):
        other = await client.post(START, json={**body, **changed}, headers=web(shop))
        assert other.status_code == 409, other.text
        assert other.json()["details"]["code"] == "REQUEST_KEY_REUSED"

    row = await payment(number)
    kept = " ".join(str(getattr(row, c.key)) for c in OnlinePayment.__table__.columns)
    audit = await rows(AuditLog, AuditLog.entity_id == str(row.id))
    kept += " ".join(f"{entry.reason} {entry.context}" for entry in audit)
    for private in (PAGE, "inventedsignedvalue", *BUYER.values()):
        if private not in ("Dhaka",):
            assert private not in kept
    listed = await client.get(HISTORY, headers=web(shop))
    assert "inventedsignedvalue" not in listed.text and "redirect" not in listed.text
    assert [p["merchant_txn_id"] for p in listed.json()] == [number]


async def test_two_clicks_at_one_moment_are_one_payment(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    body = order()
    both = await asyncio.gather(
        *(client.post(START, json=body, headers=web(shop)) for _ in range(4))
    )
    assert {r.status_code for r in both} <= {200, 201}, [r.text for r in both]
    assert len({r.json()["payment"]["merchant_txn_id"] for r in both}) == 1
    assert len(eps_server.started) == 1
    assert len(await rows(OnlinePayment, OnlinePayment.request_key == body["request_key"])) == 1


async def test_the_page_is_offered_again_only_for_a_while_and_while_switched_on(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    body = order()
    await client.post(START, json=body, headers=web(shop))
    await _switch(False)
    off = await client.post(START, json=body, headers=web(shop))
    assert (off.status_code, off.json()["action"], off.json()["redirect_url"]) == (
        200,
        "WAIT",
        None,
    )
    fresh = await client.post(START, json=order(), headers=web(shop))
    assert fresh.status_code == 403 and fresh.json()["details"]["reason"] == "FEATURE_OFF"
    await _switch(True)
    clock.forward(minutes=21)
    late = await client.post(START, json=body, headers=web(shop))
    assert (late.json()["action"], late.json()["redirect_url"]) == ("WAIT", None)
    assert len(eps_server.started) == 1


async def test_a_changed_price_creates_nothing(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    body = order(expected_total_paisa=PACK["price_paisa"] - 100)
    refused = await client.post(START, json=body, headers=web(shop))
    assert refused.status_code == 409
    assert refused.json()["details"] == {
        "code": "PRICE_CHANGED",
        "amount_paisa": PACK["price_paisa"],
    }
    assert not eps_server.calls
    assert not await rows(OnlinePayment, OnlinePayment.request_key == body["request_key"])


@pytest.mark.parametrize(
    "changes",
    [
        {"pack_code": None},
        {"plan_code": "starter", "period": "MONTHLY"},
        {"pack_code": None, "plan_code": "starter"},
        {"pack_code": None, "plan_code": "free", "period": "MONTHLY"},
        {"period": "MONTHLY"},
        {"expected_total_paisa": 0},
        {"consent": False},
        {"request_key": "short"},
        {"amount_paisa": 1},
        {"tenant_id": str(uuid.uuid4())},
        {"retry_of": "12345678901234567890x"},
        {"buyer": {**BUYER, "phone": "+14155550100"}},
        {"buyer": {**BUYER, "postcode": "12O7"}},
        {"buyer": {**BUYER, "email": "nobody"}},
        {"buyer": {**BUYER, "name": "Karim\u0000Test"}},
        {"buyer": {**BUYER, "address": "<script>x</script>"}},
        {"buyer": {**BUYER, "country": "US"}},
        {"buyer": {k: v for k, v in BUYER.items() if k != "address"}},
    ],
)
async def test_a_wrong_form_is_refused_without_repeating_it(
    client: AsyncClient, unique_phone: str, eps_server: Eps, changes: dict[str, Any]
) -> None:
    shop = await web_shop(client, unique_phone)
    refused = await client.post(START, json=order(**changes), headers=web(shop))
    assert refused.status_code == 422, refused.text
    for private in (BUYER["email"], "+14155550100", BUYER["address"]):
        assert private not in refused.text
    assert not eps_server.calls


async def test_who_may_pay_for_what(
    client: AsyncClient, unique_phone: str, other_phones: tuple[str, str], eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    started = await start(client, shop)
    number = started["payment"]["merchant_txn_id"]
    assert (await client.post(START, json=order())).status_code == 401
    assert (await client.get(f"{HISTORY}/{number}")).status_code == 401

    packer = await _member_session(client, shop, other_phones[0], TenantRole.PACKER)
    await as_browser(packer)
    for refused in (
        await client.post(START, json=order(), headers=web(packer)),
        await client.get(f"{HISTORY}/{number}", headers=web(packer)),
        await client.get(HISTORY, headers=web(packer)),
    ):
        assert refused.status_code == 403, refused.text

    stranger = await web_shop(client, other_phones[1])
    for foreign in (number, "1" * 20, "123", "return"):
        gone = await client.get(f"{HISTORY}/{foreign}", headers=web(stranger))
        assert gone.status_code == 404, foreign
    assert (await client.get(HISTORY, headers=web(stranger))).json() == []
    # Not even as something to try again.
    retry = await client.post(START, json=order(retry_of=number), headers=web(stranger))
    assert retry.status_code == 404
    assert len(eps_server.started) == 1


async def test_a_lost_answer_is_never_sent_again(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    eps_server.start = httpx.ReadTimeout("invented")
    body = order()
    lost = await client.post(START, json=body, headers=web(shop))
    assert lost.status_code == 201, lost.text
    assert (lost.json()["action"], lost.json()["redirect_url"]) == ("WAIT", None)
    assert lost.json()["payment"]["state"] == "CREATED"
    again = await client.post(START, json=body, headers=web(shop))
    assert again.json()["action"] == "WAIT" and len(eps_server.started) == 1
    # It did reach EPS and was paid: found out by asking, not by starting again.
    number = lost.json()["payment"]["merchant_txn_id"]
    eps_server.pays(number, PACK["price_paisa"])
    seen = await client.get(f"{HISTORY}/{number}", headers=web(shop))
    assert seen.json()["state"] == "PAID" and len(eps_server.started) == 1


async def test_a_refusal_ends_the_try_and_a_new_one_is_allowed(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    good = eps_server.start
    eps_server.start = {
        "TransactionId": None,
        "RedirectURL": None,
        "ErrorMessage": "Karim Test is not allowed",
        "ErrorCode": "1001",
    }
    refused = await start(client, shop)
    assert (refused["action"], refused["payment"]["state"]) == ("RETRY", "EXPIRED")
    row = await payment(refused["payment"]["merchant_txn_id"])
    assert row.reason == "NOT_STARTED" and "Karim" not in str(row.last_result)
    eps_server.start = good
    second = await start(client, shop, retry_of=row.merchant_txn_id)
    assert second["action"] == "REDIRECT"
    assert (await payment(second["payment"]["merchant_txn_id"])).order_id == row.order_id


async def test_a_page_on_another_host_is_never_handed_out(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    eps_server.start = {**eps_server.start, "RedirectURL": "https://pg.eps.com.bd/PG?data=x"}
    started = await start(client, shop)
    assert (started["action"], started["redirect_url"]) == ("WAIT", None)
    row = await payment(started["payment"]["merchant_txn_id"])
    assert row.last_result == "CHECKOUT_PAGE_NOT_ALLOWED" and row.checkout_enc is None
    alerts = await rows(OutboxEvent, OutboxEvent.dedupe_key.like(f"staff.alert:online:{row.id}:%"))
    assert len(alerts) == 1


async def test_ten_starts_an_hour_and_no_more(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    for _ in range(online_payments.STARTS_PER_HOUR):
        await start(client, shop)
    stopped = await client.post(START, json=order(), headers=web(shop))
    assert stopped.status_code == 429 and "retry-after" in stopped.headers
    assert len(eps_server.started) == online_payments.STARTS_PER_HOUR


async def test_no_transaction_is_open_while_eps_is_asked(
    client: AsyncClient, unique_phone: str, eps_server: Eps, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession

    sessions: list[AsyncSession] = []
    made = AsyncSession.__init__

    def remember(self: AsyncSession, *args: Any, **kwargs: Any) -> None:
        made(self, *args, **kwargs)
        sessions.append(self)

    shop = await web_shop(client, unique_phone)
    monkeypatch.setattr(AsyncSession, "__init__", remember)
    asked = []
    for kind, answer in list(eps_server.on.items()):

        def watch(request: httpx.Request, answer: Any = answer, kind: str = kind) -> Any:
            asked.append(kind)
            assert not [s for s in sessions if s.in_transaction()]
            return answer(request)

        eps_server.on[kind] = watch
    started = await start(client, shop)
    seen = await client.get(f"{HISTORY}/{started['payment']['merchant_txn_id']}", headers=web(shop))
    assert seen.status_code == 200 and asked == ["start", "check"]


async def test_the_form_starts_with_what_we_know(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    shop = await web_shop(client, unique_phone)
    known = await client.get(f"{HISTORY}/buyer", headers=web(shop))
    assert known.status_code == 200 and known.headers["cache-control"] == "no-store"
    assert set(known.json()) == {*BUYER}
    # Unknown stays empty: nothing is made up.
    assert known.json()["postcode"] == "" and known.json()["address"] == ""
    assert not eps_server.calls


async def test_a_trx_id_cannot_be_called_eps(
    client: AsyncClient, unique_phone: str, eps_server: Eps
) -> None:
    from tests.test_manual_payments import PAY

    shop = await web_shop(client, unique_phone)
    refused = await client.post(
        PAY,
        json={
            "pack_code": "SMS_200",
            "method": "EPS",
            "payer_number": "01700000077",
            "trx_id": key()[:12],
        },
        headers=auth_header(shop),
    )
    assert refused.status_code >= 400
    assert not await rows(
        BillingPaymentSubmission,
        BillingPaymentSubmission.tenant_id == uuid.UUID(shop["tenant_id"]),
    )


# ------------------------------------------------------------------- coming back ---

RETURN = "/v1/billing/online/return"
NUMBER = "31415926535897932384"


@pytest.mark.usefixtures("pay_env")
@pytest.mark.parametrize("result", ["success", "fail", "cancel"])
async def test_coming_back_only_leads_to_our_page(client: AsyncClient, result: str) -> None:
    for spelled in ("merchantTransactionId", "MerchantTransactionId", "merchantTransactonId"):
        query = f"{spelled}={NUMBER}&Status=Success&TotalAmount=1.00&next=https://evil.example"
        for back in (
            await client.get(f"{RETURN}/{result}?{query}"),
            await client.post(
                f"{RETURN}/{result}",
                content=query,
                headers={"content-type": "application/x-www-form-urlencoded"},
            ),
        ):
            assert back.status_code == 303
            assert back.headers["location"] == f"{WEB}/billing/online?payment={NUMBER}"
            assert back.headers["cache-control"] == "no-store"
            assert back.headers["referrer-policy"] == "no-referrer"


@pytest.mark.usefixtures("pay_env")
@pytest.mark.parametrize(
    "query",
    [
        "",
        "merchantTransactionId=",
        "merchantTransactionId=123",
        "merchantTransactionId=03141592653589793238",
        f"merchantTransactionId={NUMBER}%0d%0aX:1",
        f"merchantTransactionId={NUMBER}&MerchantTransactionId={NUMBER[::-1]}",
        "merchantTransactionId=৩১৪১৫৯২৬৫৩৫৮৯৭৯৩২৩৮৪",
        f"payment={NUMBER}",
        "x=" + "y" * 20_000 + f"&merchantTransactionId={NUMBER}",
    ],
)
async def test_without_one_good_number_it_leads_to_the_list(
    client: AsyncClient, query: str
) -> None:
    for back in (
        await client.get(
            f"{RETURN}/success", params=None if not query else httpx.QueryParams(query)
        ),
        await client.post(
            f"{RETURN}/success",
            content=query.encode(),
            headers={"content-type": "application/x-www-form-urlencoded"},
        ),
    ):
        assert back.status_code == 303
        assert back.headers["location"] == f"{WEB}/billing/online"


@pytest.mark.usefixtures("pay_env")
async def test_no_other_way_back_exists(client: AsyncClient) -> None:
    assert (await client.get(f"{RETURN}/paid")).status_code == 404
    assert (await client.put(f"{RETURN}/success")).status_code == 405


async def test_a_forged_return_pays_for_nothing(
    client: AsyncClient, unique_phone: str, eps_server: Eps, clock: Clock
) -> None:
    shop = await web_shop(client, unique_phone)
    number = (await start(client, shop))["payment"]["merchant_txn_id"]
    before = await payment(number)
    await client.get(f"{RETURN}/success?merchantTransactionId={number}&Status=Success")
    after = await payment(number)
    assert (after.state, after.checks, after.updated_at) == ("PENDING", 0, before.updated_at)
    clock.forward(seconds=30)
    seen = await client.get(f"{HISTORY}/{number}", headers=web(shop))
    assert seen.json()["state"] == "PENDING" and not seen.json()["money_received"]


async def test_the_time_table() -> None:
    from app.billing.online_payments import next_check
    from app.core.clock import utc_now

    begun = utc_now()
    ages, now = [], begun
    while (then := next_check(begun, now)) is not None:
        assert then > now
        ages.append(then - begun)
        now = then
    minutes = [int(age.total_seconds() // 60) for age in ages]
    assert minutes[:6] == [2, 5, 15, 60, 240, 420]
    hours = [m / 60 for m in minutes]
    assert 48 in hours and [h for h in hours if h > 48] == [48 + 24 * d for d in range(1, 8)]
    # An outage that lasted the whole time gives it a second week.
    assert next_check(begun, begun + timedelta(days=9), answered=False) is not None
    assert next_check(begun, begun + timedelta(days=16), answered=False) is None


@pytest.mark.usefixtures("pay_env")
async def test_these_tests_can_only_reach_an_invented_eps() -> None:
    from app.core.config import get_settings

    assert get_settings().eps_base_url == EPS_SANDBOX_ORIGIN
