"""``product_events``: one row per funnel step a shop reaches.

A row carries no personal data. ``props`` holds only allow-listed codes and
counts (see :func:`app.product_events.service.clean_props`), never a phone
number, a name, an address or message text.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import utc_now
from app.db.base import Base, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, JSONColumn, TZDateTime

__all__ = [
    "CREATOR_FUNNEL_STEPS",
    "FUNNEL_STEPS",
    "NETWORK_EVENTS",
    "ONCE_PER_SHOP",
    "SITE_FUNNEL_STEPS",
    "ProductEvent",
    "ProductEventName",
    "funnel_steps",
]


class ProductEventName(StrEnum):
    SHOP_CREATED = "shop_created"
    FIRST_ORDER = "first_order"
    FIRST_COURIER_CONNECTED = "first_courier_connected"
    FIRST_BOOKING = "first_booking"
    FIRST_PAYOUT_IMPORT = "first_payout_import"
    FIRST_RECONCILE = "first_reconcile"
    FIRST_CAPTURE = "first_capture"
    FIRST_CONFIRMATION_CALL = "first_confirmation_call"
    FIRST_AUTOPILOT_ORDER = "first_autopilot_order"
    PLAN_PAID = "plan_paid"
    WEEKLY_ACTIVE = "weekly_active"
    # V5 WP-M6.2: the marketplace funnel. Both kinds are tenants (ADR 0006):
    # a seller and a creator each reach first_contract once, and so on.
    FIRST_LISTING = "first_listing"
    FIRST_CONTRACT = "first_contract"
    FIRST_ATTRIBUTED_ORDER = "first_attributed_order"
    FIRST_DELIVERED_COMMISSION = "first_delivered_commission"
    FIRST_SETTLEMENT = "first_settlement"
    CREATOR_CREATED = "creator_created"
    CREATOR_ONBOARDED = "creator_onboarded"
    # WP-S7: the public site and role-based sign-up. The first three are
    # anonymous (``POST /v1/public/site-events``) and sit in the platform
    # workspace; ``signup_*`` and ``creator_waitlist_joined`` carry the user.
    # The brief's ``first_deal`` and ``first_take`` are ``first_listing`` and a
    # creator's ``first_contract``.
    LANDING_VIEW = "landing_view"
    CTA_CLICK = "cta_click"
    SIGNUP_STARTED = "signup_started"
    SIGNUP_COMPLETED = "signup_completed"
    CREATOR_WAITLIST_JOINED = "creator_waitlist_joined"
    EARLY_ACCESS_REQUESTED = "early_access_requested"
    BUSINESS_DASHBOARD_ENABLED = "business_dashboard_enabled"
    FIRST_HIRE = "first_hire"
    # WP "Two personas, one key" (brief B5), first-party only. ``props.kind`` is
    # ``seller`` or ``creator``; ``profile_strength`` carries ``props.bucket``.
    NETWORK_ACCESS_REQUESTED = "network_access_requested"
    NETWORK_ACCESS_APPROVED = "network_access_approved"
    EXPLORE_PROFILE_VIEWED = "explore_profile_viewed"
    SHORTLIST_SAVED = "shortlist_saved"
    INVITE_LINK_CREATED = "invite_link_created"
    INVITED_CREATOR_SIGNED_UP = "invited_creator_signed_up"
    PROFILE_STRENGTH = "profile_strength"


#: The marketplace steps both kinds reach (seller and creator alike).
_MARKET_STEPS: tuple[ProductEventName, ...] = (
    ProductEventName.FIRST_CONTRACT,
    ProductEventName.FIRST_ATTRIBUTED_ORDER,
    ProductEventName.FIRST_DELIVERED_COMMISSION,
    ProductEventName.FIRST_SETTLEMENT,
)

#: WP-S7: the site and sign-up funnel, outside the per-workspace funnels.
SITE_FUNNEL_STEPS: tuple[ProductEventName, ...] = (
    ProductEventName.LANDING_VIEW,
    ProductEventName.CTA_CLICK,
    ProductEventName.SIGNUP_STARTED,
    ProductEventName.SIGNUP_COMPLETED,
    ProductEventName.CREATOR_WAITLIST_JOINED,
    ProductEventName.EARLY_ACCESS_REQUESTED,
    ProductEventName.BUSINESS_DASHBOARD_ENABLED,
    ProductEventName.FIRST_HIRE,
)

#: WP "Two personas": network events, counted on their own (not funnel steps).
NETWORK_EVENTS: tuple[ProductEventName, ...] = (
    ProductEventName.NETWORK_ACCESS_REQUESTED,
    ProductEventName.NETWORK_ACCESS_APPROVED,
    ProductEventName.EXPLORE_PROFILE_VIEWED,
    ProductEventName.SHORTLIST_SAVED,
    ProductEventName.INVITE_LINK_CREATED,
    ProductEventName.INVITED_CREATOR_SIGNED_UP,
    ProductEventName.PROFILE_STRENGTH,
)

#: Funnel order for ``GET /v1/admin/ops/funnel`` (shops): the V4 steps, then
#: the marketplace (a first live listing, then the shared steps).
FUNNEL_STEPS: tuple[ProductEventName, ...] = (
    *(
        name
        for name in ProductEventName
        if name
        not in {
            ProductEventName.FIRST_LISTING,
            ProductEventName.CREATOR_CREATED,
            ProductEventName.CREATOR_ONBOARDED,
            *_MARKET_STEPS,
            *SITE_FUNNEL_STEPS,
            *NETWORK_EVENTS,
        }
    ),
    ProductEventName.FIRST_LISTING,
    *_MARKET_STEPS,
)

#: ``GET /v1/admin/ops/funnel?kind=CREATOR``: a workspace, onboarding done
#: (the creator's "first listing"), then the shared steps.
CREATOR_FUNNEL_STEPS: tuple[ProductEventName, ...] = (
    ProductEventName.CREATOR_CREATED,
    ProductEventName.CREATOR_ONBOARDED,
    *_MARKET_STEPS,
)


def funnel_steps(kind: str) -> tuple[ProductEventName, ...]:
    return CREATOR_FUNNEL_STEPS if kind == "CREATOR" else FUNNEL_STEPS


#: Events a shop reaches at most once. Their dedupe key is constant, so the
#: unique ``(tenant_id, name, dedupe_key)`` constraint acts as a unique
#: ``(tenant_id, name)`` for them.
ONCE_PER_SHOP: frozenset[ProductEventName] = frozenset(
    name
    for name in ProductEventName
    if name
    in {
        ProductEventName.SHOP_CREATED,
        ProductEventName.CREATOR_CREATED,
        ProductEventName.CREATOR_ONBOARDED,
    }
    or name.value.startswith("first_")
)


class ProductEvent(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "product_events"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "name", "dedupe_key", name="uq_product_events_dedupe"),
        sa.Index("ix_product_events_name_occurred", "name", "occurred_at"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    name: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    #: ``once`` for once-per-shop events, the ISO week for ``weekly_active``,
    #: the payment reference for ``plan_paid``.
    dedupe_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False, default=utc_now)
    props: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
