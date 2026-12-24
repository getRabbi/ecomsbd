"""Speed run 2 (2026-12-16): ``/v1/app/bootstrap`` and ``/v1/app/batch``.

Each part is the real route called in-process with the caller's headers, so a
part's status and body must equal a direct call's, and nothing outside ``/v1/``
GETs may be reached through it.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from httpx import ASGITransport, AsyncClient

from app.api import deps
from app.api.v1 import app_bootstrap
from app.api.v1.app_bootstrap import MAX_PARTS, bootstrap_parts
from app.main import create_app
from tests.test_supabase_auth import supabase  # noqa: F401

SHOP = {
    "name": "Bootstrap shop",
    "business_category": "OTHER",
    "pickup_contact_name": "Seller",
    "pickup_phone": "01712345678",
    "pickup_address": "Dhaka",
    "pickup_district": "Dhaka",
    "pickup_area": "Dhanmondi",
}


async def _client(settings) -> AsyncClient:
    app = create_app(settings)
    app.dependency_overrides[deps.get_app_settings] = lambda: settings
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver")


def _lines(response) -> list[dict]:
    assert response.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def test_bootstrap_parts_per_app() -> None:
    keys = [key for key, _path in bootstrap_parts("network")]
    assert keys == ["me", "entitlements", "network_access", "unread_count", "founding"]
    studio = dict(bootstrap_parts("studio"))
    assert "founding" not in studio
    assert studio["unread_count"] == "/v1/notifications/unread-count?app=studio"


async def test_bootstrap_parts_equal_direct_calls(settings, supabase):  # noqa: F811
    _verifier, token = supabase
    headers = {"Authorization": f"Bearer {token()}"}
    async with await _client(settings) as client:
        shop = await client.post("/v1/tenants", headers=headers, json=SHOP)
        assert shop.status_code == 201, shop.text
        response = await client.get("/v1/app/bootstrap?app=workstation", headers=headers)
        assert response.status_code == 200
        parts = {line["key"]: line for line in _lines(response)}
        assert set(parts) == {"me", "entitlements", "network_access", "unread_count"}
        for key, path in bootstrap_parts("workstation"):
            direct = await client.get(path, headers=headers)
            assert parts[key]["status"] == direct.status_code, key
            if key == "me":
                # Same identity; only the request-scoped fields may differ.
                assert parts[key]["body"]["tenant_id"] == direct.json()["tenant_id"]
                assert parts[key]["body"]["permissions"] == direct.json()["permissions"]
            else:
                assert parts[key]["body"] == direct.json(), key


async def test_batch_streams_each_part_with_its_own_status(settings, supabase):  # noqa: F811
    _verifier, token = supabase
    headers = {"Authorization": f"Bearer {token()}"}
    async with await _client(settings) as client:
        assert (await client.post("/v1/tenants", headers=headers, json=SHOP)).status_code == 201
        response = await client.post(
            "/v1/app/batch",
            headers=headers,
            json={
                "requests": [
                    "/v1/notifications/unread-count?app=network",
                    "/v1/no-such-route",
                    "/v1/billing/entitlements",
                ]
            },
        )
        assert response.status_code == 200
        by_index = {line["i"]: line for line in _lines(response)}
        assert by_index[0]["status"] == 200 and by_index[0]["body"] == {"unread": 0}
        assert by_index[1]["status"] == 404
        assert by_index[2]["status"] == 200 and "plan" in by_index[2]["body"]


@pytest.mark.parametrize(
    "path",
    [
        "https://evil.example/v1/me",
        "//evil.example/v1/me",
        "/health/ready",
        "/v1/app/bootstrap",
        "/v1/app/batch",
        "/v1/../health/ready",
        "/v1/" + "x" * 600,
    ],
)
async def test_batch_refuses_anything_but_v1_gets(settings, supabase, path):  # noqa: F811
    _verifier, token = supabase
    headers = {"Authorization": f"Bearer {token()}"}
    async with await _client(settings) as client:
        response = await client.post("/v1/app/batch", headers=headers, json={"requests": [path]})
    assert response.status_code == 422


async def test_batch_limits_and_needs_a_session(settings, supabase):  # noqa: F811
    _verifier, token = supabase
    headers = {"Authorization": f"Bearer {token()}"}
    async with await _client(settings) as client:
        too_many = {"requests": ["/v1/me"] * (MAX_PARTS + 1)}
        assert (
            await client.post("/v1/app/batch", headers=headers, json=too_many)
        ).status_code == 422
        anonymous = await client.post("/v1/app/batch", json={"requests": ["/v1/me"]})
        assert anonymous.status_code == 401
        assert (await client.get("/v1/app/bootstrap")).status_code == 401
        # A bad token: the parts refuse it like a direct call, so the call is a 401.
        bad = await client.get(
            "/v1/app/bootstrap?app=network", headers={"Authorization": "Bearer nope"}
        )
        assert bad.status_code == 401


async def test_one_callers_parts_run_in_order_a_few_at_a_time(  # type: ignore[no-untyped-def]
    settings, monkeypatch
):
    """Home sends its first screen and the cards below it together: the first screen's
    reads all start before any other, and somebody else's page does not wait for them."""
    began: list[str] = []
    running = most = 0
    go = asyncio.Event()

    async def slow(request, path, query):  # type: ignore[no-untyped-def]
        nonlocal running, most
        began.append(path)
        running += 1
        most = max(most, running)
        await go.wait()
        running -= 1
        return 200, {}

    monkeypatch.setattr(app_bootstrap, "_call", slow)

    async def ask(client, who, names):  # type: ignore[no-untyped-def]
        call = client.post(
            "/v1/app/batch",
            headers={"Authorization": f"Bearer {who}"},
            json={"requests": [f"/v1/{name}" for name in names]},
        )
        task = asyncio.create_task(call)
        for _ in range(200):
            await asyncio.sleep(0)
        return task

    async with await _client(settings) as client:
        top = await ask(client, "a", ["t1", "t2", "t3"])
        below = await ask(client, "a", ["b1", "b2", "b3", "b4"])
        assert began == ["/v1/t1", "/v1/t2", "/v1/t3", "/v1/b1"]
        other = await ask(client, "b", ["o1"])
        assert began[-1] == "/v1/o1"
        go.set()
        answers = await asyncio.gather(top, below, other)
    assert [len(_lines(r)) for r in answers] == [3, 4, 1]
    assert began[5:] == ["/v1/b2", "/v1/b3", "/v1/b4"]
    assert most == app_bootstrap.PARTS_AT_ONCE + 1


async def test_a_page_that_is_left_stops_no_read_halfway(settings, monkeypatch):  # type: ignore[no-untyped-def]
    """Reload or a closed tab: a read stopped in the middle of a statement loses its
    database connection, and the next page then waits for new ones."""
    began: list[str] = []
    ended: list[str] = []
    go = asyncio.Event()
    left = asyncio.Event()

    async def read(request, path, query):  # type: ignore[no-untyped-def]
        began.append(path)
        if path != "/v1/p0":
            await go.wait()
        ended.append(path)
        return 200, {}

    monkeypatch.setattr(app_bootstrap, "_call", read)
    body = json.dumps({"requests": [f"/v1/p{i}" for i in range(8)]}).encode()
    messages = [{"type": "http.request", "body": body, "more_body": False}]

    async def receive():  # type: ignore[no-untyped-def]
        if messages:
            return messages.pop()
        await left.wait()
        return {"type": "http.disconnect"}

    async def send(message):  # type: ignore[no-untyped-def]
        if message.get("body"):
            left.set()  # the first line has arrived: the person goes

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/app/batch",
        "raw_path": b"/v1/app/batch",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"testserver"),
            (b"authorization", b"Bearer a"),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
        ],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
    }
    await asyncio.wait_for(create_app(settings)(scope, receive, send), timeout=20)
    running = list(began)
    assert ended == ["/v1/p0"]
    assert 1 < len(running) < 8
    go.set()
    for _ in range(200):
        await asyncio.sleep(0)
    assert sorted(ended) == sorted(running)  # what had begun came to its end
    assert began == running  # what had not begun never does
    assert not app_bootstrap._finishing
