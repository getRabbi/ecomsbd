"""The staff panel's daily work: what waits, finding a shop, answering, blocking, alerts."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.admin.alerts import alert_staff
from app.admin.models import PlatformAdmin, PlatformAdminRole, SupportCase
from app.auth.identities import AuthIdentity
from app.billing.models import BillingPaymentSubmission
from app.common.audit import AuditAction, AuditLog
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import utc_now
from app.db.session import system_session
from app.entitlements.catalog import PlanCode
from app.entitlements.models import Subscription
from app.entitlements.service import EntitlementResolver
from app.market.models import MarketPublicSeller, SellerMarketSettings
from app.network.service import request_access
from app.notifications.models import Notification, NotificationKind
from app.notifications.transport import MockEmailTransport
from app.tenants.models import PLATFORM_TENANT_ID, Tenant
from app.users.models import User
from tests.conftest_commerce import signed_in_shop
from tests.test_admin import (  # noqa: F401  (admin_client is a fixture)
    _provision_admin,
    admin_client,
    admin_header,
    admin_settings,
)
from tests.test_auth_flow import auth_header

pytestmark = pytest.mark.usefixtures("admin_client")

REASON = {"reason": "Written by a test"}


@pytest.fixture
def mail(monkeypatch: pytest.MonkeyPatch) -> MockEmailTransport:
    transport = MockEmailTransport()
    monkeypatch.setattr("app.api.deps._email_transport", transport)
    return transport


def _phone() -> str:
    return f"017{uuid.uuid4().int % 10**8:08d}"


async def _helper(role: PlatformAdminRole, settings: Any) -> dict[str, str]:
    token = f"INSECURE_DEV_{uuid.uuid4().hex}{uuid.uuid4().hex}"
    await _provision_admin(role, token, settings, label=f"t-{uuid.uuid4().hex[:8]}")
    return admin_header(token)


async def _owner(shop: dict[str, Any], email: str | None = None) -> uuid.UUID:
    """The shop's owner, with a verified address when one is given."""
    async with system_session("test: owner") as db:
        from app.tenants.models import TenantUser

        user_id = await db.scalar(
            sa.select(TenantUser.user_id).where(
                TenantUser.tenant_id == uuid.UUID(shop["tenant_id"])
            )
        )
        assert user_id is not None
        if email:
            db.add(
                AuthIdentity(
                    user_id=user_id,
                    provider="SUPABASE",
                    provider_subject=str(uuid.uuid4()),
                    normalized_email=email,
                    email_verified=True,
                )
            )
        return user_id


async def _case(shop: dict[str, Any], **values: Any) -> uuid.UUID:
    async with system_session("test: a case") as db:
        case = SupportCase(
            reference=f"SC-{uuid.uuid4().hex[:12]}",
            tenant_id=uuid.UUID(shop["tenant_id"]),
            case_type="FEEDBACK",
            subject="Slow page",
            detail="The courier page is slow",
            **values,
        )
        db.add(case)
        await db.flush()
        return case.id


def _waiting(body: dict[str, Any]) -> dict[str, Any]:
    return {row["key"]: row for row in body["waiting"]}


class TestHome:
    async def test_it_counts_what_waits_in_one_statement(self, client: AsyncClient) -> None:
        shop = await signed_in_shop(client, _phone())
        before = _waiting((await client.get("/v1/admin/home", headers=admin_header())).json())
        await _case(shop)
        async with system_session("test: count statements") as db:
            seen: list[str] = []
            engine = db.get_bind()

            def note(_c: Any, _cur: Any, statement: str, *_a: Any) -> None:
                seen.append(statement)

            from app.admin.auth import AdminPrincipal
            from app.admin.home import home

            sa.event.listen(engine, "before_cursor_execute", note)
            try:
                body = await home(
                    db, AdminPrincipal(admin_id=None, label="t", role=PlatformAdminRole.SUPERADMIN)
                )
            finally:
                sa.event.remove(engine, "before_cursor_execute", note)
        assert len(seen) == 1
        row = _waiting(body)["feedback"]
        assert row["count"] == before["feedback"]["count"] + 1
        assert row["oldest_at"] <= utc_now()
        assert body["numbers"]["shops"] >= 1

    async def test_a_role_sees_only_the_queues_it_may_work(
        self,
        client: AsyncClient,
        admin_settings: Any,  # noqa: F811
    ) -> None:
        support = await _helper(PlatformAdminRole.SUPPORT, admin_settings)
        answer = await client.get("/v1/admin/home", headers=support)
        assert answer.status_code == 200, answer.text
        assert {"payments", "support", "verification"} <= set(_waiting(answer.json()))
        assert (await client.get("/v1/admin/home")).status_code == 401


class TestFindingAShop:
    async def test_by_name_and_page_and_state(self, client: AsyncClient) -> None:
        mark = f"Rupa {uuid.uuid4().hex[:8]}"
        shops = [await signed_in_shop(client, _phone(), shop_name=f"{mark} {n}") for n in range(3)]
        first = await client.get(
            "/v1/admin/tenants", params={"q": mark, "limit": 2}, headers=admin_header()
        )
        rest = await client.get(
            "/v1/admin/tenants",
            params={"q": mark, "limit": 2, "offset": 2, "kind": "ALL"},
            headers=admin_header(),
        )
        names = [row["name"] for row in first.json() + rest.json()]
        assert names == [f"{mark} 2", f"{mark} 1", f"{mark} 0"]
        assert first.json()[0]["owner_masked_phone"].startswith("***")
        none = await client.get(
            "/v1/admin/tenants",
            params={"q": shops[0]["tenant_id"], "status": "SUSPENDED"},
            headers=admin_header(),
        )
        assert none.json() == []
        # A percent sign is a letter to look for, not "anything".
        everything = await client.get(
            "/v1/admin/tenants", params={"q": "%"}, headers=admin_header()
        )
        assert mark not in str(everything.json())

    async def test_by_a_whole_email_only_and_it_is_written_down(self, client: AsyncClient) -> None:
        shop = await signed_in_shop(client, _phone())
        address = f"owner-{uuid.uuid4().hex[:8]}@example.com"
        await _owner(shop, address)

        async def found(q: str) -> list[str]:
            answer = await client.get("/v1/admin/tenants", params={"q": q}, headers=admin_header())
            return [row["tenant_id"] for row in answer.json()]

        assert await found(address.upper()) == [shop["tenant_id"]]
        assert await found(address[2:]) == []
        async with system_session("test: audit") as db:
            row = await db.scalar(
                sa.select(AuditLog)
                .where(AuditLog.action == str(AuditAction.ADMIN_SEARCHED_BY_EMAIL))
                .order_by(AuditLog.created_at.desc())
                .limit(1)
            )
        assert row is not None and address not in str(row.context)

        detail = await client.get(f"/v1/admin/tenants/{shop['tenant_id']}", headers=admin_header())
        member = detail.json()["members"][0]
        assert member["masked_email"].endswith("@example.com") and address not in detail.text
        assert member["user_status"] == "ACTIVE"

    async def test_the_audit_log_is_read_by_person_action_and_shop(
        self,
        client: AsyncClient,
        admin_settings: Any,  # noqa: F811
    ) -> None:
        shop = await signed_in_shop(client, _phone(), shop_name="Audited shop")
        ops = await _helper(PlatformAdminRole.OPS, admin_settings)
        await client.get(f"/v1/admin/tenants/{shop['tenant_id']}", headers=ops)
        who = (await client.get("/v1/admin/me", headers=ops)).json()["label"]
        rows = await client.get(
            "/v1/admin/ops/audit",
            params={"who": who, "action": "admin.tenant", "staff": True},
            headers=admin_header(),
        )
        assert rows.status_code == 200, rows.text
        (row,) = rows.json()
        assert (row["admin"], row["shop_name"]) == (who, "Audited shop")
        assert row["action"] == str(AuditAction.ADMIN_TENANT_VIEWED)
        gone = await client.get(
            "/v1/admin/ops/audit", params={"who": who, "to": "2020-01-01"}, headers=admin_header()
        )
        assert gone.json() == []


class TestAnswering:
    async def test_an_answer_reaches_the_app_and_the_mailbox(
        self, client: AsyncClient, mail: MockEmailTransport
    ) -> None:
        shop = await signed_in_shop(client, _phone())
        address = f"writer-{uuid.uuid4().hex[:8]}@example.com"
        writer = await _owner(shop, address)
        case = await _case(shop, metadata_json={"user_id": str(writer), "screen": "/couriers"})
        sent = await client.post(
            f"/v1/admin/support-cases/{case}/messages",
            json={"kind": "REPLY", "body": "It is fixed now. Thank you!", "status": "RESOLVED"},
            headers=admin_header(),
        )
        assert sent.status_code == 201, sent.text
        body = sent.json()
        assert (body["status"], body["resolution"]) == ("RESOLVED", "It is fixed now. Thank you!")
        assert body["messages"][0]["delivery"] == {"in_app": True, "email": "SENT"}
        assert body["from_app"] == {"screen": "/couriers"}
        (letter,) = mail.sent
        assert letter.to_address == address and "It is fixed now" in letter.text_body
        assert "The courier page is slow" in letter.text_body

        notices = await client.get(
            "/v1/notifications", params={"lang": "en"}, headers=auth_header(shop)
        )
        mine = [n for n in notices.json()["items"] if n["kind"] == "SUPPORT_REPLY"]
        assert [n["body"] for n in mine] == ["It is fixed now. Thank you!"]

    async def test_a_note_stays_in_the_panel(
        self, client: AsyncClient, mail: MockEmailTransport
    ) -> None:
        shop = await signed_in_shop(client, _phone())
        case = await _case(shop)
        noted = await client.post(
            f"/v1/admin/support-cases/{case}/messages",
            json={"kind": "NOTE", "body": "Called them, no answer"},
            headers=admin_header(),
        )
        assert noted.json()["status"] == "INVESTIGATING"
        assert mail.sent == []
        async with system_session("test: no notice") as db:
            kinds = await db.scalars(
                sa.select(Notification.kind).where(
                    Notification.tenant_id == uuid.UUID(shop["tenant_id"])
                )
            )
            assert str(NotificationKind.SUPPORT_REPLY) not in set(kinds.all())

        listed = await client.get(
            "/v1/admin/support-cases",
            params={"tenant_id": shop["tenant_id"], "unsolved": True, "feedback": True},
            headers=admin_header(),
        )
        assert [row["shop_name"] for row in listed.json()] == ["Test Shop"]
        other = await client.get(
            "/v1/admin/support-cases",
            params={"tenant_id": shop["tenant_id"], "feedback": False},
            headers=admin_header(),
        )
        assert other.json() == []


class TestBlocking:
    async def test_a_blocked_shop_opens_for_nobody_and_comes_back_as_it_was(
        self, client: AsyncClient
    ) -> None:
        shop = await signed_in_shop(client, _phone())
        tenant_id = uuid.UUID(shop["tenant_id"])
        async with system_session("test: a public page") as db:
            db.add(
                SellerMarketSettings(
                    tenant_id=tenant_id,
                    public_page_enabled=True,
                    public_slug=f"shop-{uuid.uuid4().hex[:8]}",
                )
            )
            await db.flush()
            from app.market.projections import sync_seller

            assert await sync_seller(db, tenant_id)
        assert (await client.get("/v1/orders", headers=auth_header(shop))).status_code == 200

        async def public() -> int:
            async with system_session("test: public rows") as db:
                return int(
                    await db.scalar(
                        sa.select(sa.func.count())
                        .select_from(MarketPublicSeller)
                        .join(
                            SellerMarketSettings, SellerMarketSettings.id == MarketPublicSeller.id
                        )
                        .where(SellerMarketSettings.tenant_id == tenant_id)
                    )
                    or 0
                )

        url = f"/v1/admin/tenants/{tenant_id}"
        blocked = await client.post(f"{url}/block", json=REASON, headers=admin_header())
        assert blocked.json() == {
            "tenant_id": str(tenant_id),
            "status": "SUSPENDED",
            "changed": True,
        }
        assert (await client.get("/v1/orders", headers=auth_header(shop))).status_code == 403
        assert await public() == 0
        again = await client.post(f"{url}/block", json=REASON, headers=admin_header())
        assert again.json()["changed"] is False

        back = await client.post(f"{url}/unblock", json=REASON, headers=admin_header())
        assert back.json()["status"] == "ACTIVE"
        assert (await client.get("/v1/orders", headers=auth_header(shop))).status_code == 200
        assert await public() == 1

    async def test_a_blocked_person_is_out_and_a_reason_is_kept(self, client: AsyncClient) -> None:
        shop = await signed_in_shop(client, _phone())
        user = await _owner(shop)
        url = f"/v1/admin/users/{user}"
        assert (await client.post(f"{url}/block", json=REASON, headers=admin_header())).json()[
            "status"
        ] == "SUSPENDED"
        assert (await client.get("/v1/orders", headers=auth_header(shop))).status_code == 401
        async with system_session("test: audit") as db:
            row = await db.scalar(
                sa.select(AuditLog).where(
                    AuditLog.action == str(AuditAction.ADMIN_USER_BLOCKED),
                    AuditLog.entity_id == str(user),
                )
            )
            assert row is not None and row.reason == REASON["reason"]
        await client.post(f"{url}/unblock", json=REASON, headers=admin_header())
        async with system_session("test: back") as db:
            person = await db.get(User, user)
            assert person is not None and person.is_active

    async def test_only_a_superadmin_and_never_without_a_reason(
        self,
        client: AsyncClient,
        admin_settings: Any,  # noqa: F811
    ) -> None:
        shop = await signed_in_shop(client, _phone())
        url = f"/v1/admin/tenants/{shop['tenant_id']}/block"
        for role in (PlatformAdminRole.OPS, PlatformAdminRole.SUPPORT):
            helper = await _helper(role, admin_settings)
            assert (await client.post(url, json=REASON, headers=helper)).status_code == 403
        assert (
            await client.post(url, json={"reason": "no"}, headers=admin_header())
        ).status_code == 422
        platform = f"/v1/admin/tenants/{PLATFORM_TENANT_ID}/block"
        assert (await client.post(platform, json=REASON, headers=admin_header())).status_code == 404


class TestAlerts:
    async def test_a_payment_is_told_to_those_who_decide_it(
        self, client: AsyncClient, mail: MockEmailTransport
    ) -> None:
        shop = await signed_in_shop(client, _phone(), shop_name="Paying shop")
        boss, helper = (f"{n}-{uuid.uuid4().hex[:8]}@example.com" for n in ("boss", "helper"))
        async with system_session("test: a payment and two people") as db:
            for address, role in ((boss, "SUPERADMIN"), (helper, "SUPPORT")):
                db.add(PlatformAdmin(label=address, email=address, role=role))
            payment = BillingPaymentSubmission(
                tenant_id=uuid.UUID(shop["tenant_id"]),
                plan_code="starter",
                months=1,
                amount_paisa=49_900,
                method="BKASH",
                payer_number_masked="017*****678",
                payer_key="k",
                trx_id=uuid.uuid4().hex[:10].upper(),
                state="SUBMITTED",
                purpose="PLAN",
            )
            db.add(payment)
            await db.flush()
            payment_id, trx = payment.id, payment.trx_id
        await alert_staff("PAYMENT", payment_id)
        to = [m.to_address for m in mail.sent]
        assert boss in to and helper not in to
        letter = next(m for m in mail.sent if m.to_address == boss)
        assert "Paying shop" in letter.subject and "৳499" in letter.text_body
        assert trx not in letter.text_body
        # A busy hour sends one e-mail, not one for each payment.
        sent = len(mail.sent)
        await alert_staff("PAYMENT", payment_id)
        assert len(mail.sent) == sent
        assert await alert_staff("PAYMENT", uuid.uuid4()) == "GONE"

    async def test_asking_for_verification_raises_one_alert(self, client: AsyncClient) -> None:
        shop = await signed_in_shop(client, _phone())
        tenant_id = uuid.UUID(shop["tenant_id"])
        user = await _owner(shop)
        async with system_session("test: ask") as db:
            tenant = await db.get(Tenant, tenant_id)
            assert tenant is not None
            for _ in range(2):
                await request_access(
                    db, tenant, user_id=user, note=None, platform_tenant_id=PLATFORM_TENANT_ID
                )
        async with system_session("test: events") as db:
            events = await db.scalars(
                sa.select(OutboxEvent).where(
                    OutboxEvent.topic == str(OutboxTopic.STAFF_ALERT),
                    OutboxEvent.tenant_id == tenant_id,
                )
            )
            assert [e.payload["kind"] for e in events.all()] == ["VERIFICATION"]


class TestPlans:
    async def _plan(self, tenant_id: uuid.UUID) -> tuple[str, Subscription]:
        async with system_session("test: the plan") as db:
            row = await db.scalar(
                sa.select(Subscription).where(Subscription.tenant_id == tenant_id)
            )
            assert row is not None
            return str(EntitlementResolver.resolve(row, at=utc_now()).plan), row

    async def _paid(self, client: AsyncClient, plan: PlanCode, **values: Any) -> uuid.UUID:
        shop = await signed_in_shop(client, _phone())
        tenant_id = uuid.UUID(shop["tenant_id"])
        row = {
            "plan_code": str(plan),
            "status": "ACTIVE",
            "source": "manual_admin",
            "current_period_end": utc_now() + timedelta(days=20),
            "grace_until": utc_now() + timedelta(days=23),
        } | values
        async with system_session("test: a plan") as db:
            # A new shop has its row already, on Free.
            await db.execute(
                sa.update(Subscription).where(Subscription.tenant_id == tenant_id).values(**row)
            )
        return tenant_id

    async def test_a_cheaper_plan_keeps_the_end_and_free_ends_it_now(
        self, client: AsyncClient
    ) -> None:
        tenant_id = await self._paid(client, PlanCode.PRO)
        _, before = await self._plan(tenant_id)
        url = f"/v1/admin/plans/{tenant_id}/lower"

        lower = await client.post(url, json=REASON | {"plan": "starter"}, headers=admin_header())
        assert lower.status_code == 200, lower.text
        plan, row = await self._plan(tenant_id)
        assert (plan, row.current_period_end) == ("starter", before.current_period_end)
        same = await client.post(url, json=REASON | {"plan": "starter"}, headers=admin_header())
        assert same.status_code == 409

        stop = await client.post(url, json=REASON | {"plan": "free"}, headers=admin_header())
        assert stop.json()["status"] == "CANCELLED"
        plan, row = await self._plan(tenant_id)
        # The grace does not keep it alive, and what the shop can read holds no staff words.
        assert (plan, row.grace_until) == ("free", None)
        assert row.status_reason == "Changed by ecomsbd support"
        again = await client.post(url, json=REASON | {"plan": "free"}, headers=admin_header())
        assert again.status_code == 409

        async with system_session("test: written down and told") as db:
            written = await db.scalars(
                sa.select(AuditLog)
                .where(
                    AuditLog.tenant_id == tenant_id,
                    AuditLog.action == str(AuditAction.ADMIN_PLAN_LOWERED),
                )
                .order_by(AuditLog.created_at)
            )
            assert [(r.reason, r.context["from"], r.context["to"]) for r in written] == [
                (REASON["reason"], "pro", "starter"),
                (REASON["reason"], "starter", "free"),
            ]
            told = await db.scalars(
                sa.select(OutboxEvent.payload).where(
                    OutboxEvent.tenant_id == tenant_id,
                    OutboxEvent.topic == str(OutboxTopic.PLAN_RENEWAL_DUE),
                )
            )
            assert sorted(p["event"] for p in told) == ["ENDED", "LOWERED"]

    async def test_a_trial_can_be_stopped(self, client: AsyncClient) -> None:
        tenant_id = await self._paid(
            client,
            PlanCode.STARTER,
            status="TRIAL",
            trial_end=utc_now() + timedelta(days=5),
            current_period_end=None,
            grace_until=None,
        )
        assert (await self._plan(tenant_id))[0] == "starter"
        stop = await client.post(
            f"/v1/admin/plans/{tenant_id}/lower",
            json=REASON | {"plan": "free"},
            headers=admin_header(),
        )
        assert stop.status_code == 200, stop.text
        assert (await self._plan(tenant_id))[0] == "free"

    async def test_what_play_charges_for_stays_and_only_a_superadmin_may(
        self, client: AsyncClient, settings: Any
    ) -> None:
        tenant_id = await self._paid(client, PlanCode.PRO, source="play")
        url, body = f"/v1/admin/plans/{tenant_id}/lower", REASON | {"plan": "free"}
        assert (await client.post(url, json=body, headers=admin_header())).status_code == 409
        for role in (PlatformAdminRole.SUPPORT, PlatformAdminRole.OPS):
            helper = await _helper(role, settings)
            assert (await client.post(url, json=body, headers=helper)).status_code == 403
        no_reason = await client.post(url, json={"plan": "free"}, headers=admin_header())
        assert no_reason.status_code == 422
        assert (await self._plan(tenant_id))[0] == "pro"
