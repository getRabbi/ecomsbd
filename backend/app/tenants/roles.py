"""Roles and the permission matrix.

Master spec section 88. V1 exposes only ``OWNER`` in the UI, but the schema and
authorisation primitives are complete from the start so shipping the team screen
later is a UI change rather than a rewrite of every endpoint.

Permissions are checked server-side. A mobile client that hides a button has not
enforced anything.
"""

from __future__ import annotations

from enum import StrEnum

__all__ = [
    "MARKET_PERMISSIONS",
    "Permission",
    "TenantRole",
    "has_permission",
    "listed_permissions",
    "permissions_for",
]


class TenantRole(StrEnum):
    """The five roles a shop can assign.

    ``PACKER`` and ``ACCOUNTANT`` were V1's names for the two middle roles.
    They are kept as **aliases**, not as separate members: ``TenantRole.PACKER
    is TenantRole.ORDER_OPERATOR`` is true, so existing call sites keep
    compiling and mean exactly what they meant before. :meth:`_missing_` maps
    the old strings too, so a row written before the rename — or a token issued
    before it — still resolves instead of silently losing its permissions.
    """

    OWNER = "OWNER"
    MANAGER = "MANAGER"
    #: Orders, customers, products and courier booking. No financial admin and
    #: no access to courier credentials.
    ORDER_OPERATOR = "ORDER_OPERATOR"
    #: Money, COD, payouts, reconciliation and expenses. Little operational
    #: mutation.
    FINANCE = "FINANCE"
    VIEWER = "VIEWER"

    # --- V1 names, same members -------------------------------------------
    PACKER = "ORDER_OPERATOR"
    ACCOUNTANT = "FINANCE"

    @classmethod
    def _missing_(cls, value: object) -> TenantRole | None:
        """Resolve a role stored or sent under its V1 name.

        A membership row written before the rename, or a JWT minted before it,
        must keep working. Returning ``None`` here would make
        :func:`permissions_for` hand back an empty set, which reads as "this
        person may do nothing" — a silent, total lockout rather than an error
        anyone would notice.
        """
        if isinstance(value, str):
            return _LEGACY_ROLE_NAMES.get(value.strip().upper())
        return None


class Permission(StrEnum):
    """Granular capabilities. Endpoints depend on these, never on a role name."""

    ORDER_VIEW = "order.view"
    ORDER_WRITE = "order.write"  # create/edit an unbooked order
    ORDER_BOOK = "order.book"
    ORDER_CANCEL = "order.cancel"

    CUSTOMER_VIEW = "customer.view"
    CUSTOMER_RISK_VIEW = "customer.risk_view"
    #: V3.7: ask a connected external risk provider (a paid call).
    EXTERNAL_RISK_LOOKUP = "customer.external_risk_lookup"
    CUSTOMER_EXPORT = "customer.export"

    PRODUCT_VIEW = "product.view"
    PRODUCT_WRITE = "product.write"
    INVENTORY_ADJUST = "inventory.adjust"

    MONEY_VIEW = "money.view"
    MONEY_RECONCILE = "money.reconcile"
    MONEY_CORRECT = "money.correct"  # manual financial correction

    COURIER_CREDENTIAL_MANAGE = "courier.credential_manage"

    BILLING_MANAGE = "billing.manage"
    TEAM_MANAGE = "team.manage"
    SETTINGS_MANAGE = "settings.manage"
    #: Create, edit, publish and switch off automation workflows (V3.4).
    AUTOMATION_MANAGE = "automation.manage"
    #: V3.5: suppliers, purchase orders, over-receipt approval, locations.
    PROCUREMENT_MANAGE = "procurement.manage"
    #: V3.5: record payments to suppliers (not COD, not payouts).
    PAYABLE_MANAGE = "payable.manage"
    DATA_EXPORT = "data.export"

    # V5 Creator Marketplace (spec §3.1). Sellers and creators share the names;
    # what each allows depends on the workspace kind the route serves.
    #: See the marketplace: deals, contracts, creators or sellers, analytics.
    MARKET_VIEW = "market.view"
    #: Seller: listings, invites, applications, contracts, tags, claims.
    #: Creator: take deals, apply, chat, links, posts.
    MARKET_MANAGE = "market.manage"
    #: Seller: wallet, statements, mark paid, deposits. Creator: payouts,
    #: statements received.
    MARKET_MONEY = "market.money"
    #: Seller: tag a creator on an order (the ORDER_OPERATOR's one market action).
    MARKET_TAG = "market.tag"
    # V6 Creator Hire (spec §2.1). Seller side; a creator acts on hires with
    # ``market.manage`` / ``market.money`` (creator roles as V5).
    #: Campaigns, bids, hires, draft approvals.
    HIRE_MANAGE = "hire.manage"
    #: Fund hires, release, refunds.
    HIRE_MONEY = "hire.money"


#: V1 role names -> the members they became. Read by ``TenantRole._missing_``.
_LEGACY_ROLE_NAMES: dict[str, TenantRole] = {
    "PACKER": TenantRole.ORDER_OPERATOR,
    "ACCOUNTANT": TenantRole.FINANCE,
}


#: Every marketplace permission (V5 market + V6 hire). Hidden from a shop's
#: permission lists while the shop's ``market_enabled`` flag is off
#: (:func:`listed_permissions`).
MARKET_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.MARKET_VIEW,
        Permission.MARKET_MANAGE,
        Permission.MARKET_MONEY,
        Permission.MARKET_TAG,
        Permission.HIRE_MANAGE,
        Permission.HIRE_MONEY,
    }
)

_MATRIX: dict[TenantRole, frozenset[Permission]] = {
    TenantRole.OWNER: frozenset(Permission),
    TenantRole.MANAGER: frozenset(
        {
            Permission.ORDER_VIEW,
            Permission.ORDER_WRITE,
            Permission.ORDER_BOOK,
            Permission.ORDER_CANCEL,
            Permission.CUSTOMER_VIEW,
            Permission.CUSTOMER_RISK_VIEW,
            Permission.EXTERNAL_RISK_LOOKUP,
            Permission.PRODUCT_VIEW,
            Permission.PRODUCT_WRITE,
            Permission.INVENTORY_ADJUST,
            Permission.MONEY_VIEW,
            Permission.AUTOMATION_MANAGE,
            Permission.PROCUREMENT_MANAGE,
            *MARKET_PERMISSIONS,
        }
    ),
    TenantRole.ORDER_OPERATOR: frozenset(
        {
            Permission.ORDER_VIEW,
            Permission.ORDER_WRITE,
            Permission.ORDER_BOOK,
            Permission.CUSTOMER_VIEW,
            Permission.CUSTOMER_RISK_VIEW,
            Permission.PRODUCT_VIEW,
            Permission.MARKET_VIEW,
            Permission.MARKET_TAG,
        }
    ),
    TenantRole.FINANCE: frozenset(
        {
            Permission.ORDER_VIEW,
            Permission.MONEY_VIEW,
            Permission.MONEY_RECONCILE,
            Permission.PRODUCT_VIEW,
            Permission.DATA_EXPORT,
            Permission.PAYABLE_MANAGE,
            Permission.MARKET_VIEW,
            Permission.MARKET_MONEY,
            Permission.HIRE_MONEY,
        }
    ),
    TenantRole.VIEWER: frozenset(
        {
            Permission.ORDER_VIEW,
            Permission.CUSTOMER_VIEW,
            Permission.PRODUCT_VIEW,
            Permission.MARKET_VIEW,
        }
    ),
}

#: A creator workspace (``TenantKind.CREATOR``, spec §3.1): the same role
#: names, none of the shop's order, money or stock permissions. OWNER is the
#: creator; MANAGER an agency manager or assistant (deals, chat, earnings);
#: FINANCE payouts; VIEWER reads. ORDER_OPERATOR has no creator meaning and reads.
_CREATOR_MATRIX: dict[TenantRole, frozenset[Permission]] = {
    TenantRole.OWNER: frozenset(
        {
            Permission.MARKET_VIEW,
            Permission.MARKET_MANAGE,
            Permission.MARKET_MONEY,
            Permission.TEAM_MANAGE,
            Permission.SETTINGS_MANAGE,
            Permission.BILLING_MANAGE,
            Permission.DATA_EXPORT,
        }
    ),
    TenantRole.MANAGER: frozenset({Permission.MARKET_VIEW, Permission.MARKET_MANAGE}),
    TenantRole.FINANCE: frozenset({Permission.MARKET_VIEW, Permission.MARKET_MONEY}),
    TenantRole.ORDER_OPERATOR: frozenset({Permission.MARKET_VIEW}),
    TenantRole.VIEWER: frozenset({Permission.MARKET_VIEW}),
}

#: ``TenantKind.CREATOR`` (``app.tenants.models`` imports this module).
_CREATOR = "CREATOR"


def permissions_for(role: TenantRole | str, kind: str | None = None) -> frozenset[Permission]:
    """Everything a role may do in a workspace of ``kind``. An unknown role gets nothing.

    An empty set is the safe answer for a value nobody recognises: a role name
    this build has never seen must not be treated as more privileged than the
    ones it has. ``kind`` ``None`` (or any non-creator kind) is a shop.
    """
    matrix = _CREATOR_MATRIX if kind is not None and str(kind) == _CREATOR else _MATRIX
    try:
        return matrix[TenantRole(role)]
    except ValueError:
        return frozenset()


def has_permission(role: TenantRole | str, permission: Permission, kind: str | None = None) -> bool:
    return permission in permissions_for(role, kind)


def listed_permissions(
    role: TenantRole | str | None, *, kind: str | None = None, market_enabled: bool = False
) -> list[str]:
    """A role's permissions as the API lists them (``/v1/me``, the team screen).

    A shop whose ``market_enabled`` flag is off is not shown the marketplace
    permissions, so its permission counts and role matrix read exactly as
    before V5 (gate G-M0). The checks themselves do not depend on this list:
    market routes also refuse a shop whose market is off.
    """
    if role is None:
        return []
    granted = permissions_for(role, kind)
    is_creator = kind is not None and str(kind) == _CREATOR
    if not is_creator and not market_enabled:
        granted = granted - MARKET_PERMISSIONS
    return sorted(str(p) for p in granted)
