"""EPS hosted checkout: the three calls the server makes, and how its answers are read.

Contract, sources and open questions: ``docs/providers/eps/CONTRACT.md``.

The one distinction that matters here is between *EPS said no* and *nobody knows*:

*   :class:`EpsNotSent` - the start never reached EPS, so nothing can be paid;
*   :class:`EpsRefused` - EPS answered and gave no checkout page;
*   :class:`EpsUncertain` - a timeout, a lost or unreadable answer. The payment may exist, so the
    start is never sent again: :meth:`EpsClient.check` finds out instead.

Only :func:`judge` can say that money arrived. No raw answer, link, token or signature is kept,
logged or put into an error: an error carries one of our own codes and nothing else.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.clock import DHAKA, ensure_utc, utc_now
from app.core.config import EPS_LIVE_ORIGIN, EPS_SANDBOX_ORIGIN, Settings

__all__ = [
    "CHECKOUT_HOSTS",
    "Buyer",
    "EpsAnswer",
    "EpsClient",
    "EpsError",
    "EpsNotSent",
    "EpsRefused",
    "EpsStart",
    "EpsUncertain",
    "ReturnUrls",
    "Verdict",
    "VerdictKind",
    "amount_text",
    "clear_token_cache",
    "eps_client",
    "eps_x_hash",
    "judge",
    "new_merchant_txn_id",
    "parse_amount",
    "valid_checkout_url",
]

_TOKEN_PATH = "/v1/Auth/GetToken"  # noqa: S105 - a path
_START_PATH = "/v1/EPSEngine/InitializeEPS"
_CHECK_PATH = "/v1/EPSEngine/CheckMerchantTransactionStatus"

_TIMEOUT = httpx.Timeout(connect=5, read=20, write=10, pool=5)
#: No answer of theirs is near this; more is not read.
_MAX_ANSWER = 64 * 1024

#: The pages a buyer may be sent to, exactly, by API origin. The sandbox list stays empty until a
#: sandbox call shows its host (contract, open question 3): test values never reach the live page.
CHECKOUT_HOSTS: dict[str, frozenset[str]] = {
    EPS_LIVE_ORIGIN: frozenset({"pg.eps.com.bd"}),
    EPS_SANDBOX_ORIGIN: frozenset(),
}

#: ``transactionTypeId`` of the documents' table: 1 web, 2 Android, 3 iOS.
WEB_TRANSACTION = 1

_TOKEN_LIFE = timedelta(minutes=10)
_TOKEN_MARGIN = timedelta(seconds=30)


class EpsError(Exception):
    """``code`` is ours, never text from EPS."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class EpsNotSent(EpsError):
    """The request never left, or EPS gave no token: nothing was started."""


class EpsRefused(EpsError):
    """EPS answered the start without a checkout page."""


class EpsUncertain(EpsError):
    """No answer to rely on. Never read as "not paid"."""


def eps_x_hash(hash_key: str, message: str) -> str:
    """The ``x-hash`` header: the key's own text as UTF-8, never Base64-decoded first."""
    return base64.b64encode(
        hmac.digest(hash_key.encode("utf-8"), message.encode("utf-8"), "sha512")
    ).decode("ascii")


def new_merchant_txn_id() -> str:
    """20 random digits, the first never 0. Never derived from a shop, a time or a row."""
    return str(secrets.randbelow(9 * 10**19) + 10**19)


# ------------------------------------------------------------------- amounts ---

_AMOUNT_RE = re.compile(r"(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,2})?")


def amount_text(paisa: int) -> str:
    """``50000`` -> ``500.00``."""
    if isinstance(paisa, bool) or not isinstance(paisa, int) or paisa <= 0:
        raise ValueError("amount must be a positive number of paisa")
    return f"{paisa // 100}.{paisa % 100:02d}"


def parse_amount(value: Any) -> int | None:
    """Taka as EPS writes it, in paisa. ``None`` for anything not beyond doubt.

    Plain or with correct thousands commas, and at most two decimals: ``1.000`` could be one taka
    or a thousand, so it is neither.
    """
    if isinstance(value, (Decimal, int)) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str) or not _AMOUNT_RE.fullmatch(value):
        return None
    paisa = Decimal(value.replace(",", "")) * 100
    return int(paisa) if paisa > 0 else None


# --------------------------------------------------------------- checkout URL ---


def valid_checkout_url(url: Any, *, hosts: frozenset[str]) -> bool:
    """An https page on exactly one of ``hosts``: no port, user, fragment or odd character."""
    if not isinstance(url, str) or not 12 < len(url) <= 4096:
        return False
    if not re.fullmatch(r"[\x21-\x7e]+", url) or "\\" in url:
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == "https" and parts.netloc.lower() in hosts and not parts.fragment


# ------------------------------------------------------------------- answers ---


@dataclass(frozen=True)
class Buyer:
    """What EPS's form needs about the payer. Sent once, never stored or logged by us."""

    name: str = field(repr=False)
    email: str = field(repr=False)
    phone: str = field(repr=False)
    address: str = field(repr=False)
    city: str = field(repr=False)
    state: str = field(repr=False)
    postcode: str = field(repr=False)
    country: str = "BD"


@dataclass(frozen=True)
class ReturnUrls:
    success: str
    fail: str
    cancel: str


@dataclass(frozen=True)
class EpsStart:
    """A started payment. ``redirect_url`` is a signed link: for its buyer only."""

    transaction_id: str
    redirect_url: str = field(repr=False)


@dataclass(frozen=True)
class EpsAnswer:
    """One answer to a check, by lower-case field name. Lives for one call, never stored."""

    fields: dict[str, Any] = field(repr=False)
    #: The same field arrived twice with two values.
    contradictory: bool = False

    def get(self, name: str) -> Any:
        return self.fields.get(name.lower())

    @property
    def status_word(self) -> str | None:
        """Safe to keep: a short plain word, or ``OTHER``."""
        return _safe(self.get("Status"), r"[A-Za-z][A-Za-z _-]{0,31}")


class VerdictKind(StrEnum):
    #: The money is there: our number, our amount, ``Success``.
    PAID = "PAID"
    #: EPS says success about something that is not what we asked for. A person looks.
    MISMATCH = "MISMATCH"
    #: Anything else. It is asked again; it is never read as "not paid".
    UNRESOLVED = "UNRESOLVED"


@dataclass(frozen=True)
class Verdict:
    kind: VerdictKind
    #: Our code for a mismatch or an open answer.
    reason: str | None = None
    status_word: str | None = None
    eps_txn_id: str | None = None
    financial_entity: str | None = None
    #: What EPS says was paid, when readable.
    amount_paisa: int | None = None


def _safe(value: Any, pattern: str) -> str | None:
    if value is None or value == "":
        return None
    return value if isinstance(value, str) and re.fullmatch(pattern, value) else "OTHER"


def _given(value: Any) -> bool:
    return value is not None and value != ""


def judge(
    answer: EpsAnswer,
    *,
    merchant_txn_id: str,
    amount_paisa: int,
    customer_order_id: str | None = None,
    initialization_id: str | None = None,
    merchant_id: str | None = None,
    store_id: str | None = None,
) -> Verdict:
    """What one answer proves. Every field that is present must agree with ours."""
    word = answer.status_word
    status = answer.get("Status")
    success = isinstance(status, str) and status.casefold() == "success"
    found = parse_amount(answer.get("TotalAmount"))
    eps_txn_id = _safe(answer.get("EpsTransactionId"), r"[A-Za-z0-9_-]{1,64}")
    entity = _safe(answer.get("FinancialEntity"), r"[A-Za-z0-9][A-Za-z0-9 .&()/_-]{0,39}")

    def verdict(kind: VerdictKind, reason: str | None = None) -> Verdict:
        return Verdict(
            kind=kind,
            reason=reason,
            status_word=word,
            eps_txn_id=None if eps_txn_id == "OTHER" else eps_txn_id,
            financial_entity=entity,
            amount_paisa=found,
        )

    if not success:
        return verdict(VerdictKind.UNRESOLVED, "STATUS_NOT_SUCCESS" if word else "NO_STATUS")
    if _given(answer.get("ErrorCode")) or _given(answer.get("ErrorMessage")):
        return verdict(VerdictKind.MISMATCH, "SUCCESS_WITH_ERROR")
    if answer.contradictory:
        return verdict(VerdictKind.MISMATCH, "CONTRADICTORY_ANSWER")
    if answer.get("MerchantTransactionId") != merchant_txn_id:
        return verdict(VerdictKind.MISMATCH, "OTHER_PAYMENT")
    if found is None:
        return verdict(VerdictKind.MISMATCH, "AMOUNT_UNREADABLE")
    if found != amount_paisa:
        return verdict(VerdictKind.MISMATCH, "OTHER_AMOUNT")
    if eps_txn_id == "OTHER":
        return verdict(VerdictKind.MISMATCH, "EPS_ID_UNREADABLE")

    # Not every version sends these; a value that is there must be ours.
    kind = answer.get("TransactionType")
    if _given(kind) and str(kind).casefold() != "purchase":
        return verdict(VerdictKind.MISMATCH, "NOT_A_PURCHASE")
    for name in ("Currency", "CurrencyCode"):
        currency = answer.get(name)
        if _given(currency) and str(currency).casefold() != "bdt":
            return verdict(VerdictKind.MISMATCH, "OTHER_CURRENCY")
    for name, ours, code in (
        ("CustomerOrderId", customer_order_id, "OTHER_ORDER"),
        ("TransactionId", initialization_id, "OTHER_TRANSACTION"),
        ("MerchantId", merchant_id, "OTHER_MERCHANT"),
        ("StoreId", store_id, "OTHER_STORE"),
    ):
        theirs = answer.get(name)
        if ours and _given(theirs) and str(theirs).casefold() != ours.casefold():
            return verdict(VerdictKind.MISMATCH, code)
    return verdict(VerdictKind.PAID)


# -------------------------------------------------------------------- client ---


@dataclass(frozen=True)
class _Token:
    value: str = field(repr=False)
    good_until: datetime


#: One token per environment and account, in this process only. The key is a digest, so a changed
#: password or hash key never meets a token of the old one.
_tokens: dict[str, _Token] = {}


def clear_token_cache() -> None:
    _tokens.clear()


def _token_good_until(expire_date: Any, now: datetime) -> datetime | None:
    """When to stop using a token, or ``None`` to use it once.

    ``expireDate`` names no timezone. Read as Bangladesh time it is six hours earlier than read
    as UTC, so that is the reading used: a token may be dropped early, never kept too long.
    """
    if not isinstance(expire_date, str):
        return None
    try:
        said = datetime.fromisoformat(expire_date)
    except ValueError:
        return None
    if said.tzinfo is None:
        said = said.replace(tzinfo=DHAKA)
    until = min(ensure_utc(said) - _TOKEN_MARGIN, now + _TOKEN_LIFE)
    return until if until > now else None


class EpsClient:
    """Calls EPS with one account. Holds no connection and no database session."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if not settings.eps_configured:
            raise EpsNotSent("NOT_CONFIGURED")
        self._settings = settings
        self._base_url = str(settings.eps_base_url)
        self._transport = transport
        self._clock = clock

    def __repr__(self) -> str:  # never a credential
        return f"EpsClient(base_url={self._base_url!r})"

    def _value(self, name: str) -> str:
        secret = getattr(self._settings, name)
        return str(secret.get_secret_value())

    def _x_hash(self, message: str) -> str:
        return eps_x_hash(self._value("eps_hash_key"), message)

    @property
    def merchant_id(self) -> str:
        return self._value("eps_merchant_id")

    @property
    def store_id(self) -> str:
        return self._value("eps_store_id")

    def _page_allowed(self, url: Any) -> bool:
        return valid_checkout_url(url, hosts=CHECKOUT_HOSTS.get(self._base_url, frozenset()))

    # ------------------------------------------------------------ transport ---

    async def _call(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str],
        content: str | None = None,
        params: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any] | None, bool]:
        """Status, the JSON object (or ``None``), and whether a field came twice.

        Errors are raised outside the ``except``: an httpx exception holds the request, with its
        headers and body, and must not travel along as the cause of ours.
        """
        never_sent = failed = None
        status, raw = 0, b""
        try:
            async with (
                httpx.AsyncClient(
                    transport=self._transport,
                    timeout=_TIMEOUT,
                    follow_redirects=False,
                    trust_env=False,
                ) as client,
                client.stream(
                    method,
                    f"{self._base_url}{path}",
                    headers={"Accept": "application/json", **headers},
                    content=content,
                    params=params,
                ) as response,
            ):
                status = response.status_code
                async for chunk in response.aiter_bytes():
                    raw += chunk
                    if len(raw) > _MAX_ANSWER:
                        failed = "ANSWER_TOO_LONG"
                        break
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            never_sent = "UNREACHABLE"
        except httpx.TimeoutException:
            failed = "TIMEOUT"
        except httpx.HTTPError:
            failed = "CONNECTION_LOST"
        if never_sent:
            raise EpsNotSent(never_sent)
        if failed:
            raise EpsUncertain(failed)
        body, twice = _json_object(raw)
        return status, body, twice

    async def _token(self, *, fresh: bool = False) -> str:
        """A bearer token. Every failure here is :class:`EpsNotSent`: no payment call was made."""
        key = hashlib.sha256(
            "\0".join(
                (
                    self._base_url,
                    *(self._value(f"eps_{n}") for n in ("username", "password", "hash_key")),
                )
            ).encode()
        ).hexdigest()
        now = self._clock()
        held = _tokens.get(key)
        if held and not fresh and held.good_until > now:
            return held.value
        _tokens.pop(key, None)
        username = self._value("eps_username")
        code = None
        try:
            status, body, _ = await self._call(
                "POST",
                _TOKEN_PATH,
                headers={"Content-Type": "application/json", "x-hash": self._x_hash(username)},
                content=json.dumps({"userName": username, "password": self._value("eps_password")}),
            )
        except EpsError as exc:
            code = f"TOKEN_{exc.code}"
        if code:
            raise EpsNotSent(code)
        token = body.get("token") if status == 200 and body else None
        if status in (401, 403):
            raise EpsNotSent("TOKEN_SIGN_IN_REFUSED")
        if status != 200:
            raise EpsNotSent(f"TOKEN_HTTP_{status}")
        if not body or _given(body.get("errorcode")) or _given(body.get("errormessage")):
            raise EpsNotSent("TOKEN_REFUSED")
        if not isinstance(token, str) or not re.fullmatch(r"[\x21-\x7e]{8,8192}", token):
            raise EpsNotSent("TOKEN_UNREADABLE")
        until = _token_good_until(body.get("expiredate"), now)
        if until:
            _tokens[key] = _Token(token, until)
        return token

    # ----------------------------------------------------------------- calls ---

    async def start(
        self,
        *,
        merchant_txn_id: str,
        customer_order_id: str,
        amount_paisa: int,
        product_name: str,
        buyer: Buyer,
        urls: ReturnUrls,
        transaction_type_id: int = WEB_TRANSACTION,
        extra: dict[str, Any] | None = None,
    ) -> EpsStart:
        """``InitializeEPS``, sent exactly once. ``extra`` is for the sandbox tool only."""
        token = await self._token()
        body = {
            "merchantId": self.merchant_id,
            "storeId": self.store_id,
            "CustomerOrderId": customer_order_id,
            "merchantTransactionId": merchant_txn_id,
            "transactionTypeId": transaction_type_id,
            "successUrl": urls.success,
            "failUrl": urls.fail,
            "cancelUrl": urls.cancel,
            "customerName": buyer.name,
            "customerEmail": buyer.email,
            "customerAddress": buyer.address,
            "customerCity": buyer.city,
            "customerState": buyer.state,
            "customerPostcode": buyer.postcode,
            "customerCountry": buyer.country,
            "customerPhone": buyer.phone,
            "productName": product_name,
            **(extra or {}),
        }
        # The amount is written by hand: JSON from a float would lose the second decimal.
        content = f'{json.dumps(body)[:-1]}, "totalAmount": {amount_text(amount_paisa)}}}'
        status, answer, _ = await self._call(
            "POST",
            _START_PATH,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "x-hash": self._x_hash(merchant_txn_id),
            },
            content=content,
        )
        if status == 401:
            # Not repeated: whether it was read before being turned away is not ours to guess.
            clear_token_cache()
            raise EpsUncertain("START_HTTP_401")
        if answer is None:
            raise EpsUncertain(f"START_HTTP_{status}" if status != 200 else "START_UNREADABLE")
        url, transaction = answer.get("redirecturl"), answer.get("transactionid")
        said_no = _given(answer.get("errorcode")) or _given(answer.get("errormessage"))
        if not _given(url) and not _given(transaction) and (said_no or status in (400, 422)):
            raise EpsRefused("START_REFUSED")
        if status != 200:
            raise EpsUncertain(f"START_HTTP_{status}")
        if said_no:
            raise EpsUncertain("START_CONTRADICTORY")
        if not isinstance(transaction, str) or not re.fullmatch(r"[A-Za-z0-9-]{8,64}", transaction):
            raise EpsUncertain("START_UNREADABLE")
        if not self._page_allowed(url):
            raise EpsUncertain("CHECKOUT_PAGE_NOT_ALLOWED")
        return EpsStart(transaction_id=transaction, redirect_url=str(url))

    async def check(self, merchant_txn_id: str) -> EpsAnswer:
        """``CheckMerchantTransactionStatus`` by our own number: a read, so safe to repeat."""
        for attempt in range(2):
            token = await self._token(fresh=attempt > 0)
            status, body, twice = await self._call(
                "GET",
                _CHECK_PATH,
                headers={
                    "Authorization": f"Bearer {token}",
                    "x-hash": self._x_hash(merchant_txn_id),
                },
                params={"merchantTransactionId": merchant_txn_id},
            )
            if status != 401:
                break
        if status != 200:
            raise EpsUncertain(f"CHECK_HTTP_{status}")
        if body is None:
            raise EpsUncertain("CHECK_UNREADABLE")
        return EpsAnswer(fields=body, contradictory=twice)


def _json_object(raw: bytes) -> tuple[dict[str, Any] | None, bool]:
    """A JSON object by lower-case name; numbers exact. ``None`` when it is not one."""
    twice = False

    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        nonlocal twice
        out: dict[str, Any] = {}
        for name, value in items:
            name = name.lower()
            if name in out and out[name] != value:
                twice = True
            out[name] = value
        return out

    def no_constant(_name: str) -> Any:
        raise ValueError("not a number")

    try:
        body = json.loads(
            raw.decode("utf-8-sig"),
            object_pairs_hook=pairs,
            parse_float=Decimal,
            parse_constant=no_constant,
        )
    except (ValueError, RecursionError):
        return None, False
    return (body, twice) if isinstance(body, dict) else (None, False)


def eps_client(settings: Settings) -> EpsClient:
    """The client for this process's settings. Tests replace this name."""
    return EpsClient(settings)
