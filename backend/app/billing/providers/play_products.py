"""Google Play one-time products (credit packs): the two calls the server makes.

``purchases.products.get`` and ``purchases.products.consume`` of the Android Publisher API v3
(reference read on 2026-12-19). Consuming a purchase also acknowledges it, which Google asks
for within three days, or it refunds the buyer; it also lets the same pack be bought again.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Protocol
from urllib.parse import quote, urlencode

from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

__all__ = ["GooglePlayProducts", "GooglePlaySubscriptions", "PlayProductsApi"]

_BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications"
_SCOPE = "https://www.googleapis.com/auth/androidpublisher"
_TIMEOUT_SECONDS = 15
#: The most pages of voided purchases one look reads.
_VOIDED_PAGES = 20
#: Google does not know this purchase: an invalid, foreign or long-expired token.
_UNKNOWN_PURCHASE = frozenset({400, 404, 410})


class PlayProductsApi(Protocol):
    async def get_product(
        self, *, package_name: str, product_id: str, token: str
    ) -> dict[str, Any] | None:
        """The purchase as Google describes it; ``None`` when Google does not know it."""
        ...

    async def consume(self, *, package_name: str, product_id: str, token: str) -> None: ...

    async def list_voided(self, *, package_name: str, since_ms: int) -> list[dict[str, Any]]:
        """Purchases refunded, cancelled or charged back since then (30 days at most)."""
        ...


class GooglePlayProducts:
    def __init__(self, service_account_json: str, *, session: Any = None) -> None:
        self._session = session
        self._credentials: Any = None
        if session is None:
            info = json.loads(service_account_json)
            if info.get("token_uri") != "https://oauth2.googleapis.com/token":
                raise ValueError("not a Google service account")
            self._credentials = service_account.Credentials.from_service_account_info(
                info, scopes=[_SCOPE]
            )

    async def get_product(
        self, *, package_name: str, product_id: str, token: str
    ) -> dict[str, Any] | None:
        url = _url(package_name, product_id, token)
        response = await asyncio.to_thread(self._send, "GET", url)
        if response.status_code in _UNKNOWN_PURCHASE:
            return None
        response.raise_for_status()
        body: dict[str, Any] = response.json()
        return body

    async def consume(self, *, package_name: str, product_id: str, token: str) -> None:
        url = _url(package_name, product_id, token) + ":consume"
        response = await asyncio.to_thread(self._send, "POST", url)
        response.raise_for_status()

    async def list_voided(self, *, package_name: str, since_ms: int) -> list[dict[str, Any]]:
        """``purchases.voidedpurchases.list`` (reference read on 2026-12-22): packs and
        subscriptions (``type=1``), and part refunds of a purchase of several packs."""
        found: list[dict[str, Any]] = []
        query = {
            "startTime": str(since_ms),
            "type": "1",
            "includeQuantityBasedPartialRefund": "true",
            "maxResults": "100",
        }
        base = f"{_BASE}/{quote(package_name, safe='')}/purchases/voidedpurchases"
        for _page in range(_VOIDED_PAGES):
            response = await asyncio.to_thread(self._send, "GET", f"{base}?{urlencode(query)}")
            response.raise_for_status()
            body: dict[str, Any] = response.json()
            found += body.get("voidedPurchases") or []
            after = (body.get("tokenPagination") or {}).get("nextPageToken")
            if not after:
                break
            query["token"] = str(after)
        return found

    def _send(self, method: str, url: str, body: dict[str, Any] | None = None) -> Any:
        # One session a call: requests sessions are not made to be shared by threads.
        session = self._session or AuthorizedSession(self._credentials)
        try:
            if body is None:
                return session.request(method, url, timeout=_TIMEOUT_SECONDS)
            return session.request(method, url, json=body, timeout=_TIMEOUT_SECONDS)
        finally:
            if self._session is None:
                session.close()


class GooglePlaySubscriptions(GooglePlayProducts):
    """The subscription port of :mod:`app.billing.providers.google_play` (plans).

    ``purchases.subscriptionsv2.get`` and ``:revoke``, and ``purchases.subscriptions
    .acknowledge`` (v1: v2 has no acknowledge; it needs the product id, read from the v2
    answer). Same service account and scope as the packs.
    """

    async def get_subscription(self, *, package_name: str, token: str) -> dict[str, Any]:
        response = await asyncio.to_thread(self._send, "GET", _v2_url(package_name, token))
        response.raise_for_status()
        body: dict[str, Any] = response.json()
        return body

    async def acknowledge(self, *, package_name: str, token: str) -> None:
        found = await self.get_subscription(package_name=package_name, token=token)
        items = found.get("lineItems") or [{}]
        product = str(items[0].get("productId") or "")
        package, purchase = (quote(v, safe="") for v in (package_name, token))
        url = (
            f"{_BASE}/{package}/purchases/subscriptions/{quote(product, safe='')}"
            f"/tokens/{purchase}:acknowledge"
        )
        response = await asyncio.to_thread(self._send, "POST", url, {})
        response.raise_for_status()

    async def revoke(self, *, package_name: str, token: str) -> None:
        url = _v2_url(package_name, token) + ":revoke"
        body: dict[str, Any] = {"revocationContext": {"fullRefund": {}}}
        response = await asyncio.to_thread(self._send, "POST", url, body)
        response.raise_for_status()


def _v2_url(package_name: str, token: str) -> str:
    package, purchase = (quote(v, safe="") for v in (package_name, token))
    return f"{_BASE}/{package}/purchases/subscriptionsv2/tokens/{purchase}"


def _url(package_name: str, product_id: str, token: str) -> str:
    package, product, purchase = (quote(v, safe="") for v in (package_name, product_id, token))
    return f"{_BASE}/{package}/purchases/products/{product}/tokens/{purchase}"
