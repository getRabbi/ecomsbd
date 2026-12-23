"""Block a shop, a creator or a person, and let them back in.

A blocked workspace (``SUSPENDED``):

*   opens for nobody: membership, API keys and linked devices all ask for an ACTIVE shop;
*   leaves the public pages at once, and stays out of the nightly rebuild;
*   sends nothing: no messages to customers, calls, Autopilot orders or notices.

What it does not touch: orders, parcels already with a courier, and money. Commissions,
statements and invoices stay as they are, because the other side is still owed.

A blocked person is refused on their next request in every workspace; the workspaces of
others go on. Both are one column, so letting them back in restores everything.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.auth import AdminPrincipal
from app.admin.models import AdminPermission
from app.auth.models import AuthSession, RevocationReason
from app.common.audit import AuditAction, record_audit
from app.core.clock import utc_now
from app.core.errors import NotFoundError
from app.market.models import ListingStatus, MarketListing
from app.market.projections import sync_creator, sync_listing, sync_seller
from app.privacy.service import PrivacyService
from app.tenants.models import Tenant, TenantKind, TenantStatus
from app.users.models import User, UserStatus

__all__ = ["set_shop_blocked", "set_user_blocked"]


async def set_shop_blocked(
    db: AsyncSession, admin: AdminPrincipal, tenant_id: uuid.UUID, *, blocked: bool, reason: str
) -> tuple[Tenant, bool]:
    """The workspace, and whether anything changed."""
    admin.require(AdminPermission.TENANT_BLOCK)
    tenant = await db.scalar(sa.select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    if tenant is None or tenant.deleted_at is not None or tenant.kind == TenantKind.PLATFORM:
        raise NotFoundError("No such shop")
    if (tenant.status == TenantStatus.SUSPENDED) == blocked:
        return tenant, False
    if blocked:
        tenant.status = str(TenantStatus.SUSPENDED)
    else:
        # A shop that had asked to be deleted goes on being deleted.
        leaving = await PrivacyService(db).pending_request(tenant_id)
        tenant.status = str(TenantStatus.PENDING_DELETION if leaving else TenantStatus.ACTIVE)
    await db.flush()
    await _public_pages(db, tenant)
    await _audit(
        db,
        admin,
        AuditAction.ADMIN_TENANT_BLOCKED if blocked else AuditAction.ADMIN_TENANT_UNBLOCKED,
        "tenant",
        tenant_id,
        reason,
        tenant_id=tenant_id,
    )
    return tenant, True


async def _public_pages(db: AsyncSession, tenant: Tenant) -> None:
    """The projections leave a blocked workspace out, so writing them again is enough."""
    if tenant.kind == TenantKind.CREATOR:
        await sync_creator(db, tenant.id)
        return
    listings = await db.scalars(
        sa.select(MarketListing.id).where(
            MarketListing.tenant_id == tenant.id, MarketListing.status == ListingStatus.ACTIVE
        )
    )
    for listing_id in listings.all():
        await sync_listing(db, listing_id)
    await sync_seller(db, tenant.id)


async def set_user_blocked(
    db: AsyncSession, admin: AdminPrincipal, user_id: uuid.UUID, *, blocked: bool, reason: str
) -> tuple[User, bool]:
    admin.require(AdminPermission.TENANT_BLOCK)
    user = await db.scalar(sa.select(User).where(User.id == user_id).with_for_update())
    if user is None or user.deleted_at is not None:
        raise NotFoundError("No such person")
    if (user.status == UserStatus.SUSPENDED) == blocked:
        return user, False
    user.status = str(UserStatus.SUSPENDED if blocked else UserStatus.ACTIVE)
    if blocked:
        await db.execute(
            sa.update(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=utc_now(), revoked_reason=str(RevocationReason.USER_SUSPENDED))
        )
    await _audit(
        db,
        admin,
        AuditAction.ADMIN_USER_BLOCKED if blocked else AuditAction.ADMIN_USER_UNBLOCKED,
        "user",
        user_id,
        reason,
    )
    return user, True


async def _audit(
    db: AsyncSession,
    admin: AdminPrincipal,
    action: AuditAction,
    entity: str,
    entity_id: uuid.UUID,
    reason: str,
    **scope: Any,
) -> None:
    await record_audit(
        db,
        action,
        entity_type=entity,
        entity_id=entity_id,
        reason=reason,
        context={"admin": admin.label},
        **scope,
    )
