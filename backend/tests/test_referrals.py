"""Shop referrals (V4 WP7.4; the reward since the fees program P4).

What must hold:

*   off unless ``referrals_enabled`` is on and a referral promotion runs;
*   a shop's code is made once; another shop joins with it before its first settled creator
    deal — never its own, a shop with the same owner, the shop it referred, or a shop that
    is not active; the same code again is a 200 repeat; a creator's ``@handle`` works too;
*   when the new shop settles a deal of the promotion's minimum with a creator it is not
    linked to, both shops get one deal at the lower fee, once, however often the job runs;
*   shops run by the same people get nothing, and nothing is promised beyond the budget.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.audit import AuditAction, AuditLog
from app.common.feature_flags import _DEFAULTS, FlagKey
from app.core.clock import utc_now
from app.core.errors import ValidationError
from app.creators.models import CreatorProfile, MarketReferral
from app.db.session import system_session
from app.market_ledger.models import MarketStatement, StatementState
from app.notifications.models import Notification, NotificationKind
from app.promotions.models import Promotion, PromotionClaim, PromotionStatus
from app.referrals.models import Referral
from app.referrals.rewards import reward_due
from app.referrals.service import CODE_LENGTH, new_code, normalise_code
from app.tenants.models import Tenant, TenantStatus, TenantUser
from app.tenants.roles import TenantRole
from tests.conftest_commerce import signed_in_shop
from tests.test_auth_flow import auth_header
from tests.test_manual_payments import _another_phone, _rows
from tests.test_market_deals import _ready
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)
from tests.test_team import _member_session

REFERRALS = "/v1/referrals"


OFFER = uuid.UUID("00000000-0000-0000-0000-0000000c0003")


@pytest.fixture
async def referrals_on(settings: Any) -> AsyncIterator[None]:
    """The flag and the seeded promotion, switched on as an admin would."""
    from tests.conftest import _global_flag_on

    await _offer(PromotionStatus.ACTIVE)
    async for _ in _global_flag_on(settings, str(FlagKey.REFERRALS_ENABLED)):
        yield
    await _offer(PromotionStatus.DRAFT)


async def _offer(status: PromotionStatus, **values: Any) -> None:
    await _system(
        lambda db: db.execute(
            sa.update(Promotion).where(Promotion.id == OFFER).values(status=str(status), **values)
        )
    )


async def _system(work: Any) -> Any:
    async with system_session("test: referral fixture") as db:
        return await work(db)


async def _code(client: AsyncClient, shop: dict[str, Any]) -> str:
    made = await client.post(f"{REFERRALS}/code", headers=auth_header(shop))
    assert made.status_code in (200, 201), made.text
    return str(made.json()["code"])


async def _apply(client: AsyncClient, shop: dict[str, Any], code: str) -> Any:
    return await client.post(f"{REFERRALS}/apply", json={"code": code}, headers=auth_header(shop))


async def _pair(client: AsyncClient, unique_phone: str) -> tuple[dict, dict, str]:
    """Shop A's code, applied by shop B."""
    referrer = await signed_in_shop(client, unique_phone, shop_name="Referrer Shop")
    referred = await signed_in_shop(client, _another_phone(), shop_name="Joined Shop Nine")
    code = await _code(client, referrer)
    joined = await _apply(client, referred, code)
    assert joined.status_code == 201, joined.text
    return referrer, referred, code


async def _settled(shop: dict[str, Any], paisa: int, creator: uuid.UUID | None = None) -> None:
    """The shop paid a creator: one settled weekly statement."""
    now = utc_now()

    async def work(db: Any) -> None:
        other = creator
        if other is None:
            row = Tenant(name="Paid Creator", business_category="CLOTHING")
            db.add(row)
            await db.flush()
            other = row.id
        db.add(
            MarketStatement(
                seller_tenant_id=uuid.UUID(shop["tenant_id"]),
                creator_tenant_id=other,
                period_start=now - timedelta(days=7),
                period_end=now,
                due_at=now,
                state=str(StatementState.SETTLED),
                confirmed_at=now,
                gross_paisa=paisa,
            )
        )

    await _system(work)


async def _claims(shop: dict[str, Any]) -> list[PromotionClaim]:
    return await _rows(PromotionClaim, PromotionClaim.tenant_id == uuid.UUID(shop["tenant_id"]))


async def _hour() -> None:
    await reward_due(utc_now() + timedelta(minutes=1))


async def _referral(referred_tenant_id: uuid.UUID) -> Referral:
    (row,) = await _rows(Referral, Referral.referred_tenant_id == referred_tenant_id)
    return row


# ----------------------------------------------------------------- units ---


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("abcd2345", "ABCD2345"), (" ABCD-2345 ", "ABCD2345"), ("abcd২৩৪৫", "ABCD2345")],
)
def test_a_code_is_normalised(raw: str, expected: str):
    assert normalise_code(raw) == expected


@pytest.mark.parametrize("raw", ["", "ABC", "ABCD23456", "ABCD0123", "ABCDIL23", None])
def test_a_malformed_code_is_refused(raw: str | None):
    with pytest.raises(ValidationError) as caught:
        normalise_code(raw)
    assert caught.value.details["code"] == "REFERRAL_CODE_INVALID"


def test_new_codes_have_no_lookalike_characters():
    for _ in range(200):
        code = new_code()
        assert len(code) == CODE_LENGTH and normalise_code(code) == code
        assert not set(code) & set("01OIL")


def test_the_flag_is_off_by_default():
    assert _DEFAULTS[FlagKey.REFERRALS_ENABLED] is False


# ---------------------------------------------------------- availability ---


async def test_referrals_are_off_by_default_and_say_nothing(client: AsyncClient, unique_phone: str):
    shop = await signed_in_shop(client, unique_phone)
    seen = await client.get(REFERRALS, headers=auth_header(shop))
    assert seen.status_code == 200
    assert seen.json() == {
        "available": False,
        "unavailable_reason": "FEATURE_OFF",
        "credit_days": 0,
        "reward": None,
        "code": None,
        "referred_by": None,
        "referrals": [],
    }
    refused = await client.post(f"{REFERRALS}/code", headers=auth_header(shop))
    assert refused.status_code == 403
    assert refused.json()["details"]["code"] == "REFERRALS_UNAVAILABLE"


async def test_without_a_running_offer_there_is_nothing_to_share(
    client: AsyncClient, unique_phone: str, settings: Any
):
    from tests.conftest import _global_flag_on

    shop = await signed_in_shop(client, unique_phone)
    async for _ in _global_flag_on(settings, str(FlagKey.REFERRALS_ENABLED)):
        seen = (await client.get(REFERRALS, headers=auth_header(shop))).json()
        assert (seen["available"], seen["unavailable_reason"]) == (False, "NO_OFFER")


async def test_only_the_owner_sees_and_uses_referrals(
    client: AsyncClient, unique_phone: str, referrals_on: Any
):
    owner = await signed_in_shop(client, unique_phone)
    staff = await _member_session(client, owner, _another_phone(), TenantRole.MANAGER)
    for response in (
        await client.get(REFERRALS, headers=auth_header(staff)),
        await client.post(f"{REFERRALS}/code", headers=auth_header(staff)),
    ):
        assert response.status_code == 403


# ------------------------------------------------------------------ code ---


async def test_a_shop_gets_one_code(client: AsyncClient, unique_phone: str, referrals_on: Any):
    shop = await signed_in_shop(client, unique_phone)
    first = await client.post(f"{REFERRALS}/code", headers=auth_header(shop))
    again = await client.post(f"{REFERRALS}/code", headers=auth_header(shop))
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json() == again.json() == {"code": first.json()["code"], "credit_days": 0}
    seen = (await client.get(REFERRALS, headers=auth_header(shop))).json()
    assert (seen["available"], seen["code"], seen["referrals"]) == (
        True,
        first.json()["code"],
        [],
    )
    reward = seen["reward"]
    assert (reward["cap_paisa"], reward["min_deal_paisa"]) == (30_000, 100_000)
    assert reward["rule_bn"] and reward["ends_at"]


# ----------------------------------------------------------------- apply ---


async def test_joining_with_a_code_records_a_pending_referral_once(
    client: AsyncClient, unique_phone: str, referrals_on: Any
):
    referrer, referred, code = await _pair(client, unique_phone)
    again = await _apply(client, referred, code.lower())
    assert again.status_code == 200
    body = again.json()
    assert (body["code"], body["state"], body["credit_state"]) == (code, "PENDING", "PENDING")

    mine = (await client.get(REFERRALS, headers=auth_header(referred))).json()
    assert mine["referred_by"]["code"] == code and mine["referrals"] == []
    theirs = await client.get(REFERRALS, headers=auth_header(referrer))
    (row,) = theirs.json()["referrals"]
    assert (row["state"], row["credit_state"]) == ("PENDING", "PENDING")
    # The other shop is never named to the referrer.
    assert "Joined Shop Nine" not in theirs.text and referred["tenant_id"] not in theirs.text

    referral = await _referral(uuid.UUID(referred["tenant_id"]))
    assert referral.tenant_id == uuid.UUID(referrer["tenant_id"])
    audits = await _rows(
        AuditLog,
        AuditLog.tenant_id == uuid.UUID(referred["tenant_id"]),
        AuditLog.action == str(AuditAction.REFERRAL_APPLIED),
    )
    assert len(audits) == 1


async def test_a_code_cannot_be_used_by_the_wrong_shop(
    client: AsyncClient, unique_phone: str, referrals_on: Any
):
    first = await signed_in_shop(client, unique_phone)
    first_code = await _code(client, first)

    async def refused(shop: dict[str, Any], code: str, status: int, reason: str) -> None:
        response = await _apply(client, shop, code)
        assert response.status_code == status, response.text
        assert response.json()["details"]["code"] == reason

    await refused(first, "not-a-code", 422, "REFERRAL_CODE_INVALID")
    unknown = next(c for c in iter(new_code, None) if c != first_code)
    await refused(first, unknown, 422, "REFERRAL_CODE_UNKNOWN")
    await refused(first, first_code, 422, "REFERRAL_OWN_SHOP")

    # A referred shop cannot then refer its referrer back.
    other = await signed_in_shop(client, _another_phone())
    assert (await _apply(client, other, first_code)).status_code == 201
    await refused(first, await _code(client, other), 422, "REFERRAL_CYCLE")

    # One referral per shop.
    third = await signed_in_shop(client, _another_phone())
    await refused(other, await _code(client, third), 409, "REFERRAL_ALREADY_APPLIED")

    # A suspended shop's code works for nobody.
    async def suspend(db: Any) -> None:
        tenant = await db.get(Tenant, uuid.UUID(third["tenant_id"]))
        tenant.status = str(TenantStatus.SUSPENDED)

    late = await signed_in_shop(client, _another_phone())
    third_code = await _code(client, third)
    await _system(suspend)
    await refused(late, third_code, 422, "REFERRAL_CODE_UNKNOWN")

    # The same owner opens a second shop: no referring yourself. (Last:
    # creating it binds this session to the new shop.)
    second = await client.post(
        "/v1/tenants",
        json={"name": "Owner's Second Shop", "business_category": "CLOTHING"},
        headers=auth_header(first),
    )
    assert second.status_code == 201, second.text
    await refused({**first, **second.json()}, first_code, 422, "REFERRAL_SAME_OWNER")


async def test_a_code_is_only_for_a_shop_before_its_first_settled_deal(
    client: AsyncClient, unique_phone: str, referrals_on: Any
):
    code = await _code(client, await signed_in_shop(client, unique_phone))
    old = await signed_in_shop(client, _another_phone())
    await _settled(old, 50_000)
    response = await _apply(client, old, code)
    assert response.status_code == 409
    assert response.json()["details"]["code"] == "REFERRAL_AFTER_FIRST_DEAL"


async def test_wrong_codes_are_rate_limited(
    client: AsyncClient, unique_phone: str, referrals_on: Any
):
    shop = await signed_in_shop(client, unique_phone)
    statuses = [(await _apply(client, shop, new_code())).status_code for _ in range(11)]
    assert statuses[:10] == [422] * 10 and statuses[10] == 429


# ---------------------------------------------------------------- reward ---


async def test_the_first_large_deal_rewards_both_shops_once(
    client: AsyncClient, unique_phone: str, referrals_on: Any
):
    referrer, referred, _ = await _pair(client, unique_phone)
    await _settled(referred, 99_900)
    await _hour()
    assert await _claims(referred) == []  # under ৳1,000
    await _settled(referred, 100_000)
    await _hour()
    await _hour()
    for shop in (referrer, referred):
        (claim,) = await _claims(shop)
        assert claim.promotion_id == OFFER and claim.used_at is None
        notices = await _rows(
            Notification,
            Notification.tenant_id == uuid.UUID(shop["tenant_id"]),
            Notification.kind == str(NotificationKind.PROMOTION_UPDATE),
        )
        assert len(notices) == 1
        mine = await client.get("/v1/promotions/mine", headers=auth_header(shop))
        assert [i["from"] for i in mine.json()["items"]] == ["REWARD"]
        deal = await client.get(
            "/v1/promotions/quote?type=HIRE&amount=200000", headers=auth_header(shop)
        )
        assert (deal.json()["discount_paisa"], deal.json()["fee_paisa"]) == (20_000, 0)
    row = await _referral(uuid.UUID(referred["tenant_id"]))
    assert (row.state, row.referrer_credit_state) == ("REWARDED", "GRANTED")
    assert row.qualifying_deal is not None and row.qualifying_deal.startswith("commission:")


async def test_a_referrer_that_is_no_longer_active_gets_nothing(
    client: AsyncClient, unique_phone: str, referrals_on: Any
):
    referrer, referred, _ = await _pair(client, unique_phone)
    await _system(
        lambda db: db.execute(
            sa.update(Tenant)
            .where(Tenant.id == uuid.UUID(referrer["tenant_id"]))
            .values(status=str(TenantStatus.SUSPENDED))
        )
    )
    await _settled(referred, 150_000)
    await _hour()
    assert len(await _claims(referred)) == 1 and await _claims(referrer) == []
    row = await _referral(uuid.UUID(referred["tenant_id"]))
    assert (row.referrer_credit_state, row.referrer_hold_reason) == ("HELD", "SHOP_NOT_ACTIVE")


async def test_shops_of_the_same_people_get_nothing(
    client: AsyncClient, unique_phone: str, referrals_on: Any
):
    referrer, referred, _ = await _pair(client, unique_phone)
    me = (await client.get("/v1/me", headers=auth_header(referrer))).json()["user_id"]

    async def joins_the_other_shop(db: Any) -> None:
        db.add(
            TenantUser(
                tenant_id=uuid.UUID(referred["tenant_id"]),
                user_id=uuid.UUID(me),
                role=str(TenantRole.MANAGER),
                is_active=True,
            )
        )

    await _system(joins_the_other_shop)
    await _settled(referred, 150_000)
    await _hour()
    assert await _claims(referred) == [] and await _claims(referrer) == []
    row = await _referral(uuid.UUID(referred["tenant_id"]))
    assert (row.state, row.void_reason) == ("VOID", "LINKED")


async def test_the_reward_waits_for_the_flag_and_for_the_budget(
    client: AsyncClient, unique_phone: str, referrals_on: Any
):
    _, referred, _ = await _pair(client, unique_phone)
    await _settled(referred, 150_000)
    await _offer(PromotionStatus.PAUSED)
    await _hour()
    await _offer(PromotionStatus.ACTIVE, budget_paisa=30_000)  # enough for one shop, not two
    await _hour()
    assert await _claims(referred) == []
    await _offer(PromotionStatus.ACTIVE, budget_paisa=3_000_000)
    await _hour()
    assert len(await _claims(referred)) == 1


async def test_a_creators_handle_rewards_the_shop_and_boosts_the_creator(
    client: AsyncClient,
    unique_phone: str,
    referrals_on: Any,
    market_flags: Any,  # noqa: F811
):
    creator = await _ready(client, "Inviting Creator")
    (profile,) = await _rows(
        CreatorProfile, CreatorProfile.tenant_id == uuid.UUID(str(creator["tenant_id"]))
    )
    shop = await signed_in_shop(client, unique_phone)
    missing = await _apply(client, shop, "@nobody-here")
    assert missing.json()["details"]["code"] == "REFERRAL_CODE_UNKNOWN"
    joined = await _apply(client, shop, f"@{profile.handle}")
    assert joined.status_code == 201, joined.text
    assert (await _apply(client, shop, f"@{profile.handle}")).status_code == 200
    code = await _code(client, await signed_in_shop(client, _another_phone()))
    second = await _apply(client, shop, code)
    assert second.json()["details"]["code"] == "REFERRAL_ALREADY_APPLIED"
    # A deal with the creator who invited it counts; they are not the same people.
    await _settled(shop, 150_000, creator=profile.tenant_id)
    await _hour()
    assert len(await _claims(shop)) == 1
    (row,) = await _rows(
        MarketReferral, MarketReferral.referred_tenant_id == uuid.UUID(shop["tenant_id"])
    )
    assert row.state == "REWARDED" and row.reward_until is not None
    mine = (await client.get(REFERRALS, headers=auth_header(shop))).json()["referred_by"]
    assert (mine["code"], mine["credit_state"]) == (f"@{profile.handle}", "GRANTED")
