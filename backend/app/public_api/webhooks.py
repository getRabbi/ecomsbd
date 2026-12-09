"""Signed, at-least-once webhook delivery. Consumers dedupe by event ID."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import time
import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_vault
from app.common.audit import AuditAction, record_audit
from app.common.outbox import OutboxEvent
from app.core.clock import utc_now
from app.core.context import ActorType, RequestContext, clear_context, set_context
from app.core.errors import ValidationError
from app.core.ids import new_id
from app.db.session import session_scope, system_session
from app.public_api.models import WebhookAttempt, WebhookDelivery, WebhookEndpoint

TOPICS = frozenset(
    {
        "order.created",
        "order.updated",
        "order.status_changed",
        "order.confirmed",
        "order.cancelled",
        "order.booked",
        "order.fulfilled",
        "tracking.assigned",
        "order.delivered",
        "order.returned",
        "consignment.status_changed",
        "inventory.updated",
        "product.updated",
        "import.committed",
        # Sent only by a workflow's "trigger webhook" step (V3.4).
        "automation.workflow",
        # V5 WP-M2.1: a creator contract on one of the shop's deals. Scheduled
        # by the market.contract.changed handler (schedule_market_webhook),
        # never at enqueue: a creator's session cannot write the seller's rows.
        "market.contract.started",
        "market.contract.ended",
        # V5 WP-M3.3: commissions on the shop's orders (market.commission.changed).
        "market.order.attributed",
        "market.commission.earned",
        "market.commission.released",
        "market.commission.voided",
        # V6 WP-H6.4: the shop's creator campaigns and hires (app.hires.webhooks).
        "hire.campaign.approved",
        "hire.campaign.rejected",
        "hire.bid.received",
        "hire.started",
        "hire.post.live",
        "hire.settled",
        "hire.ended",
        "hire.disputed",
        "hire.dispute_resolved",
    }
)
#: Payload fields a subscriber may receive. Identifiers and states only: no
#: customer data, no money, no courier credentials.
DATA_FIELDS = frozenset(
    {
        "order_id",
        "consignment_id",
        "import_id",
        "status",
        "old_status",
        "new_status",
        "from",
        "to",
        "changed",
        "provider",
        "tracking_code",
        "product_id",
        "variant_id",
        "sku",
        "stock_on_hand",
        "reason",
        "contract_id",
        "listing_id",
        "commission_id",
        "campaign_id",
        "bid_id",
        "hire_id",
    }
)


def public_topics(topic: str, payload: dict[str, Any]) -> list[str]:
    """The public topics one internal event announces.

    The first keeps the internal event's own id; each derived topic gets its
    own stable id, so a subscriber deduping by event id sees each exactly once.
    """
    if topic == "order.status_changed":
        extra = {"CONFIRMED": "order.confirmed", "CANCELLED": "order.cancelled"}
        return [topic, *([extra[payload["to"]]] if payload.get("to") in extra else [])]
    if topic == "order.booked":
        return [
            topic,
            "order.fulfilled",
            *(["tracking.assigned"] if payload.get("tracking_code") else []),
        ]
    if topic == "consignment.status_changed":
        extra = {
            "DELIVERED": "order.delivered",
            "PARTIAL_DELIVERED": "order.delivered",
            "RETURNED": "order.returned",
        }
        new = payload.get("new_status")
        return [topic, *([extra[new]] if new in extra else [])]
    return [topic] if topic in TOPICS else []


def valid_url(url: str) -> str:
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if (
            parsed.scheme != "https"
            or not host
            or parsed.port not in (None, 443)
            or parsed.username
            or parsed.password
            or parsed.fragment
            or any(c.isspace() for c in url)
        ):
            raise ValueError
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            raise ValueError
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            raise ValueError
    except ValueError as exc:
        raise ValidationError("Webhook URL must use HTTPS on a public host, port 443") from exc
    return host


async def resolve_public(host: str) -> str:
    answers = await asyncio.wait_for(
        asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM), timeout=5
    )
    addresses = {str(item[4][0]) for item in answers}
    if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
        raise ValidationError("Webhook DNS must resolve only to public addresses")
    return sorted(addresses)[0]


def signature(secret: str, body: bytes, timestamp: int) -> str:
    digest = hmac.new(
        secret.encode(), str(timestamp).encode() + b"." + body, hashlib.sha256
    ).hexdigest()
    return f"t={timestamp},v1={digest}"


def verify_signature(secret: str, body: bytes, header: str, *, now: int | None = None) -> bool:
    try:
        stamp = int(header.split(",")[0].removeprefix("t="))
        if abs((now if now is not None else int(time.time())) - stamp) > 300:
            return False
        return hmac.compare_digest(signature(secret, body, stamp), header)
    except (ValueError, IndexError):
        return False


async def post_signed(url: str, body: bytes, headers: dict[str, str]) -> int:
    host = valid_url(url)
    ip = await resolve_public(host)
    # Pin the validated IP; TLS still verifies the original hostname. No proxy,
    # redirect, or second DNS lookup can turn the request into a private one.
    target = httpx.URL(url).copy_with(host=ip)
    async with (
        httpx.AsyncClient(timeout=10, follow_redirects=False, trust_env=False) as client,
        client.stream(
            "POST",
            target,
            content=body,
            headers={**headers, "Host": host},
            extensions={"sni_hostname": host},
        ) as response,
    ):
        return response.status_code


async def create_endpoint(
    db: AsyncSession, url: str, topics: list[str]
) -> tuple[WebhookEndpoint, str]:
    """A new endpoint and its only plaintext signing secret."""
    valid_url(url)
    if not topics or set(topics) - TOPICS:
        raise ValidationError("Unknown webhook topic")
    row_id, secret = new_id(), secrets.token_urlsafe(32)
    row = WebhookEndpoint(
        id=row_id,
        url=url,
        topics=sorted(set(topics)),
        enabled=True,
        secret_enc=get_vault().encrypt(secret, context=f"webhook:{row_id}"),
    )
    db.add(row)
    await db.flush()
    await record_audit(
        db,
        AuditAction.WEBHOOK_CREATED,
        entity_type="webhook_endpoint",
        entity_id=row.id,
        context={"host": urlsplit(url).hostname, "topics": row.topics},
    )
    return row, secret


async def rotate_secret(db: AsyncSession, endpoint: WebhookEndpoint) -> str:
    """A new signing secret, effective for the next delivery. Shown once."""
    secret = secrets.token_urlsafe(32)
    endpoint.secret_enc = get_vault().encrypt(secret, context=f"webhook:{endpoint.id}")
    await db.flush()
    await record_audit(
        db,
        AuditAction.WEBHOOK_SECRET_ROTATED,
        entity_type="webhook_endpoint",
        entity_id=endpoint.id,
    )
    return secret


async def update_endpoint(
    db: AsyncSession,
    endpoint: WebhookEndpoint,
    *,
    enabled: bool | None = None,
    topics: list[str] | None = None,
) -> WebhookEndpoint:
    changed: dict[str, Any] = {}
    if topics is not None:
        if not topics or set(topics) - TOPICS:
            raise ValidationError("Unknown webhook topic")
        endpoint.topics = sorted(set(topics))
        changed["topics"] = endpoint.topics
    if enabled is not None and enabled != endpoint.enabled:
        endpoint.enabled = enabled
        changed["enabled"] = enabled
    await db.flush()
    if changed:
        await record_audit(
            db,
            AuditAction.WEBHOOK_UPDATED,
            entity_type="webhook_endpoint",
            entity_id=endpoint.id,
            context=changed,
        )
    return endpoint


def sample_event(topic: str, shop_id: str = "00000000-0000-0000-0000-000000000000") -> dict:
    """What a delivery of ``topic`` looks like. Placeholder identifiers only."""
    placeholder = "00000000-0000-0000-0000-000000000001"
    data: dict[str, Any] = {"order_id": placeholder}
    if topic.startswith("order.") and topic not in {"order.created", "order.updated"}:
        data["status"] = "CONFIRMED"
    if topic in {"order.status_changed"}:
        data.update({"from": "DRAFT", "to": "CONFIRMED"})
    if topic in {"order.booked", "order.fulfilled", "tracking.assigned"}:
        data.update({"provider": "steadfast", "tracking_code": "SF123456"})
    if topic in {"consignment.status_changed", "order.delivered", "order.returned"}:
        data.update({"consignment_id": placeholder, "old_status": "IN_TRANSIT"})
        data["new_status"] = "RETURNED" if topic == "order.returned" else "DELIVERED"
    if topic in {"inventory.updated", "product.updated"}:
        data = {"product_id": placeholder, "sku": "SKU-1", "stock_on_hand": 12}
    if topic == "import.committed":
        data = {"import_id": placeholder}
    if topic == "automation.workflow":
        data = {"reason": "my-label"}
    if topic.startswith("market.contract."):
        data = {"contract_id": placeholder, "listing_id": placeholder}
    if topic == "market.order.attributed" or topic.startswith("market.commission."):
        data = {"order_id": placeholder, "contract_id": placeholder, "commission_id": placeholder}
    if topic.startswith("hire.campaign."):
        data = {"campaign_id": placeholder, "reason": topic.rsplit(".", 1)[1].upper()}
    if topic == "hire.bid.received":
        data = {"campaign_id": placeholder, "bid_id": placeholder, "reason": "RECEIVED"}
    if topic.startswith("hire.") and not topic.startswith(("hire.campaign.", "hire.bid.")):
        data = {"hire_id": placeholder, "campaign_id": placeholder, "status": "SETTLED"}
        data["reason"] = "SETTLED"
    return {
        "id": placeholder,
        "type": topic,
        "version": "1",
        "created_at": "2026-01-01T00:00:00+00:00",
        "shop_id": shop_id,
        "data": {k: v for k, v in data.items() if k in DATA_FIELDS},
    }


async def queue_test_delivery(
    db: AsyncSession, endpoint: WebhookEndpoint, shop_id: uuid.UUID
) -> WebhookDelivery:
    event_id = new_id()
    delivery = WebhookDelivery(
        endpoint_id=endpoint.id,
        event_id=event_id,
        next_attempt_at=utc_now(),
        payload={
            "id": str(event_id),
            "version": "1",
            "type": "webhook.test",
            "created_at": utc_now().isoformat(),
            "shop_id": str(shop_id),
            "data": {"test": True},
        },
    )
    db.add(delivery)
    await db.flush()
    return delivery


async def schedule_event(db: AsyncSession, event: OutboxEvent) -> None:
    if event.tenant_id is None:
        return
    topics = public_topics(event.topic, event.payload)
    if not topics:
        return
    endpoints = (
        await db.scalars(
            sa.select(WebhookEndpoint).where(
                WebhookEndpoint.tenant_id == event.tenant_id, WebhookEndpoint.enabled.is_(True)
            )
        )
    ).all()
    data = {key: value for key, value in event.payload.items() if key in DATA_FIELDS}
    for index, topic in enumerate(topics):
        event_id = event.id if index == 0 else uuid.uuid5(event.id, topic)
        for endpoint in endpoints:
            if topic not in endpoint.topics:
                continue
            db.add(
                WebhookDelivery(
                    tenant_id=event.tenant_id,
                    endpoint_id=endpoint.id,
                    event_id=event_id,
                    payload={
                        "id": str(event_id),
                        "type": topic,
                        "version": "1",
                        "created_at": utc_now().isoformat(),
                        "shop_id": str(event.tenant_id),
                        "data": data,
                    },
                    next_attempt_at=utc_now(),
                )
            )


async def schedule_market_webhook(
    db: AsyncSession, *, tenant_id: uuid.UUID, topic: str, data: dict[str, Any], event_id: uuid.UUID
) -> int:
    """Queue ``topic`` for the shop's subscribed endpoints (a system session).

    Market events start in either party's session, so the outbox handler
    schedules the seller's deliveries here instead of at enqueue. ``event_id``
    is derived from the outbox event, so a replayed handler finds its rows.
    """
    if topic not in TOPICS:
        return 0
    endpoints = (
        await db.scalars(
            sa.select(WebhookEndpoint).where(
                WebhookEndpoint.tenant_id == tenant_id, WebhookEndpoint.enabled.is_(True)
            )
        )
    ).all()
    clean = {key: value for key, value in data.items() if key in DATA_FIELDS}
    added = 0
    for endpoint in endpoints:
        if topic not in endpoint.topics:
            continue
        exists = await db.scalar(
            sa.select(WebhookDelivery.id).where(
                WebhookDelivery.endpoint_id == endpoint.id, WebhookDelivery.event_id == event_id
            )
        )
        if exists is not None:
            continue
        db.add(
            WebhookDelivery(
                tenant_id=tenant_id,
                endpoint_id=endpoint.id,
                event_id=event_id,
                payload={
                    "id": str(event_id),
                    "type": topic,
                    "version": "1",
                    "created_at": utc_now().isoformat(),
                    "shop_id": str(tenant_id),
                    "data": clean,
                },
                next_attempt_at=utc_now(),
            )
        )
        added += 1
    return added


async def deliver(tenant_id: uuid.UUID, delivery_id: uuid.UUID) -> None:
    token = set_context(
        RequestContext(
            trace_id=uuid.uuid4().hex,
            tenant_id=tenant_id,
            actor_type=ActorType.SYSTEM,
            job_name="webhooks",
        )
    )
    try:
        async with session_scope() as db:
            row = await db.scalar(
                sa.select(WebhookDelivery)
                .where(WebhookDelivery.id == delivery_id)
                .with_for_update()
            )
            if not row or row.status not in {"PENDING", "RETRY"} or row.next_attempt_at > utc_now():
                return
            endpoint = await db.scalar(
                sa.select(WebhookEndpoint)
                .where(WebhookEndpoint.id == row.endpoint_id)
                .with_for_update()
            )
            if endpoint is None or not endpoint.enabled:
                row.status = "DISABLED"
                return
            body = json.dumps(
                row.payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode()
            secret = get_vault().decrypt(endpoint.secret_enc, context=f"webhook:{endpoint.id}")
            stamp = int(time.time())
            status, error = None, None
            try:
                status = await post_signed(
                    endpoint.url,
                    body,
                    {
                        "Content-Type": "application/json",
                        "X-Ecomsbd-Signature": signature(secret, body, stamp),
                        "X-Ecomsbd-Event-Id": str(row.event_id),
                        "X-Ecomsbd-Delivery-Id": str(row.id),
                    },
                )
            except (httpx.HTTPError, OSError, TimeoutError, ValidationError):
                error = "DESTINATION_UNAVAILABLE_OR_UNSAFE"
            row.attempts += 1
            row.last_status, row.last_error = status, error
            row.status = (
                "DELIVERED"
                if status and 200 <= status < 300
                else ("FAILED" if row.attempts >= 6 else "RETRY")
            )
            row.next_attempt_at = utc_now() + timedelta(seconds=min(3600, 30 * 2**row.attempts))
            db.add(WebhookAttempt(delivery_id=row.id, status_code=status, error=error))
    finally:
        clear_context(token)


async def dispatch_webhooks(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    async with system_session("outbound webhooks: due IDs") as db:
        rows = (
            await db.execute(
                sa.select(WebhookDelivery.tenant_id, WebhookDelivery.id)
                .where(
                    WebhookDelivery.status.in_(["PENDING", "RETRY"]),
                    WebhookDelivery.next_attempt_at <= utc_now(),
                )
                .order_by(WebhookDelivery.next_attempt_at)
                .limit(25)
            )
        ).all()
    for tenant_id, delivery_id in rows:
        await deliver(tenant_id, delivery_id)
    return {"processed": len(rows)}
