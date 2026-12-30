"""Try the real EPS sandbox, by hand, from the operator's own computer.

    cd backend
    python -m app.billing.providers.eps_smoke config    # which settings are there (names only)
    python -m app.billing.providers.eps_smoke probe     # one attempt nobody pays: shows the page's host
    python -m app.billing.providers.eps_smoke run       # pay one, cancel one, in the browser
    python -m app.billing.providers.eps_smoke recheck   # ask about the same attempts again

It refuses to run with anything but the sandbox address on a local environment, and it never opens
the application's database. It prints field names, types, status words and the last four digits of
our own number. It never prints a credential, a token, a signature, a link or a value EPS sent:
the checkout page is opened in the browser directly and its address is kept nowhere.

``recheck`` never starts anything. The attempts are remembered in ``backend/.eps_smoke.json``
(ignored by git): our number, the amount and the label, nothing else.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import threading
import webbrowser
from datetime import UTC, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from dotenv import dotenv_values

from app.billing.providers import eps
from app.core.config import EPS_SANDBOX_ORIGIN, AppEnv, Settings, get_settings
from app.core.logging import configure_logging

__all__ = ["main", "plain_words", "shape"]

_STATE = Path(__file__).resolve().parents[3] / ".eps_smoke.json"
_PORT = 8799
#: Invented, and only ever sent to the sandbox.
_TEST_BUYER = eps.Buyer(
    name="Test Shop",
    email="test@example.com",
    phone="01700000000",
    address="Test address",
    city="Dhaka",
    state="Dhaka",
    postcode="1000",
)
_NAMES = (
    "EPS_BASE_URL",
    "EPS_USERNAME",
    "EPS_PASSWORD",
    "EPS_HASH_KEY",
    "EPS_MERCHANT_ID",
    "EPS_STORE_ID",
    "EPS_MERCHANT_NAME",
)


def shape(fields: dict[str, Any]) -> list[str]:
    """``name: type`` for every field, never a value. Dates and numbers show only as such."""

    def kind(value: Any) -> str:
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "bool"
        if isinstance(value, (int, float, Decimal)):
            return "number"
        if isinstance(value, dict):
            return "object"
        if isinstance(value, list):
            return "list"
        text = str(value)
        if text == "":
            return "empty text"
        if re.fullmatch(r"[0-9]+(\.[0-9]+)?", text):
            return f"text, digits, {len(text)} long"
        return f"text, {len(text)} long"

    return [f"{name}: {kind(value)}" for name, value in sorted(fields.items())]


def plain_words(text: Any, secrets: tuple[str, ...]) -> str:
    """An error text of EPS without anything that could be a value: only words of letters stay,
    and none that is, or holds, or is part of one of our settings."""
    held = [value.casefold() for value in secrets if value]
    words = []
    for word in str(text)[:2000].split():
        bare = word.strip(".,:;!?()[]{}'\"").casefold()
        safe = re.fullmatch(r"[a-z][a-z'/-]{0,23}", bare) and not any(
            bare in value or value in bare for value in held if len(bare) > 3
        )
        words.append(word if safe else "*")
    return " ".join(words)[:200]


def _refusal(settings: Settings) -> str | None:
    if settings.app_env not in (AppEnv.LOCAL, AppEnv.TEST):
        return f"APP_ENV is {settings.app_env}. This tool runs on a local environment only."
    if settings.eps_base_url and settings.eps_base_url != EPS_SANDBOX_ORIGIN:
        return "EPS_BASE_URL is not the sandbox. This tool never calls the live system."
    if not settings.eps_configured:
        return "EPS is not configured. Run `config` to see which names are missing."
    return None


class _Client(eps.EpsClient):
    """Remembers the page's host, and lets one extra host through when it was named by hand."""

    host: str | None = None
    allow: str | None = None

    async def _call(
        self, method: str, path: str, **kwargs: Any
    ) -> tuple[int, dict[str, Any] | None, bool]:
        """Shows what every answer looks like. Not one value, and an error only in plain words."""
        status, body, twice = await super()._call(method, path, **kwargs)
        print(f"  {path.rsplit('/', 1)[1]}: HTTP {status}{'' if body else ', no JSON object'}")
        fields = body or {}
        for line in shape(fields):
            print(f"    {line}")
        ours = tuple(
            self._value(f"eps_{name}")
            for name in ("username", "password", "hash_key", "merchant_id", "store_id")
        )
        for name in ("errorcode", "errormessage", "message", "title", "detail"):
            if fields.get(name) not in (None, ""):
                print(f"    {name} says: {plain_words(fields[name], ours)}")
        if isinstance(fields.get("errors"), dict):
            print(f"    errors about: {plain_words(' '.join(map(str, fields['errors'])), ours)}")
        try:
            until = datetime.fromisoformat(str(fields.get("expiredate"))).replace(tzinfo=None)
        except ValueError:
            return status, body, twice
        left = until - datetime.now(UTC).replace(tzinfo=None)
        print(f"    expireDate read as UTC is {left.total_seconds() / 60:.0f} minutes away")
        return status, body, twice

    def _page_allowed(self, url: Any) -> bool:
        try:
            self.host = urlsplit(str(url)).netloc.lower() or None
        except ValueError:
            self.host = None
        if self.allow and re.fullmatch(r"[a-z0-9-]+\.eps\.com\.bd", self.allow):
            return eps.valid_checkout_url(url, hosts=frozenset({self.allow}))
        return super()._page_allowed(url)


class _Returns:
    """A page on this computer that EPS sends the browser back to. Notes names, not values."""

    def __init__(self) -> None:
        self.numbers: list[str] = []
        self.seen = threading.Event()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                length = min(int(self.headers.get("content-length") or 0), 65536)
                body = self.rfile.read(length).decode("utf-8", "replace") if length else ""
                parts = urlsplit(self.path)
                query = dict(parse_qsl(parts.query, keep_blank_values=True))
                form = dict(parse_qsl(body, keep_blank_values=True))
                if not parts.path.startswith("/return/"):
                    self.send_error(404)
                    return
                print(f"  back by {self.command} to {parts.path}")
                for where, fields in (("address", query), ("form", form)):
                    for line in shape(fields):
                        print(f"    {where} {line}")
                    for name, value in fields.items():
                        if value in outer.numbers:
                            print(f"    our number is in the {where} field {name}")
                        if name.lower() == "status":
                            word = value if re.fullmatch(r"[A-Za-z _-]{1,32}", value) else "OTHER"
                            print(f"    status word: {word}")
                self.send_response(200)
                self.send_header("content-type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"<p>Noted. You can close this tab and go back to the terminal.")
                outer.seen.set()

            do_GET = do_POST = _answer

            def log_message(self, *_args: Any) -> None:
                """The default prints the whole address."""

        self._server = HTTPServer(("127.0.0.1", _PORT), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()


def _load() -> list[dict[str, Any]]:
    return json.loads(_STATE.read_text("utf-8")) if _STATE.exists() else []


def _urls() -> eps.ReturnUrls:
    base = f"http://localhost:{_PORT}/return"
    return eps.ReturnUrls(f"{base}/success", f"{base}/fail", f"{base}/cancel")


async def _start(client: _Client, label: str, amount: int, args: argparse.Namespace) -> str | None:
    """Starts one attempt and returns its page's address, which is never printed."""
    number = eps.new_merchant_txn_id()
    attempt = {"label": label, "number": number, "amount_paisa": amount}
    # Written first: an attempt whose answer is lost is still asked about, never started again.
    _STATE.write_text(json.dumps([*_load(), attempt]), "utf-8")
    print(f"{label}: attempt ...{number[-4:]}")
    try:
        started = await client.start(
            merchant_txn_id=number,
            customer_order_id=f"EB{number}",
            amount_paisa=amount,
            product_name="ecomsbd test",
            buyer=_TEST_BUYER,
            urls=_urls(),
            transaction_type_id=args.type_id,
        )
    except eps.EpsError as exc:
        print(f"  start: {type(exc).__name__} {exc.code}")
        if exc.code == "CHECKOUT_PAGE_NOT_ALLOWED":
            print(f"  the page's host is {client.host}; it is not in CHECKOUT_HOSTS")
        return None
    print(f"  start: ok, page on {client.host}")
    return started.redirect_url


async def _check(client: _Client, attempt: dict[str, Any]) -> None:
    number = attempt["number"]
    print(f"{attempt['label']}: check of ...{number[-4:]}")
    try:
        answer = await client.check(number)
    except eps.EpsError as exc:
        print(f"  {type(exc).__name__} {exc.code}")
        return
    verdict = eps.judge(
        answer,
        merchant_txn_id=number,
        amount_paisa=attempt["amount_paisa"],
        customer_order_id=f"EB{number}",
        merchant_id=client.merchant_id,
        store_id=client.store_id,
    )
    print(f"  verdict {verdict.kind} {verdict.reason or ''} status word {verdict.status_word}")


async def _run(args: argparse.Namespace, settings: Settings) -> int:
    client = _Client(settings)
    client.allow = args.allow_host
    if args.command == "recheck":
        for attempt in _load():
            await _check(client, attempt)
        return 0
    amount = args.taka * 100
    if args.command == "probe":
        await _start(client, "untouched", amount, args)
        await _check(client, _load()[-1])
        return 0
    returns = _Returns()
    try:
        for label, ask in (("paid", "PAY this one"), ("cancelled", "CANCEL this one")):
            page = await _start(client, label, amount, args)
            if page is None:
                return 1
            returns.numbers.append(_load()[-1]["number"])
            returns.seen.clear()
            print(f"  opened in your browser: {ask}. Waiting up to {args.wait} minutes.")
            webbrowser.open(page)
            if not await asyncio.to_thread(returns.seen.wait, args.wait * 60):
                print("  nothing came back")
            await _check(client, _load()[-1])
    finally:
        returns.close()
    print("Run `recheck` in a few minutes for the final words.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.billing.providers.eps_smoke")
    parser.add_argument("command", choices=("config", "probe", "run", "recheck"))
    parser.add_argument("--taka", type=int, default=10, help="whole taka of each test payment")
    parser.add_argument("--wait", type=int, default=10, help="minutes to wait for the browser")
    parser.add_argument("--type-id", type=int, default=eps.WEB_TRANSACTION)
    parser.add_argument("--allow-host", help="a checkout host this run may open, once checked")
    args = parser.parse_args(argv)
    configure_logging(level="WARNING", json_output=False)
    if args.command == "config":
        # Read without the settings, which refuse to load while a name is missing.
        there = {**dotenv_values(".env"), **os.environ}
        for name in _NAMES:
            print(f"{name}: {'set' if (there.get(name) or '').strip() else 'missing'}")
        return 0
    settings = get_settings()
    refused = _refusal(settings)
    if refused:
        print(refused, file=sys.stderr)
        return 2
    if not 1 <= args.taka <= 1000:
        print("--taka must be 1 to 1000", file=sys.stderr)
        return 2
    return asyncio.run(_run(args, settings))


if __name__ == "__main__":
    raise SystemExit(main())
