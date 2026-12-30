"""The EPS client, its settings and what may leave the process (E1).

Every value here is invented and every call goes to an ``httpx.MockTransport``: the suite never
talks to EPS. A test that a protocol detail is *right* needs the sandbox, not this file.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import traceback
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from pydantic import ValidationError as PydanticValidationError

from app.billing.providers import eps, eps_smoke
from app.core.config import EPS_LIVE_ORIGIN, EPS_SANDBOX_ORIGIN, AppEnv, Settings
from app.core.observability import _scrub
from app.core.redaction import REDACTED, redact_text, redact_value
from tests.test_production_config_check import production_settings

HOST = "pay.invented.test"
PAGE = f"https://{HOST}/PG?data=inventedsignedvalue"
TXN = "31415926535897932384"
NOW = datetime(2026, 12, 30, 6, 0, tzinfo=UTC)
#: Looks like Base64 on purpose: it must be used as text, never decoded.
SECRETS = {
    "eps_username": "invented-user@example.com",
    "eps_password": "invented-pass-Zz9",
    "eps_hash_key": "aW52ZW50ZWQ=",
    "eps_merchant_id": "invented-merchant-0007",
    "eps_store_id": "invented-store-0042",
}
BUYER = eps.Buyer(
    name="Karim Test",
    email="karim@example.com",
    phone="01700000001",
    address="House 1",
    city="Dhaka",
    state="Dhaka",
    postcode="1207",
)
URLS = eps.ReturnUrls("https://api.test/s", "https://api.test/f", "https://api.test/c")


def eps_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "app_env": AppEnv.TEST,
        "eps_base_url": EPS_SANDBOX_ORIGIN,
        "eps_merchant_name": "Invented Traders",
        **SECRETS,
        **overrides,
    }
    return Settings(_env_file=None, **values)


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in ("BASE_URL", "MERCHANT_NAME", *(k[4:].upper() for k in SECRETS)):
        monkeypatch.delenv(f"EPS_{name}", raising=False)
    monkeypatch.setitem(eps.CHECKOUT_HOSTS, EPS_SANDBOX_ORIGIN, frozenset({HOST}))
    eps.clear_token_cache()
    yield
    eps.clear_token_cache()


class FakeEps:
    """Answers like the documents describe, and remembers what it was asked."""

    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.token: Any = {
            "token": "invented.bearer.token",
            "expireDate": "2026-12-31T16:27:23.3751441",
            "errorMessage": None,
            "errorCode": None,
        }
        self.start: Any = {
            "TransactionId": "0b0e9f5c-1111-4222-8333-444455556666",
            "RedirectURL": PAGE,
            "ErrorMessage": "",
            "ErrorCode": None,
            "FinancialEntityList": None,
        }
        self.check: Any = paid_answer()
        self.status = {"token": 200, "start": 200, "check": 200}
        self.on: dict[str, Callable[[httpx.Request], httpx.Response]] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        kind = {
            "/v1/Auth/GetToken": "token",
            "/v1/EPSEngine/InitializeEPS": "start",
            "/v1/EPSEngine/CheckMerchantTransactionStatus": "check",
        }[request.url.path]
        if kind in self.on:
            return self.on[kind](request)
        body = getattr(self, kind)
        if isinstance(body, (bytes, str)):
            return httpx.Response(self.status[kind], content=body)
        return httpx.Response(self.status[kind], json=body)

    def paths(self) -> list[str]:
        return [request.url.path.rsplit("/", 1)[1] for request in self.calls]

    def client(self, settings: Settings | None = None, **kwargs: Any) -> eps.EpsClient:
        kwargs.setdefault("clock", lambda: NOW)
        return eps.EpsClient(
            settings or eps_settings(), transport=httpx.MockTransport(self), **kwargs
        )


def paid_answer(**overrides: Any) -> dict[str, Any]:
    return {
        "MerchantTransactionId": TXN,
        "Status": "Success",
        "TotalAmount": "500.00",
        "TransactionDate": "30Dec202612:00:00PM",
        "TransactionType": "Purchase",
        "FinancialEntity": "OKWallet",
        "ErrorCode": "",
        "ErrorMessage": "",
        "CustomerName": "Karim Test",
        **overrides,
    }


async def begin(client: eps.EpsClient, **overrides: Any) -> eps.EpsStart:
    values: dict[str, Any] = {
        "merchant_txn_id": TXN,
        "customer_order_id": f"EB{TXN}",
        "amount_paisa": 50_000,
        "product_name": "Growth plan",
        "buyer": BUYER,
        "urls": URLS,
        **overrides,
    }
    return await client.start(**values)


def verdict(**overrides: Any) -> eps.Verdict:
    fields = {k.lower(): v for k, v in paid_answer(**overrides).items()}
    return eps.judge(
        eps.EpsAnswer(fields),
        merchant_txn_id=TXN,
        amount_paisa=50_000,
        customer_order_id=f"EB{TXN}",
        merchant_id="invented-merchant-0007",
        store_id="invented-store-0042",
    )


# --------------------------------------------------------------- signature ---


@pytest.mark.parametrize("message", ["invented-user@example.com", "00012345678901234567", "দোকান"])
def test_the_signature_uses_the_keys_own_text(message: str):
    key = SECRETS["eps_hash_key"]
    wanted = hmac.new(key.encode(), message.encode("utf-8"), hashlib.sha512).digest()
    assert base64.b64decode(eps.eps_x_hash(key, message)) == wanted
    decoded = hmac.new(base64.b64decode(key), message.encode("utf-8"), hashlib.sha512).digest()
    assert wanted != decoded
    assert eps.eps_x_hash(key, message) != eps.eps_x_hash(key, message.upper() + " ")


def test_our_numbers_are_twenty_digits_and_never_start_with_zero():
    numbers = {eps.new_merchant_txn_id() for _ in range(500)}
    assert len(numbers) == 500
    assert all(len(n) == 20 and n.isascii() and n.isdigit() and n[0] != "0" for n in numbers)


# ----------------------------------------------------------------- amounts ---


@pytest.mark.parametrize(
    ("said", "paisa"),
    [
        ("1.00", 100),
        ("500", 50_000),
        ("500.5", 50_050),
        ("1,234.56", 123_456),
        ("12,345,678.90", 1_234_567_890),
        (Decimal("999.99"), 99_999),
        (7, 700),
        ("0.01", 1),
        # Not beyond doubt.
        ("1.000", None),
        ("1.005", None),
        (Decimal("1.005"), None),
        ("12,34.00", None),
        ("1234,567.00", None),
        ("1.234,56", None),
        ("-5.00", None),
        ("+5.00", None),
        ("0.00", None),
        (0, None),
        ("NaN", None),
        ("Infinity", None),
        (Decimal("Infinity"), None),
        ("1e3", None),
        (Decimal("1E+3"), None),
        (" 500.00", None),
        ("500.00 BDT", None),
        ("৫০০.০০", None),
        ("", None),
        (None, None),
        (True, None),
        (500.0, None),
        (["500.00"], None),
    ],
)
def test_an_amount_is_read_exactly_or_not_at_all(said: Any, paisa: int | None):
    assert eps.parse_amount(said) == paisa


def test_an_amount_is_written_with_two_decimals():
    assert [eps.amount_text(p) for p in (1, 100, 50_050)] == ["0.01", "1.00", "500.50"]
    for bad in (0, -1, True, 1.5):
        with pytest.raises(ValueError):
            eps.amount_text(bad)  # type: ignore[arg-type]


# ----------------------------------------------------------- checkout page ---


@pytest.mark.parametrize(
    ("url", "good"),
    [
        (PAGE, True),
        (PAGE.replace("https", "HTTPS"), True),
        (PAGE.replace("https", "http"), False),
        (f"https://{HOST}:443/PG", False),
        (f"https://{HOST}.evil.test/PG", False),
        (f"https://evil.test/{HOST}", False),
        (f"https://{HOST}@evil.test/PG", False),
        (f"https://user:pw@{HOST}/PG", False),
        (f"https://evil.test\\@{HOST}/PG", False),
        (f"https://{HOST}/PG#x", False),
        (f"https://{HOST}/PG?data=a b", False),
        (f"https://{HOST}/PG?data=a\nb", False),
        (f"https://{HOST[:-1]}т/PG", False),
        ("https://pg.eps.com.bd/PG?data=live", False),
        ("javascript:alert(1)", False),
        (f"//{HOST}/PG", False),
        ("", False),
        (None, False),
        ({"url": PAGE}, False),
        (f"https://{HOST}/{'a' * 5000}", False),
    ],
)
def test_only_the_exact_page_of_this_environment_is_opened(url: Any, good: bool):
    assert eps.valid_checkout_url(url, hosts=frozenset({HOST})) is good


def test_neither_environment_may_open_the_others_page(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.undo()
    live, sandbox = eps.CHECKOUT_HOSTS[EPS_LIVE_ORIGIN], eps.CHECKOUT_HOSTS[EPS_SANDBOX_ORIGIN]
    assert (live, sandbox) == ({"pg.eps.com.bd"}, {"sandboxpg.eps.com.bd"})


# ------------------------------------------------------------------- start ---


async def test_a_start_sends_the_documented_request():
    fake = FakeEps()
    started = await begin(fake.client())
    assert (started.transaction_id, started.redirect_url) == (fake.start["TransactionId"], PAGE)
    token, start = fake.calls
    assert json.loads(token.content) == {
        "userName": SECRETS["eps_username"],
        "password": SECRETS["eps_password"],
    }
    key = SECRETS["eps_hash_key"]
    assert token.headers["x-hash"] == eps.eps_x_hash(key, SECRETS["eps_username"])
    assert start.method == "POST"
    assert start.headers["x-hash"] == eps.eps_x_hash(key, TXN)
    assert start.headers["authorization"] == "Bearer invented.bearer.token"
    assert start.content.endswith(b'"totalAmount": 500.00}')
    body = json.loads(start.content)
    assert body == {
        "merchantId": SECRETS["eps_merchant_id"],
        "storeId": SECRETS["eps_store_id"],
        "CustomerOrderId": f"EB{TXN}",
        "merchantTransactionId": TXN,
        "transactionTypeId": 1,
        "totalAmount": 500.0,
        "successUrl": URLS.success,
        "failUrl": URLS.fail,
        "cancelUrl": URLS.cancel,
        "productName": "Growth plan",
        "customerName": BUYER.name,
        "customerEmail": BUYER.email,
        "customerPhone": BUYER.phone,
        "customerAddress": BUYER.address,
        "customerCity": BUYER.city,
        "customerState": BUYER.state,
        "customerPostcode": BUYER.postcode,
        "customerCountry": "BD",
    }


def _raise(error: Exception) -> Callable[[httpx.Request], httpx.Response]:
    def answer(_request: httpx.Request) -> httpx.Response:
        raise error

    return answer


@pytest.mark.parametrize(
    ("status", "body", "error", "code"),
    [
        (200, {"ErrorMessage": "no", "ErrorCode": "7"}, eps.EpsRefused, "START_REFUSED"),
        (400, {"title": "bad"}, eps.EpsRefused, "START_REFUSED"),
        (401, {"ErrorMessage": "no"}, eps.EpsUncertain, "START_HTTP_401"),
        (302, "", eps.EpsUncertain, "START_HTTP_302"),
        (500, "oops", eps.EpsUncertain, "START_HTTP_500"),
        (500, {}, eps.EpsUncertain, "START_HTTP_500"),
        (200, "<html>", eps.EpsUncertain, "START_UNREADABLE"),
        (200, [], eps.EpsUncertain, "START_UNREADABLE"),
        (200, {}, eps.EpsUncertain, "START_UNREADABLE"),
        (200, {"RedirectURL": PAGE}, eps.EpsUncertain, "START_UNREADABLE"),
        (
            200,
            {"RedirectURL": PAGE, "TransactionId": "a" * 36, "ErrorCode": "7"},
            eps.EpsUncertain,
            "START_CONTRADICTORY",
        ),
        (
            200,
            {"RedirectURL": "https://pg.eps.com.bd/PG?data=x", "TransactionId": "a" * 36},
            eps.EpsUncertain,
            "CHECKOUT_PAGE_NOT_ALLOWED",
        ),
    ],
)
async def test_a_start_is_sent_once_whatever_comes_back(
    status: int, body: Any, error: type[eps.EpsError], code: str
):
    fake = FakeEps()
    fake.status["start"], fake.start = status, body
    with pytest.raises(error) as caught:
        await begin(fake.client())
    assert caught.value.code == code
    assert fake.paths().count("InitializeEPS") == 1


@pytest.mark.parametrize(
    ("failure", "error", "code"),
    [
        (httpx.ReadTimeout("t"), eps.EpsUncertain, "TIMEOUT"),
        (httpx.RemoteProtocolError("t"), eps.EpsUncertain, "CONNECTION_LOST"),
        (httpx.ConnectTimeout("t"), eps.EpsNotSent, "UNREACHABLE"),
        (httpx.ConnectError("t"), eps.EpsNotSent, "UNREACHABLE"),
    ],
)
async def test_a_lost_answer_is_not_a_refusal(
    failure: Exception, error: type[eps.EpsError], code: str
):
    fake = FakeEps()
    fake.on["start"] = _raise(failure)
    with pytest.raises(error) as caught:
        await begin(fake.client())
    assert caught.value.code == code
    assert fake.paths().count("InitializeEPS") == 1
    # The httpx error holds the request, so it is not even the hidden context of ours.
    assert caught.value.__cause__ is None and caught.value.__context__ is None


async def test_a_very_long_answer_is_not_read():
    fake = FakeEps()
    fake.start = b"x" * 200_000
    with pytest.raises(eps.EpsUncertain, match="ANSWER_TOO_LONG"):
        await begin(fake.client())


# ------------------------------------------------------------------- token ---


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (401, {}, "TOKEN_SIGN_IN_REFUSED"),
        (500, "", "TOKEN_HTTP_500"),
        (200, {"token": "", "errorMessage": "Invalid"}, "TOKEN_REFUSED"),
        (200, "nope", "TOKEN_REFUSED"),
        (200, {"token": None}, "TOKEN_UNREADABLE"),
        (200, {"token": "bad token"}, "TOKEN_UNREADABLE"),
    ],
)
async def test_without_a_token_nothing_is_started(status: int, body: Any, code: str):
    fake = FakeEps()
    fake.status["token"], fake.token = status, body
    with pytest.raises(eps.EpsNotSent) as caught:
        await begin(fake.client())
    assert caught.value.code == code
    assert fake.paths() == ["GetToken"]


async def test_a_token_timeout_means_nothing_was_started():
    fake = FakeEps()
    fake.on["token"] = _raise(httpx.ReadTimeout("t"))
    with pytest.raises(eps.EpsNotSent, match="TOKEN_TIMEOUT") as caught:
        await begin(fake.client())
    assert caught.value.__context__ is None


async def test_a_token_is_kept_ten_minutes_at_most():
    fake, clock = FakeEps(), [NOW]
    client = fake.client(clock=lambda: clock[0])
    await client.check(TXN)
    clock[0] = NOW + timedelta(minutes=9, seconds=59)
    await client.check(TXN)
    assert fake.paths().count("GetToken") == 1
    clock[0] = NOW + timedelta(minutes=10)
    await client.check(TXN)
    assert fake.paths().count("GetToken") == 2


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        # 12:05 without a zone: in Bangladesh that is 06:05 UTC, five minutes from now.
        ("2026-12-30T12:05:00.1234567", timedelta(minutes=4)),
        # 06:05 without a zone could be UTC, five minutes from now, or six hours ago: used once.
        ("2026-12-30T06:05:00", None),
        ("2026-12-30T06:05:00Z", timedelta(minutes=4)),
        ("soon", None),
        (None, None),
    ],
)
async def test_an_unclear_expiry_shortens_a_tokens_life(said: Any, kept: timedelta | None):
    fake, clock = FakeEps(), [NOW]
    fake.token["expireDate"] = said
    client = fake.client(clock=lambda: clock[0])
    await client.check(TXN)
    if kept is not None:
        clock[0] = NOW + kept
        await client.check(TXN)
        assert fake.paths().count("GetToken") == 1
        clock[0] = NOW + timedelta(minutes=5)
    await client.check(TXN)
    assert fake.paths().count("GetToken") == 2


async def test_a_changed_account_never_meets_the_old_token():
    fake = FakeEps()
    await fake.client().check(TXN)
    await fake.client(eps_settings(eps_hash_key="another")).check(TXN)
    await fake.client(eps_settings(eps_password="another")).check(TXN)
    await fake.client().check(TXN)
    assert fake.paths().count("GetToken") == 3
    assert all(SECRETS["eps_password"] not in key for key in eps._tokens)


async def test_a_check_renews_the_token_once_after_a_401():
    fake = FakeEps()
    answers = iter([401, 200])
    fake.on["check"] = lambda _r: httpx.Response(next(answers), json=fake.check)
    answer = await fake.client().check(TXN)
    assert answer.get("Status") == "Success"
    assert fake.paths() == ["GetToken", "CheckMerchantTransactionStatus"] * 2

    fake.calls.clear()
    fake.on["check"] = lambda _r: httpx.Response(401, json={})
    with pytest.raises(eps.EpsUncertain, match="CHECK_HTTP_401"):
        await fake.client().check(TXN)
    assert fake.paths().count("CheckMerchantTransactionStatus") == 2


# ------------------------------------------------------------------ verify ---


async def test_a_check_asks_by_our_number():
    fake = FakeEps()
    await fake.client().check(TXN)
    asked = fake.calls[-1]
    assert (asked.method, dict(asked.url.params)) == ("GET", {"merchantTransactionId": TXN})
    assert asked.headers["x-hash"] == eps.eps_x_hash(SECRETS["eps_hash_key"], TXN)


@pytest.mark.parametrize("status", [204, 302, 400, 404, 500, 503])
async def test_a_failed_check_proves_nothing(status: int):
    fake = FakeEps()
    fake.status["check"] = status
    with pytest.raises(eps.EpsUncertain):
        await fake.client().check(TXN)


async def test_numbers_and_double_fields_are_read_exactly():
    fake = FakeEps()
    fake.check = '{"Status":"Success","TotalAmount":500.00,"totalamount":500.00}'
    answer = await fake.client().check(TXN)
    assert answer.get("TotalAmount") == Decimal("500.00") and not answer.contradictory
    fake.check = '{"Status":"Success","TotalAmount":"500.00","totalAmount":"5.00"}'
    assert (await fake.client().check(TXN)).contradictory
    for broken in ('{"TotalAmount":NaN}', "[1]", "", "\xff"):
        fake.check = broken
        with pytest.raises(eps.EpsUncertain, match="CHECK_UNREADABLE"):
            await fake.client().check(TXN)


def test_money_is_proven_with_and_without_the_newer_fields():
    v4 = verdict()
    assert (v4.kind, v4.eps_txn_id, v4.financial_entity, v4.amount_paisa) == (
        "PAID",
        None,
        "OKWallet",
        50_000,
    )
    v5 = verdict(
        EpsTransactionId="EPS123",
        Status="SUCCESS",
        Currency="BDT",
        StoreId="INVENTED-STORE-0042",
        MerchantId="invented-merchant-0007",
        CustomerOrderId=f"EB{TXN}",
    )
    assert (v5.kind, v5.eps_txn_id) == ("PAID", "EPS123")


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"MerchantTransactionId": TXN[:-1] + "5"}, "OTHER_PAYMENT"),
        ({"MerchantTransactionId": int(TXN)}, "OTHER_PAYMENT"),
        ({"MerchantTransactionId": TXN + " "}, "OTHER_PAYMENT"),
        ({"MerchantTransactionId": None}, "OTHER_PAYMENT"),
        ({"TotalAmount": "499.99"}, "OTHER_AMOUNT"),
        ({"TotalAmount": "50,000.00"}, "OTHER_AMOUNT"),
        ({"TotalAmount": None}, "AMOUNT_UNREADABLE"),
        ({"TotalAmount": "500.001"}, "AMOUNT_UNREADABLE"),
        ({"ErrorCode": "7"}, "SUCCESS_WITH_ERROR"),
        ({"ErrorMessage": "but"}, "SUCCESS_WITH_ERROR"),
        ({"TransactionType": "Refund"}, "NOT_A_PURCHASE"),
        ({"Currency": "USD"}, "OTHER_CURRENCY"),
        ({"CustomerOrderId": "EB1"}, "OTHER_ORDER"),
        ({"MerchantId": "someone-else"}, "OTHER_MERCHANT"),
        ({"StoreId": "someone-else"}, "OTHER_STORE"),
        ({"EpsTransactionId": "<b>"}, "EPS_ID_UNREADABLE"),
    ],
)
def test_success_about_something_else_goes_to_a_person(overrides: dict[str, Any], reason: str):
    found = verdict(**overrides)
    assert (found.kind, found.reason) == ("MISMATCH", reason)


@pytest.mark.parametrize(
    "status", ["Failed", "Pending", "Cancelled", "successful", "Success ", "", None, 1, "<script>"]
)
def test_any_other_word_leaves_the_payment_open(status: Any):
    found = verdict(Status=status)
    assert found.kind == "UNRESOLVED"
    assert found.status_word in {
        None,
        "OTHER",
        "Failed",
        "Pending",
        "Cancelled",
        "successful",
        "Success ",
    }


# ---------------------------------------------------------------- settings ---


def test_eps_is_whole_or_absent():
    assert Settings(_env_file=None, app_env=AppEnv.TEST).eps_configured is False
    assert Settings(_env_file=None, app_env=AppEnv.TEST, eps_merchant_name="X").eps_configured is (
        False
    )
    assert eps_settings().eps_configured is True
    for name in SECRETS:
        with pytest.raises(PydanticValidationError, match=f"missing {name.upper()}"):
            eps_settings(**{name: "  "})
    with pytest.raises(PydanticValidationError, match="EPS_MERCHANT_NAME is required"):
        eps_settings(eps_merchant_name="")


@pytest.mark.parametrize(
    "url",
    [
        EPS_LIVE_ORIGIN,
        EPS_SANDBOX_ORIGIN + "/",
        EPS_SANDBOX_ORIGIN + ":443",
        EPS_SANDBOX_ORIGIN + "/v1",
        EPS_SANDBOX_ORIGIN + "?a=1",
        EPS_SANDBOX_ORIGIN + "#a",
        EPS_SANDBOX_ORIGIN.replace("https", "http"),
        EPS_SANDBOX_ORIGIN.replace("https://", "https://user:pw@"),
        EPS_SANDBOX_ORIGIN + ".evil.test",
    ],
)
def test_outside_production_only_the_sandbox(url: str):
    with pytest.raises(PydanticValidationError, match="must be exactly") as caught:
        eps_settings(eps_base_url=url)
    assert not any(value in str(caught.value) for value in SECRETS.values())


def test_production_takes_only_the_live_address_and_staging_only_the_sandbox():
    group = {**SECRETS, "eps_merchant_name": "Invented Traders"}
    assert production_settings(eps_base_url=EPS_LIVE_ORIGIN, **group).eps_configured
    with pytest.raises(
        PydanticValidationError, match=r"//pgapi\.eps\.com\.bd for APP_ENV=production"
    ):
        production_settings(eps_base_url=EPS_SANDBOX_ORIGIN, **group)
    staging = {"app_env": AppEnv.STAGING, **group}
    assert production_settings(eps_base_url=EPS_SANDBOX_ORIGIN, **staging).eps_configured
    with pytest.raises(PydanticValidationError, match="sandboxpgapi"):
        production_settings(eps_base_url=EPS_LIVE_ORIGIN, **staging)


# ------------------------------------------------------------ what may leave ---


async def test_nothing_secret_is_printed_logged_or_carried_by_an_error(
    caplog: pytest.LogCaptureFixture,
):
    hidden = [
        *SECRETS.values(),
        "invented.bearer.token",
        "inventedsignedvalue",
        BUYER.phone,
        BUYER.email,
        BUYER.address,
        eps.eps_x_hash(SECRETS["eps_hash_key"], TXN),
    ]
    settings, fake = eps_settings(), FakeEps()
    client = fake.client(settings)
    started = await begin(client)
    answer = await client.check(TXN)
    texts = [
        repr(client),
        repr(started),
        repr(answer),
        repr(BUYER),
        repr(settings),
        str(settings.sanitized()),
        repr(eps._tokens),
    ]
    with caplog.at_level(logging.DEBUG, logger="app"):
        for code in (400, 500):
            fake.status["start"] = code
            with pytest.raises(eps.EpsError) as caught:
                await begin(client)
            texts.append("".join(traceback.format_exception(caught.value)))
    texts.append(caplog.text)
    for text in texts:
        assert not [value for value in hidden if value in text]


def test_log_lines_and_error_reports_lose_eps_data():
    line = 'GET /v1/billing/online/return/success?MerchantTransactionId=1&x=2 HTTP/1.1" 303'
    assert redact_text(line) == (f'GET /v1/billing/online/return/success?{REDACTED} HTTP/1.1" 303')
    assert "signed" not in redact_text("to https://pg.eps.com.bd/PG?data=signed now")
    kept = redact_value({"x-hash": "a", "RedirectURL": "b", "eps_store_id": "c", "state": "d"})
    assert kept == {
        "x-hash": REDACTED,
        "RedirectURL": REDACTED,
        "eps_store_id": REDACTED,
        "state": "d",
    }
    event = _scrub(
        {
            "request": {
                "url": "https://api.test/v1/billing/online/return/fail?a=secretish",
                "query_string": "a=secretish",
                "data": {"customer": "secretish"},
            }
        },
        {},
    )
    assert event and "secretish" not in json.dumps(event)


# ---------------------------------------------------------------- the tool ---


def test_the_smoke_tool_refuses_anything_but_a_local_sandbox(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    group = {**SECRETS, "eps_merchant_name": "Invented Traders"}
    called: list[Any] = []
    monkeypatch.setattr(eps_smoke.asyncio, "run", lambda c: (c.close(), called.append(1), 0)[2])
    for settings in (
        production_settings(eps_base_url=EPS_LIVE_ORIGIN, **group),
        production_settings(eps_base_url=EPS_SANDBOX_ORIGIN, app_env=AppEnv.STAGING, **group),
        Settings(_env_file=None, app_env=AppEnv.TEST),
    ):
        monkeypatch.setattr(eps_smoke, "get_settings", lambda s=settings: s)
        assert eps_smoke.main(["probe"]) == 2
    assert not called
    monkeypatch.setattr(eps_smoke, "get_settings", eps_settings)
    assert eps_smoke.main(["probe"]) == 0 and called
    out = capsys.readouterr()
    assert not [v for v in SECRETS.values() if v in out.out + out.err]


async def test_the_smoke_tool_shows_shapes_and_the_host_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any
):
    fake = FakeEps()
    fake.start["RedirectURL"] = "https://newpage.eps.com.bd/PG?data=inventedsignedvalue"
    client = eps_smoke._Client(eps_settings(), transport=httpx.MockTransport(fake))
    monkeypatch.setattr(eps_smoke, "_STATE", tmp_path / "state.json")
    args = eps_smoke.argparse.Namespace(type_id=1)
    assert await eps_smoke._start(client, "untouched", 1000, args) is None
    client.allow = "newpage.eps.com.bd"
    assert await eps_smoke._start(client, "paid", 1000, args)
    fake.check = paid_answer(TotalAmount="10.00")
    await eps_smoke._check(client, eps_smoke._load()[-1])
    shown = capsys.readouterr().out
    assert "newpage.eps.com.bd; it is not in CHECKOUT_HOSTS" in shown
    assert "totalamount: text, digits, 5 long" in shown
    for hidden in (*SECRETS.values(), "inventedsignedvalue", "Karim", "OKWallet", TXN):
        assert hidden not in shown
    assert "inventedsignedvalue" not in (tmp_path / "state.json").read_text()


async def test_the_smoke_tool_says_why_eps_refused_without_a_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any
):
    fake = FakeEps()
    secret = SECRETS["eps_password"]
    fake.start = {
        "ErrorCode": "E17",
        "ErrorMessage": f"Invalid phone 01700000000 for {secret} at https://x.test/PG?data=abc",
        "errors": {"customerPhone": ["01700000000 is wrong"], secret: ["x"]},
    }
    client = eps_smoke._Client(eps_settings(), transport=httpx.MockTransport(fake))
    monkeypatch.setattr(eps_smoke, "_STATE", tmp_path / "state.json")
    args = eps_smoke.argparse.Namespace(type_id=1)
    assert await eps_smoke._start(client, "untouched", 1000, args) is None
    shown = capsys.readouterr().out
    assert "EpsRefused START_REFUSED" in shown
    assert "errormessage says: Invalid phone * for * at *" in shown
    assert "errors about: customerphone *" in shown
    for hidden in (*SECRETS.values(), "01700000000", "abc", "x.test"):
        assert hidden not in shown
