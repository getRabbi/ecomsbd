"""Speed run 2 (2026-12-16): ``/v1/app/bootstrap`` and ``/v1/app/batch``.

Each part is the real route called in-process with the caller's headers, so a
part's status and body must equal a direct call's, and nothing outside ``/v1/``
GETs may be reached through it.
"""

from __future__ import annotations

import json

import pytest
from httpx import ASGITransport, AsyncClient

from app.api import deps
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
        # A bad token reaches the parts, which refuse it like a direct call.
        bad = await client.get(
            "/v1/app/bootstrap?app=network", headers={"Authorization": "Bearer nope"}
        )
        assert bad.status_code == 200
        assert {line["status"] for line in _lines(bad)} == {401}
