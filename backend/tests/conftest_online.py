"""Shared by the online-payment suites: a pretend EPS, a web session, and small readers.

Nothing here can reach the real EPS: the client runs on ``httpx.MockTransport``, its host list is
an invented one, and every credential is invented.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

from app.billing import online_payments
from app.billing.online_models import OnlinePayment
from app.billing.providers import eps
from app.core.clock import utc_now
from app.core.config import EPS_SANDBOX_ORIGIN
from app.pricing.seed import V2_BODY
from tests.conftest_billing import meter, packs_run
from tests.conftest_commerce import signed_in_shop
from tests.test_admin import BOOTSTRAP_TOKEN
from tests.test_auth_flow import auth_header
from tests.test_eps_client import HOST, PAGE, SECRETS, FakeEps, paid_answer
from tests.test_manual_payments import _env

WEB = "https://web.invented.test"
START = "/v1/billing/online/start"
HISTORY = "/v1/billing/online"
STAFF = "/v1/admin/online-payments"
PACK = next(pack for pack in V2_BODY["packs"] if pack["code"] == "SMS_200")
BUYER = {
    "name": "Karim Test",
    "email": "karim@example.com",
    "phone": "01700000001",
    "address": "House 1, Road 2",
    "city": "Dhaka",
    "state": "Dhaka",
    "postcode": "1207",
}


class Eps(FakeEps):
    """Answers per payment number. A number nobody paid is ``Pending``, as an unknown word."""

    def __init__(self) -> None:
        super().__init__()
        self.answers: dict[str, Any] = {}
        self.down = False
        self.on = {"check": self._check, "start": self._start}
        self.started: list[dict[str, Any]] = []

    def _start(self, request: httpx.Request) -> httpx.Response:
        self.started.append(json.loads(request.content))
        if isinstance(self.start, Exception):
            raise self.start
        answer = dict(self.start)
        if answer.get("TransactionId"):
            answer["TransactionId"] = str(uuid.uuid4())
        return httpx.Response(self.status["start"], json=answer)

    def _check(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectTimeout("invented outage")
        number = request.url.params["merchantTransactionId"]
        answer = self.answers.get(number) or {
            "MerchantTransactionId": number,
            "Status": "Pending",
            "TotalAmount": "0.00",
        }
        return httpx.Response(200, json=answer)

    def pays(self, number: str, paisa: int, **more: Any) -> None:
        answer = {
            "MerchantTransactionId": number,
            "TotalAmount": f"{paisa // 100}.{paisa % 100:02d}",
            "EpsTransactionId": f"EPS{number[:12]}",
        }
        self.answers[number] = paid_answer(**{**answer, **more})

    def asked(self, number: str) -> int:
        return sum(
            request.url.params.get("merchantTransactionId") == number for request in self.calls
        )


class Clock:
    """The time the online payments run on. Everything else keeps the real one."""

    def __init__(self) -> None:
        self.now = utc_now()

    def __call__(self) -> datetime:
        return self.now

    def forward(self, **by: float) -> None:
        self.now += timedelta(**by)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(online_payments, "utc_now", clock)
    return clock


@pytest_asyncio.fixture
async def pay_env(settings: Any, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Any]:
    """EPS configured and switched on, no manual receiving number, SMS and calls metered."""
    from app.common.feature_flags import FlagKey
    from app.core.config import reset_settings_cache
    from tests.conftest import _global_flag_on

    monkeypatch.setitem(eps.CHECKOUT_HOSTS, EPS_SANDBOX_ORIGIN, frozenset({HOST}))
    live = _env(
        monkeypatch,
        EPS_BASE_URL=EPS_SANDBOX_ORIGIN,
        EPS_MERCHANT_NAME="Invented Traders",
        **{name.upper(): value for name, value in SECRETS.items()},
        PUBLIC_BASE_URL="https://api.invented.test",
        PUBLIC_WEB_URL=WEB,
        CORS_ALLOW_ORIGINS=WEB,
        ADMIN_API_TOKENS=json.dumps([BOOTSTRAP_TOKEN]),
    )
    eps.clear_token_cache()
    try:
        async for _ in _global_flag_on(settings, str(FlagKey.EPS_PAYMENTS_ENABLED)):
            meter(monkeypatch)
            packs_run(monkeypatch)
            yield live
    finally:
        eps.clear_token_cache()
        monkeypatch.undo()
        reset_settings_cache()


@pytest_asyncio.fixture
async def market_on(settings: Any) -> AsyncIterator[None]:
    from app.common.feature_flags import FlagKey
    from tests.conftest import _global_flag_on

    async for _ in _global_flag_on(settings, str(FlagKey.MARKET_ENABLED)):
        yield


@pytest_asyncio.fixture
async def manual_on(settings: Any) -> AsyncIterator[None]:
    from app.common.feature_flags import FlagKey
    from tests.conftest import _global_flag_on

    async for _ in _global_flag_on(settings, str(FlagKey.MANUAL_PAYMENTS_ENABLED)):
        yield


@pytest.fixture
def eps_server(pay_env: Any, monkeypatch: pytest.MonkeyPatch) -> Eps:
    server = Eps()
    monkeypatch.setattr(
        online_payments,
        "eps_client",
        lambda settings: eps.EpsClient(settings, transport=httpx.MockTransport(server)),
    )
    return server


async def web_shop(client: AsyncClient, phone: str, **kwargs: Any) -> dict[str, Any]:
    """A shop whose owner is signed in with a browser: a session without a device."""
    shop = await signed_in_shop(client, phone, **kwargs)
    await as_browser(shop)
    return shop


async def as_browser(session: dict[str, Any]) -> None:
    from app.auth.models import AuthSession
    from app.db.session import system_session

    async with system_session("test: a browser session") as db:
        await db.execute(
            sa.update(AuthSession)
            .where(AuthSession.id == uuid.UUID(session["session_id"]))
            .values(device_id=None)
        )


def web(session: dict[str, Any], **more: str) -> dict[str, str]:
    return {**auth_header(session), "Origin": WEB, "X-Distribution-Channel": "WEB", **more}


def key() -> str:
    return uuid.uuid4().hex


def order(**changes: Any) -> dict[str, Any]:
    body = {
        "pack_code": PACK["code"],
        "expected_total_paisa": PACK["price_paisa"],
        "request_key": key(),
        "buyer": BUYER,
        "consent": True,
    }
    body.update(changes)
    return {name: value for name, value in body.items() if value is not None}


async def start(client: AsyncClient, shop: dict[str, Any], **changes: Any) -> dict[str, Any]:
    response = await client.post(START, json=order(**changes), headers=web(shop))
    assert response.status_code == 201, response.text
    return response.json()


async def rows(model: Any, *where: Any) -> list[Any]:
    from app.db.session import system_session

    async with system_session("test: read rows") as db:
        return list((await db.scalars(sa.select(model).where(*where))).all())


async def payment(number: str) -> OnlinePayment:
    found = await rows(OnlinePayment, OnlinePayment.merchant_txn_id == number)
    assert len(found) == 1
    return found[0]


async def change(number: str, **values: Any) -> None:
    from app.db.session import system_session

    async with system_session("test: set a payment up") as db:
        await db.execute(
            sa.update(OnlinePayment).where(OnlinePayment.merchant_txn_id == number).values(**values)
        )


__all__ = [
    "BUYER",
    "HISTORY",
    "PACK",
    "PAGE",
    "STAFF",
    "START",
    "WEB",
    "Clock",
    "Eps",
    "as_browser",
    "change",
    "clock",
    "eps_server",
    "key",
    "manual_on",
    "market_on",
    "order",
    "pay_env",
    "payment",
    "rows",
    "start",
    "web",
    "web_shop",
]
