"""QA-13: what a pasted order says about money, and what is only calculated.

One product line stays one item, a delivery charge is never a product, a price
for one piece is never the total, and a COD written in the message is kept.
"""

from __future__ import annotations

import time
from typing import Any

import pytest
from httpx import AsyncClient

from app.orders.parser import DeterministicOrderParser, ParsedOrder
from app.orders.parser.deterministic import (
    AMOUNT_NOT_WRITTEN,
    AMOUNT_UNCLEAR,
    DELIVERY_SEPARATE,
    DELIVERY_UNCLEAR,
    MONEY_TAKEN_OFF,
    literal_item,
)
from app.orders.parser.llm_schema import LlmParseOutput
from app.orders.parser.merge import merge
from tests.conftest_commerce import create_product, signed_in_shop
from tests.test_auth_flow import auth_header
from tests.test_market_supply import _phone

FIXTURE = "Name: QA Demo\nMirpur 10, Dhaka\n2 x Jamdani Saree @ 2500 each\nDelivery charge 100"


def parse(text: str) -> ParsedOrder:
    return DeterministicOrderParser().parse(text)


def lines(parsed: ParsedOrder) -> list[tuple[str, int, int | None]]:
    return [(item.name, item.quantity, item.unit_price_paisa) for item in parsed.items]


def test_the_reported_message() -> None:
    parsed = parse(FIXTURE)
    assert parsed.customer_name == "QA Demo"
    assert parsed.address == "Mirpur 10, Dhaka"
    assert lines(parsed) == [("Jamdani Saree", 2, 250_000)]
    assert (parsed.delivery_fee_paisa, parsed.delivery_included) == (10_000, False)
    # Nobody wrote a total, so none is reported as written.
    assert parsed.cod_amount_paisa is None
    # An installed phone app shows only the warnings: it hears of the charge there.
    assert parsed.warnings == ["No Bangladeshi mobile number found", DELIVERY_SEPARATE]


@pytest.mark.parametrize(
    "line",
    [
        "2x Jamdani Saree @ 2500 each",
        "2 x Jamdani Saree @2500",
        "2 × Jamdani Saree 2,500 tk each",
        "Jamdani Saree x2 @ ৳2500",
        "Jamdani Saree 2 pcs @ 2500/pc",
        "Jamdani Saree 2 x 2500",
        "Jamdani Saree 2500 x 2",
        "2 x Jamdani Saree @ 2500 = 5000",
        "২টা Jamdani Saree ২৫০০ টাকা করে",
        "২ টি Jamdani Saree প্রতি পিস ২,৫০০ টাকা",
        "২ x Jamdani Saree @ ২৫০০",
    ],
)
@pytest.mark.parametrize("delivery", ["Delivery charge 100", "ডেলিভারি চার্জ: ১০০ টাকা"])
def test_the_ways_a_count_and_a_price_for_one_are_written(line: str, delivery: str) -> None:
    parsed = parse(f"Name: QA Demo\nMirpur 10, Dhaka\n{line}\n{delivery}")
    assert lines(parsed) == [("Jamdani Saree", 2, 250_000)]
    assert parsed.delivery_fee_paisa == 10_000
    assert parsed.cod_amount_paisa is None


@pytest.mark.parametrize(
    ("text", "fee", "included"),
    [
        ("delivery 60 tk", 6_000, False),
        ("Delivery: 120", 12_000, False),
        ("+ 100 delivery charge", 10_000, False),
        ("ডেলিভারি চার্জ ১২০ টাকা", 12_000, False),
        ("কুরিয়ার চার্জ - ১৩০", 13_000, False),
        ("Shipping fee 80", 8_000, False),
        ("Free delivery", 0, False),
        ("ডেলিভারি ফ্রি", 0, False),
        ("Delivery charge included", None, True),
        ("ডেলিভারি চার্জ সহ", None, True),
        ("Delivery charge 100\nDelivery charge 100", 10_000, False),
    ],
)
def test_a_delivery_charge_is_never_an_item(text: str, fee: int | None, included: bool) -> None:
    parsed = parse(f"Black Abaya XL\n{text}")
    assert [item.name for item in parsed.items] == ["Black Abaya"]
    assert (parsed.delivery_fee_paisa, parsed.delivery_included) == (fee, included)
    # The charge alone is not something to collect.
    assert parsed.cod_amount_paisa is None


def test_delivery_words_that_are_not_a_charge() -> None:
    assert parse("Delivery: Mirpur 10\nBlack Abaya XL").address == "Delivery: Mirpur 10"
    assert parse("Black Abaya XL\ndelivery 2 din e").delivery_fee_paisa is None
    paid = parse("Rahim\nCash on delivery\nBlack Abaya 1250")
    assert (paid.customer_name, paid.cod_amount_paisa) == ("Rahim", 125_000)
    assert paid.delivery_fee_paisa is None
    assert parse("Cash on delivery 5100\n2 x Saree").cod_amount_paisa == 510_000
    # A price list: no single charge, and still not a product.
    unclear = parse("Delivery charge outside Dhaka 120, inside 60\nBlack Abaya XL")
    assert unclear.delivery_fee_paisa is None and DELIVERY_UNCLEAR in unclear.warnings
    assert [item.name for item in unclear.items] == ["Black Abaya"]
    two = parse("Black Abaya XL\nDelivery charge 60\nDelivery charge 120")
    assert two.delivery_fee_paisa is None and DELIVERY_UNCLEAR in two.warnings


@pytest.mark.parametrize(
    "stated", ["COD 5100", "COD: 5100", "Cash on delivery: ৳5,100", "মোট ৫১০০ টাকা"]
)
def test_a_written_cod_is_read_as_written(stated: str) -> None:
    parsed = parse(f"{FIXTURE}\n{stated}")
    assert parsed.cod_amount_paisa == 510_000
    assert parsed.confidence["amount"] == 1.0
    assert parsed.uncertain_fields == []
    assert lines(parsed) == [("Jamdani Saree", 2, 250_000)]


def test_the_cod_label_wins_over_a_total_and_a_price() -> None:
    parsed = parse("2 x Saree\nPrice: 2500\nTotal: 5000\nDelivery charge 100\nCOD: 5100")
    assert parsed.cod_amount_paisa == 510_000
    summed = parse("Total: 5000+100=5100\n2 x Saree @ 2500\nDelivery charge 100")
    assert summed.cod_amount_paisa == 510_000 and summed.uncertain_fields == []


def test_totals_that_can_be_read_two_ways_are_flagged() -> None:
    # Is the delivery charge in the ৳5,000 or not?
    total = parse("2 x Saree @ 2500 each\nDelivery charge 100\nTotal 5000")
    assert total.cod_amount_paisa == 500_000
    assert DELIVERY_SEPARATE in total.warnings and total.uncertain_fields == ["amount"]
    # For one saree or for both?
    price = parse("Saree\nQty: 2\nPrice: 2450")
    assert price.cod_amount_paisa == 245_000 and price.confidence["amount"] <= 0.25
    assert AMOUNT_UNCLEAR in price.warnings and price.uncertain_fields == ["amount"]
    taken = parse("Saree 2500\nAdvance 500\nDelivery 100")
    assert [item.name for item in taken.items] == ["Saree"]
    assert MONEY_TAKEN_OFF in taken.warnings


def test_delivery_already_in_the_total() -> None:
    whole = parse("2 x Saree\nTotal with delivery 5100")
    assert (whole.cod_amount_paisa, whole.delivery_fee_paisa) == (510_000, None)
    assert whole.delivery_included is True and whole.uncertain_fields == []
    named = parse("2 x Saree @ 2500 each\n5100 including delivery charge 100")
    assert (named.cod_amount_paisa, named.delivery_fee_paisa) == (510_000, 10_000)
    assert named.delivery_included is True


def test_several_products_keep_their_own_prices() -> None:
    expected = [("Jamdani Saree", 2, 250_000), ("Cotton Panjabi", 1, 120_000)]
    for text in (
        "2 x Jamdani Saree @ 2500 each\n1 x Cotton Panjabi @ 1200 each\nDelivery 100",
        "2 x Jamdani Saree @ 2500 each, 1 x Cotton Panjabi @ 1200 each, delivery 100",
        "2 x Jamdani Saree @ 2500 + 1 x Cotton Panjabi @ 1200 + delivery 100",
    ):
        parsed = parse(text)
        assert lines(parsed) == expected, text
        assert parsed.delivery_fee_paisa == 10_000 and parsed.cod_amount_paisa is None
    # Two bare prices are two line prices, never one of them as the COD.
    bare = parse("Abaya 1250\nBag 990")
    assert lines(bare) == [("Abaya", 1, 125_000), ("Bag", 1, 99_000)]
    assert bare.cod_amount_paisa is None and AMOUNT_NOT_WRITTEN in bare.warnings


def test_numbers_that_belong_to_the_product_stay_in_its_name() -> None:
    assert lines(parse("Name: Rahim\nPerfume 100 ml x2")) == [("Perfume 100 ml", 2, None)]
    assert lines(parse("Name: Rahim\niPhone 15 cover 350 tk")) == [("iPhone 15 cover", 1, 35_000)]
    assert lines(parse("Name: Rahim\nBedsheet 90 x 100 1500 tk")) == [
        ("Bedsheet 90 x 100", 1, 150_000)
    ]


def test_our_own_order_form_line_is_read_back_exactly() -> None:
    for name, quantity in (
        ("Soap 2 pcs pack", 3),
        ("Gift box x2", 5),
        ("Model 2050 watch @ 500 each", 20),
        ('Free delivery combo, 24" TV. Black', 1),
    ):
        parsed = parse(f"Name: Shirin\n{literal_item(name, quantity)}\nNote: call first")
        assert lines(parsed) == [(name, quantity, None)]
        assert parsed.cod_amount_paisa is None and parsed.delivery_fee_paisa is None
    chosen = parse(literal_item("Cotton Panjabi", 2, "Black / XL"))
    assert (chosen.items[0].size, chosen.items[0].color) == ("XL", "Black")


def test_an_option_with_an_inch_mark_is_read_back_exactly() -> None:
    parsed = parse(literal_item("Laptop sleeve", 2, '15"'))
    assert lines(parsed) == [("Laptop sleeve", 2, None)]


@pytest.mark.parametrize("start", ["Delivery 100", "Saree @ 2500", "advance 100", "2"])
def test_a_long_run_of_spaces_is_one_space(start: str) -> None:
    """Anybody may send a shop such a message; reading it may not hold the server up."""
    began = time.perf_counter()
    spaced = parse(f"{start}{' ' * 1500}x")
    assert time.perf_counter() - began < 5
    assert spaced.to_json() | {"source_text": ""} == parse(f"{start} x").to_json() | {
        "source_text": ""
    }


def test_a_number_too_long_to_be_money_is_not_money() -> None:
    began = time.perf_counter()
    parsed = parse(f"Saree\n{'100,' * 1500}100\nTotal: {'9' * 60}")
    assert time.perf_counter() - began < 5
    assert parsed.cod_amount_paisa is None


def test_a_model_cannot_bring_the_delivery_charge_back_as_an_item() -> None:
    answer = LlmParseOutput.model_validate(
        {
            "items": [
                {"name": "Jamdani Saree", "quantity": 2, "unit_price_paisa": 250_000},
                {"name": "Delivery charge", "quantity": 1, "unit_price_paisa": 10_000},
            ]
        }
    )
    merged = merge(parse(FIXTURE), answer)
    assert [item.name for item in merged.items] == ["Jamdani Saree"]
    assert merged.delivery_fee_paisa == 10_000


# --------------------------------------------------------------------- API ---


async def _paste(client: AsyncClient, shop: dict[str, Any], text: str) -> dict[str, Any]:
    response = await client.post("/v1/orders/parse", json={"text": text}, headers=auth_header(shop))
    assert response.status_code == 200, response.text
    return dict(response.json())


async def test_the_paste_box_prices_what_was_written(client: AsyncClient) -> None:
    shop = await signed_in_shop(client, _phone(), shop_name="Paste Shop")
    body = await _paste(client, shop, FIXTURE)
    assert [(i["name"], i["quantity"], i["unit_price_paisa"]) for i in body["items"]] == [
        ("Jamdani Saree", 2, 250_000)
    ]
    assert body["cod_amount_paisa"] is None  # not written
    pricing = body["pricing"]
    assert body["items_total_paisa"] == 500_000
    assert body["delivery_fee_paisa"] == pricing["delivery_fee_paisa"] == 10_000
    assert body["calculated_paisa"] == pricing["cod_amount_paisa"] == 510_000
    assert pricing["cod_source"] == "CATALOG"  # calculated

    written = (await _paste(client, shop, f"{FIXTURE}\nCOD 5100"))["pricing"]
    assert (written["cod_amount_paisa"], written["cod_source"]) == (510_000, "PARSED")
    assert written["delivery_fee_paisa"] == 10_000

    # ৳5,000 may leave the delivery out: kept, with the sum beside it.
    short = await _paste(client, shop, f"{FIXTURE}\nCOD 5000")
    assert short["pricing"]["cod_amount_paisa"] == 500_000
    assert short["pricing"]["cod_source"] == "PARSED"
    assert short["calculated_paisa"] == 510_000

    # ৳4,000 is nothing delivery can explain: kept, and marked.
    far = (await _paste(client, shop, f"{FIXTURE}\nCOD 4000"))["pricing"]
    assert (far["cod_amount_paisa"], far["cod_source"]) == (400_000, "CHAT_MISMATCH")
    assert "COD_MISMATCH" in far["warnings"]

    inside = await _paste(client, shop, "Name: QA Demo\n2 x Saree @ 2500 each, delivery included")
    assert inside["pricing"]["cod_amount_paisa"] == 500_000
    assert inside["pricing"]["delivery_fee_paisa"] == 0
    assert inside["delivery_included"] is True

    two = (await _paste(client, shop, "Saree 2500\nPanjabi 1200\nDelivery 100"))["pricing"]
    assert (two["cod_amount_paisa"], two["cod_source"]) == (380_000, "CATALOG")


async def test_a_written_price_comes_before_the_catalogue(client: AsyncClient) -> None:
    shop = await signed_in_shop(client, _phone(), shop_name="Paste Shop")
    await create_product(client, shop, name="Jamdani Saree", price_paisa=260_000)
    body = await _paste(client, shop, FIXTURE)
    assert body["items"][0]["match"]["unit_price_paisa"] == 260_000
    assert body["pricing"]["cod_amount_paisa"] == 510_000
    # With no price written the catalogue's is used, and the charge still counts once.
    listed = await _paste(client, shop, "Name: QA Demo\n2 x Jamdani Saree\nDelivery charge 100")
    assert listed["pricing"]["cod_amount_paisa"] == 530_000
