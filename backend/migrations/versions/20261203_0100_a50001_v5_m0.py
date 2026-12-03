"""V5 M0 (WP-M0.2): ``tenants.kind`` (SELLER / CREATOR / PLATFORM, ADR 0006) and
the one PLATFORM row. Every existing tenant becomes a SELLER."""

import uuid
from datetime import UTC, datetime

from alembic import op
import sqlalchemy as sa
from app.db.types import GUID, JSONColumn, TZDateTime

revision = "a50001"
down_revision = "a48001"
branch_labels = None
depends_on = None

# Same value as ``app.tenants.models.PLATFORM_TENANT_ID`` (the default of
# ``MARKET_PLATFORM_TENANT_ID``). Copied, not imported: a migration must not
# change when application code does.
_PLATFORM_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-00000000e0b5")


def upgrade():
    with op.batch_alter_table("tenants") as batch:
        batch.add_column(sa.Column("kind", sa.String(16), nullable=False, server_default="SELLER"))
        batch.create_index("ix_tenants_kind", ["kind"])

    tenants = sa.table(
        "tenants",
        sa.column("id", GUID),
        sa.column("created_at", TZDateTime()),
        sa.column("updated_at", TZDateTime()),
        sa.column("deleted_at", TZDateTime()),
        sa.column("name", sa.String(160)),
        sa.column("business_category", sa.String(40)),
        sa.column("status", sa.String(24)),
        sa.column("kind", sa.String(16)),
        sa.column("timezone", sa.String(64)),
        sa.column("currency", sa.String(3)),
        sa.column("order_number_prefix", sa.String(8)),
        sa.column("onboarding_step", sa.String(32)),
        sa.column("settings", JSONColumn),
    )
    now = datetime.now(UTC)
    # No members, so no session can ever be active in it; written only under
    # ``system_session``. Every "all shops" query filters ``kind = 'SELLER'``.
    op.bulk_insert(
        tenants,
        [
            {
                "id": _PLATFORM_TENANT_ID,
                "created_at": now,
                "updated_at": now,
                "deleted_at": None,
                "name": "ecomsbd platform",
                "business_category": "OTHER",
                "status": "ACTIVE",
                "kind": "PLATFORM",
                "timezone": "Asia/Dhaka",
                "currency": "BDT",
                "order_number_prefix": "CP",
                "onboarding_step": "COMPLETE",
                "settings": {},
            }
        ],
    )


def downgrade():
    tenants = sa.table("tenants", sa.column("id", GUID), sa.column("kind", sa.String(16)))
    op.execute(tenants.delete().where(tenants.c.kind == "PLATFORM"))
    with op.batch_alter_table("tenants") as batch:
        batch.drop_index("ix_tenants_kind")
        batch.drop_column("kind")
