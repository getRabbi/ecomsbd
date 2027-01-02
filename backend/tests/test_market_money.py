"""V5 Phase M4: the market ledger, DIRECT statements and fee invoices, ESCROW
through the fake rail, disputes.

* WP-M4.1 posting rules (balanced, non-negative, idempotent per key + lines);
  a property test over 1,000 random sequences of deposit / reserve / release /
  void / clawback / credit / payout / refund keeps every entry balanced and no
  normal balance negative (a clawback beyond available money is owed instead);
  the database ``post()`` and the nightly invariants.
* WP-M4.2 weekly statement → Mark paid (TrxID) → Received → SETTLED, the
  receive number only on the seller's own statement, a clawback taken off the
  next statement, overdue blocks new contracts, 7-day auto-confirm; the monthly
  fee invoice paid through the manual TrxID flow (``MARKET_FEE``).
* WP-M4.3 deposit, reserve at PENDING (a shortfall pauses the deals), release
  to the creator, payout → PAID_OUT, clawback beyond the balance, refund with
  failure injection, the signed rail webhook, daily recon.
* WP-M4.4 a dispute freezes its commission, the SLA sends it to mediation, a
  PARTIAL outcome is a credit on the next statement; "Not received" disputes a
  statement; 3 disputes per 30 days and the support override; isolation.
"""

from __future__ import annotations

import json
import random
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

import app.market.jobs  # noqa: F401  (handlers, consumers and the overdue check)
from app.commissions.models import (
    CommissionState,
    MarketCommission,
    MarketCommissionAdjustment,
    MarketCommissionTransition,
)
from app.commissions.service import CommissionService
from app.common.feature_flags import FeatureFlag, FlagKey
from app.common.outbox import OutboxEvent, OutboxTopic
from app.consignments.models import Consignment, ConsignmentStatus
from app.core.clock import business_date, utc_now
from app.core.context import use_context
from app.core.errors import AppError
from app.db.session import system_session
from app.db.tenancy import allow_cross_tenant
from app.fees.quote import fee_of
from app.market_ledger.book import (
    LedgerError,
    Line,
    MemoryBook,
    clawback_lines,
    credit_lines,
    deposit_lines,
    digest,
    payout_failed_lines,
    payout_paid_lines,
    payout_request_lines,
    refund_failed_lines,
    refund_lines,
    release_lines,
    reserve_lines,
    unreserve_lines,
    validate,
)
from app.market_ledger.models import (
    AccountKind,
    Direction,
    EntryKind,
    MarketFeeInvoice,
    MarketJournalEntry,
    MarketRailOperation,
    MarketReconRun,
    MarketStatement,
)
from app.market_ledger.service import LedgerService
from app.market_ledger.statements import StatementService, paid_ref, seller_overdue
from tests.conftest import _global_flag_on
from tests.test_admin import admin_client, admin_header  # noqa: F401  (fixture)
from tests.test_auth_flow import auth_header
from tests.test_manual_payments import payments_on  # noqa: F401  (fixture)
from tests.test_market_attribution import _commissions, _deal, _order, _ship_and_finish
from tests.test_market_deals import _ready, _take
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)
from tests.test_pricing import body, clean_book  # noqa: F401  (fixture)

A = AccountKind


def _patch(monkeypatch: pytest.MonkeyPatch, settings: Any, **values: Any) -> None:
    """Patch the session settings and the object the API reads (``get_settings()``
    is a new object once any earlier test reset the settings cache)."""
    from app.core.config import get_settings

    targets = [settings] if get_settings() is settings else [settings, get_settings()]
    for target in targets:
        for name, value in values.items():
            monkeypatch.setattr(target, name, value)


# ======================================================================= pure


def test_entries_balance_and_a_key_replays_only_with_the_same_lines() -> None:
    seller, platform = uuid.uuid4(), uuid.uuid4()
    with pytest.raises(LedgerError):
        validate([])
    with pytest.raises(LedgerError):
        validate([Line(seller, A.SELLER_WALLET, Direction.CREDIT, 100)])
    with pytest.raises(LedgerError):
        validate(
            [
                Line(seller, A.SELLER_WALLET, Direction.CREDIT, -5),
                Line(platform, A.PLATFORM_CLEARING, Direction.DEBIT, -5),
            ]
        )
    lines = deposit_lines(seller, platform, 10_000)
    assert digest(lines) == digest(list(reversed(lines)))
    book = MemoryBook()
    assert book.post("dep:1", lines) is True
    assert book.post("dep:1", list(reversed(lines))) is False  # replay: nothing written
    with pytest.raises(LedgerError):
        book.post("dep:1", deposit_lines(seller, platform, 9_999))
    assert book.balance(seller, A.SELLER_WALLET) == 10_000
    assert book.balance(platform, A.PLATFORM_CLEARING) == 10_000
    # A release with a reserve below the cost takes the rest from the wallet.
    creator = uuid.uuid4()
    lines = release_lines(
        seller, creator, platform, reserved=8_000, net=9_500, tds=500, fee=2_000, receivable=0
    )
    validate(lines)
    assert sum(x.amount_paisa for x in lines if x.kind == A.SELLER_WALLET) == 4_000


@pytest.mark.parametrize(
    ("sent", "kept"),
    [
        ("bKash 8n7a2x", "bKash 8N7A2X"),
        ("BKASH  8N7 A2X", "bKash 8N7A2X"),
        ("Cash", "Cash"),
        ("8n7a2x", "8N7A2X"),
        ("ab-12 3", "AB-123"),
        ("Bank " + "x" * 80, "Bank " + "X" * 35),
        (" <b> ", "B"),
        ("  ", None),
        (None, None),
    ],
)
def test_a_payment_reference_keeps_how_it_was_paid_apart(
    sent: str | None, kept: str | None
) -> None:
    assert paid_ref(sent) == kept


@pytest.mark.parametrize(
    ("amount", "fee"),
    [(50_000, 1_250), (50_020, 1_251), (123_456, 3_086), (500_000, 12_500), (1_000_000, 25_000)],
)
def test_a_paid_withdrawal_splits_into_what_is_sent_and_the_fee(amount: int, fee: int) -> None:
    creator, platform = uuid.uuid4(), uuid.uuid4()
    assert fee_of(amount, 250) == fee
    lines = payout_paid_lines(creator, platform, amount, fee)
    assert [(x.kind, x.direction, x.amount_paisa) for x in validate(lines)] == [
        (A.CREATOR_PENDING, Direction.DEBIT, amount),
        (A.PLATFORM_CLEARING, Direction.CREDIT, amount - fee),
        (A.PLATFORM_FEES, Direction.CREDIT, fee),
    ]
    # Without a fee: the two lines of before it existed, so an old key replays.
    free = [
        Line(creator, A.CREATOR_PENDING, Direction.DEBIT, amount),
        Line(platform, A.PLATFORM_CLEARING, Direction.CREDIT, amount),
    ]
    assert payout_paid_lines(creator, platform, amount) == free
    assert payout_paid_lines(creator, platform, amount, 0) == free


def test_property_random_money_sequences_keep_the_books_balanced() -> None:
    """1,000 random sequences (seeded): every entry balances and no account
    is ever below zero on its normal side; clawbacks beyond the available
    balance land in CREATOR_RECEIVABLE."""
    rng = random.Random(20261206)
    # Of their own: the money moves stay the sequences from before the withdrawal fee.
    fees = random.Random(20261229)
    used_receivable = withdrawal_fees = 0
    for _sequence in range(1000):
        book = MemoryBook()
        platform = uuid.uuid4()
        sellers = [uuid.uuid4(), uuid.uuid4()]
        creators = [uuid.uuid4(), uuid.uuid4()]
        commissions: list[dict[str, Any]] = []
        payouts: list[tuple[uuid.UUID, int, int]] = []
        refunds: list[tuple[uuid.UUID, int, int]] = []
        key = 0
        # What the rail holds for us: in with deposits, out with what is really sent.
        at_rail = 0

        def post(lines: list[Line], *, book: MemoryBook = book) -> None:
            nonlocal key
            key += 1
            if any(line.amount_paisa for line in lines):
                book.post(f"k{key}", lines)

        for _step in range(rng.randint(5, 40)):
            op = rng.choice(
                [
                    "deposit",
                    "commission",
                    "void",
                    "release",
                    "clawback",
                    "credit",
                    "payout",
                    "payout_done",
                    "refund",
                    "refund_done",
                ]
            )
            seller, creator = rng.choice(sellers), rng.choice(creators)
            wallet = book.balance(seller, A.SELLER_WALLET)
            if op == "deposit":
                amount = rng.randint(1, 50_000)
                post(deposit_lines(seller, platform, amount))
                at_rail += amount
            elif op == "commission":
                commission = rng.randint(3_000, 20_000)
                bonus = rng.choice([0, 0, 1_000])
                tds = (commission + bonus) * rng.choice([0, 0, 500]) // 10_000
                fee = (commission + bonus) * rng.choice([0, 1_000, 2_000]) // 10_000
                net = commission + bonus - tds
                take = min(net + tds + fee, wallet)
                post(reserve_lines(seller, take))
                commissions.append(
                    {
                        "seller": seller,
                        "creator": creator,
                        "reserved": take,
                        "net": net,
                        "tds": tds,
                        "fee": fee,
                        "state": "PENDING",
                    }
                )
            elif op == "void":
                open_ = [c for c in commissions if c["state"] == "PENDING"]
                if open_:
                    c = rng.choice(open_)
                    post(unreserve_lines(c["seller"], c["reserved"]))
                    c["reserved"], c["state"] = 0, "VOID"
            elif op == "release":
                open_ = [c for c in commissions if c["state"] == "PENDING"]
                if open_:
                    c = rng.choice(open_)
                    cost = c["net"] + c["tds"] + c["fee"]
                    if cost - c["reserved"] <= book.balance(c["seller"], A.SELLER_WALLET):
                        post(
                            release_lines(
                                c["seller"],
                                c["creator"],
                                platform,
                                reserved=c["reserved"],
                                net=c["net"],
                                tds=c["tds"],
                                fee=c["fee"],
                                receivable=book.balance(c["creator"], A.CREATOR_RECEIVABLE),
                            )
                        )
                        c["reserved"], c["state"] = 0, "RELEASED"
            elif op == "clawback":
                released = [c for c in commissions if c["state"] == "RELEASED"]
                if released:
                    c = rng.choice(released)
                    available = book.balance(c["creator"], A.CREATOR_AVAILABLE)
                    if c["net"] > available:
                        used_receivable += 1
                    post(
                        clawback_lines(
                            c["seller"],
                            c["creator"],
                            platform,
                            creator_part=c["net"],
                            tds=c["tds"],
                            fee=c["fee"],
                            available=available,
                        )
                    )
                    c["state"] = "CLAWED"
            elif op == "credit":
                amount = rng.randint(1, 5_000)
                if amount <= wallet:
                    post(
                        credit_lines(
                            seller,
                            creator,
                            amount=amount,
                            receivable=book.balance(creator, A.CREATOR_RECEIVABLE),
                        )
                    )
            elif op == "payout":
                available = book.balance(creator, A.CREATOR_AVAILABLE)
                if available > 0:
                    amount = rng.randint(1, available)
                    post(payout_request_lines(creator, amount))
                    payouts.append((creator, amount, fee_of(amount, fees.choice([0, 250, 1000]))))
            elif op == "payout_done" and payouts:
                who, amount, fee = payouts.pop(rng.randrange(len(payouts)))
                if rng.random() < 0.8:
                    before = book.balance(platform, A.PLATFORM_FEES)
                    post(payout_paid_lines(who, platform, amount, fee))
                    assert book.balance(platform, A.PLATFORM_FEES) == before + fee
                    at_rail -= amount - fee
                    withdrawal_fees += fee
                else:
                    post(payout_failed_lines(who, amount))
            elif op == "refund" and wallet > 0:
                amount = rng.randint(1, wallet)
                post(refund_lines(seller, platform, amount))
                refunds.append((seller, amount, key))
                at_rail -= amount
            elif op == "refund_done" and refunds and rng.random() < 0.3:
                who, amount, _ = refunds.pop(rng.randrange(len(refunds)))
                post(refund_failed_lines(who, platform, amount))
                at_rail += amount
            held = 0
            for (_tenant, kind), value in book.balances().items():
                assert value >= 0, (kind, value)
                if kind != A.PLATFORM_CLEARING:
                    held += -value if kind == A.CREATOR_RECEIVABLE else value
            # Clearing is what the rail holds, and it covers every balance and every fee.
            assert book.balance(platform, A.PLATFORM_CLEARING) == at_rail == held
        for _fingerprint, lines in book.entries.values():
            debits = sum(x.amount_paisa for x in lines if x.direction == Direction.DEBIT)
            assert debits == sum(x.amount_paisa for x in lines if x.direction == Direction.CREDIT)
    assert used_receivable > 0  # the receivable path was exercised
    assert withdrawal_fees > 0


async def test_post_is_balanced_idempotent_and_append_only(db) -> None:
    seller, platform = uuid.uuid4(), uuid.uuid4()
    async with system_session("test: ledger tenants") as sdb:
        from app.tenants.models import Tenant

        for tenant_id in (seller, platform):
            sdb.add(Tenant(id=tenant_id, name="ledger test"))
    key = f"test-dep:{uuid.uuid4()}"
    async with system_session("test: ledger post") as sdb:
        ledger = LedgerService(sdb)
        entry, created = await ledger.post(
            EntryKind.DEPOSIT, key, deposit_lines(seller, platform, 7_500)
        )
        assert created
        again, created = await ledger.post(
            EntryKind.DEPOSIT, key, deposit_lines(seller, platform, 7_500)
        )
        assert not created and again.id == entry.id
        with pytest.raises(AppError) as reused:
            await ledger.post(EntryKind.DEPOSIT, key, deposit_lines(seller, platform, 1))
        assert reused.value.code == "MARKET_LEDGER_KEY_REUSED"
        with pytest.raises(AppError) as unbalanced:
            await ledger.post(
                EntryKind.DEPOSIT,
                f"{key}:x",
                [Line(seller, A.SELLER_WALLET, Direction.CREDIT, 5)],
            )
        assert unbalanced.value.code == "MARKET_LEDGER_UNBALANCED"
        assert await ledger.balance(seller, A.SELLER_WALLET) == 7_500
        assert await ledger.balance(platform, A.PLATFORM_CLEARING) == 7_500
        history = await ledger.history(seller, kinds=(A.SELLER_WALLET,))
        assert [h["amount_paisa"] for h in history] == [7_500]
    async with system_session("test: ledger append-only") as sdb:
        row = await sdb.scalar(
            sa.select(MarketJournalEntry).where(MarketJournalEntry.business_key == key)
        )
        assert row is not None
        row.memo = "changed"
        with pytest.raises(ValueError, match="append-only"):
            await sdb.flush()
        await sdb.rollback()
    async with system_session("test: invariants") as sdb:
        assert (await LedgerService(sdb).check_invariants())["ok"]


# ================================================================ integration


def _ids(deal: dict[str, Any]) -> tuple[uuid.UUID, uuid.UUID]:
    return uuid.UUID(str(deal["shop"]["tenant_id"])), uuid.UUID(str(deal["creator"]["tenant_id"]))


async def _released(
    client: AsyncClient, db: Any, settings: Any, deal: dict[str, Any], phone: str, *, qty: int = 1
) -> tuple[MarketCommission, Consignment]:
    promo = deal["contract"]["promo_code"]["code"]
    created = await _order(client, deal, code=promo, phone=phone, qty=qty)
    assert created.status_code == 201, created.text
    order_id = created.json()["order"]["id"]
    parcel = await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    async with system_session("test: release") as sdb:
        await CommissionService(sdb, settings).release_due(utc_now() + timedelta(days=30))
    (row,) = await _commissions(order_id)
    return row, parcel


_WEEK_ENDS: dict[int, Any] = {}


async def _issue(settings: Any, deal: dict[str, Any], days: int) -> uuid.UUID | None:
    """The pair's statement for the week ending ``days`` from the first call."""
    seller, creator = _ids(deal)
    period_end = _WEEK_ENDS.setdefault(days, utc_now() + timedelta(days=days))
    if period_end < utc_now():
        period_end = _WEEK_ENDS[days] = utc_now() + timedelta(days=days)
    async with system_session("test: weekly statement") as sdb:
        row = await StatementService(sdb, settings).issue_for_pair(seller, creator, period_end)
        return row.id if row else None


async def _statement(client: AsyncClient, who: dict[str, Any], statement_id: Any) -> dict[str, Any]:
    response = await client.get(f"/v1/market/statements/{statement_id}", headers=auth_header(who))
    assert response.status_code == 200, response.text
    return response.json()


async def _run_handlers(topic: OutboxTopic, tenant_id: uuid.UUID) -> None:
    from app.worker.jobs import HANDLERS

    async with system_session("test: events") as sdb:
        events = (
            await sdb.scalars(
                sa.select(OutboxEvent).where(
                    OutboxEvent.topic == str(topic), OutboxEvent.tenant_id == tenant_id
                )
            )
        ).all()
    for event in events:
        async with system_session("test: handler") as sdb:
            await HANDLERS[event.topic](sdb, event)


async def _events_heard(tenant_id: uuid.UUID) -> set[str]:
    from app.notifications.models import Notification

    async with system_session("test: notes") as sdb:
        return {
            str(n.payload["params"]["event"])
            for n in (
                await sdb.scalars(
                    sa.select(Notification).where(Notification.tenant_id == tenant_id)
                )
            ).all()
            if n.payload and n.payload.get("params")
        }


@pytest.mark.usefixtures("market_flags")
async def test_direct_statement_mark_paid_received_and_a_clawback(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    seller, creator = _ids(deal)
    first, _parcel = await _released(client, db, settings, deal, "01700000041")
    assert first.state == "RELEASABLE" and first.settlement_mode == "DIRECT"

    statement_id = await _issue(settings, deal, days=1)
    assert statement_id is not None and await _issue(settings, deal, days=1) == statement_id
    (statemented,) = await _commissions(str(first.order_id))
    assert statemented.state == "STATEMENTED" and statemented.statement_id == statement_id

    listed = (await client.get("/v1/market/statements", headers=auth_header(deal["shop"]))).json()
    item = next(i for i in listed["items"] if i["id"] == str(statement_id))
    assert (item["amount_paisa"], item["fee_paisa"], item["state"]) == (10_000, 1_000, "OPEN")
    assert deal["creator"]["handle"] in item["counterpart"]
    mine = (await client.get("/v1/market/statements", headers=auth_header(deal["creator"]))).json()
    assert "fee_paisa" not in mine["items"][0]

    assert (await _statement(client, deal["shop"], statement_id))["pay_to"] is None
    receive = await client.put(
        "/v1/market/creator/receive-method",
        json={"kind": "BKASH", "number": "01700000099"},
        headers=auth_header(deal["creator"]),
    )
    assert receive.status_code == 200, receive.text
    assert receive.json()["set"] and "01700000099" not in receive.json()["masked"]
    seller_view = await _statement(client, deal["shop"], statement_id)
    assert seller_view["pay_to"] == {"kind": "BKASH", "number": "01700000099"}
    assert seller_view["commissions"][0]["net_to_creator_paisa"] == 10_000
    creator_view = await _statement(client, deal["creator"], statement_id)
    assert "pay_to" not in creator_view and "fee_paisa" not in creator_view

    paid = await client.post(
        f"/v1/market/statements/{statement_id}/mark-paid",
        json={"trx_ref": "bKash ab-12 3"},
        headers=auth_header(deal["shop"]),
    )
    assert paid.status_code == 200, paid.text
    assert (paid.json()["state"], paid.json()["trx_ref"]) == ("PAID_MARKED", "bKash AB-123")
    received = await client.post(
        f"/v1/market/statements/{statement_id}/received", headers=auth_header(deal["creator"])
    )
    assert received.status_code == 200, received.text
    assert (received.json()["state"], received.json()["settled_reason"]) == ("SETTLED", "RECEIVED")
    (settled,) = await _commissions(str(first.order_id))
    assert settled.state == "SETTLED" and settled.settled_at is not None
    ledger = (await client.get("/v1/market/ledger", headers=auth_header(deal["shop"]))).json()
    assert ledger["balances"].get("SELLER_PAYABLE", 0) == 0
    assert {i["entry_kind"] for i in ledger["items"]} == {"STATEMENT", "STATEMENT_SETTLED"}

    # A return after settlement: a clawback taken off the next statement.
    second, parcel = await _released(client, db, settings, deal, "01700000042")
    second_statement = await _issue(settings, deal, days=2)
    await client.post(
        f"/v1/market/statements/{second_statement}/received", headers=auth_header(deal["creator"])
    )
    with use_context(tenant_id=seller):
        row = await db.get(Consignment, parcel.id)
        row.status = str(ConsignmentStatus.RETURNED)
        await db.flush()
        await CommissionService(db, settings).sync(second.order_id)
        await db.commit()
    async with system_session("test: clawback") as sdb:
        clawback = await sdb.scalar(
            sa.select(MarketCommissionAdjustment).where(
                MarketCommissionAdjustment.commission_id == second.id
            )
        )
        assert clawback is not None and (clawback.state, clawback.amount_paisa) == ("OPEN", 10_000)
    third, _ = await _released(client, db, settings, deal, "01700000043", qty=2)
    assert third.net_to_creator_paisa == 20_000
    third_statement = await _issue(settings, deal, days=3)
    view = await _statement(client, deal["shop"], third_statement)
    assert (view["gross_paisa"], view["clawback_paisa"], view["amount_paisa"]) == (
        20_000,
        10_000,
        10_000,
    )
    assert view["fee_credit_paisa"] == 1_000
    async with system_session("test: applied") as sdb:
        applied = await sdb.get(MarketCommissionAdjustment, clawback.id)
        assert applied is not None and applied.state == "APPLIED"
        assert applied.statement_id == third_statement
        assert (await LedgerService(sdb).check_invariants())["ok"]
        assert await LedgerService(sdb).balance(creator, A.CREATOR_DUE) == 10_000


@pytest.mark.usefixtures("market_flags", "disputes_on")
async def test_paying_a_creator_number_proof_and_a_corrected_trx_id(
    client: AsyncClient, db, settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Seller final, D17: the full number only where the shop pays, every look logged; a
    screenshot the creator sees with the marked payment; a wrong TrxID can be corrected."""
    from app.common import object_storage
    from app.common.audit import AuditAction, AuditLog
    from app.core.config import Settings

    files: dict[str, bytes] = {}

    class Storage:
        def __init__(self, _settings: Any) -> None: ...

        async def put(self, key: str, content: bytes, _type: str) -> None:
            files[key] = content

        async def delete(self, key: str) -> None:
            files.pop(key)

        async def presigned_get_url(self, key: str, **_: Any) -> str:
            return f"https://r2.example.test/{key}"

    monkeypatch.setattr(object_storage, "ObjectStorage", Storage)
    monkeypatch.setattr(Settings, "r2_configured", property(lambda _self: True))

    deal = await _deal(client)
    shop, creator = auth_header(deal["shop"]), auth_header(deal["creator"])
    await _released(client, db, settings, deal, "01700000044")
    statement_id = await _issue(settings, deal, days=1)
    path = f"/v1/market/statements/{statement_id}"
    await client.put(
        "/v1/market/creator/receive-method",
        json={"kind": "BKASH", "number": "01700000099"},
        headers=creator,
    )

    async def looks() -> int:
        async with system_session("test: who opened the number") as sdb:
            return int(
                await sdb.scalar(
                    sa.select(sa.func.count()).where(
                        AuditLog.action == str(AuditAction.MARKET_PAYOUT_NUMBER_VIEWED),
                        AuditLog.entity_id == str(statement_id),
                    )
                )
                or 0
            )

    listed = await client.get("/v1/market/statements", headers=shop)
    who = listed.json()["items"][0]["creator"]
    assert (who["handle"], who["pay_to_kind"]) == (deal["creator"]["handle"], "BKASH")
    assert who["pay_to_masked"] and "01700000099" not in listed.text
    quiet = (await client.get(f"{path}?number=false", headers=shop)).json()
    assert "pay_to" not in quiet and await looks() == 0
    assert quiet["commissions"][0]["title_en"] and quiet["commissions"][0]["earned_at"]
    for n in (1, 2):
        assert (await client.get(path, headers=shop)).json()["pay_to"]["number"] == "01700000099"
        assert await looks() == n

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    text = await client.post(f"{path}/proof", files={"image": ("a.txt", b"hi")}, headers=shop)
    assert text.status_code == 422 and text.json()["details"]["reason"] == "type"
    theirs = await client.post(f"{path}/proof", files={"image": ("a.png", png)}, headers=creator)
    assert theirs.status_code == 403
    outsider = auth_header(await _seller(client))
    hidden = await client.post(f"{path}/proof", files={"image": ("a.png", png)}, headers=outsider)
    assert hidden.status_code == 404 and not files
    for _ in range(2):
        added = await client.post(f"{path}/proof", files={"image": ("a.png", png)}, headers=shop)
        assert added.status_code == 201 and added.json()["proof_url"], added.text
    assert len(files) == 1  # a new picture takes the old one's place
    before = (await client.get(path, headers=creator)).json()
    assert before["proof_url"] is None  # nothing is said to be paid yet

    paid = await client.post(f"{path}/mark-paid", json={"trx_ref": "bKash AAA111"}, headers=shop)
    assert paid.json()["state"] == "PAID_MARKED" and paid.json()["check_until"]
    same = await client.post(f"{path}/mark-paid", json={"trx_ref": "bKash BBB222"}, headers=shop)
    assert same.json()["trx_ref"] == "bKash AAA111"  # installed apps press it twice
    fixed = await client.post(
        f"{path}/mark-paid", json={"trx_ref": "bKash BBB222", "change": True}, headers=shop
    )
    assert fixed.json()["trx_ref"] == "bKash BBB222"
    assert fixed.json()["check_until"] > paid.json()["check_until"]
    seen = (await client.get(path, headers=creator)).json()
    assert seen["proof_url"] and seen["trx_ref"] == "bKash BBB222"
    summary = (await client.get("/v1/market/money/summary", headers=shop)).json()
    assert summary["due"]["count"] == summary["late"]["count"] == 0
    assert summary["paid"]["weeks"][-1]["amount_paisa"] == 10_000 == summary["paid"]["total_paisa"]

    await client.post(f"{path}/received", headers=creator)
    closed = await client.post(f"{path}/proof", files={"image": ("a.png", png)}, headers=shop)
    assert closed.status_code == 409


@pytest.mark.usefixtures("market_flags", "disputes_on")
async def test_overdue_blocks_new_contracts_and_paid_marked_auto_confirms(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    seller, creator = _ids(deal)
    await _released(client, db, settings, deal, "01700000051")
    statement_id = await _issue(settings, deal, days=1)
    later = utc_now() + timedelta(days=settings.market_statement_due_days + 1)
    async with system_session("test: overdue") as sdb:
        assert await StatementService(sdb, settings).mark_overdue(now=later) >= 1
        assert await seller_overdue(sdb, seller)
    assert (await _statement(client, deal["shop"], statement_id))["state"] == "OVERDUE"
    summary = (
        await client.get("/v1/market/money/summary", headers=auth_header(deal["shop"]))
    ).json()
    assert summary["overdue"] is True and summary["settlement_mode"] == "DIRECT"

    newcomer = await _ready(client, "Late Taker")
    refused = await _take(client, newcomer, deal["listing"])
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "MARKET_LISTING_NOT_ACTIVE"
    assert refused.json()["details"]["reason"] == "seller_overdue"

    pay = f"/v1/market/statements/{statement_id}/mark-paid"
    for bare in ({}, {"trx_ref": "bKash", "change": True}):
        # The shop's word alone: nobody is told that silence counts, and it does not.
        marked = await client.post(pay, json=bare, headers=auth_header(deal["shop"]))
        assert marked.json()["state"] == "PAID_MARKED" and marked.json()["check_until"] is None
        async with system_session("test: nothing to check") as sdb:
            service = StatementService(sdb, settings)
            assert await service.auto_confirm(now=later + timedelta(days=8)) == 0
            assert await service.remind_unanswered(now=utc_now() + timedelta(days=6)) == 1
    marked = await client.post(
        pay, json={"trx_ref": "bKash TX1", "change": True}, headers=auth_header(deal["shop"])
    )
    assert marked.json()["check_until"]
    async with system_session("test: auto confirm") as sdb:
        assert (
            await StatementService(sdb, settings).auto_confirm(now=later + timedelta(days=8)) >= 1
        )
    settled = await _statement(client, deal["creator"], statement_id)
    assert (settled["state"], settled["settled_reason"]) == ("SETTLED", "AUTO_CONFIRMED")
    taken = await _take(client, newcomer, deal["listing"])
    assert taken.status_code == 201, taken.text

    await _run_handlers(OutboxTopic.MARKET_STATEMENT_CHANGED, seller)
    assert {"STATEMENT_DUE", "STATEMENT_OVERDUE", "STATEMENT_SETTLED"} <= await _events_heard(
        seller
    )
    assert {
        "STATEMENT_READY",
        "STATEMENT_LATE",
        "STATEMENT_PAID_MARKED",
        "STATEMENT_UNANSWERED",
        "STATEMENT_AUTO_CONFIRMED",
    } <= await _events_heard(creator)


@pytest.mark.usefixtures("market_flags", "payments_on")
async def test_fee_invoice_is_paid_with_a_trx_id(client: AsyncClient, db, settings) -> None:
    from app.market_ledger.fees import FeeInvoiceService

    deal = await _deal(client)
    seller, _creator = _ids(deal)
    await _released(client, db, settings, deal, "01700000061")
    await _issue(settings, deal, days=1)
    month = business_date().strftime("%Y-%m")
    async with system_session("test: fee invoice") as sdb:
        invoice = await FeeInvoiceService(sdb, settings).issue(seller, month)
        assert invoice is not None and invoice.amount_paisa == 1_000
        invoice_id = invoice.id
        again = await FeeInvoiceService(sdb, settings).issue(seller, month)
        assert again is not None and again.id == invoice_id
        invoice.due_at = utc_now() - timedelta(minutes=1)
    async with system_session("test: fee overdue") as sdb:
        assert await seller_overdue(sdb, seller)

    listed = (await client.get("/v1/market/fee-invoices", headers=auth_header(deal["shop"]))).json()
    assert [i["amount_paisa"] for i in listed["items"]] == [1_000]
    # The running bill of a month is the sum its invoice asks for.
    assert (listed["running"]["month"], listed["running"]["amount_paisa"]) == (month, 1_000)
    home = (await client.get("/v1/market/seller-home", headers=auth_header(deal["shop"]))).json()
    bill = next(r for r in home["needs"] if r["kind"] == "BILL")
    assert (bill["amount_paisa"], bill["days_late"], bill["id"]) == (1_000, 1, str(invoice_id))
    trx = "TX" + uuid.uuid4().hex[:10].upper()
    paid = await client.post(
        f"/v1/market/fee-invoices/{invoice_id}/pay",
        json={"method": "BKASH", "payer_number": "01700000077", "trx_id": trx},
        headers=auth_header(deal["shop"]),
    )
    assert paid.status_code == 201, paid.text
    payment = paid.json()["payment"]
    assert payment["purpose"] == "MARKET_FEE" and payment["amount"]["amount_paisa"] == 1_000
    assert paid.json()["invoice"]["state"] == "SUBMITTED"
    async with system_session("test: submitted is not overdue") as sdb:
        assert not await seller_overdue(sdb, seller)
    approved = await client.post(
        f"/v1/admin/payments/{payment['id']}/approve", json={}, headers=admin_header()
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["purpose"] == "MARKET_FEE"
    async with system_session("test: fee paid") as sdb:
        row = await sdb.get(MarketFeeInvoice, invoice_id)
        assert row is not None and row.state == "PAID" and row.paid_at is not None
        ledger = LedgerService(sdb)
        assert await ledger.balance(seller, A.SELLER_PAYABLE) == 10_000  # the open statement
        assert (await ledger.check_invariants())["ok"]


# ===================================================================== escrow


@pytest.fixture
async def escrow_on(settings: Any, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Any]:
    from app.payment_rails.fake import FakeRail, reset_fake_rail
    from app.payment_rails.registry import set_rail_override

    state = reset_fake_rail()
    previous = set_rail_override(FakeRail())
    # Deals are published with an empty wallet here; the floor is checked last.
    _patch(
        monkeypatch,
        settings,
        market_min_payout_paisa=5_000,
        market_payout_cooldown_days=0,
        market_payout_method_wait_hours=0,
        market_settlement_mode="ESCROW",
        market_min_wallet_to_publish_paisa=0,
    )
    try:
        async for _ in _global_flag_on(settings, str(FlagKey.MARKET_ESCROW_ENABLED)):
            yield state
    finally:
        set_rail_override(previous)


@pytest.mark.usefixtures("market_flags")
async def test_escrow_reserve_release_payout_clawback_and_refund(
    client: AsyncClient, db, settings, escrow_on, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.market_ledger.escrow import EscrowService

    deal = await _deal(client)
    seller, creator = _ids(deal)
    shop, studio = auth_header(deal["shop"]), auth_header(deal["creator"])
    summary = (await client.get("/v1/market/money/summary", headers=shop)).json()
    assert summary["settlement_mode"] == "ESCROW"

    small = await client.post(
        "/v1/market/deposits", json={"amount_paisa": 5_000, "request_key": "dep-0001"}, headers=shop
    )
    assert small.status_code == 201 and small.json()["status"] == "SUCCEEDED", small.text
    again = await client.post(
        "/v1/market/deposits", json={"amount_paisa": 5_000, "request_key": "dep-0001"}, headers=shop
    )
    assert again.json()["id"] == small.json()["id"]

    promo = deal["contract"]["promo_code"]["code"]
    order_id = (await _order(client, deal, code=promo, phone="01700000071")).json()["order"]["id"]
    parcel = await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    (earned,) = await _commissions(order_id)
    assert earned.state == "EARNED" and earned.reserved_paisa == 5_000
    assert earned.pending_reason == "SELLER_FUNDING_PENDING"
    listing = (
        await client.get(f"/v1/market/listings/{deal['listing']['id']}", headers=shop)
    ).json()
    assert listing["status"] == "PAUSED"

    topped = await client.post(
        "/v1/market/deposits",
        json={"amount_paisa": 20_000, "request_key": "dep-0002"},
        headers=shop,
    )
    assert topped.status_code == 201
    (funded,) = await _commissions(order_id)
    assert funded.reserved_paisa == 11_000 and funded.pending_reason is None
    listing = (
        await client.get(f"/v1/market/listings/{deal['listing']['id']}", headers=shop)
    ).json()
    assert listing["status"] == "ACTIVE"
    async with system_session("test: the creator hears both") as sdb:
        events = await sdb.scalars(
            sa.select(OutboxEvent)
            .where(OutboxEvent.topic == str(OutboxTopic.MARKET_CONTRACT_CHANGED))
            .order_by(OutboxEvent.created_at)
        )
        names = [e.payload["event"] for e in events]
    assert [n for n in names if n.startswith("LISTING_")] == ["LISTING_PAUSED", "LISTING_LIVE"]

    async with system_session("test: escrow release") as sdb:
        await CommissionService(sdb, settings).release_due(utc_now() + timedelta(days=30))
    (released,) = await _commissions(order_id)
    assert released.state == "RELEASED" and released.settlement_mode == "ESCROW"
    balance = (await client.get("/v1/market/money/summary", headers=studio)).json()["balance"]
    assert balance["available_paisa"] == 10_000

    missing = await client.post(
        "/v1/market/payout-requests", json={"request_key": "pay-0001"}, headers=studio
    )
    assert missing.status_code == 409 and missing.json()["code"] == "MARKET_RECEIVE_METHOD_REQUIRED"
    await client.put(
        "/v1/market/creator/receive-method",
        json={"kind": "NAGAD", "number": "01700000098"},
        headers=studio,
    )
    too_much = await client.post(
        "/v1/market/payout-requests",
        json={"amount_paisa": 99_000, "request_key": "pay-0002"},
        headers=studio,
    )
    assert too_much.json()["code"] == "MARKET_INSUFFICIENT_BALANCE"
    payout = await client.post(
        "/v1/market/payout-requests", json={"request_key": "pay-0003"}, headers=studio
    )
    assert payout.status_code == 201 and payout.json()["status"] == "SUCCEEDED", payout.text
    # No withdrawal fee in the price book: nothing is kept.
    assert [payout.json()[k] for k in ("amount_paisa", "fee_paisa", "net_paisa")] == [
        10_000,
        0,
        10_000,
    ]
    (paid_out,) = await _commissions(order_id)
    assert paid_out.state == "PAID_OUT"

    # A return after the payout: the seller gets commission + fee back; the
    # creator's part is owed (no available money left).
    with use_context(tenant_id=seller):
        row = await db.get(Consignment, parcel.id)
        row.status = str(ConsignmentStatus.RETURNED)
        await db.flush()
        await CommissionService(db, settings).sync(uuid.UUID(order_id))
        await db.commit()
    async with system_session("test: escrow clawback") as sdb:
        ledger = LedgerService(sdb)
        assert await ledger.balance(creator, A.CREATOR_RECEIVABLE) == 10_000
        assert await ledger.balance(creator, A.CREATOR_AVAILABLE) == 0
        assert await ledger.balance(seller, A.SELLER_WALLET) == 25_000
        adjustment = await sdb.scalar(
            sa.select(MarketCommissionAdjustment).where(
                MarketCommissionAdjustment.commission_id == paid_out.id
            )
        )
        assert adjustment is not None and adjustment.state == "APPLIED"

    escrow_on.fail_next["REFUND"] = "BANK_DOWN"
    failed = await client.post(
        "/v1/market/wallet/refunds",
        json={"amount_paisa": 1_000, "request_key": "ref-0001"},
        headers=shop,
    )
    assert failed.json()["status"] == "FAILED"
    refunded = await client.post(
        "/v1/market/wallet/refunds",
        json={"amount_paisa": 1_000, "request_key": "ref-0002"},
        headers=shop,
    )
    assert refunded.json()["status"] == "SUCCEEDED"
    async with system_session("test: escrow end") as sdb:
        ledger = LedgerService(sdb)
        assert await ledger.balance(seller, A.SELLER_WALLET) == 24_000
        assert (await ledger.check_invariants())["ok"]
        escrow = EscrowService(sdb, settings)
        # The test database is shared by the whole session and other tests move
        # money on the fake rail too (hire funding, sponsored deposits), while
        # this test reset the rail at its start: the day's recon also lists
        # their operations, which the reset rail no longer knows. Check this
        # test's own operations, and that nothing else is a real mismatch.
        with allow_cross_tenant("test: this test's rail operations"):
            own = {
                str(ref): int(amount)
                for ref, amount in (
                    await sdb.execute(
                        sa.select(
                            MarketRailOperation.provider_ref, MarketRailOperation.amount_paisa
                        ).where(
                            MarketRailOperation.tenant_id.in_([seller, creator]),
                            MarketRailOperation.status == "SUCCEEDED",
                        )
                    )
                ).all()
            }
        # two deposits, the payout and the refund that went through
        assert sorted(own.values()) == [1_000, 5_000, 10_000, 20_000], own
        day = business_date()
        statement = await escrow.rail().statement(day)
        assert {line.provider_ref: line.amount_paisa for line in statement} == own
        await sdb.execute(
            sa.delete(MarketReconRun).where(
                MarketReconRun.rail == "fake", MarketReconRun.day == day.isoformat()
            )
        )
        run = await escrow.recon(day)
        # Every rail line is ours with the same amount; what is left can only be
        # earlier tests' operations that the reset rail does not list.
        assert all(
            m["provider_ref"] not in own and m["rail_paisa"] is None for m in run.mismatches
        ), run.mismatches
        assert run.rail_total_paisa == sum(own.values())
        assert await escrow.publish_problem(seller) is None
        _patch(monkeypatch, settings, market_min_wallet_to_publish_paisa=100_000)
        assert await escrow.publish_problem(seller) == "wallet_low"


async def _withdrawal_fee(settings: Any, bps: int) -> None:
    """Publish a withdrawal fee with its notice, then let its day come."""
    from app.pricing.jobs import pricing_activate
    from app.pricing.models import PricingVersion
    from app.pricing.service import PricingService

    async with system_session("test: a withdrawal fee") as sdb:
        service = PricingService(sdb, settings, actor="test")
        await service.create_draft(body(payout_fee_bps=bps))
        row = await service.publish(effective_from=utc_now() + timedelta(days=8), reason="test")
    async with system_session("test: its day has come") as sdb:
        await sdb.execute(
            sa.update(PricingVersion)
            .where(PricingVersion.id == row.id)
            .values(effective_from=utc_now() - timedelta(seconds=1))
        )
    assert await pricing_activate() == row.number


async def _creator_money(client: AsyncClient, settings: Any, deal: dict[str, Any], sum_: int):
    """``sum_`` in the creator's balance, and a number to send it to."""
    seller, creator = _ids(deal)
    key = uuid.uuid4()
    async with system_session("test: money for the creator") as sdb:
        ledger = LedgerService(sdb)
        platform = settings.market_platform_tenant_id
        await ledger.post(
            EntryKind.DEPOSIT, f"test-dep:{key}", deposit_lines(seller, platform, sum_)
        )
        await ledger.post(
            EntryKind.CREDIT,
            f"test-credit:{key}",
            credit_lines(seller, creator, amount=sum_, receivable=0),
        )
    saved = await client.put(
        "/v1/market/creator/receive-method",
        json={"kind": "NAGAD", "number": "01700000098"},
        headers=auth_header(deal["creator"]),
    )
    assert saved.status_code == 200, saved.text


async def _books(settings: Any, creator: uuid.UUID) -> dict[str, int]:
    platform = settings.market_platform_tenant_id
    async with system_session("test: the books") as sdb:
        ledger = LedgerService(sdb)
        assert (await ledger.check_invariants())["ok"]
        return {
            "available": await ledger.balance(creator, A.CREATOR_AVAILABLE),
            "pending": await ledger.balance(creator, A.CREATOR_PENDING),
            "fees": await ledger.balance(platform, A.PLATFORM_FEES),
            "clearing": await ledger.balance(platform, A.PLATFORM_CLEARING),
        }


async def _payouts(creator: uuid.UUID) -> list[MarketRailOperation]:
    async with system_session("test: the creator's withdrawals") as sdb:
        with allow_cross_tenant("test: the creator's withdrawals"):
            return list(
                await sdb.scalars(
                    sa.select(MarketRailOperation).where(
                        MarketRailOperation.tenant_id == creator,
                        MarketRailOperation.kind == "PAYOUT",
                    )
                )
            )


async def _money_titles(creator: uuid.UUID, event: str) -> list[str]:
    from app.notifications.models import Notification

    async with system_session("test: money notes") as sdb:
        rows = await sdb.scalars(sa.select(Notification).where(Notification.tenant_id == creator))
        return [
            n.title for n in rows if ((n.payload or {}).get("params") or {}).get("event") == event
        ]


@pytest.mark.usefixtures("market_flags", "clean_book")
async def test_a_withdrawal_sends_the_rest_and_keeps_the_fee_it_showed(
    client: AsyncClient, settings, escrow_on
) -> None:
    from app.market_ledger.escrow import EscrowService

    deal = await _deal(client)
    _seller, creator = _ids(deal)
    shop, studio = auth_header(deal["shop"]), auth_header(deal["creator"])
    await _creator_money(client, settings, deal, 50_020)
    await _withdrawal_fee(settings, 250)
    balance = (await client.get("/v1/market/money/summary", headers=studio)).json()["balance"]
    shown = [balance[f"payout_{key}"] for key in ("fee_bps", "fee_paisa", "net_paisa")]
    assert balance["available_paisa"] == 50_020 and shown == [250, 1_251, 48_769]

    async def withdraw(**payload: Any) -> Any:
        return await client.post("/v1/market/payout-requests", json=payload, headers=studio)

    # The shop's own money moves whole.
    deposit = await client.post(
        "/v1/market/deposits", json={"amount_paisa": 9_000, "request_key": "dep-fee1"}, headers=shop
    )
    refund = await client.post(
        "/v1/market/wallet/refunds",
        json={"amount_paisa": 9_000, "request_key": "ref-fee1"},
        headers=shop,
    )
    for answer in (deposit, refund):
        assert answer.json()["status"] == "SUCCEEDED", answer.text
        assert (answer.json()["fee_paisa"], answer.json()["net_paisa"]) == (0, 9_000)

    before = await _books(settings, creator)
    # Shown before the price changed: nothing is sent, and the new sums come back.
    stale = await withdraw(amount_paisa=50_020, request_key="fee-0001", expected_fee_paisa=0)
    assert stale.status_code == 409, stale.text
    assert stale.json()["details"] == {
        "reason": "fee_changed",
        "amount_paisa": 50_020,
        "fee_bps": 250,
        "fee_paisa": 1_251,
        "net_paisa": 48_769,
    }
    assert await _books(settings, creator) == before and await _payouts(creator) == []

    sent = await withdraw(amount_paisa=50_020, request_key="fee-0001", expected_fee_paisa=1_251)
    assert sent.status_code == 201 and sent.json()["status"] == "SUCCEEDED", sent.text
    assert [sent.json()[k] for k in ("amount_paisa", "fee_bps", "fee_paisa", "net_paisa")] == [
        50_020,
        250,
        1_251,
        48_769,
    ]
    after = await _books(settings, creator)
    assert (after["available"], after["pending"]) == (0, 0)
    assert after["fees"] - before["fees"] == 1_251
    assert before["clearing"] - after["clearing"] == 48_769

    # The answer got lost and the phone asks again, with the balance now empty.
    for repeat in ({}, {"amount_paisa": 50_020, "expected_fee_paisa": 1_251}):
        again = await withdraw(request_key="fee-0001", **repeat)
        assert again.status_code == 201 and again.json()["id"] == sent.json()["id"], again.text
    other = await withdraw(request_key="fee-0001", amount_paisa=50_000)
    assert other.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"
    assert await _books(settings, creator) == after and len(await _payouts(creator)) == 1

    # The rail moved the net, and the nightly comparison agrees.
    (row,) = await _payouts(creator)
    async with system_session("test: recon with a fee") as sdb:
        escrow = EscrowService(sdb, settings)
        day = business_date()
        lines = {x.provider_ref: x.amount_paisa for x in await escrow.rail().statement(day)}
        assert lines[row.provider_ref] == 48_769
        await sdb.execute(
            sa.delete(MarketReconRun).where(
                MarketReconRun.rail == "fake", MarketReconRun.day == day.isoformat()
            )
        )
        run = await escrow.recon(day)
        # Only other tests' operations, which the reset rail does not list, may be left.
        assert all(m["provider_ref"] not in lines for m in run.mismatches), run.mismatches
        assert run.rail_total_paisa == sum(lines.values())

    await _run_handlers(OutboxTopic.MARKET_STATEMENT_CHANGED, creator)
    (title,) = await _money_titles(creator, "PAYOUT_PAID")
    assert "487.69" in title


@pytest.mark.usefixtures("market_flags", "clean_book")
async def test_a_withdrawal_keeps_the_fee_of_its_request_and_a_failed_one_has_none(
    client: AsyncClient, settings, escrow_on
) -> None:
    from app.market_ledger.escrow import EscrowService
    from app.payment_rails.port import RailEvent, RailStatus

    deal = await _deal(client)
    _seller, creator = _ids(deal)
    studio = auth_header(deal["creator"])
    await _creator_money(client, settings, deal, 30_000)
    await _withdrawal_fee(settings, 250)
    before = await _books(settings, creator)

    async def withdraw(key: str) -> dict[str, Any]:
        answer = await client.post(
            "/v1/market/payout-requests",
            json={"amount_paisa": 10_000, "request_key": key},
            headers=studio,
        )
        assert answer.status_code == 201, answer.text
        return answer.json()

    async def rail_says(operation_id: str, status: RailStatus) -> bool:
        async with system_session("test: the rail's answer") as sdb:
            with allow_cross_tenant("test: the operation"):
                row = await sdb.get(MarketRailOperation, uuid.UUID(operation_id))
            assert row is not None and row.provider_ref is not None
            return await EscrowService(sdb, settings).apply_rail_event(
                RailEvent(provider_ref=row.provider_ref, status=status)
            )

    escrow_on.asynchronous = True
    first, second = await withdraw("late-0001"), await withdraw("late-0002")
    assert first["status"] == "PROCESSING" and first["fee_paisa"] == 250
    # On its way: no fee is taken yet.
    waiting = await _books(settings, creator)
    assert (waiting["available"], waiting["pending"]) == (10_000, 20_000)
    assert waiting["fees"] == before["fees"] and waiting["clearing"] == before["clearing"]

    await _withdrawal_fee(settings, 500)
    assert await rail_says(first["id"], RailStatus.SUCCEEDED)
    assert not await rail_says(first["id"], RailStatus.SUCCEEDED)
    paid = await _books(settings, creator)
    assert paid["fees"] - before["fees"] == 250
    assert before["clearing"] - paid["clearing"] == 9_750

    assert await rail_says(second["id"], RailStatus.FAILED)
    assert not await rail_says(second["id"], RailStatus.SUCCEEDED)
    back = await _books(settings, creator)
    assert (back["available"], back["pending"]) == (20_000, 0)
    assert back["fees"] == paid["fees"] and back["clearing"] == paid["clearing"]
    assert (await withdraw("late-0003"))["fee_paisa"] == 500

    await _run_handlers(OutboxTopic.MARKET_STATEMENT_CHANGED, creator)
    (sent,), (failed,) = [
        await _money_titles(creator, event) for event in ("PAYOUT_PAID", "PAYOUT_FAILED")
    ]
    assert "97.50" in sent and failed == "Withdrawal failed"


@pytest.mark.usefixtures("market_flags", "clean_book")
async def test_a_return_after_a_withdrawal_with_a_fee_owes_the_whole_commission(
    client: AsyncClient, db, settings, escrow_on
) -> None:
    deal = await _deal(client)
    seller, creator = _ids(deal)
    studio = auth_header(deal["creator"])
    funded = await client.post(
        "/v1/market/deposits",
        json={"amount_paisa": 20_000, "request_key": "dep-fee2"},
        headers=auth_header(deal["shop"]),
    )
    assert funded.json()["status"] == "SUCCEEDED", funded.text
    released, parcel = await _released(client, db, settings, deal, "01700000073")
    assert released.state == "RELEASED" and released.net_to_creator_paisa == 10_000
    await client.put(
        "/v1/market/creator/receive-method",
        json={"kind": "NAGAD", "number": "01700000098"},
        headers=studio,
    )
    await _withdrawal_fee(settings, 250)
    payout = await client.post(
        "/v1/market/payout-requests", json={"request_key": "fee-0004"}, headers=studio
    )
    assert payout.json()["net_paisa"] == 9_750, payout.text
    # The commission counts as paid out in full: the fee is not a missing part of it.
    (paid_out,) = await _commissions(str(released.order_id))
    assert paid_out.state == "PAID_OUT"
    before = await _books(settings, creator)

    with use_context(tenant_id=seller):
        row = await db.get(Consignment, parcel.id)
        row.status = str(ConsignmentStatus.RETURNED)
        await db.flush()
        await CommissionService(db, settings).sync(released.order_id)
        await db.commit()
    after = await _books(settings, creator)
    async with system_session("test: owed") as sdb:
        ledger = LedgerService(sdb)
        assert await ledger.balance(creator, A.CREATOR_RECEIVABLE) == 10_000
        assert await ledger.balance(seller, A.SELLER_WALLET) == 20_000
    # The shop has its own fee back; the withdrawal fee stays.
    assert before["fees"] - after["fees"] == released.fee_paisa


@pytest.mark.usefixtures("market_flags", "clean_book")
async def test_a_shop_that_pays_directly_pays_the_whole_commission(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    _seller, creator = _ids(deal)
    await _withdrawal_fee(settings, 250)
    row, _parcel = await _released(client, db, settings, deal, "01700000074")
    statement_id = await _issue(settings, deal, days=4)
    before = await _books(settings, creator)
    assert (await _statement(client, deal["shop"], statement_id))["amount_paisa"] == 10_000
    received = await client.post(
        f"/v1/market/statements/{statement_id}/received", headers=auth_header(deal["creator"])
    )
    assert received.json()["state"] == "SETTLED", received.text
    assert received.json()["amount_paisa"] == row.net_to_creator_paisa == 10_000
    assert await _books(settings, creator) == before


@pytest.mark.usefixtures("market_flags")
async def test_the_rail_webhook_is_signed_and_applies_once(
    client: AsyncClient, settings, escrow_on, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.payment_rails.webhooks import sign

    deal = await _deal(client)
    seller, _creator = _ids(deal)
    url = "/v1/webhooks/payment-rails/fake/tok-0123456789"
    unsigned = await client.post(url, content=b"{}")
    assert unsigned.status_code == 401  # no secret configured: refuse everything

    escrow_on.asynchronous = True
    deposit = await client.post(
        "/v1/market/deposits",
        json={"amount_paisa": 3_000, "request_key": "dep-async-1"},
        headers=auth_header(deal["shop"]),
    )
    assert deposit.json()["status"] == "PROCESSING" and deposit.json()["redirect_url"]
    async with system_session("test: rail ref") as sdb:
        ref = await sdb.scalar(
            sa.select(MarketRailOperation.provider_ref).where(
                MarketRailOperation.id == uuid.UUID(deposit.json()["id"])
            )
        )
    secret = "s" * 40
    _patch(
        monkeypatch,
        settings,
        payment_rail_webhook_secret=SecretStr(secret),
        payment_rail_webhook_token=SecretStr("tok-0123456789"),
    )
    body = json.dumps({"events": [{"provider_ref": ref, "status": "SUCCEEDED"}]}).encode()
    forged = await client.post(url, content=body, headers={"X-Rail-Signature": "t=1,v1=00"})
    assert forged.status_code == 401
    signature = sign(secret, body, int(time.time()))
    applied = await client.post(url, content=body, headers={"X-Rail-Signature": signature})
    assert applied.status_code == 200 and applied.json() == {"applied": 1}, applied.text
    replay = await client.post(url, content=body, headers={"X-Rail-Signature": signature})
    assert replay.json() == {"applied": 0}
    async with system_session("test: webhook deposit") as sdb:
        assert await LedgerService(sdb).balance(seller, A.SELLER_WALLET) == 3_000


# =================================================================== disputes


@pytest.fixture
async def disputes_on(settings: Any) -> AsyncIterator[None]:
    async for _ in _global_flag_on(settings, str(FlagKey.MARKET_DISPUTES_ENABLED)):
        yield


@pytest.mark.usefixtures("market_flags", "disputes_on", "admin_client")
async def test_a_dispute_freezes_goes_to_mediation_and_credits_the_creator(
    client: AsyncClient, db, settings
) -> None:
    from app.disputes.models import DisputeState, MarketDispute
    from app.disputes.service import DisputeService

    deal = await _deal(client)
    seller, creator = _ids(deal)
    promo = deal["contract"]["promo_code"]["code"]
    order_id = (await _order(client, deal, code=promo, phone="01700000081")).json()["order"]["id"]
    await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    (earned,) = await _commissions(order_id)

    opened = await client.post(
        "/v1/market/disputes",
        json={
            "kind": "COMMISSION_AMOUNT",
            "summary": "The bonus for a new customer is missing",
            "commission_id": str(earned.id),
        },
        headers=auth_header(deal["creator"]),
    )
    assert opened.status_code == 201, opened.text
    dispute = opened.json()
    assert (dispute["state"], dispute["mine"], dispute["opened_by_side"]) == (
        "OPEN",
        True,
        "CREATOR",
    )
    duplicate = await client.post(
        "/v1/market/disputes",
        json={"kind": "COMMISSION_AMOUNT", "summary": "again", "commission_id": str(earned.id)},
        headers=auth_header(deal["creator"]),
    )
    assert duplicate.status_code == 409
    (frozen,) = await _commissions(order_id)
    assert frozen.frozen and frozen.frozen_reason == "DISPUTE"
    async with system_session("test: frozen release") as sdb:
        await CommissionService(sdb, settings).release_due(utc_now() + timedelta(days=30))
    assert (await _commissions(order_id))[0].state == "EARNED"

    outsider = await _ready(client, "Outsider")
    hidden = await client.get(f"/v1/market/disputes/{dispute['id']}", headers=auth_header(outsider))
    assert hidden.status_code == 404

    answer = await client.post(
        f"/v1/market/disputes/{dispute['id']}/events",
        json={"action": "RESPOND", "body": "The customer bought before"},
        headers=auth_header(deal["shop"]),
    )
    assert answer.status_code == 200 and answer.json()["state"] == "RESPONDED", answer.text
    assert [e["kind"] for e in answer.json()["events"]] == ["OPENED", "RESPONSE"]
    async with system_session("test: sla") as sdb:
        assert await DisputeService(sdb, settings).escalate_due(utc_now() + timedelta(days=4)) >= 1
        # The test database is shared by the whole session: the sweep above also moved
        # every earlier test's overdue dispute to mediation (V6 hires open disputes on
        # their own), and the queue lists the 100 that waited longest. With enough of
        # them this dispute fell off the page (CI, PR #101). Queue the others behind it.
        await sdb.execute(
            sa.update(MarketDispute)
            .where(
                MarketDispute.state == DisputeState.IN_MEDIATION,
                MarketDispute.id != uuid.UUID(dispute["id"]),
            )
            .values(escalated_at=utc_now() + timedelta(days=1))
        )
    queue = (await client.get("/v1/admin/market/disputes", headers=admin_header())).json()
    assert dispute["id"] in [d["id"] for d in queue["items"]]
    resolved = await client.post(
        f"/v1/admin/market/disputes/{dispute['id']}/resolve",
        json={
            "outcome": "PARTIAL",
            "note": "Half the bonus applies",
            "adjustment_direction": "CREDIT_CREATOR",
            "adjustment_paisa": 2_500,
        },
        headers=admin_header(),
    )
    assert resolved.status_code == 200, resolved.text
    assert (resolved.json()["state"], resolved.json()["outcome"]) == ("RESOLVED", "PARTIAL")
    (thawed,) = await _commissions(order_id)
    assert not thawed.frozen and thawed.commission_paisa == 10_000  # never edited
    async with system_session("test: outcome rows") as sdb:
        credit = await sdb.scalar(
            sa.select(MarketCommissionAdjustment).where(
                MarketCommissionAdjustment.commission_id == thawed.id
            )
        )
        assert credit is not None
        assert (credit.kind, credit.direction, credit.amount_paisa, credit.fee_paisa) == (
            "DISPUTE",
            "CREDIT_CREATOR",
            2_500,
            0,
        )
        reasons = (
            await sdb.scalars(
                sa.select(MarketCommissionTransition.reason_code).where(
                    MarketCommissionTransition.commission_id == thawed.id
                )
            )
        ).all()
        assert "DISPUTE_PARTIAL" in reasons
        await CommissionService(sdb, settings).release_due(utc_now() + timedelta(days=30))
    statement_id = await _issue(settings, deal, days=1)
    view = await _statement(client, deal["shop"], statement_id)
    assert (view["gross_paisa"], view["credit_paisa"], view["amount_paisa"]) == (
        10_000,
        2_500,
        12_500,
    )
    await _run_handlers(OutboxTopic.MARKET_DISPUTE_CHANGED, seller)
    assert {"DISPUTE_OPENED", "DISPUTE_ESCALATED", "DISPUTE_RESOLVED"} <= await _events_heard(
        seller
    )
    assert {"DISPUTE_RESPONDED", "DISPUTE_RESOLVED"} <= await _events_heard(creator)


@pytest.mark.usefixtures("market_flags", "disputes_on", "admin_client")
async def test_not_received_disputes_a_statement_and_three_per_month(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    studio = auth_header(deal["creator"])
    commission, _ = await _released(client, db, settings, deal, "01700000091")
    statement_id = await _issue(settings, deal, days=1)
    await client.post(
        f"/v1/market/statements/{statement_id}/mark-paid",
        json={"trx_ref": "TX1"},
        headers=auth_header(deal["shop"]),
    )
    complaint = await client.post(
        f"/v1/market/statements/{statement_id}/not-received",
        json={"summary": "Nothing arrived in my bKash"},
        headers=studio,
    )
    assert complaint.status_code == 201, complaint.text
    assert (await _statement(client, deal["creator"], statement_id))["state"] == "DISPUTED"
    received = await client.post(f"/v1/market/statements/{statement_id}/received", headers=studio)
    assert received.status_code == 409 and received.json()["code"] == "MARKET_STATEMENT_STATE"
    async with system_session("test: disputed no auto-confirm") as sdb:
        await StatementService(sdb, settings).auto_confirm(now=utc_now() + timedelta(days=30))
    assert (await _statement(client, deal["creator"], statement_id))["state"] == "DISPUTED"

    contract_id = deal["contract"]["id"]
    for kind in ("FRAUD", "CONTENT_BREACH"):
        response = await client.post(
            "/v1/market/disputes",
            json={"kind": kind, "summary": f"{kind} by the seller", "contract_id": contract_id},
            headers=studio,
        )
        assert response.status_code == 201, response.text
    limited = await client.post(
        "/v1/market/disputes",
        json={
            "kind": "ATTRIBUTION",
            "summary": "A fourth one",
            "commission_id": str(commission.id),
        },
        headers=studio,
    )
    assert limited.status_code == 429 and limited.json()["code"] == "MARKET_DISPUTE_LIMIT"
    override = await client.post(
        "/v1/admin/market/disputes",
        json={
            "side": "CREATOR",
            "kind": "ATTRIBUTION",
            "summary": "Opened by support after a call",
            "commission_id": str(commission.id),
        },
        headers=admin_header(),
    )
    assert override.status_code == 201 and override.json()["support_opened"], override.text

    resolved = await client.post(
        f"/v1/admin/market/disputes/{complaint.json()['id']}/resolve",
        json={"outcome": "REJECTED", "note": "The bKash statement shows the payment"},
        headers=admin_header(),
    )
    assert resolved.status_code == 200, resolved.text
    settled = await _statement(client, deal["creator"], statement_id)
    assert (settled["state"], settled["settled_reason"]) == ("SETTLED", "DISPUTE_REJECTED")


@pytest.mark.usefixtures("market_flags")
async def test_disputes_stay_off_until_the_flag(client: AsyncClient, db, settings) -> None:
    deal = await _deal(client)
    refused = await client.post(
        "/v1/market/disputes",
        json={"kind": "FRAUD", "summary": "flag is off", "contract_id": deal["contract"]["id"]},
        headers=auth_header(deal["creator"]),
    )
    assert refused.status_code == 403 and refused.json()["code"] == "FEATURE_DISABLED"
    off = await client.post(
        "/v1/market/deposits",
        json={"amount_paisa": 1_000, "request_key": "dep-off-01"},
        headers=auth_header(deal["shop"]),
    )
    assert off.status_code == 503 and off.json()["code"] == "MARKET_RAIL_UNAVAILABLE"


@pytest.mark.usefixtures("market_flags", "disputes_on", "admin_client")
async def test_an_upheld_attribution_dispute_revokes_and_voids(
    client: AsyncClient, db, settings
) -> None:
    from app.attribution.models import MarketOrderAttribution

    deal = await _deal(client)
    promo = deal["contract"]["promo_code"]["code"]
    order_id = (await _order(client, deal, code=promo, phone="01700000095")).json()["order"]["id"]
    await _ship_and_finish(db, settings, deal, order_id, ConsignmentStatus.DELIVERED)
    (earned,) = await _commissions(order_id)
    opened = await client.post(
        "/v1/market/disputes",
        json={
            "kind": "ATTRIBUTION",
            "summary": "This customer came from our own page",
            "commission_id": str(earned.id),
        },
        headers=auth_header(deal["shop"]),
    )
    assert opened.status_code == 201, opened.text
    assert opened.json()["opened_by_side"] == "SELLER"
    resolved = await client.post(
        f"/v1/admin/market/disputes/{opened.json()['id']}/resolve",
        json={"outcome": "UPHELD", "note": "The order came from the shop's own ad"},
        headers=admin_header(),
    )
    assert resolved.status_code == 200, resolved.text
    (voided,) = await _commissions(order_id)
    assert voided.state == "VOID" and voided.void_reason == "ATTRIBUTION_REVOKED"
    async with system_session("test: revoked") as sdb:
        attribution = await sdb.get(MarketOrderAttribution, earned.attribution_id)
        assert attribution is not None and attribution.status == "REVOKED"
        assert attribution.revoked_by == "DISPUTE"


async def _marked(
    client: AsyncClient, db: Any, settings: Any, deal: dict[str, Any], phone: str, days: int = 1
) -> uuid.UUID:
    """A week's payment the shop says it sent."""
    await _released(client, db, settings, deal, phone)
    statement_id = await _issue(settings, deal, days=days)
    assert statement_id is not None
    marked = await client.post(
        f"/v1/market/statements/{statement_id}/mark-paid",
        json={"trx_ref": "TX1"},
        headers=auth_header(deal["shop"]),
    )
    assert marked.status_code == 200, marked.text
    return statement_id


async def _quiet_for(settings: Any, days: int) -> int:
    """The daily job, ``days`` from now."""
    async with system_session("test: nobody answered") as sdb:
        return await StatementService(sdb, settings).auto_confirm(
            now=utc_now() + timedelta(days=days)
        )


async def _flag_since(moment: datetime) -> None:
    async with system_session("test: when the flag changed") as sdb:
        await sdb.execute(
            sa.update(FeatureFlag)
            .where(FeatureFlag.key == str(FlagKey.MARKET_DISPUTES_ENABLED))
            .values(updated_at=moment)
        )


@pytest.mark.usefixtures("market_flags", "admin_client")
async def test_not_paid_can_be_said_with_disputes_off_and_nothing_settles_by_itself(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    studio = auth_header(deal["creator"])
    statement_id = await _marked(client, db, settings, deal, "01700000201")
    path = f"/v1/market/statements/{statement_id}"
    # Nobody is told that silence counts as paid, and it does not.
    assert (await _statement(client, deal["shop"], statement_id))["check_until"] is None
    assert await _quiet_for(settings, 30) == 0
    assert (await _statement(client, deal["creator"], statement_id))["state"] == "PAID_MARKED"

    said = await client.post(
        f"{path}/not-received", json={"summary": "Nothing arrived"}, headers=studio
    )
    assert said.status_code == 201, said.text
    again = await client.post(
        f"{path}/not-received", json={"summary": "Nothing arrived"}, headers=studio
    )
    assert again.status_code == 409, again.text
    await _quiet_for(settings, 30)
    assert (await _statement(client, deal["creator"], statement_id))["state"] == "DISPUTED"

    # The seller answers and support decides, as with the flag on.
    upheld = await client.post(
        f"/v1/admin/market/disputes/{said.json()['id']}/resolve",
        json={"outcome": "UPHELD", "note": "The TrxID is not real"},
        headers=admin_header(),
    )
    assert upheld.status_code == 200, upheld.text
    owed = await _statement(client, deal["creator"], statement_id)
    assert owed["state"] in ("OPEN", "OVERDUE") and owed["marked_at"] is None
    # Nothing is marked as sent now: this one needs the flag.
    early = await client.post(f"{path}/not-received", json={"summary": "Still no"}, headers=studio)
    assert early.status_code == 403 and early.json()["code"] == "FEATURE_DISABLED"


@pytest.mark.usefixtures("market_flags")
async def test_received_still_settles_once_with_disputes_off(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    studio = auth_header(deal["creator"])
    statement_id = await _marked(client, db, settings, deal, "01700000202")
    path = f"/v1/market/statements/{statement_id}"
    for _ in range(2):
        got = await client.post(f"{path}/received", headers=studio)
        assert got.status_code == 200, got.text
        assert (got.json()["state"], got.json()["settled_reason"]) == ("SETTLED", "RECEIVED")
    late = await client.post(f"{path}/not-received", json={"summary": "Too late"}, headers=studio)
    assert late.status_code == 409, late.text
    async with system_session("test: one settlement") as sdb:
        entries = (
            await sdb.scalars(
                sa.select(MarketCommission.state).where(
                    MarketCommission.statement_id == statement_id
                )
            )
        ).all()
    assert entries and set(entries) == {CommissionState.SETTLED}


@pytest.mark.usefixtures("market_flags", "disputes_on")
async def test_silence_counts_only_after_seven_days_with_the_button(
    client: AsyncClient, db, settings
) -> None:
    deal = await _deal(client)
    statement_id = await _marked(client, db, settings, deal, "01700000203")
    # Switched on three days after the shop marked it: the seven days start there.
    await _flag_since(utc_now() + timedelta(days=3))
    shown = (await _statement(client, deal["shop"], statement_id))["check_until"]
    assert datetime.fromisoformat(shown) > utc_now() + timedelta(days=9)
    assert await _quiet_for(settings, 8) == 0
    assert await _quiet_for(settings, 11) >= 1
    settled = await _statement(client, deal["creator"], statement_id)
    assert (settled["state"], settled["settled_reason"]) == ("SETTLED", "AUTO_CONFIRMED")
    assert await _quiet_for(settings, 11) == 0


@pytest.mark.usefixtures("market_flags", "disputes_on", "admin_client")
async def test_a_second_report_and_another_kind_of_dispute_hold_the_payment(
    client: AsyncClient, db, settings
) -> None:
    from app.disputes.models import DisputeState, MarketDispute

    deal = await _deal(client)
    studio = auth_header(deal["creator"])
    # The month's three are used: "I was not paid" is heard all the same.
    for kind in ("FRAUD", "CONTENT_BREACH"):
        made = await client.post(
            "/v1/market/disputes",
            json={"kind": kind, "summary": "About the deal", "contract_id": deal["contract"]["id"]},
            headers=studio,
        )
        assert made.status_code == 201, made.text
    statement_id = await _marked(client, db, settings, deal, "01700000204")
    path = f"/v1/market/statements/{statement_id}"
    first = await client.post(f"{path}/not-received", json={"summary": "No money"}, headers=studio)
    assert first.status_code == 201, first.text
    back = await client.post(
        f"/v1/market/disputes/{first.json()['id']}/events",
        json={"action": "WITHDRAW"},
        headers=studio,
    )
    assert back.status_code == 200, back.text
    assert (await _statement(client, deal["creator"], statement_id))["state"] == "PAID_MARKED"
    second = await client.post(f"{path}/not-received", json={"summary": "No money"}, headers=studio)
    assert second.status_code == 201, second.text

    # Support opened a fraud case about the same payment; rejecting it says nothing about the
    # money, and the creator's own report still stands.
    async with system_session("test: a case of support") as sdb:
        mine = await sdb.get(MarketDispute, uuid.UUID(second.json()["id"]))
        assert mine is not None
        sdb.add(
            MarketDispute(
                seller_tenant_id=mine.seller_tenant_id,
                creator_tenant_id=mine.creator_tenant_id,
                opened_by_side=mine.opened_by_side,
                kind="FRAUD",
                summary="Opened by support",
                statement_id=statement_id,
                state=DisputeState.IN_MEDIATION,
                respond_by=mine.respond_by,
                support_opened=True,
            )
        )
        await sdb.flush()
        fraud = await sdb.scalar(
            sa.select(MarketDispute.id).where(
                MarketDispute.statement_id == statement_id, MarketDispute.kind == "FRAUD"
            )
        )
    done = await client.post(
        f"/v1/admin/market/disputes/{fraud}/resolve",
        json={"outcome": "REJECTED", "note": "No fraud here"},
        headers=admin_header(),
    )
    assert done.status_code == 200, done.text
    assert (await _statement(client, deal["creator"], statement_id))["state"] == "DISPUTED"

    # Withdrawn again: seven quiet days from there, not from the mark.
    back = await client.post(
        f"/v1/market/disputes/{second.json()['id']}/events",
        json={"action": "WITHDRAW"},
        headers=studio,
    )
    assert back.status_code == 200, back.text
    async with system_session("test: withdrawn later") as sdb:
        await sdb.execute(
            sa.update(MarketDispute)
            .where(MarketDispute.statement_id == statement_id)
            .values(resolved_at=utc_now() + timedelta(days=5))
        )
    await _quiet_for(settings, 8)
    assert (await _statement(client, deal["creator"], statement_id))["state"] == "PAID_MARKED"
    await _quiet_for(settings, 13)
    assert (await _statement(client, deal["creator"], statement_id))["state"] == "SETTLED"


@pytest.mark.usefixtures("market_flags", "admin_client")
async def test_support_sees_the_payments_nobody_answered(client: AsyncClient, db, settings) -> None:
    deal = await _deal(client)
    statement_id = await _marked(client, db, settings, deal, "01700000205")

    async def seen() -> tuple[int, set[str]]:
        home = (await client.get("/v1/admin/home", headers=admin_header())).json()
        (queue,) = [q for q in home["waiting"] if q["key"] == "held_payments"]
        listed = await client.get(
            "/v1/admin/market/statements", params={"state": "HELD"}, headers=admin_header()
        )
        assert listed.status_code == 200, listed.text
        return queue["count"], {row["id"] for row in listed.json()["items"]}

    count, ids = await seen()
    assert str(statement_id) not in ids
    async with system_session("test: marked eight days ago") as sdb:
        await sdb.execute(
            sa.update(MarketStatement)
            .where(MarketStatement.id == statement_id)
            .values(marked_at=utc_now() - timedelta(days=8))
        )
    after, ids = await seen()
    assert after == count + 1 and str(statement_id) in ids
