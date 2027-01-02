"""Seller payment by bKash / Nagad TrxID (V4 WP2.5).

What must hold:

*   the form is offered only with the flag on, a Pricing Book that meters SMS and
    calls, a build that may show an external payment (never Play) and a receiving
    number; what is sold is a credit pack, never a plan;
*   a submission grants nothing; the payer's number is kept masked only;
*   one TrxID pays once — per method, across every shop and state — while the
    same shop retrying the same submission gets its first row back;
*   an operator approves (BILLING_GRANT) with an absolute period end, once;
    rejects with a reason the seller sees; the seller is notified once.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.admin.models import PlatformAdminRole
from app.billing.manual_payments import (
    PaymentPurpose,
    normalise_trx_id,
    period_end_for,
    receiving_accounts,
    time_left_on,
)
from app.billing.models import BillingPaymentSubmission, BillingTransaction
from app.common.audit import AuditAction, AuditLog
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.context import RequestContext, clear_context, set_context
from app.core.errors import ValidationError
from app.credits.models import SmsCreditPack
from app.entitlements.models import Subscription
from app.notifications.models import Notification, NotificationKind
from app.notifications.templates import render
from app.pricing.schema import PriceBody
from app.pricing.seed import V2_BODY
from app.tenants.roles import TenantRole
from tests.conftest_billing import meter, packs_run
from tests.conftest_commerce import grant_plan, signed_in_shop
from tests.test_admin import BOOTSTRAP_TOKEN, _provision_admin, admin_header
from tests.test_auth_flow import auth_header
from tests.test_team import _member_session

ACCOUNTS = [
    {"method": "BKASH", "number": "01700000001", "label": "Personal"},
    {"method": "nagad", "number": "+8801700000002", "label": "Nagad"},
    {"method": "ROCKET", "number": "01700000003"},  # unknown method: ignored
    {"method": "BKASH", "number": "12345"},  # not a mobile: ignored
    "not an object",
]
PAYER = "01700000077"
OPTIONS = "/v1/billing/manual-payments/options"
SUBMIT = "/v1/billing/manual-payments"
PACKS = "/v1/billing/packs"
PAY = "/v1/billing/packs/pay"
PRICES = {pack["code"]: pack["price_paisa"] for pack in V2_BODY["packs"]}


def _env(monkeypatch: pytest.MonkeyPatch, **values: str) -> Any:
    from app.core.config import get_settings, reset_settings_cache

    for key, value in values.items():
        monkeypatch.setenv(key, value)
    reset_settings_cache()
    return get_settings()


@pytest.fixture
async def payments_on(settings: Any, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Any]:
    """Flag on, the book meters SMS and calls, two receiving accounts, the admin token."""
    from app.common.feature_flags import FlagKey
    from app.core.config import reset_settings_cache
    from tests.conftest import _global_flag_on

    live = _env(
        monkeypatch,
        MANUAL_PAYMENT_ACCOUNTS=json.dumps(ACCOUNTS),
        ADMIN_API_TOKENS=json.dumps([BOOTSTRAP_TOKEN]),
    )
    try:
        async for _ in _global_flag_on(settings, str(FlagKey.MANUAL_PAYMENTS_ENABLED)):
            meter(monkeypatch)
            packs_run(monkeypatch)
            yield live
    finally:
        monkeypatch.undo()
        reset_settings_cache()


def _another_phone() -> str:
    return f"018{uuid.uuid4().int % 100_000_000:08d}"


def _trx() -> str:
    return "TX" + uuid.uuid4().hex[:10].upper()


def _body(trx: str, **overrides: Any) -> dict[str, Any]:
    body = {
        "pack_code": "SMS_200",
        "method": "BKASH",
        "payer_number": PAYER,
        "trx_id": trx,
    }
    body.update(overrides)
    return body


async def _submit(client: AsyncClient, shop: dict[str, Any], trx: str, **overrides: Any) -> Any:
    return await client.post(PAY, json=_body(trx, **overrides), headers=auth_header(shop))


async def _rows(model: Any, *where: Any) -> list[Any]:
    from app.core.config import get_settings
    from app.db.session import get_sessionmaker
    from app.db.tenancy import mark_session_system

    async with get_sessionmaker(get_settings())() as raw:
        mark_session_system(raw.sync_session, "test: read manual payment rows")
        return list((await raw.scalars(sa.select(model).where(*where))).all())


# ----------------------------------------------------------------- units ---


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("8n7a6d5c4b", "8N7A6D5C4B"),
        (" 8N7A 6D5C-4B ", "8N7A6D5C4B"),
        ("৮N৭A৬D৫C৪B", "8N7A6D5C4B"),
    ],
)
def test_a_trx_id_is_normalised(raw: str, expected: str):
    assert normalise_trx_id(raw) == expected


@pytest.mark.parametrize("raw", ["", "12345", "ABC$12345", "A" * 21, None])
def test_a_malformed_trx_id_is_refused(raw: str | None):
    with pytest.raises(ValidationError) as caught:
        normalise_trx_id(raw)
    assert caught.value.details == {"code": "TRX_ID_INVALID", "field": "trx_id"}


def test_only_sensible_receiving_accounts_are_kept(monkeypatch: pytest.MonkeyPatch):
    from app.core.config import reset_settings_cache

    try:
        live = _env(monkeypatch, MANUAL_PAYMENT_ACCOUNTS=json.dumps(ACCOUNTS))
        assert [account.as_dict() for account in receiving_accounts(live)] == [
            {"method": "BKASH", "number": "01700000001", "label": "Personal"},
            {"method": "NAGAD", "number": "01700000002", "label": "Nagad"},
        ]
        assert receiving_accounts(_env(monkeypatch, MANUAL_PAYMENT_ACCOUNTS="")) == []
    finally:
        monkeypatch.undo()
        reset_settings_cache()


def test_time_already_paid_is_never_lost():
    now = datetime(2026, 11, 19, 6, 0, tzinfo=UTC)
    assert period_end_for(None, 1, now) == now + timedelta(days=30)
    assert period_end_for(now - timedelta(days=5), 2, now) == now + timedelta(days=60)
    later = now + timedelta(days=10)
    assert period_end_for(later, 3, now) == later + timedelta(days=90)


def test_time_left_on_another_plan_is_worth_the_same():
    from tests.test_plans import LATER_BODY  # it imports this file

    book = PriceBody.model_validate(LATER_BODY)
    now = datetime(2027, 1, 5, 6, 0, tzinfo=UTC)

    def left(plan: str, to: str, **time: float) -> timedelta:
        row = Subscription(plan_code=plan, current_period_end=now + timedelta(**time))
        return time_left_on(book, row, to, now)

    # Growth costs a third of Pro: a year is four months, and half a year of Pro is 18.
    assert left("starter", "pro", days=360) == timedelta(days=120)
    assert left("pro", "starter", days=180) == timedelta(days=541)
    # A part of a day counts as a day, for the shop.
    assert left("starter", "pro", hours=1) == timedelta(days=1)
    # The same plan keeps it to the second, a plan without a price in the book as well.
    assert left("starter", "starter", days=9, seconds=7) == timedelta(days=9, seconds=7)
    assert left("old_plan", "pro", days=9) == timedelta(days=9)
    # Nothing left, nothing given: ended, never paid, or no plan at all.
    assert left("starter", "pro", days=-2) == timedelta(0)
    assert left("free", "pro", days=300) == timedelta(0)
    assert time_left_on(book, Subscription(plan_code="starter"), "pro", now) == timedelta(0)
    assert time_left_on(book, None, "pro", now) == timedelta(0)


# ------------------------------------------------------------ options ---


async def _packs(client: AsyncClient, shop: dict[str, Any], channel: str = "WEB") -> Any:
    headers = {**auth_header(shop), "X-Distribution-Channel": channel}
    response = await client.get(PACKS, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def test_the_form_is_off_by_default_and_says_nothing(client: AsyncClient, unique_phone: str):
    shop = await signed_in_shop(client, unique_phone)
    body = await _packs(client, shop)
    assert (body["available"], body["unavailable_reason"]) == (False, "FEATURE_OFF")
    assert body["accounts"] == []
    refused = await _submit(client, shop, _trx())
    assert refused.status_code == 403, refused.text
    assert refused.json()["details"]["code"] == "MANUAL_PAYMENT_UNAVAILABLE"


async def test_the_packs_on_sale_come_from_the_book_with_the_receiving_numbers(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    shop = await signed_in_shop(client, unique_phone)
    body = await _packs(client, shop)
    assert body["available"] is True and body["unavailable_reason"] is None
    assert body["pay_with"] == "TRX_ID"
    assert [a["method"] for a in body["accounts"]] == ["BKASH", "NAGAD"]
    assert {p["code"]: p["price"]["amount_paisa"] for p in body["packs"]} == PRICES
    assert [p["play_product_id"] for p in body["packs"]] == [code.lower() for code in PRICES]
    sms, calls = body["credit"]
    assert (sms["kind"], sms["metered"], sms["included"], sms["remaining"]) == ("SMS", True, 50, 50)
    assert (calls["kind"], calls["included"], calls["packs"]) == ("CALLS", 20, [])


ACCOUNTS_URL = "/v1/admin/payments/accounts"


async def _set(client: AsyncClient, accounts: list[dict[str, str]], token: str) -> Any:
    body = {"accounts": accounts, "reason": "the shop's own numbers"}
    return await client.put(ACCOUNTS_URL, json=body, headers=admin_header(token))


async def test_the_numbers_an_admin_saves_are_the_ones_sellers_see(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    shop = await signed_in_shop(client, unique_phone)
    first = (await client.get(ACCOUNTS_URL, headers=admin_header())).json()
    assert (first["source"], first["enabled"], len(first["accounts"])) == ("SERVER", True, 2)

    new = [
        {"method": "NAGAD", "number": "+880 1800-000009", "label": " Merchant "},
        {"method": "BKASH", "number": "01700000009", "label": ""},
    ]
    saved = await _set(client, new, BOOTSTRAP_TOKEN)
    assert saved.status_code == 200, saved.text
    want = [
        {"method": "NAGAD", "number": "01800000009", "label": "Merchant"},
        {"method": "BKASH", "number": "01700000009", "label": ""},
    ]
    assert saved.json() == {"accounts": want, "source": "ADMIN", "enabled": True}
    assert (await _packs(client, shop))["accounts"] == want

    entry = (await _rows(AuditLog, AuditLog.action == AuditAction.ADMIN_PAYMENT_ACCOUNTS_SET))[-1]
    assert entry.reason == "the shop's own numbers"
    assert [a["method"] for a in entry.context["before"]] == ["BKASH", "NAGAD"]
    assert "01800000009" not in json.dumps(entry.context)

    # An empty list stops payments; it does not bring the server's numbers back.
    assert (await _set(client, [], BOOTSTRAP_TOKEN)).json()["accounts"] == []
    assert (await _packs(client, shop))["unavailable_reason"] == "NO_ACCOUNTS"


async def test_a_wrong_number_or_a_lesser_admin_changes_nothing(
    client: AsyncClient, payments_on: Any
):
    good = {"method": "BKASH", "number": "01700000009", "label": "Personal"}
    for bad, field in (
        ({**good, "number": "0170000000"}, "accounts.1.number"),
        ({**good, "number": "8801700000009"}, "accounts.1.number"),  # the same one again
    ):
        refused = await _set(client, [good, bad], BOOTSTRAP_TOKEN)
        assert refused.status_code == 422, refused.text
        assert refused.json()["details"]["field"] == field
    assert (await _set(client, [{**good, "method": "ROCKET"}], BOOTSTRAP_TOKEN)).status_code == 422
    for role in (PlatformAdminRole.OPS, PlatformAdminRole.SUPPORT):
        token = f"accounts-{role.lower()}-{uuid.uuid4().hex}"
        await _provision_admin(role, token, payments_on)
        assert (await client.get(ACCOUNTS_URL, headers=admin_header(token))).status_code == 200
        assert (await _set(client, [good], token)).status_code == 403
    assert (await client.get(ACCOUNTS_URL, headers=admin_header())).json()["source"] == "SERVER"


async def test_a_play_build_never_gets_the_form(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    shop = await signed_in_shop(client, unique_phone)
    body = await _packs(client, shop, "PLAY")
    assert (body["pay_with"], body["accounts"], body["available"]) == ("PLAY", [], False)
    play = {**auth_header(shop), "X-Distribution-Channel": "PLAY"}
    refused = await client.post(PAY, json=_body(_trx()), headers=play)
    assert refused.status_code == 403
    assert refused.json()["details"]["reason"] == "CHANNEL"


async def test_nothing_is_sold_while_everything_is_free_or_no_number_can_receive(
    client: AsyncClient, unique_phone: str, payments_on: Any, monkeypatch: pytest.MonkeyPatch
):
    from app.pricing.service import reset_pricing_cache

    shop = await signed_in_shop(client, unique_phone)
    _env(monkeypatch, MANUAL_PAYMENT_ACCOUNTS="[]")
    assert (await _packs(client, shop))["unavailable_reason"] == "NO_ACCOUNTS"
    reset_pricing_cache()  # the published book: not metered (decision D1)
    body = await _packs(client, shop)
    assert (body["available"], body["unavailable_reason"]) == (False, "FREE_NOW")
    sms = body["credit"][0]
    assert (sms["metered"], sms["included"], sms["remaining"]) == (False, None, None)
    refused = await _submit(client, shop, _trx())
    assert refused.status_code == 403 and refused.json()["details"]["reason"] == "FREE_NOW"


async def test_packs_are_sold_ahead_of_a_scheduled_day_and_last_from_it(
    client: AsyncClient, unique_phone: str, payments_on: Any, monkeypatch: pytest.MonkeyPatch
):
    """E8: SMS and calls are free until the day the next version counts them."""
    import time

    from app.core.clock import utc_now
    from app.pricing import service as pricing
    from app.pricing.schema import PriceBody
    from app.pricing.seed import V1_EFFECTIVE_FROM, V2_BODY, V2_ID

    day = utc_now().replace(microsecond=0) + timedelta(days=9)
    later = {**V2_BODY, "benefits": {**V2_BODY["benefits"], "metered": True}}
    book = (
        pricing.Version(V2_ID, 2, V1_EFFECTIVE_FROM, PriceBody.model_validate(V2_BODY)),
        pricing.Version(uuid.uuid4(), 3, day, PriceBody.model_validate(later)),
    )
    monkeypatch.setattr(pricing, "_cache", (time.monotonic() + 1e6, book))
    shop = await signed_in_shop(client, unique_phone)
    body = await _packs(client, shop)
    assert (body["available"], body["unavailable_reason"]) == (True, None)
    assert datetime.fromisoformat(body["free_until"]) == day
    assert body["credit"][0]["metered"] is False
    sent = await _submit(client, shop, _trx())
    assert sent.status_code == 201, sent.text
    approved = await client.post(
        f"/v1/admin/payments/{sent.json()['id']}/approve", json={}, headers=admin_header()
    )
    assert approved.status_code == 200, approved.text
    pack = (await _packs(client, shop))["credit"][0]["packs"][0]
    assert datetime.fromisoformat(pack["expires_at"]) == day + timedelta(days=90)


async def test_the_old_plan_form_stays_closed_for_installed_apps(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    shop = await signed_in_shop(client, unique_phone)
    body = (await client.get(OPTIONS, headers=auth_header(shop))).json()
    assert (body["available"], body["unavailable_reason"]) == (False, "FREE_LAUNCH")
    assert (body["accounts"], body["plans"], body["max_months"]) == ([], [], 12)
    old = {"plan_code": "starter", "months": 3, "method": "BKASH", "payer_number": PAYER}
    refused = await client.post(SUBMIT, json={**old, "trx_id": _trx()}, headers=auth_header(shop))
    assert refused.status_code == 403
    assert refused.json()["details"]["reason"] == "FREE_LAUNCH"


async def test_only_the_owner_may_pay(client: AsyncClient, unique_phone: str, payments_on: Any):
    owner = await signed_in_shop(client, unique_phone, plan="pro")
    manager = await _member_session(client, owner, _another_phone(), TenantRole.MANAGER)
    for path in (OPTIONS, PACKS):
        assert (await client.get(path, headers=auth_header(manager))).status_code == 403
    assert (await _submit(client, manager, _trx())).status_code == 403


# ------------------------------------------------------------- submit ---


async def test_a_submission_grants_nothing_and_keeps_the_payer_number_masked(
    client: AsyncClient, unique_phone: str, payments_on: Any, caplog: pytest.LogCaptureFixture
):
    shop = await signed_in_shop(client, unique_phone)
    trx = _trx()
    caplog.set_level(logging.DEBUG)
    response = await _submit(client, shop, trx.lower())
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["state"] == "SUBMITTED"
    assert body["trx_id"] == trx
    assert body["amount"]["amount_paisa"] == PRICES["SMS_200"]
    assert (body["purpose"], body["pack_code"]) == ("CREDIT_PACK", "SMS_200")
    assert body["payer_number_masked"] == "01700****77"
    assert PAYER not in response.text
    # The application's own logs (the SQLite driver's DEBUG echo is not ours).
    app_logs = " ".join(
        f"{record.getMessage()} {record.__dict__}"
        for record in caplog.records
        if record.name.startswith("app")
    )
    assert app_logs and PAYER not in app_logs and trx not in app_logs

    (row,) = await _rows(BillingPaymentSubmission, BillingPaymentSubmission.trx_id == trx)
    assert row.payer_number_masked == "01700****77"
    assert str(row.tenant_id) == shop["tenant_id"]
    assert (await _packs(client, shop))["credit"][0]["packs"] == []

    (audit,) = await _rows(
        AuditLog,
        AuditLog.action == str(AuditAction.BILLING_MANUAL_PAYMENT_SUBMITTED),
        AuditLog.entity_id == str(row.id),
    )
    assert PAYER not in json.dumps(audit.context)

    listed = (await client.get(SUBMIT, headers=auth_header(shop))).json()
    assert [item["id"] for item in listed] == [body["id"]]


async def test_one_trx_id_pays_once(client: AsyncClient, unique_phone: str, payments_on: Any):
    shop = await signed_in_shop(client, unique_phone)
    other = await signed_in_shop(client, _another_phone())
    trx = _trx()
    first = await _submit(client, shop, trx)
    assert first.status_code == 201

    retry = await _submit(client, shop, f" {trx.lower()} ")
    assert retry.status_code == 200 and retry.json()["id"] == first.json()["id"]

    for refused in (
        await _submit(client, shop, trx, pack_code="SMS_1000"),
        await _submit(client, other, trx),
    ):
        assert refused.status_code == 409, refused.text
        assert refused.json()["details"]["code"] == "TRX_ID_ALREADY_USED"

    # Unique per method: the same letters on Nagad are a different payment.
    assert (await _submit(client, other, trx, method="NAGAD")).status_code == 201
    assert len(await _rows(BillingPaymentSubmission, BillingPaymentSubmission.trx_id == trx)) == 2


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"pack_code": "SMS_7"}, "PACK_NOT_SOLD"),
        ({"method": "ROCKET"}, "METHOD_NOT_OFFERED"),
        ({"trx_id": "AB$#12"}, "TRX_ID_INVALID"),
        ({"payer_number": "0123456789"}, None),
    ],
)
async def test_a_bad_submission_is_refused(
    client: AsyncClient,
    unique_phone: str,
    payments_on: Any,
    overrides: dict[str, Any],
    code: str | None,
):
    shop = await signed_in_shop(client, unique_phone)
    refused = await _submit(client, shop, _trx(), **overrides)
    assert refused.status_code == 422, refused.text
    if code is not None:
        assert refused.json()["details"]["code"] == code


# -------------------------------------------------------------- admin ---


async def _submitted(client: AsyncClient, shop: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    """A plan payment left from before plans were free: they are only reviewed now."""
    from app.db.session import system_session

    plan, months = overrides.get("plan_code", "starter"), overrides.get("months", 3)
    row = BillingPaymentSubmission(
        tenant_id=uuid.UUID(shop["tenant_id"]),
        plan_code=plan,
        months=months,
        amount_paisa={"starter": 19_900, "pro": 39_900}[plan] * months,
        method="BKASH",
        payer_number_masked="01700****77",
        trx_id=_trx(),
        state="SUBMITTED",
        purpose=str(PaymentPurpose.PLAN),
    )
    async with system_session("test: an old plan payment") as db:
        db.add(row)
        await db.flush()
        return {"id": str(row.id), "trx_id": row.trx_id}


async def test_approving_a_pack_grants_it_once_at_the_price_it_was_sold_for(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    shop = await signed_in_shop(client, unique_phone)
    submitted = (await _submit(client, shop, _trx())).json()
    url = f"/v1/admin/payments/{submitted['id']}/approve"
    (queued,) = [
        row
        for row in (await client.get("/v1/admin/payments", headers=admin_header())).json()
        if row["id"] == submitted["id"]
    ]
    assert (queued["pack"]["code"], queued["purpose"]) == ("SMS_200", "CREDIT_PACK")
    for _ in range(2):
        approved = await client.post(url, json={}, headers=admin_header())
        assert approved.status_code == 200, approved.text
    tenant_id = uuid.UUID(shop["tenant_id"])
    (pack,) = await _rows(SmsCreditPack, SmsCreditPack.tenant_id == tenant_id)
    assert (pack.units, pack.remaining, pack.source) == (200, 200, "PAYMENT_SUBMISSION")
    assert str(pack.payment_submission_id) == submitted["id"]
    assert datetime.fromisoformat(approved.json()["period_end"]) == pack.expires_at
    assert pack.expires_at - pack.created_at >= timedelta(days=90) - timedelta(minutes=1)
    sms = (await _packs(client, shop))["credit"][0]
    assert (sms["extra_remaining"], sms["packs"][0]["source"]) == (200, "PAYMENT_SUBMISSION")
    # A pack changes no subscription.
    assert await _rows(BillingTransaction, BillingTransaction.tenant_id == tenant_id) == []


async def test_approve_grants_the_plan_once_with_a_fixed_end(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    shop = await signed_in_shop(client, unique_phone)
    submitted = await _submitted(client, shop)
    queue = await client.get(
        "/v1/admin/payments", params={"state": "SUBMITTED"}, headers=admin_header()
    )
    assert queue.status_code == 200
    assert submitted["id"] in [row["id"] for row in queue.json()]
    assert PAYER not in queue.text

    url = f"/v1/admin/payments/{submitted['id']}/approve"
    before = datetime.now(UTC)
    approved = await client.post(url, json={"note": "seen in bKash app"}, headers=admin_header())
    assert approved.status_code == 200, approved.text
    first = approved.json()
    assert first["state"] == "APPROVED"
    period_end = datetime.fromisoformat(first["period_end"])
    assert before + timedelta(days=90) <= period_end <= datetime.now(UTC) + timedelta(days=90)

    again = await client.post(url, json={}, headers=admin_header())
    assert again.status_code == 200 and again.json()["period_end"] == first["period_end"]

    tenant_id = uuid.UUID(shop["tenant_id"])
    (subscription,) = await _rows(Subscription, Subscription.tenant_id == tenant_id)
    assert (subscription.plan_code, subscription.source) == ("starter", "manual_admin")
    assert subscription.current_period_end == period_end
    (transaction,) = await _rows(BillingTransaction, BillingTransaction.tenant_id == tenant_id)
    assert (transaction.kind, transaction.amount_paisa) == ("PURCHASE", 59_700)
    assert transaction.provider_event_id == f"manual_payment:{submitted['id']}"
    entitlements = (await client.get("/v1/billing/entitlements", headers=auth_header(shop))).json()
    assert entitlements["plan"] == "starter"
    # Paid, so not "given to you by support", although the source is manual.
    seen = (await client.get("/v1/billing/subscription", headers=auth_header(shop))).json()
    assert (seen["provider"], seen["support_credit"]) == ("manual_admin", False)
    assert seen["status_reason"].startswith("Paid: ")

    refused = await client.post(
        f"/v1/admin/payments/{submitted['id']}/reject",
        json={"reason": "changed my mind"},
        headers=admin_header(),
    )
    assert refused.status_code == 409
    assert refused.json()["details"]["code"] == "PAYMENT_ALREADY_REVIEWED"


async def test_approve_adds_after_time_already_paid(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    shop = await signed_in_shop(client, unique_phone)
    await grant_plan(shop["tenant_id"], "starter", days=20)
    (paid,) = await _rows(
        Subscription,
        Subscription.tenant_id == uuid.UUID(shop["tenant_id"]),
        Subscription.plan_code == "starter",
    )
    submitted = await _submitted(client, shop, months=1, plan_code="pro")
    approved = await client.post(
        f"/v1/admin/payments/{submitted['id']}/approve", json={}, headers=admin_header()
    )
    assert approved.status_code == 200, approved.text
    assert datetime.fromisoformat(approved.json()["period_end"]) == paid.current_period_end + (
        timedelta(days=30)
    )


@pytest.mark.parametrize(
    ("plan", "days", "to", "ends"), [("starter", 360, "pro", 150), ("pro", 180, "starter", 571)]
)
async def test_approve_of_another_plan_turns_the_time_left_by_price(
    client: AsyncClient,
    unique_phone: str,
    payments_on: Any,
    monkeypatch: pytest.MonkeyPatch,
    plan: str,
    days: int,
    to: str,
    ends: int,
):
    from tests.test_plans import plans_book  # it imports this file

    plans_book(monkeypatch)
    shop = await signed_in_shop(client, unique_phone)
    await grant_plan(shop["tenant_id"], plan, days=days)
    submitted = await _submitted(client, shop, months=1, plan_code=to)
    url = f"/v1/admin/payments/{submitted['id']}/approve"
    before = datetime.now(UTC)
    approved = await client.post(url, json={}, headers=admin_header())
    assert approved.status_code == 200, approved.text
    period_end = datetime.fromisoformat(approved.json()["period_end"])
    assert before + timedelta(days=ends) <= period_end <= datetime.now(UTC) + timedelta(days=ends)
    again = await client.post(url, json={}, headers=admin_header())
    assert again.json()["period_end"] == approved.json()["period_end"]


async def test_a_renewal_in_the_days_of_grace_starts_a_new_month(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    from app.db.session import system_session

    shop = await signed_in_shop(client, unique_phone)
    await grant_plan(shop["tenant_id"], "starter", days=10)
    mine = (
        Subscription.tenant_id == uuid.UUID(shop["tenant_id"]),
        Subscription.plan_code == "starter",
    )
    now = datetime.now(UTC)
    async with system_session("test: the paid time is over, the grace is not") as db:
        await db.execute(
            sa.update(Subscription)
            .where(*mine)
            .values(current_period_end=now - timedelta(days=1), grace_until=now + timedelta(days=2))
        )
    submitted = await _submitted(client, shop, months=1)
    approved = await client.post(
        f"/v1/admin/payments/{submitted['id']}/approve", json={}, headers=admin_header()
    )
    assert approved.status_code == 200, approved.text
    end = datetime.fromisoformat(approved.json()["period_end"])
    assert now + timedelta(days=30) <= end <= datetime.now(UTC) + timedelta(days=30)
    (row,) = await _rows(Subscription, *mine)
    assert (row.status, row.current_period_end) == ("ACTIVE", end)
    assert row.grace_until == end + timedelta(days=3)


async def test_a_support_grant_is_still_called_support_credit(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    shop = await signed_in_shop(client, unique_phone)
    await grant_plan(shop["tenant_id"], "starter", days=20)
    seen = (await client.get("/v1/billing/subscription", headers=auth_header(shop))).json()
    assert (seen["provider"], seen["support_credit"]) == ("manual_admin", True)


async def test_reject_needs_a_reason_the_seller_then_sees(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    shop = await signed_in_shop(client, unique_phone)
    submitted = await _submitted(client, shop)
    url = f"/v1/admin/payments/{submitted['id']}/reject"
    assert (await client.post(url, json={"reason": ""}, headers=admin_header())).status_code == 422
    reason = "No payment with this TrxID reached our bKash"
    rejected = await client.post(url, json={"reason": reason}, headers=admin_header())
    assert rejected.status_code == 200 and rejected.json()["state"] == "REJECTED"
    assert (await client.post(url, json={"reason": reason}, headers=admin_header())).json()[
        "reviewed_at"
    ] == rejected.json()["reviewed_at"]

    (mine,) = (await client.get(SUBMIT, headers=auth_header(shop))).json()
    assert (mine["state"], mine["reason"]) == ("REJECTED", reason)
    approve = await client.post(
        f"/v1/admin/payments/{submitted['id']}/approve", json={}, headers=admin_header()
    )
    assert approve.status_code == 409
    tenant_id = uuid.UUID(shop["tenant_id"])
    assert await _rows(BillingTransaction, BillingTransaction.tenant_id == tenant_id) == []
    entitlements = (await client.get("/v1/billing/entitlements", headers=auth_header(shop))).json()
    assert entitlements["plan"] == "free"


async def test_a_support_admin_may_read_the_queue_but_not_approve(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    shop = await signed_in_shop(client, unique_phone)
    submitted = await _submitted(client, shop)
    token = "INSECURE_DEV_support_admin_" + uuid.uuid4().hex
    await _provision_admin(PlatformAdminRole.SUPPORT, token, payments_on)
    support = admin_header(token)
    assert (await client.get("/v1/admin/payments", headers=support)).status_code == 200
    for action, body in (("approve", {}), ("reject", {"reason": "not found"})):
        denied = await client.post(
            f"/v1/admin/payments/{submitted['id']}/{action}", json=body, headers=support
        )
        assert denied.status_code == 403, denied.text
    assert (await client.get("/v1/admin/payments", headers=auth_header(shop))).status_code == 401
    missing = await client.post(
        f"/v1/admin/payments/{uuid.uuid4()}/approve", json={}, headers=admin_header()
    )
    assert missing.status_code == 404


# ------------------------------------------------------- notification ---


def test_the_review_topic_has_a_handler():
    import app.billing.jobs  # noqa: F401  (registers the handlers, as the worker does)
    from app.worker.jobs import HANDLERS

    assert str(OutboxTopic.BILLING_MANUAL_PAYMENT_REVIEWED) in HANDLERS


@pytest.mark.parametrize("locale", ["en", "bn"])
def test_the_review_notification_reads_in_both_languages(locale: str):
    pack = render(
        NotificationKind.BILLING_PAYMENT_REVIEWED,
        {
            "state": "APPROVED",
            "plan": "credit_pack",
            "pack_en": "200 SMS",
            "pack_bn": "২০০ এসএমএস",
            "valid_until": "2027-02-17",
        },
        locale,
    )
    assert pack and {"en": "200 SMS", "bn": "২০০ এসএমএস"}[locale] in pack[1]
    approved = render(
        NotificationKind.BILLING_PAYMENT_REVIEWED,
        {"state": "APPROVED", "plan": "starter", "valid_until": "2027-02-17"},
        locale,
    )
    rejected = render(NotificationKind.BILLING_PAYMENT_REVIEWED, {"state": "REJECTED"}, locale)
    assert approved and rejected and approved != rejected
    assert "2027-02-17" in approved[1]


async def test_the_seller_is_notified_once_per_review(
    client: AsyncClient, unique_phone: str, payments_on: Any
):
    import app.billing.jobs  # noqa: F401
    from app.db.session import session_scope
    from app.worker.jobs import HANDLERS

    shop = await signed_in_shop(client, unique_phone)
    approved = await _submitted(client, shop)
    rejected = await _submitted(client, shop)
    await client.post(
        f"/v1/admin/payments/{approved['id']}/approve", json={}, headers=admin_header()
    )
    await client.post(
        f"/v1/admin/payments/{rejected['id']}/reject",
        json={"reason": "Amount does not match"},
        headers=admin_header(),
    )
    tenant_id = uuid.UUID(shop["tenant_id"])
    events = await _rows(
        OutboxEvent,
        OutboxEvent.tenant_id == tenant_id,
        OutboxEvent.topic == str(OutboxTopic.BILLING_MANUAL_PAYMENT_REVIEWED),
    )
    assert sorted(event.payload["state"] for event in events) == ["APPROVED", "REJECTED"]

    token = set_context(RequestContext(trace_id="test", tenant_id=tenant_id))
    try:
        for _ in range(2):  # a retried event notifies once
            for event in events:
                async with session_scope() as db:
                    await HANDLERS[event.topic](db, event)
    finally:
        clear_context(token)

    alerts = await _rows(
        Notification,
        Notification.tenant_id == tenant_id,
        Notification.kind == str(NotificationKind.BILLING_PAYMENT_REVIEWED),
    )
    assert sorted(alert.payload["params"]["state"] for alert in alerts) == [
        "APPROVED",
        "REJECTED",
    ]
    for alert in alerts:
        assert alert.audience == "billing.manage"
        assert alert.payload["target"] == {"route": "billing"}
        assert approved["trx_id"] not in alert.body and "Amount does not match" not in alert.body
