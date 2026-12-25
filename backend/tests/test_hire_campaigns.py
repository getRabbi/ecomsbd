"""V6 WP-H2.1: campaign briefs, templates, lifecycle, moderation (spec §2.5, §2.10.5)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient

from app.common.feature_flags import FlagKey
from app.hire_campaigns.brief import Brief, problems, templates
from app.hire_campaigns.models import HIRE_CAMPAIGN_TABLES
from app.hires.access import require_hiring
from app.realtime.topics import TABLE_TOPICS
from tests.conftest_commerce import create_product
from tests.hire_support import (  # noqa: F401  (fixtures)
    hire_fakes_fixture,
    set_flags,
    unprotected_on_fixture,
)
from tests.test_admin import BOOTSTRAP_TOKEN, admin_client  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_market_supply import _creator, _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")
NOW = datetime.now(UTC)
DHAKA = ZoneInfo("Asia/Dhaka")


def brief(**changes: Any) -> dict[str, Any]:
    """A publishable bidding brief; ``changes`` replace top-level keys."""

    def day(n: int) -> str:
        return (datetime.now(UTC) + timedelta(days=n)).isoformat()

    return {
        "title": "Eid panjabi review videos",
        "category": "mens-fashion",
        "objective": "AWARENESS",
        "items": [{"format": "DEDICATED_VIDEO", "platforms": ["youtube"]}],
        "pricing_mode": "BIDDING",
        "pricing_models": ["FLAT", "CPM"],
        "budget_paisa": 5_000_000,
        "per_creator_max_paisa": 1_000_000,
        "key_messages": ["Soft cotton, true to size"],
        "timeline": {
            "apply_until": day(7),
            "draft_due": day(14),
            "publish_from": day(15),
            "publish_until": day(25),
        },
        **changes,
    }


FIXED = {
    "pricing_mode": "FIXED",
    "pricing_models": ["FLAT"],
    "fixed_terms": {"model": "FLAT", "price_paisa": 300_000},
}


def _reasons(**changes: Any) -> set[tuple[str, str]]:
    parsed = Brief.model_validate(brief(**changes))
    return {(p["field"], p["reason"]) for p in problems(parsed, now=datetime.now(UTC))}


def test_a_complete_brief_has_no_problems() -> None:
    assert _reasons() == set()
    assert _reasons(**FIXED) == set()


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"items": [{"format": "NOPE", "platforms": []}]}, ("items.0.format", "unknown")),
        (
            {"items": [{"format": "DEDICATED_VIDEO", "platforms": ["whatsapp"]}]},
            ("items.0.platforms", "not_for_format"),
        ),
        (
            {"items": [{"format": "DEDICATED_VIDEO", "platforms": []}]},
            ("items.0.platforms", "not_for_format"),
        ),
        ({"pricing_models": ["CPC"]}, ("items.0.format", "no_allowed_pricing")),
        ({"per_creator_max_paisa": 9_000_000}, ("per_creator_max_paisa", "above_budget")),
        ({**FIXED, "fixed_terms": None}, ("fixed_terms", "required")),
        ({**FIXED, "pricing_models": ["CPM"]}, ("fixed_terms", "model_not_listed")),
        (
            {**FIXED, "fixed_terms": {"model": "FLAT", "price_paisa": 1_000_001}},
            ("fixed_terms", "above_per_creator_max"),
        ),
        ({**FIXED, "settle_days": 14}, ("fixed_terms", "settle_days_differ")),
        ({"fixed_terms": FIXED["fixed_terms"]}, ("fixed_terms", "not_with_bidding")),
    ],
)
def test_brief_problems(changes: dict[str, Any], expected: tuple[str, str]) -> None:
    assert expected in _reasons(**changes)


def test_templates_use_real_formats_and_carry_no_price() -> None:
    assert len(templates()) >= 4
    for template in templates():
        assert template["name_bn"] and template["key_messages_bn"]
        assert "paisa" not in json.dumps(template)


def test_campaign_tables_are_mapped_for_realtime() -> None:
    assert set(HIRE_CAMPAIGN_TABLES) <= set(TABLE_TOPICS)


async def _post(client: AsyncClient, shop: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    response = await client.post("/v1/hire/campaigns", json=body, headers=auth_header(shop))
    assert response.status_code == 201, response.text
    made: dict[str, Any] = response.json()
    return made


async def test_draft_publish_extend_close(client: AsyncClient) -> None:
    shop = await _seller(client)
    headers = auth_header(shop)
    product = await create_product(client, shop, name="Panjabi", price_paisa=100_000)
    item = {"format": "DEDICATED_VIDEO", "platforms": ["youtube"], "product_id": product["id"]}
    made = await _post(client, shop, brief(items=[item]))
    path = f"/v1/hire/campaigns/{made['id']}"
    assert made["state"] == "DRAFT" and made["items"][0]["product_id"] == product["id"]
    edited = await client.put(path, json=brief(title="Better title here"), headers=headers)
    assert edited.json()["title"] == "Better title here"

    live = await client.post(f"{path}/publish", headers=headers)
    assert live.status_code == 200 and live.json()["state"] == "OPEN", live.text
    # Creators price what they read: the published brief is fixed.
    late = await client.put(path, json=brief(), headers=headers)
    assert late.status_code == 409 and late.json()["code"] == "HIRE_INVALID_STATE"
    for days, status in ((3, 422), (10, 200), (20, 422)):
        until = (datetime.now(UTC) + timedelta(days=days)).isoformat()
        moved = await client.patch(path, json={"apply_until": until}, headers=headers)
        assert moved.status_code == status, (days, moved.text)

    creator = await _creator(client)
    seen = await client.get(f"/v1/opportunities/{made['id']}", headers=auth_header(creator))
    assert seen.status_code == 200 and seen.json()["accepting"] is True
    assert "budget_paisa" not in seen.json()["brief"]  # the seller's total stays theirs
    assert str(shop["tenant_id"]) not in seen.text

    assert (await client.post(f"{path}/close", headers=headers)).json()["state"] == "CLOSED"
    gone = await client.get(f"/v1/opportunities/{made['id']}", headers=auth_header(creator))
    assert gone.status_code == 404
    assert (await client.post(f"{path}/cancel", headers=headers)).status_code == 409


@pytest.mark.usefixtures("unprotected_on")
async def test_a_paid_job_waits_until_the_shop_can_hire_for_it(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It went live although no creator could take it: the shop is new and has no
    protected payment."""
    monkeypatch.setattr("app.hire_campaigns.service.require_hiring", require_hiring)
    shop = await _seller(client)
    headers = auth_header(shop)
    for changes in ({}, FIXED, {"pricing_models": ["FLAT", "CPA"]}):
        made = await _post(client, shop, brief(**changes))
        path = f"/v1/hire/campaigns/{made['id']}"
        refused = await client.post(f"{path}/publish", headers=headers)
        assert refused.status_code == 409, refused.text
        body = refused.json()
        assert body["details"]["reason"] == "seller_new"
        day = datetime.fromisoformat(body["details"]["hire_from"]).astimezone(DHAKA)
        assert f"after {day.day} {day:%B %Y}" in body["message_en"]
        assert "৩০ দিন" in body["message_bn"] and "ড্রাফট" in body["message_bn"]
        assert (await client.get(path, headers=headers)).json()["state"] == "DRAFT"

    # Commission costs the shop nothing up front.
    link = [{"format": "PINNED_LINK", "platforms": ["youtube"]}]
    made = await _post(client, shop, brief(pricing_models=["CPA"], items=link))
    live = await client.post(f"/v1/hire/campaigns/{made['id']}/publish", headers=headers)
    assert live.status_code == 200 and live.json()["state"] == "OPEN", live.text

    await set_flags([str(FlagKey.HIRE_DIRECT_UNPROTECTED_ENABLED)], enabled=False)
    made = await _post(client, shop, brief())
    refused = await client.post(f"/v1/hire/campaigns/{made['id']}/publish", headers=headers)
    assert refused.json()["details"] == {"reason": "direct_off", "hire_from": None}


async def test_isolation_visibility_and_other_shops_products(client: AsyncClient) -> None:
    shop, other = await _seller(client), await _seller(client)
    theirs = await create_product(client, other, name="Not mine", price_paisa=1_000)
    item = {"format": "DEDICATED_VIDEO", "platforms": ["youtube"], "product_id": theirs["id"]}
    stolen = await client.post(
        "/v1/hire/campaigns", json=brief(items=[item]), headers=auth_header(shop)
    )
    assert stolen.status_code == 422
    private = await _post(client, shop, brief(visibility="INVITE_ONLY"))
    path = f"/v1/hire/campaigns/{private['id']}"
    await client.post(f"{path}/publish", headers=auth_header(shop))
    assert (await client.get(path, headers=auth_header(other))).status_code == 404
    assert (await client.post(f"{path}/cancel", headers=auth_header(other))).status_code == 404
    creator = await _creator(client)
    hidden = await client.get(f"/v1/opportunities/{private['id']}", headers=auth_header(creator))
    assert hidden.status_code == 404
    refused = await client.get("/v1/hire/campaigns", headers=auth_header(creator))
    assert refused.status_code in (403, 404)


async def test_a_shop_may_run_several_campaigns(client: AsyncClient) -> None:
    shop = await _seller(client)
    headers = auth_header(shop)
    for _ in range(2):
        made = await _post(client, shop, brief())
        live = await client.post(f"/v1/hire/campaigns/{made['id']}/publish", headers=headers)
        assert live.status_code == 200, live.text


async def test_an_unready_brief_is_refused_with_every_problem(client: AsyncClient) -> None:
    shop = await _seller(client)
    made = await _post(client, shop, brief(pricing_models=["CPC"], per_creator_max_paisa=9_000_000))
    refused = await client.post(
        f"/v1/hire/campaigns/{made['id']}/publish", headers=auth_header(shop)
    )
    assert refused.status_code == 422
    fields = {p["field"] for p in refused.json()["details"]["problems"]}
    assert fields == {"items.0.format", "per_creator_max_paisa"}


@pytest.mark.usefixtures("admin_client")
async def test_moderation_holds_a_brief_until_support_decides(client: AsyncClient) -> None:
    from app.market.taxonomy import get_taxonomy

    shop = await _seller(client)
    headers = auth_header(shop)
    bad = next(c.slug for c in get_taxonomy().categories if c.prohibited)
    states = []
    for approve in (False, True):
        made = await _post(client, shop, brief(category=bad))
        path = f"/v1/hire/campaigns/{made['id']}"
        held = await client.post(f"{path}/publish", headers=headers)
        assert held.json()["state"] == "PENDING_REVIEW"
        assert "category:" not in held.text  # the rule stays internal
        creator = await _creator(client)
        hidden = await client.get(f"/v1/opportunities/{made['id']}", headers=auth_header(creator))
        assert hidden.status_code == 404
        verb = "approve" if approve else "reject"
        decided = await client.post(
            f"/v1/admin/hire-campaigns/{made['id']}/{verb}",
            json={"reason": "checked by hand"},
            headers={"X-Admin-Token": BOOTSTRAP_TOKEN},
        )
        assert decided.status_code == 200, decided.text
        states.append(decided.json()["state"])
        if not approve:
            mine = (await client.get(path, headers=headers)).json()
            assert mine["rejected_reason"] == "checked by hand"
            again = await client.put(path, json=brief(), headers=headers)
            assert again.json()["state"] == "DRAFT"  # fix it and publish again
    assert states == ["REJECTED", "OPEN"]


async def test_the_sms_campaigns_api_is_untouched_and_flags_refuse(client: AsyncClient) -> None:
    """``/v1/campaigns`` belongs to V3.3 messaging and is used by shipped clients."""
    shop = await _seller(client)
    headers = auth_header(shop)
    assert (await client.get("/v1/campaigns/catalog", headers=headers)).status_code != 404
    made = await _post(client, shop, brief())
    await set_flags(["hire_campaigns_enabled"], enabled=False)
    off = await client.get("/v1/hire/campaigns", headers=headers)
    assert off.status_code == 403 and off.json()["code"] == "HIRE_DISABLED"
    # The kill switch never traps a seller in a running brief.
    ended = await client.post(f"/v1/hire/campaigns/{made['id']}/cancel", headers=headers)
    assert ended.json()["state"] == "CANCELLED"
