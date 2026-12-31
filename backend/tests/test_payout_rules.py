"""Creator Studio final, S1: when a creator may withdraw.

The least at once, once every N days (counted in Dhaka days from the request), a wait after a
changed payout method, the number kept on each withdrawal, and the one state the screen shows.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.market.jobs  # noqa: F401  (handlers)
from app.auth.identities import AuthIdentity
from app.common.feature_flags import FeatureFlag, FlagKey
from app.common.outbox import OutboxTopic
from app.creators.models import CreatorProfile
from app.creators.receive import open_destination, read_receive_method
from app.db.session import system_session
from app.market.notify import _money_available
from app.market_ledger import escrow as escrow_module
from app.market_ledger.models import MarketRailOperation
from app.market_ledger.withdraw_again import market_withdraw_again
from app.market_ledger.withdrawals import next_open, rules_of
from app.notifications.transport import MockEmailTransport
from app.payment_rails.port import RailEvent, RailStatus
from app.pricing.schema import PriceBody, changes
from app.tenants.models import NetworkStatus, Tenant
from tests.conftest import _global_flag_on
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _deal
from tests.test_market_money import (
    _books,
    _creator_money,
    _ids,
    _money_titles,
    _patch,
    _payouts,
    _run_handlers,
)
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)
from tests.test_pricing import body, clean_book  # noqa: F401  (fixture)

#: Thursday 31 December 2026, 12:45 in Dhaka.
ASKED = datetime(2026, 12, 31, 6, 45, tzinfo=UTC)
#: Thursday 7 January 2027, 00:00 in Dhaka.
OPENS = datetime(2027, 1, 6, 18, 0, tzinfo=UTC)
NAGAD = {"kind": "NAGAD", "number": "01700000098"}
BKASH = {"kind": "BKASH", "number": "01800000041"}


@pytest.fixture
async def rail(settings: Any, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Any]:
    """The fake rail with the real rules: 1,000 taka, 7 days, 24 hours."""
    from app.payment_rails.fake import FakeRail, reset_fake_rail
    from app.payment_rails.registry import set_rail_override

    state = reset_fake_rail()
    previous = set_rail_override(FakeRail())
    _patch(
        monkeypatch,
        settings,
        market_min_payout_paisa=100_000,
        market_payout_cooldown_days=7,
        market_payout_method_wait_hours=24,
        market_settlement_mode="ESCROW",
        market_min_wallet_to_publish_paisa=0,
    )
    try:
        async for _ in _global_flag_on(settings, str(FlagKey.MARKET_ESCROW_ENABLED)):
            yield state
    finally:
        set_rail_override(previous)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], None]:
    def at(moment: datetime) -> None:
        monkeypatch.setattr(escrow_module, "utc_now", lambda: moment)

    return at


class Creator:
    """One creator with money, as their own screen sees it."""

    def __init__(self, client: AsyncClient, settings: Any, deal: dict[str, Any]) -> None:
        self.client, self.settings = client, settings
        self.id = _ids(deal)[1]
        self.deal = deal
        self.header = auth_header(deal["creator"])

    async def withdraw(self, key: str, amount: int | None = None) -> Any:
        payload: dict[str, Any] = {"request_key": key}
        if amount is not None:
            payload["amount_paisa"] = amount
        return await self.client.post(
            "/v1/market/payout-requests", json=payload, headers=self.header
        )

    async def balance(self) -> dict[str, Any]:
        answer = await self.client.get("/v1/market/money/summary", headers=self.header)
        return answer.json()["balance"]

    async def method(self, payload: dict[str, Any]) -> dict[str, Any]:
        answer = await self.client.put(
            "/v1/market/creator/receive-method", json=payload, headers=self.header
        )
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def money(self, paisa: int) -> None:
        await _creator_money(self.client, self.settings, self.deal, paisa)

    async def asked_at(self, moment: datetime) -> None:
        """Moves every withdrawal so far to ``moment``."""
        async with system_session("test: an older withdrawal") as sdb:
            await sdb.execute(
                sa.update(MarketRailOperation)
                .where(MarketRailOperation.tenant_id == self.id)
                .values(created_at=moment)
            )

    async def changed_at(self, moment: datetime) -> None:
        async with system_session("test: an older change") as sdb:
            await sdb.execute(
                sa.update(CreatorProfile)
                .where(CreatorProfile.tenant_id == self.id)
                .values(receive_method_changed_at=moment)
            )

    async def rail_says(self, status: RailStatus, reason: str | None = None) -> None:
        (row,) = [r for r in await _payouts(self.id) if r.status == "PROCESSING"]
        assert row.provider_ref is not None
        async with system_session("test: the rail's answer") as sdb:
            assert await escrow_module.EscrowService(sdb, self.settings).apply_rail_event(
                RailEvent(provider_ref=row.provider_ref, status=status, failure_reason=reason)
            )


@pytest.fixture
async def creator(client: AsyncClient, settings: Any, market_flags, clean_book, rail) -> Creator:  # noqa: F811
    return Creator(client, settings, await _deal(client))


async def _owner_mail(creator: uuid.UUID) -> str:
    """Gives the creator's owner an e-mail sign-in."""
    from app.network.service import owner_user

    address = f"{uuid.uuid4().hex[:10]}@example.com"
    async with system_session("test: the owner's e-mail") as sdb:
        owner = await owner_user(sdb, creator)
        assert owner is not None
        sdb.add(
            AuthIdentity(
                user_id=owner,
                provider="PASSWORD",
                provider_subject=address,
                normalized_email=address,
                email_verified=True,
            )
        )
    return address


# ======================================================================= pure


def test_the_days_are_counted_in_dhaka_from_the_request() -> None:
    assert next_open(ASKED, 7) == OPENS
    # 23:59 and 00:00 in Dhaka are two days.
    assert next_open(datetime(2026, 12, 31, 17, 59, tzinfo=UTC), 7) == OPENS
    assert next_open(datetime(2026, 12, 31, 18, 0, tzinfo=UTC), 7) == OPENS + timedelta(days=1)
    assert next_open(None, 7) is None and next_open(ASKED, 0) is None


def book(**over: Any) -> PriceBody:
    return PriceBody.model_validate(body(**over))


def test_the_price_book_wins_over_the_settings_and_old_versions_still_load(settings) -> None:
    plain = book()
    assert not {"payout_min_paisa", "payout_cooldown_days"} & set(plain.dump())
    assert PriceBody.model_validate(plain.dump()) == plain
    rules = rules_of(plain, settings)
    assert (rules.min_paisa, rules.cooldown_days) == (
        settings.market_min_payout_paisa,
        settings.market_payout_cooldown_days,
    )
    own = book(payout_min_paisa=150_000, payout_cooldown_days=3)
    assert own.dump()["payout_min_paisa"] == 150_000
    assert PriceBody.model_validate(own.dump()) == own
    rules = rules_of(own, settings)
    assert (rules.min_paisa, rules.cooldown_days) == (150_000, 3)
    # Zero days is a rule of its own, not "absent".
    assert rules_of(book(payout_cooldown_days=0), settings).cooldown_days == 0
    later = book(payout_min_paisa=200_000, payout_cooldown_days=1)
    worse = {c.key: c.worse for c in changes(own, later)}
    assert worse == {"payout_min_paisa": True, "payout_cooldown_days": False}


# ================================================================== the rules


async def test_one_taka_short_is_refused_and_the_minimum_is_taken(creator: Creator) -> None:
    await creator.money(99_999)
    assert (await creator.balance())["state"] == "BELOW_MIN"
    short = await creator.withdraw("min-0001")
    assert short.status_code == 422 and short.json()["code"] == "MARKET_PAYOUT_BELOW_MINIMUM"
    assert short.json()["details"] == {"min_payout_paisa": 100_000}
    await creator.money(100_001)
    view = await creator.balance()
    assert (view["state"], view["min_payout_paisa"], view["cooldown_days"]) == ("READY", 100_000, 7)
    under = await creator.withdraw("min-0002", 99_999)
    assert under.json()["code"] == "MARKET_PAYOUT_BELOW_MINIMUM"
    # Any amount from the minimum up, not only everything.
    sent = await creator.withdraw("min-0003", 100_000)
    assert sent.status_code == 201 and sent.json()["amount_paisa"] == 100_000, sent.text
    assert sent.json()["destination"].startswith("Nagad ")
    assert sent.json()["trx_ref"]
    view = await creator.balance()
    assert (view["available_paisa"], view["paid_total_paisa"]) == (100_000, 100_000)
    assert view["last_payout_at"] and view["state"] == "COOLDOWN"
    await _books(creator.settings, creator.id)


async def test_day_six_at_2359_is_refused_and_day_seven_at_midnight_is_taken(
    creator: Creator, clock
) -> None:
    await creator.money(300_000)
    first = await creator.withdraw("week-0001", 100_000)
    assert first.status_code == 201, first.text
    await creator.asked_at(ASKED)

    clock(OPENS - timedelta(minutes=1))
    early = await creator.withdraw("week-0002", 100_000)
    assert early.status_code == 409 and early.json()["code"] == "MARKET_PAYOUT_COOLDOWN"
    assert datetime.fromisoformat(early.json()["details"]["next_payout_at"]) == OPENS
    view = await creator.balance()
    assert view["state"] == "COOLDOWN" and datetime.fromisoformat(view["next_payout_at"]) == OPENS
    # The answer got lost: the same key gives the same withdrawal, inside the wait too.
    again = await creator.withdraw("week-0001", 100_000)
    assert again.status_code == 201 and again.json()["id"] == first.json()["id"]
    assert len(await _payouts(creator.id)) == 1

    clock(OPENS)
    assert (await creator.balance())["state"] == "READY"
    late = await creator.withdraw("week-0003", 100_000)
    assert late.status_code == 201, late.text
    assert (await _books(creator.settings, creator.id))["available"] == 100_000


async def test_a_failed_withdrawal_gives_all_back_and_does_not_start_the_wait(
    creator: Creator, rail
) -> None:
    await creator.money(200_000)
    before = await _books(creator.settings, creator.id)
    rail.asynchronous = True
    asked = await creator.withdraw("fail-0001")
    assert asked.json()["status"] == "PROCESSING", asked.text
    view = await creator.balance()
    assert view["state"] == "IN_PROGRESS" and view["available_paisa"] == 0
    assert view["current"]["net_paisa"] == 200_000 and view["current"]["destination"]

    await creator.rail_says(RailStatus.FAILED, "ACCOUNT_CLOSED")
    assert await _books(creator.settings, creator.id) == before
    view = await creator.balance()
    assert view["state"] == "FAILED" and view["available_paisa"] == 200_000
    assert view["next_payout_at"] is None and view["paid_total_paisa"] == 0
    rail.asynchronous = False
    at_once = await creator.withdraw("fail-0002")
    assert at_once.status_code == 201 and at_once.json()["status"] == "SUCCEEDED", at_once.text
    after = await _books(creator.settings, creator.id)
    assert (after["available"], after["pending"]) == (0, 0)


async def test_two_requests_at_the_same_moment_make_one_withdrawal(creator: Creator) -> None:
    if creator.settings.database_url.startswith("sqlite"):
        pytest.skip("SQLite has no row locks: CI runs this on PostgreSQL")
    await creator.money(400_000)
    answers = await asyncio.gather(
        creator.withdraw("both-0001", 100_000), creator.withdraw("both-0002", 100_000)
    )
    assert sorted(a.status_code for a in answers) == [201, 409], [a.text for a in answers]
    (refused,) = [a.json()["code"] for a in answers if a.status_code == 409]
    assert refused == "MARKET_PAYOUT_COOLDOWN"
    assert len(await _payouts(creator.id)) == 1
    assert (await _books(creator.settings, creator.id))["available"] == 300_000


async def test_a_changed_number_waits_a_day_and_the_first_does_not(
    creator: Creator, monkeypatch: pytest.MonkeyPatch
) -> None:
    mail = MockEmailTransport()
    monkeypatch.setattr("app.api.deps._email_transport", mail)
    address = await _owner_mail(creator.id)
    # ``money`` saves the first method: no wait, no notice.
    await creator.money(300_000)
    assert (await creator.balance())["state"] == "READY"
    # The same method again changes nothing.
    assert (await creator.method(NAGAD))["changed_at"] is None

    changed = await creator.method(BKASH)
    assert changed["changed_at"] and changed["kind"] == "BKASH"
    view = await creator.balance()
    assert view["state"] == "METHOD_WAIT" and view["method_ready_at"]
    refused = await creator.withdraw("wait-0001")
    assert refused.status_code == 409 and refused.json()["code"] == "MARKET_PAYOUT_METHOD_WAIT"
    ready = datetime.fromisoformat(refused.json()["details"]["ready_at"])
    assert timedelta(hours=23) < ready - datetime.now(UTC) <= timedelta(hours=24)

    await _run_handlers(OutboxTopic.MARKET_STATEMENT_CHANGED, creator.id)
    assert await _money_titles(creator.id, "RECEIVE_METHOD_CHANGED") == [
        "Your payout method was changed"
    ]
    (message,) = mail.sent
    assert message.to_address == address and "01800000041" not in message.text_body
    assert changed["masked"] in message.text_body

    await creator.changed_at(datetime.now(UTC) - timedelta(hours=24, seconds=1))
    sent = await creator.withdraw("wait-0001")
    assert sent.status_code == 201, sent.text


async def test_a_change_while_the_money_is_on_its_way_keeps_the_old_number(
    creator: Creator, rail
) -> None:
    await creator.money(100_000)
    rail.asynchronous = True
    asked = (await creator.withdraw("keep-0001")).json()
    await creator.method(BKASH)
    (row,) = await _payouts(creator.id)
    assert row.destination_enc is not None and "01700000098" not in row.destination_enc
    assert open_destination(creator.settings, creator.id, row.destination_enc) == NAGAD
    assert row.destination_masked == asked["destination"] and "Nagad" in asked["destination"]
    await creator.rail_says(RailStatus.SUCCEEDED)
    listed = await creator.client.get("/v1/market/rail-operations", headers=creator.header)
    shown = next(item for item in listed.json()["items"] if item["id"] == asked["id"])
    assert shown["destination"] == asked["destination"] and shown["trx_ref"] == row.provider_ref
    assert (await _books(creator.settings, creator.id))["pending"] == 0


async def test_an_account_without_the_blue_tick_cannot_withdraw(creator: Creator) -> None:
    await creator.money(200_000)
    async with system_session("test: no longer verified") as sdb:
        await sdb.execute(
            sa.update(Tenant)
            .where(Tenant.id == creator.id)
            .values(network_status=str(NetworkStatus.DECLINED))
        )
    assert (await creator.balance())["state"] == "NOT_VERIFIED"
    refused = await creator.withdraw("tick-0001")
    assert refused.status_code == 409 and refused.json()["code"] == "MARKET_KYC_REQUIRED"
    assert refused.json()["details"] == {"reason": "not_verified"}
    assert await _payouts(creator.id) == []


async def test_nothing_is_ready_without_a_payout_method(creator: Creator) -> None:
    assert (await creator.balance())["state"] == "NO_METHOD"
    refused = await creator.withdraw(f"none-{uuid.uuid4().hex[:8]}")
    assert refused.json()["code"] == "MARKET_RECEIVE_METHOD_REQUIRED"


async def test_me_says_when_a_creator_has_a_balance_here(creator: Creator) -> None:
    """The Studio's top bar asks for a balance only then; a shop never does."""
    shop = auth_header(creator.deal["shop"])
    assert (await creator.client.get("/v1/me", headers=creator.header)).json()["market_escrow"]
    assert not (await creator.client.get("/v1/me", headers=shop)).json()["market_escrow"]
    async with system_session("test: shops pay straight") as sdb:
        await sdb.execute(
            sa.delete(FeatureFlag).where(FeatureFlag.key == str(FlagKey.MARKET_ESCROW_ENABLED))
        )
    assert not (await creator.client.get("/v1/me", headers=creator.header)).json()["market_escrow"]


async def test_the_name_on_the_account_is_kept_and_is_no_new_number(creator: Creator) -> None:
    async def saved() -> dict[str, str] | None:
        async with system_session("test: the saved method") as sdb:
            return await read_receive_method(sdb, creator.settings, creator.id)

    await creator.money(200_000)
    assert await saved() == NAGAD
    named = await creator.method({**NAGAD, "account_name": "  Sample   Creator "})
    assert named["changed_at"] is None and named["masked"].startswith("Nagad")
    assert await saved() == {**NAGAD, "account_name": "Sample Creator"}
    # An older phone app saves the same number without a name: the name stays.
    await creator.method(NAGAD)
    assert await saved() == {**NAGAD, "account_name": "Sample Creator"}
    assert (await creator.balance())["state"] == "READY"
    # Another number is another place, whoever's name is on it.
    moved = await creator.method({**BKASH, "account_name": "Sample Creator"})
    assert moved["changed_at"] and (await creator.balance())["state"] == "METHOD_WAIT"


# ==================================================================== notices


async def test_you_can_withdraw_again_goes_out_once_and_only_with_enough(
    creator: Creator, clock
) -> None:
    await creator.money(150_000)
    assert (await creator.withdraw("again-001", 100_000)).status_code == 201
    await creator.asked_at(ASKED)

    async def told() -> list[str]:
        return await _money_titles(creator.id, "WITHDRAW_AGAIN")

    clock(OPENS - timedelta(minutes=1))
    await market_withdraw_again({}, now=OPENS - timedelta(minutes=1))
    assert await told() == []  # the days are not over
    clock(OPENS)
    await market_withdraw_again({}, now=OPENS)
    assert await told() == []  # 500 taka is under the minimum
    await creator.money(100_000)
    await market_withdraw_again({}, now=OPENS + timedelta(hours=4))
    await market_withdraw_again({}, now=OPENS + timedelta(hours=8))
    assert await told() == ["You can withdraw again"]


async def test_no_such_notice_while_shops_pay_straight(settings: Any) -> None:
    assert await market_withdraw_again({}) == {"skipped": "no_balances"}


async def test_money_available_is_said_once_a_day_with_the_whole_balance(creator: Creator) -> None:
    await creator.money(120_000)
    for _ in range(2):
        async with system_session("test: money reached the balance") as sdb:
            await _money_available(sdb, creator.id)
    titles = await _money_titles(creator.id, "MONEY_AVAILABLE")
    assert len(titles) == 1 and "1,200" in titles[0], titles
    # Where ecomsbd pays, an order's own "released" says nothing of money that can be taken.
    assert await _money_titles(creator.id, "RELEASABLE") == []


async def test_a_creator_switches_single_notices_off(creator: Creator) -> None:
    from types import SimpleNamespace

    from app.notifications.delivery import NotificationPreference

    path = "/v1/account/notification-preferences"
    first = (await creator.client.get(path, headers=creator.header)).json()
    assert first["muted_topics"] == [] and "WITHDRAW_AGAIN" in first["topics"]

    async def change(**body: Any) -> dict[str, Any]:
        answer = await creator.client.patch(path, json=body, headers=creator.header)
        assert answer.status_code == 200, answer.text
        return answer.json()

    off = await change(muted_topics=["WITHDRAWAL", "NOT_A_TOPIC"])
    assert off["muted_topics"] == ["WITHDRAWAL"] and off["muted_kinds"] == []
    # An installed phone app knows kinds only and sends its whole list back.
    kept = await change(muted_kinds=["MARKET_MESSAGE"])
    assert kept["muted_topics"] == ["WITHDRAWAL"] and kept["muted_kinds"] == ["MARKET_MESSAGE"]

    row = NotificationPreference(
        push_enabled=True, muted_kinds=["TOPIC:WITHDRAWAL"], muted_categories=[]
    )

    def blocked(event: str) -> str | None:
        return row.push_block(
            SimpleNamespace(
                kind="MARKET_DEAL_UPDATE", category="MARKET", payload={"params": {"event": event}}
            )  # type: ignore[arg-type]
        )

    assert blocked("PAYOUT_FAILED") == "WITHDRAWAL is muted"
    assert blocked("WITHDRAW_AGAIN") is None and blocked("RECEIVE_METHOD_CHANGED") is None
