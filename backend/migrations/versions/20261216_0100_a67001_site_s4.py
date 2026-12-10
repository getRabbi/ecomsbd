"""Public site S4/S5: the role chosen at sign-up and the workspace last opened, on
``users``; how much of the product a seller's workspace shows (``workspace_mode``,
every existing shop FULL); and ``early_access_requests`` (seller features opening
in stages, and the creator waitlist). The new table is a user-owned system table:
RLS on, client roles revoked."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import protect_tables
from app.db.types import GUID, TZDateTime

revision = "a67001"
down_revision = "a66001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("signup_intent", sa.String(16), nullable=True))
        batch.add_column(sa.Column("last_tenant_id", GUID, nullable=True))
    # Existing shops keep the whole dashboard: the server default fills every row.
    with op.batch_alter_table("tenants") as batch:
        batch.add_column(
            sa.Column("workspace_mode", sa.String(16), nullable=False, server_default="FULL")
        )
    op.create_table(
        "early_access_requests",
        sa.Column("id", GUID, primary_key=True),
        sa.Column("created_at", TZDateTime(), nullable=False, index=True),
        sa.Column("updated_at", TZDateTime(), nullable=False),
        sa.Column(
            "user_id",
            GUID,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "tenant_id", GUID, sa.ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("feature", sa.String(32), nullable=False, index=True),
        sa.UniqueConstraint("user_id", "feature", name="uq_early_access_requests_user_feature"),
    )
    protect_tables(["early_access_requests"])


def downgrade():
    op.drop_table("early_access_requests")
    with op.batch_alter_table("tenants") as batch:
        batch.drop_column("workspace_mode")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("last_tenant_id")
        batch.drop_column("signup_intent")
