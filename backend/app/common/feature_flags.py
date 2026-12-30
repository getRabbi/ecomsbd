"""Feature flags.

Master spec section 45: flags can be global, per tenant, or a percentage
rollout, and a provider outage must be survivable without shipping a new app
version.

Percentage rollout is deterministic — the same tenant always lands on the same
side of a given threshold — so a seller does not see a feature appear and vanish
between requests, and a shadow-mode financial comparison (section 112) stays
comparable across runs.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
import uuid
from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import utc_now
from app.core.ids import new_id
from app.db.base import Base
from app.db.types import GUID, JSONColumn, TZDateTime

__all__ = ["FeatureFlag", "FeatureFlagService", "FlagKey", "FlagScope", "flag_rows"]

#: One flag row as the resolver needs it: (tenant_id, enabled, rollout_percentage).
FlagRow = tuple["uuid.UUID | None", bool, int]
#: P1: key -> (generation, monotonic time, rows). See ``flag_rows``.
_ROWS: dict[str, tuple[int, float, tuple[FlagRow, ...]]] = {}
#: The read of the whole table going on now, so a page's dozen calls make one.
_READING: asyncio.Future[None] | None = None


async def flag_rows(session: AsyncSession, key: str) -> tuple[FlagRow, ...]:
    """Every row of one flag key, from a short process cache (P1).

    Flags are read on almost every request and change a few times a month, while
    each read is a long round trip to the database. A write to ``feature_flags``
    from this process bumps the generation (``app.core.perf``), so a change made
    through the admin API is seen at once; one made elsewhere (a script, the
    worker) within ``read_cache_seconds``. Off in the test environment.

    A miss reads every flag in one round trip: ``/me`` alone asks for eleven, and
    one at a time they cost two seconds. The table holds a few rows per shop.
    """
    from app.core.config import get_settings
    from app.core.perf import generation

    global _READING
    ttl = get_settings().read_cache_ttl
    for _ in range(2 if ttl else 0):
        cached = _ROWS.get(key)
        if cached is not None and cached[0] == generation() and time.monotonic() - cached[1] < ttl:
            return cached[2]
        if _READING is None or _READING.done():
            break
        # Another call is reading them now: use its answer. Not for long: this session may
        # hold the very connection that call is waiting for.
        await asyncio.wait({_READING}, timeout=1)
    if not ttl:
        return await _read_flags(session, key, 0)
    reading = _READING = asyncio.get_running_loop().create_future()
    try:
        return await _read_flags(session, key, ttl)
    finally:
        reading.set_result(None)


async def _read_flags(session: AsyncSession, key: str, ttl: int) -> tuple[FlagRow, ...]:
    from app.core.perf import generation

    now, seen = time.monotonic(), generation()
    stmt = sa.select(
        FeatureFlag.key, FeatureFlag.tenant_id, FeatureFlag.enabled, FeatureFlag.rollout_percentage
    )
    if not ttl:
        stmt = stmt.where(FeatureFlag.key == key)
    found: dict[str, list[FlagRow]] = {key: []}
    for name, tenant_id, enabled, rollout in (await session.execute(stmt)).all():
        found.setdefault(name, []).append((tenant_id, bool(enabled), int(rollout or 0)))
    if ttl:
        # A known flag without a row is an answer too (its default applies).
        for name in {*found, *map(str, FlagKey)}:
            _ROWS[name] = (seen, now, tuple(found.get(name, ())))
    return tuple(found[key])


class FlagScope(StrEnum):
    GLOBAL = "GLOBAL"
    TENANT = "TENANT"


class FlagKey(StrEnum):
    """Known flag keys (master spec section 45).

    Every provider integration gets a kill switch before it gets an
    implementation, so a broken provider can be disabled from the server.
    """

    STEADFAST_ENABLED = "steadfast_enabled"
    PATHAO_ENABLED = "pathao_enabled"
    REDX_ENABLED = "redx_enabled"
    #: V4 WP7.2: the Carrybee courier integration.
    CARRYBEE_ENABLED = "carrybee_enabled"
    PROVIDER_AUTO_ADDRESS = "provider_auto_address"
    RISK_AGGREGATOR_FALLBACK = "risk_aggregator_fallback"
    AI_PARSE_ENABLED = "ai_parse_enabled"
    BKASH_WEB_BILLING_ENABLED = "bkash_web_billing_enabled"
    PLAY_BILLING_ENABLED = "play_billing_enabled"
    COURIER_RECOMMENDATION_ENABLED = "courier_recommendation_enabled"
    RECONCILIATION_AUTO_MATCH = "reconciliation_auto_match"
    RECONCILIATION_SHADOW_MODE = "reconciliation_shadow_mode"
    #: V4 WP0.2: server-side funnel events (``product_events``).
    PRODUCT_EVENTS_ENABLED = "product_events_enabled"
    #: V4 WP0.4: shop delivery rules API and zone-aware COD on chat drafts.
    DELIVERY_RULES_ENABLED = "delivery_rules_enabled"
    #: V4 WP0.5: invoice and shipping-label HTML.
    ORDER_DOCUMENTS_ENABLED = "order_documents_enabled"
    #: V4 WP1.1+: linked phones capture orders (DEVICE connections, ingest keys).
    INTAKE_DEVICE_ENABLED = "intake_device_enabled"
    #: V4 WP2.1+: customer confirmation of orders (``order_confirmations``).
    CONFIRMATION_ENGINE_ENABLED = "confirmation_engine_enabled"
    #: V4 WP2.3: after the last unanswered call, SMS the customer a confirm link.
    CONFIRMATION_SMS_LINK_ENABLED = "confirmation_sms_link_enabled"
    #: V4 WP2.5: a seller pays by bKash / Nagad send-money and submits the TrxID.
    MANUAL_PAYMENTS_ENABLED = "manual_payments_enabled"
    #: A shop on the web pays online on EPS's page: plans, packs, fee invoices (global or per
    #: shop). Off stops new payments only; payments already started are still checked.
    EPS_PAYMENTS_ENABLED = "eps_payments_enabled"
    #: A shop on the web pays money ahead and its plan renews from it (global or per shop).
    #: Off stops new top-ups and new "renew by itself"; what was agreed goes on.
    SHOP_BALANCE_ENABLED = "shop_balance_enabled"
    #: V4 Phase 3: IVR confirmation calls (``VoiceTransport``).
    VOICE_CONFIRMATION_ENABLED = "voice_confirmation_enabled"
    #: V4 Phase 4: Autopilot turns ready chat drafts into orders. Off is the
    #: global kill switch; a shop's own row off is that shop's.
    AUTOPILOT_ENABLED = "autopilot_enabled"
    #: V4 Phase 5: the Chrome extension captures from Messenger / WhatsApp Web.
    EXTENSION_ENABLED = "extension_enabled"
    #: V4 Phase 6: Messenger / WhatsApp official connections cover the matching
    #: phone apps and may leave "Coming soon" (with META_APP_REVIEW_APPROVED).
    META_OFFICIAL_PATH_ENABLED = "meta_official_path_enabled"
    #: V4 WP7.4: shop referral codes and the 30-day credit for both shops
    #: after the referred shop's first approved TrxID payment.
    REFERRALS_ENABLED = "referrals_enabled"
    #: V4 WP7.1: the Alpha SMS gateway (sms.net.bd) sends customer SMS (the
    #: confirm link, tracking SMS) once its admin-console account is on too.
    ALPHA_SMS_ENABLED = "alpha_sms_enabled"
    #: V4 WP0.6: the BD Courier (bdcourier.com) external risk lookup, with the
    #: shop's own BD Courier API key.
    BDCOURIER_ENABLED = "bdcourier_enabled"
    #: Operator task 2026-11-29: the confirm link and tracking SMS end with
    #: " Call: <shop contact number>" when the whole SMS stays one GSM segment.
    SMS_CALL_LINE_ENABLED = "sms_call_line_enabled"
    #: Operator task 2026-11-29: after the customer presses 3 (callback), also
    #: SMS them the shop's contact number (shop's SMS on, allowance left).
    CALLBACK_SMS_ENABLED = "callback_sms_enabled"
    #: Operator task 2026-11-29: provider-neutral call routing. Press 3 is
    #: transferred to the shop where the provider verifies ``call_transfer``;
    #: an inbound call to a platform number is routed to the caller's shop.
    VOICE_ROUTING_ENABLED = "voice_routing_enabled"

    # V5 Creator Marketplace (spec §9). All off until the operator turns them on.
    #: Per shop: the seller "Creators" section, market routes and permissions.
    MARKET_ENABLED = "market_enabled"
    #: The public network on ecomsbd.com (/deals, storefronts, /go links).
    MARKET_PUBLIC_ENABLED = "market_public_enabled"
    #: Anyone may create a creator workspace.
    MARKET_CREATOR_SIGNUP_ENABLED = "market_creator_signup_enabled"
    #: The landing order form (capture source MARKET_LANDING).
    MARKET_LANDING_ORDERS_ENABLED = "market_landing_orders_enabled"
    #: AI listing copilot and content kit.
    MARKET_AI_COPILOT_ENABLED = "market_ai_copilot_enabled"
    #: Listing embeddings (Cloudflare Workers AI); off = category vectors.
    MARKET_EMBEDDINGS_ENABLED = "market_embeddings_enabled"
    #: Stage B learned ranker; off = the Bayesian baseline (locked decision M9).
    MARKET_LEARNED_RANKER_ENABLED = "market_learned_ranker_enabled"
    #: ESCROW settlement through a payment rail partner.
    MARKET_ESCROW_ENABLED = "market_escrow_enabled"
    #: Messenger ref attribution (needs the Meta official path).
    MARKET_MESSENGER_REF_ENABLED = "market_messenger_ref_enabled"
    #: Creator digest and seller to-dos.
    MARKET_DIGEST_ENABLED = "market_digest_enabled"
    MARKET_DISPUTES_ENABLED = "market_disputes_enabled"
    MARKET_REVIEWS_ENABLED = "market_reviews_enabled"
    MARKET_SMART_REPLIES_ENABLED = "market_smart_replies_enabled"
    MARKET_CUSTOMER_SHARE_ENABLED = "market_customer_share_enabled"
    #: Marketplace V2: Today cards (the rail, posting, reporting).
    MARKET_TODAY_ENABLED = "market_today_enabled"
    #: One intro video on a creator's profile (global or per creator workspace).
    CREATOR_INTRO_ENABLED = "creator_intro_enabled"

    # V6 Creator Hire (spec §6.6). All off until the operator turns them on.
    #: Per shop / creator workspace: hires, campaigns and their routes.
    HIRE_ENABLED = "hire_enabled"
    HIRE_CAMPAIGNS_ENABLED = "hire_campaigns_enabled"
    HIRE_DIRECT_ENABLED = "hire_direct_enabled"
    HIRE_SWARM_ENABLED = "hire_swarm_enabled"
    #: CPM pricing (still only where a manifest declares verified views, spec H3).
    HIRE_CPM_ENABLED = "hire_cpm_enabled"
    #: Platform adapters (ADR 0010); each needs its key or app approval.
    SOCIAL_YOUTUBE_ENABLED = "social_youtube_enabled"
    SOCIAL_META_ENABLED = "social_meta_enabled"
    SOCIAL_TIKTOK_ENABLED = "social_tiktok_enabled"
    #: DIRECT-Unprotected hires until the payment partner is live (spec H5).
    HIRE_DIRECT_UNPROTECTED_ENABLED = "hire_direct_unprotected_enabled"
    OVERLAY_STUDIO_ENABLED = "overlay_studio_enabled"
    CREATOR_EXPLORE_ENABLED = "creator_explore_enabled"
    HIRE_AI_HELPERS_ENABLED = "hire_ai_helpers_enabled"


#: Which flag gates each built-in external risk provider adapter
#: (:mod:`app.risk_providers.registry`). Off: the provider is not offered,
#: and a shop that connected it before makes no lookups and sees no answers.
RISK_PROVIDER_FLAGS: dict[str, str] = {
    "bdcourier": FlagKey.BDCOURIER_ENABLED,
}


#: Which flag gates each courier provider. Manual mode has no flag: it must
#: never be switchable off, because it is the fallback every other provider
#: degrades to. Shared, because both the provider listing and the bookable-
#: courier check need it and two copies would drift.
COURIER_PROVIDER_FLAGS: dict[str, str] = {
    "steadfast": FlagKey.STEADFAST_ENABLED,
    "pathao": FlagKey.PATHAO_ENABLED,
    "redx": FlagKey.REDX_ENABLED,
    "carrybee": FlagKey.CARRYBEE_ENABLED,
}


#: Values used when a flag has no row yet. Everything provider-facing is off:
#: a feature that has not been verified against real documentation must not be
#: reachable just because its row is missing.
_DEFAULTS: dict[str, bool] = {
    FlagKey.STEADFAST_ENABLED: False,
    FlagKey.PATHAO_ENABLED: False,
    FlagKey.REDX_ENABLED: False,
    FlagKey.CARRYBEE_ENABLED: False,
    FlagKey.PROVIDER_AUTO_ADDRESS: True,
    FlagKey.RISK_AGGREGATOR_FALLBACK: False,
    FlagKey.AI_PARSE_ENABLED: False,
    FlagKey.BKASH_WEB_BILLING_ENABLED: False,
    FlagKey.PLAY_BILLING_ENABLED: False,
    FlagKey.COURIER_RECOMMENDATION_ENABLED: False,
    FlagKey.RECONCILIATION_AUTO_MATCH: False,
    FlagKey.RECONCILIATION_SHADOW_MODE: True,
    FlagKey.PRODUCT_EVENTS_ENABLED: False,
    FlagKey.DELIVERY_RULES_ENABLED: False,
    FlagKey.ORDER_DOCUMENTS_ENABLED: False,
    FlagKey.INTAKE_DEVICE_ENABLED: False,
    FlagKey.CONFIRMATION_ENGINE_ENABLED: False,
    FlagKey.CONFIRMATION_SMS_LINK_ENABLED: False,
    FlagKey.MANUAL_PAYMENTS_ENABLED: False,
    FlagKey.EPS_PAYMENTS_ENABLED: False,
    FlagKey.SHOP_BALANCE_ENABLED: False,
    FlagKey.VOICE_CONFIRMATION_ENABLED: False,
    FlagKey.AUTOPILOT_ENABLED: False,
    FlagKey.EXTENSION_ENABLED: False,
    FlagKey.META_OFFICIAL_PATH_ENABLED: False,
    FlagKey.REFERRALS_ENABLED: False,
    FlagKey.ALPHA_SMS_ENABLED: False,
    FlagKey.BDCOURIER_ENABLED: False,
    FlagKey.SMS_CALL_LINE_ENABLED: False,
    FlagKey.CALLBACK_SMS_ENABLED: False,
    FlagKey.VOICE_ROUTING_ENABLED: False,
    FlagKey.MARKET_ENABLED: False,
    FlagKey.MARKET_PUBLIC_ENABLED: False,
    FlagKey.MARKET_CREATOR_SIGNUP_ENABLED: False,
    FlagKey.MARKET_LANDING_ORDERS_ENABLED: False,
    FlagKey.MARKET_AI_COPILOT_ENABLED: False,
    FlagKey.MARKET_EMBEDDINGS_ENABLED: False,
    FlagKey.MARKET_LEARNED_RANKER_ENABLED: False,
    FlagKey.MARKET_ESCROW_ENABLED: False,
    FlagKey.MARKET_MESSENGER_REF_ENABLED: False,
    FlagKey.MARKET_DIGEST_ENABLED: False,
    FlagKey.MARKET_DISPUTES_ENABLED: False,
    FlagKey.MARKET_REVIEWS_ENABLED: False,
    FlagKey.MARKET_SMART_REPLIES_ENABLED: False,
    FlagKey.MARKET_CUSTOMER_SHARE_ENABLED: False,
    FlagKey.MARKET_TODAY_ENABLED: False,
    FlagKey.CREATOR_INTRO_ENABLED: False,
    FlagKey.HIRE_ENABLED: False,
    FlagKey.HIRE_CAMPAIGNS_ENABLED: False,
    FlagKey.HIRE_DIRECT_ENABLED: False,
    FlagKey.HIRE_SWARM_ENABLED: False,
    FlagKey.HIRE_CPM_ENABLED: False,
    FlagKey.SOCIAL_YOUTUBE_ENABLED: False,
    FlagKey.SOCIAL_META_ENABLED: False,
    FlagKey.SOCIAL_TIKTOK_ENABLED: False,
    FlagKey.HIRE_DIRECT_UNPROTECTED_ENABLED: False,
    FlagKey.OVERLAY_STUDIO_ENABLED: False,
    FlagKey.CREATOR_EXPLORE_ENABLED: False,
    FlagKey.HIRE_AI_HELPERS_ENABLED: False,
}

#: V5 flags (spec §9). ``market_enabled`` is per shop; the rest are global
#: switches read without a tenant.
MARKET_FLAGS: tuple[FlagKey, ...] = (
    *(key for key in FlagKey if str(key).startswith("market_")),
    FlagKey.CREATOR_INTRO_ENABLED,
)

#: V6 flags (spec §6.6). ``hire_enabled`` is per workspace; the rest are global.
HIRE_FLAGS: tuple[FlagKey, ...] = (
    FlagKey.HIRE_ENABLED,
    FlagKey.HIRE_CAMPAIGNS_ENABLED,
    FlagKey.HIRE_DIRECT_ENABLED,
    FlagKey.HIRE_SWARM_ENABLED,
    FlagKey.HIRE_CPM_ENABLED,
    FlagKey.SOCIAL_YOUTUBE_ENABLED,
    FlagKey.SOCIAL_META_ENABLED,
    FlagKey.SOCIAL_TIKTOK_ENABLED,
    FlagKey.HIRE_DIRECT_UNPROTECTED_ENABLED,
    FlagKey.OVERLAY_STUDIO_ENABLED,
    FlagKey.CREATOR_EXPLORE_ENABLED,
    FlagKey.HIRE_AI_HELPERS_ENABLED,
)


class FeatureFlag(Base):
    """A flag row. A tenant-scoped row overrides the global row for that tenant."""

    __tablename__ = "feature_flags"
    __table_args__ = (
        sa.UniqueConstraint("key", "tenant_id", name="uq_feature_flags_key_tenant_id"),
        sa.CheckConstraint(
            "rollout_percentage >= 0 AND rollout_percentage <= 100",
            name="rollout_percentage_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_id)
    key: Mapped[str] = mapped_column(sa.String(80), nullable=False, index=True)
    scope: Mapped[str] = mapped_column(sa.String(20), nullable=False, default=FlagScope.GLOBAL)
    #: NULL means the global row.
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)

    enabled: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    rollout_percentage: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    description: Mapped[str | None] = mapped_column(sa.String(400), nullable=True)

    created_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )


def _in_rollout(key: str, tenant_id: uuid.UUID, percentage: int) -> bool:
    """Stable bucketing of a tenant into a percentage rollout."""
    if percentage <= 0:
        return False
    if percentage >= 100:
        return True
    digest = hashlib.sha256(f"{key}:{tenant_id}".encode()).digest()
    bucket = int.from_bytes(digest[:4], "big") % 100
    return bucket < percentage


class FeatureFlagService:
    """Resolves flags with tenant override, then global, then a safe default."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._cache: dict[tuple[str, uuid.UUID | None], bool] = {}

    async def is_enabled(self, key: FlagKey | str, *, tenant_id: uuid.UUID | None = None) -> bool:
        cache_key = (str(key), tenant_id)
        if cache_key in self._cache:
            return self._cache[cache_key]

        rows = await flag_rows(self._session, str(key))

        tenant_row = next((r for r in rows if r[0] == tenant_id), None) if tenant_id else None
        global_row = next((r for r in rows if r[0] is None), None)

        if tenant_row is not None:
            result = tenant_row[1]
        elif global_row is None:
            result = _DEFAULTS.get(str(key), False)
        elif global_row[1]:
            result = True
        elif tenant_id is not None:
            result = _in_rollout(str(key), tenant_id, global_row[2])
        else:
            result = False

        self._cache[cache_key] = result
        return result

    async def enabled_for(
        self, key: FlagKey | str, tenant_ids: Iterable[uuid.UUID]
    ) -> set[uuid.UUID]:
        """Which of these workspaces have the flag on, in one read for all of them."""
        rows = await flag_rows(self._session, str(key))
        own = {tenant_id: on for tenant_id, on, _rollout in rows if tenant_id is not None}
        everyone = next((r for r in rows if r[0] is None), None)

        def on(tenant_id: uuid.UUID) -> bool:
            if tenant_id in own:
                return own[tenant_id]
            if everyone is None:
                return _DEFAULTS.get(str(key), False)
            return everyone[1] or _in_rollout(str(key), tenant_id, everyone[2])

        return {tenant_id for tenant_id in tenant_ids if on(tenant_id)}

    async def payload(
        self, key: FlagKey | str, *, tenant_id: uuid.UUID | None = None
    ) -> dict[str, Any]:
        """Structured configuration attached to a flag (thresholds, provider tuning)."""
        stmt = sa.select(FeatureFlag).where(FeatureFlag.key == str(key))
        rows = list((await self._session.execute(stmt)).scalars().all())
        tenant_row = (
            next((r for r in rows if r.tenant_id == tenant_id), None) if tenant_id else None
        )
        if tenant_row is not None:
            return dict(tenant_row.payload)
        global_row = next((r for r in rows if r.tenant_id is None), None)
        return dict(global_row.payload) if global_row else {}

    def invalidate(self) -> None:
        self._cache.clear()
