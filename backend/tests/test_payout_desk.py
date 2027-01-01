"""Creator Studio final, S3: withdrawals that a person sends (``PAYMENT_RAIL=manual``).

Who may see a number and who may send, one TrxID for one withdrawal, all of it back when it
could not be sent, the pause, the audit rows, and books that still balance.
"""

from __future__ import annotations

import csv
import io
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.market.jobs  # noqa: F401  (handlers)
from app.admin.alerts import alert_staff
from app.admin.models import PlatformAdminRole
from app.common.audit import AuditAction, AuditLog
from app.common.feature_flags import FlagKey
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import business_date, utc_now
from app.core.config import Settings
from app.core.errors import ErrorCode
from app.creators.models import CreatorProfile
from app.creators.receive import same_name
from app.db.session import system_session
from app.market_ledger.escrow import EscrowService
from app.market_ledger.models import MarketPayoutDeskEntry, MarketRailOperation
from app.market_ledger.payout_desk import market_payout_watch
from app.payment_rails.manual import ManualRail
from app.payment_rails.registry import rail_for, set_rail_override
from tests.conftest import _global_flag_on
from tests.test_admin_people import (  # noqa: F401  (fixtures)
    BOSS,
    HELPER,
    KEY_HEADER,
    door,
    login,
    nobody_yet,
    person,
)
from tests.test_config import production_settings
from tests.test_market_attribution import _deal
from tests.test_market_money import _books, _money_titles, _patch, _payouts, _run_handlers
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)
from tests.test_payout_rules import NAGAD, Creator, _owner_mail
from tests.test_pricing import clean_book  # noqa: F401  (fixture)

DESK = "/v1/admin/withdrawals"
OPS = "ops@example.com"


@pytest.fixture
async def rail(door, settings: Any, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:  # noqa: F811
    previous = set_rail_override(ManualRail())
    _patch(
        monkeypatch,
        settings,
        market_min_payout_paisa=100_000,
        market_payout_cooldown_days=0,
        market_payout_method_wait_hours=0,
        market_settlement_mode="ESCROW",
        market_min_wallet_to_publish_paisa=0,
        payment_rail="manual",
    )
    async with system_session("test: an empty desk") as db:
        await db.execute(sa.delete(MarketPayoutDeskEntry))
    try:
        async for _ in _global_flag_on(settings, str(FlagKey.MARKET_ESCROW_ENABLED)):
            yield
    finally:
        set_rail_override(previous)
        async with system_session("test: an empty desk") as db:
            await db.execute(sa.delete(MarketPayoutDeskEntry))


@pytest.fixture
async def creator(client: AsyncClient, settings: Any, market_flags, clean_book, rail) -> Creator:  # noqa: F811
    await person(BOSS, PlatformAdminRole.SUPERADMIN)
    return Creator(client, settings, await _deal(client))


async def asked(creator: Creator, amount: int = 120_000, key: str = "desk-0001") -> str:
    await creator.money(amount)
    answer = await creator.withdraw(key)
    assert answer.status_code == 201, answer.text
    assert answer.json()["status"] == "PROCESSING" and answer.json()["trx_ref"] is None
    return str(answer.json()["id"])


async def post(creator: Creator, path: str, body: Any = None, who: str = BOSS) -> Any:
    return await creator.client.post(f"{DESK}{path}", json=body or {}, headers=login(who))


async def own_row(creator: Creator, done: bool = False) -> dict[str, Any]:
    rows = (
        await creator.client.get(DESK, params={"done": done, "limit": 200}, headers=login(BOSS))
    ).json()
    (row,) = [r for r in rows if r["tenant_id"] == str(creator.id)]
    return row


async def notes(operation: str) -> list[AuditLog]:
    async with system_session("test: the audit rows") as db:
        return list(
            await db.scalars(
                sa.select(AuditLog)
                .where(AuditLog.entity_id == operation)
                .order_by(AuditLog.created_at, AuditLog.id)
            )
        )


def trx() -> str:
    return uuid.uuid4().hex[:10].upper()


# ======================================================================= pure


def test_production_refuses_the_manual_rail_without_the_lawyers_answer() -> None:
    with pytest.raises(ValueError, match="MARKET_PAYOUT_LEGAL_OK"):
        production_settings(payment_rail="manual")
    allowed = production_settings(payment_rail="manual", market_payout_legal_ok=True)
    assert isinstance(rail_for(allowed), ManualRail)
    assert rail_for(production_settings()) is None
    # Nothing but the exact words opens it, and a local machine needs no lawyer.
    assert Settings(app_env="test", payment_rail="manual").manual_payouts_allowed


def test_two_names_of_one_person() -> None:
    assert same_name("Test  Rima", "test rima") and same_name("Md. Test", "MD Test")
    assert not same_name("Test Rima", "Test Sita")
    assert not same_name("", "") and not same_name(None, "Test")


# =================================================================== the desk


async def test_sent_with_its_trxid_is_paid_once_and_the_books_balance(creator: Creator) -> None:
    operation = await asked(creator)
    row = await own_row(creator)
    assert row["id"] == operation and row["send_paisa"] == row["amount_paisa"] - row["fee_paisa"]
    assert (row["method"], row["sent_before"], row["name_check"]) == ("NAGAD", 0, "NOT_SAVED")
    assert NAGAD["number"] not in str(row)

    shown = await post(creator, f"/{operation}/number")
    assert shown.json()["number"] == NAGAD["number"]
    assert shown.headers["cache-control"] == "no-store"

    reference = trx()
    sent = {"reference": f" {reference.lower()} ", "sent_paisa": row["send_paisa"]}
    wrong = await post(creator, f"/{operation}/sent", {**sent, "sent_paisa": row["send_paisa"] - 1})
    assert wrong.status_code == 422
    assert wrong.json()["details"]["code"] == "NOT_THE_EXACT_AMOUNT"
    pasted = await post(creator, f"/{operation}/sent", {**sent, "reference": NAGAD["number"]})
    assert pasted.status_code == 422 and pasted.json()["details"]["code"] == "REFERENCE"

    first = await post(creator, f"/{operation}/sent", sent)
    assert first.status_code == 200, first.text
    assert (first.json()["status"], first.json()["changed"]) == ("SUCCEEDED", True)
    again = await post(creator, f"/{operation}/sent", sent)
    assert again.status_code == 200 and again.json()["changed"] is False
    other = await post(creator, f"/{operation}/sent", {**sent, "reference": trx()})
    assert other.status_code == 409 and other.json()["details"]["code"] == "ALREADY_DONE"
    late = await post(creator, f"/{operation}/send-back", {"reason": "Too late for this"})
    assert late.status_code == 409
    closed = await post(creator, f"/{operation}/number")
    assert closed.status_code == 409

    books = await _books(creator.settings, creator.id)
    assert (books["available"], books["pending"]) == (0, 0)
    (paid,) = await _payouts(creator.id)
    assert (paid.provider_ref, paid.status) == (reference, "SUCCEEDED")
    assert (await creator.balance())["paid_total_paisa"] == 120_000

    rows = await notes(operation)
    assert [r.action for r in rows] == [
        str(AuditAction.ADMIN_PAYOUT_NUMBER_SHOWN),
        str(AuditAction.ADMIN_PAYOUT_SENT),
    ]
    assert rows[1].reason == reference and rows[1].context["admin"].startswith("SUPERADMIN")
    assert NAGAD["number"] not in str([r.context for r in rows])

    # The recon compares the ledger with what staff wrote down.
    async with system_session("test: the recon") as db:
        lines = await ManualRail().statement(business_date())
        assert [(li.provider_ref, li.amount_paisa) for li in lines if li.provider_ref == reference]
        run = await EscrowService(db, creator.settings).recon(business_date())
        assert not [m for m in run.mismatches if m["provider_ref"] == reference]
        await db.rollback()


async def test_one_trxid_belongs_to_one_withdrawal(creator: Creator) -> None:
    first = await asked(creator)
    reference = trx()
    body = {"reference": reference, "sent_paisa": (await own_row(creator))["send_paisa"]}
    assert (await post(creator, f"/{first}/sent", body)).status_code == 200
    second = await asked(creator, 150_000, "desk-0002")
    body["sent_paisa"] = (await own_row(creator))["send_paisa"]
    used = await post(creator, f"/{second}/sent", body)
    assert used.status_code == 409 and used.json()["details"]["code"] == "REFERENCE_USED"
    assert (await own_row(creator))["sent_before"] == 1
    # The database says it too, whoever writes.
    with pytest.raises(sa.exc.IntegrityError):
        async with system_session("test: the same TrxID behind the desk") as db:
            await db.execute(
                sa.update(MarketRailOperation)
                .where(MarketRailOperation.id == uuid.UUID(second))
                .values(provider_ref=reference)
            )


async def test_sent_back_returns_all_of_it_with_the_reason(creator: Creator) -> None:
    operation = await asked(creator)
    assert (await _books(creator.settings, creator.id))["available"] == 0
    reason = "The number {who} is not a Nagad account"
    back = await post(creator, f"/{operation}/send-back", {"reason": reason})
    assert back.status_code == 200 and back.json()["status"] == "FAILED", back.text
    again = await post(creator, f"/{operation}/send-back", {"reason": reason})
    assert again.json()["changed"] is False
    books = await _books(creator.settings, creator.id)
    assert (books["available"], books["pending"]) == (120_000, 0)
    view = await creator.balance()
    assert view["state"] == "FAILED" and view["current"]["note"] == reason
    await _run_handlers(OutboxTopic.MARKET_STATEMENT_CHANGED, creator.id)
    assert await _money_titles(creator.id, "PAYOUT_FAILED")
    # Nothing was sent, so nothing keeps them from asking again.
    assert (await creator.withdraw("desk-0009")).status_code == 201


async def test_pause_stops_new_ones_and_leaves_the_running(creator: Creator) -> None:
    running = await asked(creator)
    stop = {"paused": True, "reason": "The account is being checked"}
    assert (await post(creator, "/pause", stop)).json() == {"paused": True, "changed": True}
    assert (await post(creator, "/pause", stop)).json()["changed"] is False
    await creator.money(200_000)
    assert (await creator.balance())["paused"] is True
    refused = await creator.withdraw("desk-0002")
    assert refused.status_code == 503, refused.text
    assert refused.json()["code"] == ErrorCode.MARKET_RAIL_UNAVAILABLE
    assert refused.json()["details"] == {"reason": "paused"}
    # The same request again is the same answer, not a refusal.
    repeat = await creator.withdraw("desk-0001", 120_000)
    assert repeat.json()["id"] == running
    send = (await own_row(creator))["send_paisa"]
    done = await post(creator, f"/{running}/sent", {"reference": trx(), "sent_paisa": send})
    assert done.json()["status"] == "SUCCEEDED"
    await post(creator, "/pause", {"paused": False, "reason": "All is well again"})
    assert (await creator.withdraw("desk-0003")).status_code == 201


async def test_no_rail_shows_as_paused(creator: Creator, monkeypatch: pytest.MonkeyPatch) -> None:
    """Escrow on before a rail is set up: the money is seen, the button stays shut."""
    await creator.money(200_000)
    assert (await creator.balance())["paused"] is False
    previous = set_rail_override(None)
    _patch(monkeypatch, creator.settings, payment_rail="none")
    try:
        view = await creator.balance()
        assert view["paused"] is True and view["available_paisa"] == 200_000
        refused = await creator.withdraw("desk-0001")
        assert refused.status_code == 503
        assert refused.json()["code"] == ErrorCode.MARKET_RAIL_UNAVAILABLE
    finally:
        set_rail_override(previous)


async def test_who_may_look_and_who_may_send(creator: Creator) -> None:
    operation = await asked(creator)
    send = (await own_row(creator))["send_paisa"]
    await person(HELPER, PlatformAdminRole.SUPPORT)
    await person(OPS, PlatformAdminRole.OPS)
    acts: list[tuple[str, Any]] = [
        (f"/{operation}/number", None),
        (f"/{operation}/sent", {"reference": trx(), "sent_paisa": send}),
        (f"/{operation}/send-back", {"reason": "No reason at all"}),
        ("/pause", {"paused": True, "reason": "Because I can"}),
        ("/balance", {"amount_paisa": 1}),
        ("/export", None),
    ]
    for path, body in acts:
        for who in (HELPER, OPS):
            assert (await post(creator, path, body, who)).status_code == 403, (path, who)
        no_one = await creator.client.post(f"{DESK}{path}", json=body or {})
        assert no_one.status_code == 401, path
        assert (
            await creator.client.post(f"{DESK}{path}", json=body or {}, headers=creator.header)
        ).status_code == 401, path
    # A shared key opens the panel, but names nobody.
    for path, body in (*acts[:3], acts[5]):
        answer = await creator.client.post(f"{DESK}{path}", json=body or {}, headers=KEY_HEADER)
        assert answer.status_code == 403, path
        assert answer.json()["details"]["code"] == "WHO_IS_SENDING"
    assert not await notes(operation)


async def test_nobody_sends_their_own_withdrawal(creator: Creator) -> None:
    operation = await asked(creator)
    mine = await _owner_mail(creator.id)
    await person(mine, PlatformAdminRole.SUPERADMIN)
    send = (await own_row(creator))["send_paisa"]
    for path, body in (
        ("number", None),
        ("sent", {"reference": trx(), "sent_paisa": send}),
        ("send-back", {"reason": "It is mine anyway"}),
    ):
        answer = await post(creator, f"/{operation}/{path}", body, mine)
        assert answer.status_code == 403, path
        assert answer.json()["details"]["code"] == "OWN_WITHDRAWAL"


async def test_the_list_for_the_bank_is_safe_to_open_and_logged(creator: Creator) -> None:
    await creator.money(120_050)
    await creator.method(
        {
            "kind": "BANK",
            "bank_name": "Test Bank",
            "account_name": "=Test Rima",
            "account_number": "1234567890",
            "branch": "Dhaka",
        }
    )
    asked_for = await creator.withdraw("desk-0001")
    assert asked_for.status_code == 201, asked_for.text
    row = await own_row(creator)
    assert (row["method"], row["name_check"]) == ("BANK", "DIFFERENT")
    assert row["method_changed_at"] and "1234567890" not in str(row)
    async with system_session("test: the profile has the account's name") as db:
        await db.execute(
            sa.update(CreatorProfile)
            .where(CreatorProfile.tenant_id == creator.id)
            .values(display_name="=TEST rima")
        )
    row = await own_row(creator)
    assert row["name_check"] == "MATCH"
    file = await post(creator, "/export")
    assert file.headers["content-type"].startswith("text/csv")
    assert file.headers["cache-control"] == "no-store"
    lines = list(csv.DictReader(io.StringIO(file.content.decode("utf-8-sig"))))
    (line,) = [li for li in lines if li["request"] == row["id"]]
    assert line["number"].lstrip("'\t") == "1234567890" and line["bank"] == "Test Bank"
    assert not line["account_name"].startswith("=")
    assert line["send_bdt"] == f"{row['send_paisa'] / 100:.2f}"
    async with system_session("test: the export is logged") as db:
        assert await db.scalar(
            sa.select(sa.func.count()).where(
                AuditLog.action == str(AuditAction.ADMIN_PAYOUT_LIST_EXPORTED)
            )
        )


async def test_the_sums_and_the_own_account(creator: Creator) -> None:
    async def summary() -> dict[str, Any]:
        return (await creator.client.get(f"{DESK}/summary", headers=login(BOSS))).json()

    before = await summary()
    assert before["open"] is True and before["paused"] is False and before["partner"] is None
    assert before["can_send"] is True
    # The panel offers its buttons only to a person who may send. A shared key looks.
    looks = await creator.client.get(f"{DESK}/summary", headers=KEY_HEADER)
    assert looks.status_code == 200 and looks.json()["can_send"] is False
    await asked(creator)
    after = await summary()
    assert after["waiting"] == before["waiting"] + 1 and after["oldest_at"]
    assert after["owed_paisa"] == before["owed_paisa"] + 120_000
    row = await own_row(creator)
    assert after["to_send_paisa"] == before["to_send_paisa"] + row["send_paisa"]
    await post(creator, "/balance", {"amount_paisa": after["owed_paisa"] - 1})
    assert (await summary())["partner"]["covers"] is False
    await post(creator, "/balance", {"amount_paisa": after["owed_paisa"]})
    partner = (await summary())["partner"]
    assert partner["covers"] is True and partner["by"].startswith("SUPERADMIN")
    home = (await creator.client.get("/v1/admin/home", headers=login(BOSS))).json()
    (queue,) = [q for q in home["waiting"] if q["key"] == "withdrawals"]
    assert queue["count"] == after["waiting"]


async def test_staff_hear_of_a_new_one_a_late_one_and_a_low_account(creator: Creator) -> None:
    operation = await asked(creator)

    async def alerts() -> dict[str, int]:
        async with system_session("test: the alerts") as db:
            rows = await db.scalars(
                sa.select(OutboxEvent.payload).where(
                    OutboxEvent.topic == str(OutboxTopic.STAFF_ALERT)
                )
            )
            kinds = [str(row["kind"]) for row in rows]
        return {kind: kinds.count(kind) for kind in set(kinds)}

    before = await alerts()
    assert before.get("WITHDRAWAL", 0) >= 1
    assert await alert_staff("WITHDRAWAL", uuid.UUID(operation)) != "GONE"
    await creator.asked_at(utc_now() - timedelta(hours=25))
    await post(creator, "/balance", {"amount_paisa": 1})
    for _ in range(2):
        found = await market_payout_watch({})
        assert found["late"] >= 1 and found["short"] is True
    after = await alerts()
    assert after["WITHDRAWAL_LATE"] == 1 and after["PAYOUT_FUNDS"] == 1
    assert await alert_staff("WITHDRAWAL_LATE", uuid.UUID(operation)) != "GONE"
    await post(creator, f"/{operation}/send-back", {"reason": "Not a number"})
    assert await alert_staff("WITHDRAWAL", uuid.UUID(operation)) == "GONE"
