"""WP "Two personas, one key": per-workspace network access (``tenants.network_*``).

Columns, then the existing state moved into the new model (operator brief B2):

* a shop whose own ``market_enabled`` row is on already works in the network:
  APPROVED;
* a shop that asked for a feature (``early_access_requests`` with its id):
  REQUESTED, from its first request;
* a creator workspace: APPROVED when its owner's waitlist request was approved
  or its own ``hire_enabled`` row is on, DECLINED when the request was
  declined, otherwise REQUESTED (from the workspace's creation);
* every other shop: NONE (the server default).

A creator who is not APPROVED is never public: their storefront projection row
is removed here and is not written again until approval.

Downgrade drops the columns only; the projection comes back on the creator's next
profile change (or the nightly re-projection).
"""

from alembic import op
import sqlalchemy as sa
from app.db.types import GUID, TZDateTime

revision = "a69001"
down_revision = "a68001"
branch_labels = None
depends_on = None

_DECIDER = "system:migration-a69001"


def upgrade():
    with op.batch_alter_table("tenants") as batch:
        batch.add_column(
            sa.Column("network_status", sa.String(16), nullable=False, server_default="NONE")
        )
        batch.add_column(sa.Column("network_requested_at", TZDateTime(), nullable=True))
        batch.add_column(sa.Column("network_note", sa.String(300), nullable=True))
        batch.add_column(sa.Column("network_decided_at", TZDateTime(), nullable=True))
        batch.add_column(sa.Column("network_decided_by", sa.String(120), nullable=True))
        batch.add_column(sa.Column("network_reason", sa.String(300), nullable=True))
        batch.add_column(sa.Column("network_invited_by", GUID, nullable=True))
        batch.create_index("ix_tenants_network_status", ["network_status"])

    bind = op.get_bind()
    on = {"on": True, "by": _DECIDER}
    # Shops whose market is already on for them.
    bind.execute(
        sa.text(
            "UPDATE tenants SET network_status = 'APPROVED', network_decided_at = CURRENT_TIMESTAMP,"
            " network_decided_by = :by"
            " WHERE kind = 'SELLER' AND id IN (SELECT tenant_id FROM feature_flags"
            " WHERE key = 'market_enabled' AND tenant_id IS NOT NULL AND enabled = :on)"
        ),
        on,
    )
    # Shops that asked for a network feature.
    bind.execute(
        sa.text(
            "UPDATE tenants SET network_status = 'REQUESTED', network_requested_at ="
            " (SELECT MIN(r.created_at) FROM early_access_requests r WHERE r.tenant_id = tenants.id)"
            " WHERE kind = 'SELLER' AND network_status = 'NONE' AND id IN"
            " (SELECT tenant_id FROM early_access_requests WHERE tenant_id IS NOT NULL)"
        )
    )
    # Creators: approved on the waitlist, or hires already on for them.
    bind.execute(
        sa.text(
            "UPDATE tenants SET network_status = 'APPROVED', network_decided_at = CURRENT_TIMESTAMP,"
            " network_decided_by = :by, network_requested_at = created_at"
            " WHERE kind = 'CREATOR' AND ('APPROVED' IN"
            " (SELECT r.status FROM early_access_requests r JOIN tenant_users tu"
            " ON tu.user_id = r.user_id WHERE tu.tenant_id = tenants.id AND tu.role = 'OWNER'"
            " AND r.feature = 'creator')"
            " OR id IN"
            " (SELECT tenant_id FROM feature_flags WHERE key = 'hire_enabled'"
            " AND tenant_id IS NOT NULL AND enabled = :on))"
        ),
        on,
    )
    bind.execute(
        sa.text(
            "UPDATE tenants SET network_status = 'DECLINED', network_decided_at = CURRENT_TIMESTAMP,"
            " network_decided_by = :by, network_requested_at = created_at"
            " WHERE kind = 'CREATOR' AND network_status = 'NONE' AND 'DECLINED' IN"
            " (SELECT r.status FROM early_access_requests r JOIN tenant_users tu"
            " ON tu.user_id = r.user_id WHERE tu.tenant_id = tenants.id AND tu.role = 'OWNER'"
            " AND r.feature = 'creator')"
        ),
        {"by": _DECIDER},
    )
    bind.execute(
        sa.text(
            "UPDATE tenants SET network_status = 'REQUESTED', network_requested_at = created_at"
            " WHERE kind = 'CREATOR' AND network_status = 'NONE'"
        )
    )
    # Not approved: not public.
    bind.execute(
        sa.text(
            "DELETE FROM market_public_creators WHERE id IN (SELECT p.id FROM creator_profiles p"
            " JOIN tenants t ON t.id = p.tenant_id WHERE t.network_status <> 'APPROVED')"
        )
    )


def downgrade():
    with op.batch_alter_table("tenants") as batch:
        batch.drop_index("ix_tenants_network_status")
        batch.drop_column("network_invited_by")
        batch.drop_column("network_reason")
        batch.drop_column("network_decided_by")
        batch.drop_column("network_decided_at")
        batch.drop_column("network_note")
        batch.drop_column("network_requested_at")
        batch.drop_column("network_status")
