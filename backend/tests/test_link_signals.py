"""Fees program D4: keyed network and device hashes on sign-in and money actions."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

from app.auth import link_signals
from app.auth.link_signals import MONEY_ACTIONS, money_action, network_of, record, signal_hash
from app.auth.models import LinkSignal
from app.core.clock import utc_now
from app.core.config import get_settings
from app.core.context import RequestContext, use_context
from app.main import create_app
from app.users.models import User
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _deal
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)

PEPPER = "p" * 40


@pytest.fixture
def pepper(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(get_settings(), "link_signal_pepper", SecretStr(PEPPER))
    return PEPPER


async def _rows(db: Any, user_id: uuid.UUID) -> list[LinkSignal]:
    db.expire_all()
    query = sa.select(LinkSignal).where(LinkSignal.user_id == user_id)
    return list((await db.execute(query)).scalars())


def test_a_network_is_the_slash_24_or_the_subscriber_range() -> None:
    assert network_of("103.4.145.9") == network_of("103.4.145.200") == "103.4.145.0/24"
    assert network_of("103.4.146.9") != network_of("103.4.145.9")
    assert network_of("::ffff:103.4.145.9") == "103.4.145.0/24"
    assert network_of("2001:db8:1:2ff::1") == network_of("2001:db8:1:200::9")
    assert network_of("testclient") is network_of(None) is None


def test_the_hash_changes_with_the_year_the_kind_and_the_pepper() -> None:
    same = signal_hash(PEPPER, 2026, "NETWORK", "103.4.145.0/24")
    assert same == signal_hash(PEPPER, 2026, "NETWORK", "103.4.145.0/24")
    assert "103.4" not in same and len(same) == 64
    others = {
        signal_hash(PEPPER, 2027, "NETWORK", "103.4.145.0/24"),
        signal_hash(PEPPER, 2026, "DEVICE", "103.4.145.0/24"),
        signal_hash("q" * 40, 2026, "NETWORK", "103.4.145.0/24"),
    }
    assert len(others | {same}) == 4


def test_every_money_action_is_a_real_route(settings: Any) -> None:
    paths = create_app(settings).openapi()["paths"]
    real = {
        (method.upper(), re.sub(r"\{[^}]+\}", "{id}", path))
        for path, operations in paths.items()
        for method in operations
    }
    assert set(MONEY_ACTIONS) <= real, set(MONEY_ACTIONS) - real
    deal = uuid.uuid4()
    assert money_action("POST", f"/v1/hires/{deal}/fund") == "HIRE_FUND"
    assert money_action("POST", "/v1/hires") == "HIRE_OFFER"
    assert money_action("GET", "/v1/hires") is None
    assert money_action("POST", f"/v1/hires/{deal}/decline") is None
    assert money_action("POST", f"/v1/hires/{deal}/x/fund") is None
    assert all(len(name) <= 24 for name in MONEY_ACTIONS.values())


async def test_sign_in_and_a_money_action_are_recorded_as_hashes(
    client: AsyncClient,
    db: Any,
    pepper: str,
    market_flags: Any,  # noqa: F811
) -> None:
    client.headers.update({"x-forwarded-for": "103.4.145.9", "x-install-id": "install-0001"})
    deal = await _deal(client)
    auth = auth_header(deal["creator"])
    user_id = uuid.UUID((await client.get("/v1/me", headers=auth)).json()["user_id"])

    def written(network: str) -> set[tuple[str, str]]:
        now = utc_now()
        return {
            (kind, signal_hash(pepper, year, kind, value))
            for year in {now.year, (now - timedelta(days=30)).year}
            for kind, value in (("NETWORK", network), ("DEVICE", "install-0001"))
        }

    rows = await _rows(db, user_id)
    assert {(row.kind, row.value_hash) for row in rows} == written("103.4.145.0/24")

    # A read leaves nothing, nor does a refused money action.
    client.headers["x-forwarded-for"] = "103.4.200.7"
    await client.get("/v1/me", headers=auth)
    refused = await client.put(
        "/v1/market/creator/receive-method", json={"kind": "NOPE"}, headers=auth
    )
    assert refused.status_code == 422
    assert len(await _rows(db, user_id)) == len(rows)

    done = await client.put(
        "/v1/market/creator/receive-method",
        json={"kind": "BKASH", "number": "01700000099"},
        headers=auth,
    )
    assert done.status_code == 200, done.text
    after = await _rows(db, user_id)
    assert {(row.kind, row.value_hash) for row in after} == (
        written("103.4.145.0/24") | written("103.4.200.0/24")
    )
    touched = {row.value_hash for row in after if row.last_action == "RECEIVE_METHOD"}
    assert touched == {value for _, value in written("103.4.200.0/24")}


async def test_seen_again_updates_one_row_and_no_pepper_records_nothing(
    db: Any, pepper: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = User(phone_enc="x", phone_search_hmac=uuid.uuid4().hex, phone_last4="0000")
    db.add(user)
    await db.flush()
    user_id = user.id
    at = datetime(2026, 6, 1, tzinfo=UTC)
    here = {"client_ip": "103.4.145.9", "install_id": "install-0001"}
    with use_context(**here):
        assert await record(db, user_id, "SIGN_IN", now=at) == 2
        assert await record(db, user_id, "HIRE_FUND", now=at + timedelta(days=2)) == 2
    rows = await _rows(db, user_id)
    assert len(rows) == 2
    assert {(r.last_action, r.first_seen_at, r.last_seen_at) for r in rows} == {
        ("HIRE_FUND", at, at + timedelta(days=2))
    }
    # January still writes last year's hash, so December and January can match.
    with use_context(**here):
        assert await record(db, user_id, "SIGN_IN", now=datetime(2027, 1, 10, tzinfo=UTC)) == 4
        assert await record(db, user_id, "SIGN_IN", now=datetime(2027, 2, 10, tzinfo=UTC)) == 2
        monkeypatch.setattr(get_settings(), "link_signal_pepper", None)
        assert await record(db, user_id, "SIGN_IN") == 0
    with use_context(client_ip=None, install_id=None):
        assert await record(db, user_id, "SIGN_IN") == 0


async def test_the_prune_keeps_ninety_days(db: Any, pepper: str) -> None:
    users = [
        User(phone_enc="x", phone_search_hmac=uuid.uuid4().hex, phone_last4="0000")
        for _ in range(2)
    ]
    db.add_all(users)
    await db.flush()
    with use_context(client_ip="103.4.145.9"):
        await record(db, users[0].id, "SIGN_IN", now=utc_now() - timedelta(days=91))
        await record(db, users[1].id, "SIGN_IN", now=utc_now() - timedelta(days=89))
    ids = [user.id for user in users]
    await db.commit()
    assert await link_signals.link_signals_prune() >= 1
    assert await _rows(db, ids[0]) == []
    assert await _rows(db, ids[1])


def test_only_a_plausible_installation_id_is_used_and_never_logged() -> None:
    assert link_signals.clean_install_id(" install-0001 ") == "install-0001"
    for bad in (None, "", "short", "x" * 129, "has space 1", "ok-value-1\nx"):
        assert link_signals.clean_install_id(bad) is None
    context = RequestContext(trace_id="t", install_id="install-0001")
    assert "install" not in str(context.log_fields())
