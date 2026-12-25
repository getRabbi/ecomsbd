"""Network-first D7: one honest state per network feature, for ``GET /v1/me``.

Every seller and creator screen reads ``network_features`` and calls a feature's API
only when it is ``OPEN``, so no screen shows an API error for a switched-off
feature (the "Campaigns: HIRE_DISABLED" bug: approval turned the shop's own
``hire_enabled`` row on while the global ``hire_campaigns_enabled`` stayed off).

States, decided in this order:

* ``COMING_SOON``: not built, or waiting on a partner (``site.config.NOT_BUILT``);
* ``EARLY_ACCESS``: built, but the global switch is off. ``hire_enabled`` counts as on for
  a workspace when its own row or the global row says so: the rule of the hire routes
  (``api/v1/hire_access.py``), so a pilot shop is not told "opening in stages";
* ``DECLINED`` / ``PENDING``: support declined, or has not yet decided, this
  workspace's network request;
* ``OPEN``: the global and the workspace switches are on (an approved workspace,
  or one from before the review that already had its switch);
* ``NEEDS_APPROVAL``: the workspace never asked for network access;
* ``EARLY_ACCESS`` again for an approved workspace whose own switch is off.

``explore`` is browsing, which needs no approval (WP "Two personas"): it is ``OPEN``
whenever its global switch is.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Final

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.network.service import browse_open
from app.site.config import NOT_BUILT

__all__ = [
    "COMING_SOON",
    "DECLINED",
    "EARLY_ACCESS",
    "FEATURES",
    "NEEDS_APPROVAL",
    "OPEN",
    "PENDING",
    "hires_open",
    "network_features",
    "resolve",
    "workstation_used",
]

OPEN: Final = "OPEN"
EARLY_ACCESS: Final = "EARLY_ACCESS"
NEEDS_APPROVAL: Final = "NEEDS_APPROVAL"
PENDING: Final = "PENDING"
DECLINED: Final = "DECLINED"
COMING_SOON: Final = "COMING_SOON"

#: Feature → its key in the public site's ``features`` (for ``NOT_BUILT``).
FEATURES: Final[dict[str, str]] = {
    "deals": "commission",
    "campaigns": "campaign",
    "direct_hire": "direct",
    "swarm": "swarm",
    "cpm": "cpm",
    "explore": "explore",
    "overlays": "overlays",
}


def resolve(
    feature: str,
    *,
    global_on: bool,
    workspace_on: bool,
    network_status: str,
) -> str:
    """The one state of ``feature`` for a workspace. Pure, so every rule is tested."""
    if FEATURES.get(feature, feature) in NOT_BUILT:
        return COMING_SOON
    if not global_on:
        return EARLY_ACCESS
    if feature == "explore":
        return OPEN
    if network_status == "DECLINED":
        return DECLINED
    if network_status == "REQUESTED":
        return PENDING
    if workspace_on:
        return OPEN
    if network_status == "APPROVED":
        return EARLY_ACCESS
    return NEEDS_APPROVAL


async def network_features(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID | None,
    kind: str | None,
    network_status: str,
) -> dict[str, str]:
    """Every network feature's state for the active workspace (all seven keys, always)."""
    flags = FeatureFlagService(db)

    async def on(key: FlagKey, tenant: uuid.UUID | None = None) -> bool:
        return await flags.is_enabled(key, tenant_id=tenant)

    creator = kind == "CREATOR"
    hire_global = await on(FlagKey.HIRE_ENABLED)
    if tenant_id is None:
        market_ws = hire_ws = overlays_ws = False
    else:
        # A shop needs its own market switch; a Studio acts once verified (R2 R3).
        market_ws = (
            network_status == "APPROVED" if creator else await on(FlagKey.MARKET_ENABLED, tenant_id)
        )
        hire_ws = market_ws and await on(FlagKey.HIRE_ENABLED, tenant_id)
        overlays_ws = await on(FlagKey.OVERLAY_STUDIO_ENABLED, tenant_id)
    hire_on = hire_global or hire_ws

    globals_: dict[str, bool] = {
        "deals": await on(FlagKey.MARKET_PUBLIC_ENABLED),
        "campaigns": hire_on and await on(FlagKey.HIRE_CAMPAIGNS_ENABLED),
        "direct_hire": hire_on and await on(FlagKey.HIRE_DIRECT_ENABLED),
        "swarm": hire_on
        and await on(FlagKey.HIRE_CAMPAIGNS_ENABLED)
        and await on(FlagKey.HIRE_SWARM_ENABLED),
        "cpm": hire_on and await on(FlagKey.HIRE_CPM_ENABLED),
        "explore": await browse_open(db),
        "overlays": await on(FlagKey.OVERLAY_STUDIO_ENABLED),
    }
    workspace: dict[str, bool] = {
        "deals": market_ws,
        "campaigns": hire_ws,
        "direct_hire": hire_ws,
        "swarm": hire_ws,
        "cpm": hire_ws,
        "explore": True,
        "overlays": overlays_ws,
    }
    return {
        feature: resolve(
            feature,
            global_on=globals_[feature],
            workspace_on=workspace[feature],
            network_status=network_status,
        )
        for feature in FEATURES
    }


async def hires_open(
    db: AsyncSession, tenant_id: uuid.UUID | None, features: dict[str, str]
) -> bool:
    """The hires list has something to show: hiring is open, or there already is a hire
    (work and money may be under way after a switch goes off)."""
    if OPEN in (features["direct_hire"], features["campaigns"]):
        return True
    if tenant_id is None:
        return False
    from app.hires.access import has_hires

    return await _kept(_HAS_HIRES, tenant_id, lambda: has_hires(db, tenant_id), slow=True)


async def _kept(
    store: dict[uuid.UUID, tuple[float, bool]],
    tenant_id: uuid.UUID,
    read: Callable[[], Awaitable[bool]],
    *,
    slow: bool = False,
) -> bool:
    """P1: read on every /me, so the answer is kept: a yes ten minutes (it almost never
    goes back), a no for the read-cache TTL (off in tests) or, ``slow``, as long as a yes."""
    from app.core.config import get_settings

    ttl = get_settings().read_cache_ttl
    now = time.monotonic()
    cached = store.get(tenant_id)
    if ttl and cached is not None and now - cached[0] < (600 if cached[1] or slow else ttl):
        return cached[1]
    value = await read()
    if ttl:
        if len(store) > 5000:
            store.clear()
        store[tenant_id] = (now, value)
    return value


async def workstation_used(db: AsyncSession, tenant_id: uuid.UUID | None, kind: str | None) -> bool:
    """D2: the shop has used the Workstation: an order no creator brought, a courier
    account or a product. A Studio never has one."""
    if tenant_id is None or kind == "CREATOR":
        return False
    from app.attribution.models import MarketOrderAttribution
    from app.couriers.models import CourierAccount
    from app.orders.models import Order
    from app.products.models import Product

    own_order = sa.exists().where(
        Order.tenant_id == tenant_id,
        ~sa.exists().where(MarketOrderAttribution.active_order_id == Order.id),
    )
    courier = sa.exists().where(CourierAccount.tenant_id == tenant_id)
    product = sa.exists().where(Product.tenant_id == tenant_id)

    async def read() -> bool:
        return bool(await db.scalar(sa.select(sa.or_(own_order, courier, product))))

    return await _kept(_WS_USED, tenant_id, read)


#: Tenant -> (monotonic time, answer). See ``_kept``.
_WS_USED: dict[uuid.UUID, tuple[float, bool]] = {}
_HAS_HIRES: dict[uuid.UUID, tuple[float, bool]] = {}
