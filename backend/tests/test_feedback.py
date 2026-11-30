"""Seller feedback, "Feedback pathan" (launch run 19).

``POST /v1/feedback`` from any member: stored as a FEEDBACK support case with
the screen, app version and platform; an optional PNG/JPEG screenshot in R2;
one push to the operator (a notification in ``FEEDBACK_NOTIFY_TENANT_ID``);
``GET /v1/admin/feedback`` lists them.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.admin.models import SupportCase
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.config import reset_settings_cache
from app.db.session import system_session
from app.feedback.service import DAILY_LIMIT, inspect_screenshot
from app.notifications.models import Notification, NotificationKind
from app.notifications.templates import render
from tests.conftest_commerce import signed_in_shop
from tests.test_admin import BOOTSTRAP_TOKEN, admin_header
from tests.test_auth_flow import auth_header

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def _phone() -> str:
    return f"017{uuid.uuid4().int % 100_000_000:08d}"


class Store:
    def __init__(self) -> None:
        self.files: dict[str, tuple[bytes, str]] = {}

    async def put(self, key: str, content: bytes, content_type: str = "") -> None:
        self.files[key] = (content, content_type)

    async def get(self, key: str) -> bytes:
        return self.files[key][0]


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    from app.common import object_storage

    found = Store()

    class FakeStorage:
        def __init__(self, _settings: Any) -> None:
            pass

        put = staticmethod(found.put)
        get = staticmethod(found.get)

    monkeypatch.setattr(object_storage, "ObjectStorage", FakeStorage)
    return found


@pytest.fixture
def admin_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    import json

    monkeypatch.setenv("ADMIN_API_TOKENS", json.dumps([BOOTSTRAP_TOKEN]))
    for name in ("R2_ENDPOINT_URL", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(
            name, "https://r2.example.test" if name == "R2_ENDPOINT_URL" else "x" * 12
        )

    def operator(tenant_id: str | None) -> None:
        if tenant_id is None:
            monkeypatch.delenv("FEEDBACK_NOTIFY_TENANT_ID", raising=False)
        else:
            monkeypatch.setenv("FEEDBACK_NOTIFY_TENANT_ID", tenant_id)
        reset_settings_cache()

    reset_settings_cache()
    try:
        yield operator
    finally:
        monkeypatch.undo()
        reset_settings_cache()


async def _send(client: AsyncClient, shop: dict[str, Any], text: str, **extra: Any) -> Any:
    files = {}
    screenshot = extra.pop("screenshot", None)
    if screenshot is not None:
        files["screenshot"] = ("shot.png", screenshot, "image/png")
    data = {"text": text, **extra}
    return await client.post(
        "/v1/feedback", data=data, files=files or None, headers=auth_header(shop)
    )


def test_a_screenshot_is_a_png_or_jpeg_by_its_bytes() -> None:
    from app.core.errors import ValidationError

    assert inspect_screenshot(PNG) == ("image/png", "png")
    assert inspect_screenshot(JPEG) == ("image/jpeg", "jpg")
    with pytest.raises(ValidationError):
        inspect_screenshot(b"GIF89a....")
    with pytest.raises(ValidationError):
        inspect_screenshot(PNG + b"\x00" * (2 * 1024 * 1024))


def test_the_operator_push_names_the_shop_in_both_languages() -> None:
    params = {"reference": "SC-20261130-0001", "shop": "Rupa", "excerpt": "Courier page slow"}
    en = render(NotificationKind.SELLER_FEEDBACK, params, "en")
    bn = render(NotificationKind.SELLER_FEEDBACK, params, "bn")
    assert en == ("New feedback: Rupa", "SC-20261130-0001 · Courier page slow")
    assert bn is not None and bn[0].startswith("নতুন ফিডব্যাক")


async def test_feedback_is_stored_with_its_context_and_pushed_to_the_operator_once(
    client: AsyncClient, admin_env: Any, store: Store
) -> None:
    operator_shop = await signed_in_shop(client, _phone())
    admin_env(operator_shop["tenant_id"])
    seller = await signed_in_shop(client, _phone())
    response = await _send(
        client,
        seller,
        "  The courier page is slow when I book 20 orders.  ",
        screen="/orders/book",
        app_version="3.1.0+314",
        platform="android",
        screenshot=PNG,
    )
    assert response.status_code == 201, response.text
    reference = response.json()["reference"]
    assert reference.startswith("SC-")

    async with system_session("test: feedback row") as db:
        case = await db.scalar(sa.select(SupportCase).where(SupportCase.reference == reference))
        assert case is not None and case.case_type == "FEEDBACK"
        assert case.tenant_id == uuid.UUID(seller["tenant_id"])
        assert case.detail == "The courier page is slow when I book 20 orders."
        meta = case.metadata_json
        assert (meta["screen"], meta["app_version"], meta["platform"]) == (
            "/orders/book",
            "3.1.0+314",
            "android",
        )
        assert meta["screenshot_key"] == f"feedback/{seller['tenant_id']}/{case.id}.png"
        (event,) = (
            await db.scalars(
                sa.select(OutboxEvent).where(
                    OutboxEvent.topic == str(OutboxTopic.FEEDBACK_RECEIVED),
                    OutboxEvent.tenant_id == uuid.UUID(seller["tenant_id"]),
                )
            )
        ).all()
    assert store.files[meta["screenshot_key"]] == (PNG, "image/png")

    import app.feedback.jobs  # noqa: F401  (registers the handler, as the worker does)
    from app.worker.jobs import HANDLERS

    for _ in range(2):  # a retried event pushes once
        async with system_session("test: handler") as db:
            await HANDLERS[event.topic](db, event)
    async with system_session("test: operator notification") as db:
        notes = (
            await db.scalars(
                sa.select(Notification).where(
                    Notification.tenant_id == uuid.UUID(operator_shop["tenant_id"]),
                    Notification.kind == str(NotificationKind.SELLER_FEEDBACK),
                )
            )
        ).all()
    assert len(notes) == 1 and reference in notes[0].body

    listed = await client.get("/v1/admin/feedback", headers=admin_header())
    assert listed.status_code == 200, listed.text
    item = next(row for row in listed.json() if row["reference"] == reference)
    assert item["has_screenshot"] is True and item["platform"] == "android"
    assert item["text"] == "The courier page is slow when I book 20 orders."
    shot = await client.get(f"/v1/admin/feedback/{item['id']}/screenshot", headers=admin_header())
    assert shot.status_code == 200 and shot.content == PNG
    assert (await client.get("/v1/admin/feedback")).status_code in (401, 403)


async def test_bad_input_is_refused_and_a_member_is_limited_per_day(
    client: AsyncClient, admin_env: Any, store: Store
) -> None:
    admin_env(None)
    shop = await signed_in_shop(client, _phone())
    assert (await _send(client, shop, "ok")).status_code == 422  # too short
    assert (await _send(client, shop, "x" * 2001)).status_code == 422
    bad = await _send(client, shop, "A screenshot that is not one", screenshot=b"GIF89a")
    assert bad.status_code == 422
    # Unknown context values are dropped, not stored.
    odd = await _send(client, shop, "Hello team", screen="<script>", platform="toaster")
    assert odd.status_code == 201
    async with system_session("test: odd") as db:
        case = await db.scalar(
            sa.select(SupportCase).where(SupportCase.reference == odd.json()["reference"])
        )
        assert case is not None
        assert (case.metadata_json["screen"], case.metadata_json["platform"]) == (None, None)
    for n in range(DAILY_LIMIT - 1):
        assert (await _send(client, shop, f"Note number {n}")).status_code == 201
    limited = await _send(client, shop, "One too many")
    assert limited.status_code == 429
