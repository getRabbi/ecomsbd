"""Audit P0-03: what was paid and what is due are never products, and the courier never
collects what the customer paid already."""

from __future__ import annotations

import time
from typing import Any

import pytest
from httpx import AsyncClient

from app.orders.parser import DeterministicOrderParser, ParsedOrder
from app.orders.parser.deterministic import MONEY_TAKEN_OFF, PAID_IN_FULL, PAYMENT_CONFLICT
from app.orders.parser.llm_schema import LlmParseOutput
from app.orders.parser.merge import merge
from tests.conftest_commerce import create_product, signed_in_shop
from tests.test_auth_flow import auth_header
from tests.test_market_supply import _phone

ENGLISH = "Product: Shirt\nTotal: 1200\nPaid: 200\nBalance: 1000"
BANGLA = "পণ্য: শার্ট\nমোট: ১২০০\nঅগ্রিম: ২০০\nবাকি: ১০০০"


def parse(text: str) -> ParsedOrder:
    return DeterministicOrderParser().parse(text)


def read(text: str) -> tuple[list[str], int | None, bool]:
    """The products, the COD in taka, and whether the seller has to confirm it."""
    parsed = parse(text)
    cod = parsed.cod_amount_paisa
    return [i.name for i in parsed.items], None if cod is None else cod // 100, parsed.confirm_cod


@pytest.mark.parametrize(("text", "product"), [(ENGLISH, "Shirt"), (BANGLA, "শার্ট")])
def test_the_reported_messages(text: str, product: str) -> None:
    parsed = parse(text)
    assert [(i.name, i.quantity) for i in parsed.items] == [(product, 1)]
    assert (parsed.cod_amount_paisa, parsed.paid_paisa) == (100_000, 20_000)
    # Total, paid and due agree with each other: nothing to ask.
    assert parsed.confidence["amount"] == 1.0 and not parsed.confirm_cod
    assert parsed.uncertain_fields == []


@pytest.mark.parametrize(
    "paid",
    [
        "Paid: 200",
        "Advance 200",
        "Advance paid: ৳200",
        "Advance (bKash): 200 tk",
        "Pre-paid 200",
        "200 tk advance",
        "200 paid",
        "ogrim 200",
        "agrim 200 tk disi",
        "bKash 200 korsi",
        "200 taka diyechi",
        "Paid 200 TrxID 9HK4T7Q2LM",
        "অগ্রিম ২০০ টাকা",
        "অগ্রীম দেওয়া হয়েছে ২০০ টাকা",
        "এডভান্স - ২০০",
        "পেইড ২০০",
        "২০০ টাকা পরিশোধ",
        "বিকাশে ২০০ টাকা দিয়েছি",
    ],
)
@pytest.mark.parametrize(
    "due",
    [
        "Balance: 1000",
        "Due 1000",
        "Remaining amount: 1,000",
        "Balance due = 1000 tk",
        "baki 1000",
        "baki taka 1000 COD te",
        "bokeya: 1000",
        "বাকি ১০০০ টাকা",
        "বাকী টাকা: ১০০০",
        "বকেয়া ১০০০",
        "ব্যালেন্স ১০০০",
    ],
)
def test_the_ways_paid_and_due_are_written(paid: str, due: str) -> None:
    for text in (
        f"Product: Shirt\nTotal: 1200\n{paid}\n{due}",
        f"Product: Shirt, Total: 1200, {paid}, {due}",
    ):
        parsed = parse(text)
        assert [i.name for i in parsed.items] == ["Shirt"], text
        assert (parsed.cod_amount_paisa, parsed.paid_paisa) == (100_000, 20_000), text
        assert parsed.confidence["amount"] == 1.0, text


@pytest.mark.parametrize(
    "line",
    [
        "Total 1200 paid 200 due 1000",
        "1200 total 200 paid 1000 due",
        "Total: 1200 - 200 (advance) = 1000",
        "mot 1200, ogrim 200, baki 1000",
    ],
)
def test_all_on_one_line(line: str) -> None:
    assert read(f"Product: Shirt\n{line}") == (["Shirt"], 1000, False)


@pytest.mark.parametrize(
    ("text", "product"),
    [
        ("Product: New Balance 574\nTotal: 3500", "New Balance"),
        ("Name: Rahim\nBalance bike 3500", "Balance bike"),
        ("Name: Rahim\nArm rest 500", "Arm rest"),
        ("Name: Rahim\nAdvance Wars game 900", "Advance Wars game"),
    ],
)
def test_a_product_with_such_a_word_in_its_name_stays_a_product(text: str, product: str) -> None:
    parsed = parse(text)
    assert [i.name for i in parsed.items] == [product]
    assert parsed.payment_stated is False and parsed.cod_amount_paisa


def test_a_name_and_an_address_are_left_alone() -> None:
    parsed = parse("Name: Abdul Baki\nAddress: Balance Tower, Mirpur 10, Dhaka\nProduct: Shirt")
    assert (parsed.customer_name, parsed.payment_stated) == ("Abdul Baki", False)
    assert parsed.address == "Balance Tower, Mirpur 10, Dhaka"


def test_an_advance_alone_comes_off_the_total_and_is_confirmed() -> None:
    parsed = parse("Product: Shirt\nTotal: 1200\nAdvance: 200")
    assert read("Product: Shirt\nTotal: 1200\nAdvance: 200") == (["Shirt"], 1000, True)
    assert MONEY_TAKEN_OFF in parsed.warnings and parsed.confidence["amount"] <= 0.5
    # How much was paid is not said, so nothing is taken off and nobody is sure.
    for paid in ("Payment: Paid", "Paid", "50% advance"):
        assert read(f"Product: Shirt\nTotal: 1200\n{paid}") == (["Shirt"], 1200, True), paid


@pytest.mark.parametrize(
    ("lines", "sure"),
    [
        ("Paid: 1200\nDue: 0", True),
        ("Full paid\nDue: 0", True),
        ("অগ্রিম: ১২০০\nবাকি নেই", True),
        ("Paid: 1200", False),
        ("Full paid", False),
        ("পুরো টাকা দিয়েছি", False),
        ("fully paid by bKash", False),
    ],
)
def test_an_order_that_is_paid_already(lines: str, sure: bool) -> None:
    parsed = parse(f"Product: Shirt\nTotal: 1200\n{lines}")
    assert [i.name for i in parsed.items] == ["Shirt"]
    assert parsed.cod_amount_paisa == 0
    assert parsed.confirm_cod is not sure
    assert (PAID_IN_FULL in parsed.warnings) is not sure


@pytest.mark.parametrize(
    ("lines", "cod"),
    [
        ("Total: 1200\nPaid: 200\nBalance: 900", 900),
        ("Total: 1200\nPaid: 200\nCOD: 1200", 1200),
        ("Total: 1200\nPaid: 200\nDue: 1000\nCOD: 1100", 1100),
        ("Total: 1200\nDue: 1000\nBalance: 800", 1000),
        ("Total: 200\nPaid: 1200", 200),
        ("Total: 1200\nFull paid\nDue: 300", 300),
        ("Total: 1200\nDue: 1500", 1500),
    ],
)
def test_amounts_that_disagree_are_never_certain(lines: str, cod: int) -> None:
    parsed = parse(f"Product: Shirt\n{lines}")
    assert [i.name for i in parsed.items] == ["Shirt"]
    assert parsed.cod_amount_paisa == cod * 100
    assert parsed.confirm_cod and PAYMENT_CONFLICT in parsed.warnings
    assert parsed.confidence["amount"] <= 0.25


def test_a_written_cod_is_kept_and_checked() -> None:
    assert read("Product: Shirt\nTotal: 1200\nPaid: 200\nCOD: 1000") == (["Shirt"], 1000, False)
    # Before or after the advance? Kept as it is written, and asked.
    assert read("Product: Shirt\nCOD: 1200\nAdvance: 200") == (["Shirt"], 1200, True)


def test_the_delivery_charge_and_a_discount_keep_their_rules() -> None:
    base = "Product: Shirt\nTotal: 1200\nDelivery: 60\nPaid: 200"
    assert read(f"{base}\nDue: 1060") == (["Shirt"], 1060, False)
    assert read(f"{base}\nDue: 1000") == (["Shirt"], 1000, True)
    # The goods are paid for and the delivery is not.
    assert read("Product: Shirt\nTotal: 1200\nDelivery: 60\nPaid: 1200")[1:] == (60, True)
    off = parse("Product: Shirt\nTotal: 1200\nDiscount: 100")
    assert off.cod_amount_paisa == 120_000 and off.confidence["amount"] < 0.8
    assert off.uncertain_fields == ["amount"] and MONEY_TAKEN_OFF in off.warnings
    known = parse("Product: Shirt\nTotal: 1200\nDiscount: 100\nPaid: 200\nDue: 900")
    assert known.cod_amount_paisa == 90_000 and not known.confirm_cod


def test_a_model_cannot_undo_what_was_paid() -> None:
    answer = LlmParseOutput.model_validate(
        {
            "items": [
                {"name": "Shirt", "quantity": 1},
                {"name": "Paid", "quantity": 1, "unit_price_paisa": 20_000},
                {"name": "বাকি", "quantity": 1, "unit_price_paisa": 100_000},
            ],
            "cod_amount_paisa": 120_000,
        }
    )
    merged = merge(parse("Shirt ekta\nTotal 1200\nAdvance 200"), answer)
    assert [i.name for i in merged.items] == ["Shirt"]
    assert merged.cod_amount_paisa == 100_000 and merged.confirm_cod


@pytest.mark.parametrize(
    "text",
    ["advance " * 600, "paid 200 " * 500, "বাকি " * 900 + "100", "bkash e " * 600, "due:" * 1200],
)
def test_a_long_row_of_payment_words_is_read_quickly(text: str) -> None:
    began = time.perf_counter()
    parse(text)
    assert time.perf_counter() - began < 5


# --------------------------------------------------------------------- API ---


async def _paste(client: AsyncClient, shop: dict[str, Any], text: str) -> dict[str, Any]:
    response = await client.post("/v1/orders/parse", json={"text": text}, headers=auth_header(shop))
    assert response.status_code == 200, response.text
    return dict(response.json())


async def test_the_paste_box_collects_what_is_left(client: AsyncClient) -> None:
    shop = await signed_in_shop(client, _phone(), shop_name="Advance Shop")
    await create_product(client, shop, name="Shirt", price_paisa=120_000)
    body = await _paste(client, shop, ENGLISH)
    assert (body["cod_amount_paisa"], body["paid_paisa"], body["confirm_cod"]) == (
        100_000,
        20_000,
        False,
    )
    # Against the catalogue's ৳1,200 less the ৳200 paid, this is no mismatch.
    assert body["pricing"]["cod_amount_paisa"] == 100_000
    assert body["pricing"]["cod_source"] == "PARSED"

    # No total is written: the catalogue's, less what was paid, in both places a form reads.
    listed = await _paste(client, shop, "Product: Shirt\nDelivery 60\nAdvance 200")
    assert listed["cod_amount_paisa"] == listed["pricing"]["cod_amount_paisa"] == 106_000
    assert listed["delivery_fee_paisa"] == 6_000 and listed["calculated_paisa"] == 126_000
    assert listed["confirm_cod"] is True

    clash = await _paste(client, shop, "Product: Shirt\nTotal: 1200\nPaid: 200\nDue: 700")
    assert clash["cod_amount_paisa"] == 70_000 and clash["confirm_cod"] is True


@pytest.mark.parametrize(
    "total",
    [
        "Total bill 1200/-",
        "Bill 1200 tk",
        "Mot bill 1200",
        "Net payable 1200",
        "Total cost 1200",
        "মোট বিল ১২০০ টাকা",
        "সর্বমোট ১২০০/=",
        "সর্বমোট ১২০০ টাকা ডেলিভারি চার্জ সহ",
    ],
)
def test_a_total_in_any_words_is_never_a_product(total: str) -> None:
    assert read(f"Cotton Kurti 1 pc\n{total}") == (["Cotton Kurti"], 1200, False)


@pytest.mark.parametrize(
    "paid",
    [
        "200 taka bkash korchi",
        "nagad 200 korci",
        "advance disi 200",
        "200 taka agei diye diyechi bkash e",
    ],
)
def test_money_sent_in_banglish_is_taken_off_and_is_no_product(paid: str) -> None:
    items, cod, confirm = read(f"Cotton Kurti 1 pc\nTotal 1200\n{paid}")
    assert (items, cod, confirm) == (["Cotton Kurti"], 1000, True)


def test_one_line_order_with_money_sent() -> None:
    parsed = parse(
        "vai ami 2 ta t-shirt nibo. nam: Sumon, 01912345678, Uttara sector 7 road 3 Dhaka."
        " total 1200, 200 taka bkash korchi"
    )
    assert [(i.name, i.quantity) for i in parsed.items] == [("t-shirt", 2)]
    assert (parsed.cod_amount_paisa, parsed.paid_paisa) == (100_000, 20_000)
    assert parsed.customer_name == "Sumon"


def test_a_product_that_begins_with_such_a_word_stays_a_product() -> None:
    assert read("Total Care Shampoo 2 pcs\nTotal 1200")[0] == ["Total Care Shampoo"]
