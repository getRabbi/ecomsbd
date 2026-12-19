"""Google Play one-time products (credit packs): the two calls the server makes.

``purchases.products.get`` and ``purchases.products.consume`` of the Android Publisher API v3
(reference read on 2026-12-19). Consuming a purchase also acknowledges it, which Google asks
for within three days, or it refunds the buyer; it also lets the same pack be bought again.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Protocol
from urllib.parse import quote

from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

__all__ = ["GooglePlayProducts", "PlayProductsApi"]

_BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications"
_SCOPE = "https://www.googleapis.com/auth/androidpublisher"
_TIMEOUT_SECONDS = 15
#: Google does not know this purchase: an invalid, foreign or long-expired token.
_UNKNOWN_PURCHASE = frozenset({400, 404, 410})


class PlayProductsApi(Protocol):
    async def get_product(
        self, *, package_name: str, product_id: str, token: str
    ) -> dict[str, Any] | None:
        """The purchase as Google describes it; ``None`` when Google does not know it."""
        ...

    async def consume(self, *, package_name: str, product_id: str, token: str) -> None: ...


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

    def _send(self, method: str, url: str) -> Any:
        # One session a call: requests sessions are not made to be shared by threads.
        session = self._session or AuthorizedSession(self._credentials)
        try:
            return session.request(method, url, timeout=_TIMEOUT_SECONDS)
        finally:
            if self._session is None:
                session.close()


def _url(package_name: str, product_id: str, token: str) -> str:
    package, product, purchase = (quote(v, safe="") for v in (package_name, product_id, token))
    return f"{_BASE}/{package}/purchases/products/{product}/tokens/{purchase}"
