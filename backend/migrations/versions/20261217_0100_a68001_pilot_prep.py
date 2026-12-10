"""Pilot prep: ``tenants.is_test`` (release and pilot test accounts, left out of
metrics; every existing row false), and support's decision on an early-access
request (``status`` PENDING for every existing row, who decided and when) plus the
channel links a creator gave when joining the waitlist. Columns only: the table's
RLS from a67001 stays as it is."""

from alembic import op
import sqlalchemy as sa
from app.db.types import JSONColumn, TZDateTime

revision = "a68001"
down_revision = "a67001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("tenants") as batch:
        batch.add_column(
            sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    with op.batch_alter_table("early_access_requests") as batch:
        batch.add_column(
            sa.Column("status", sa.String(16), nullable=False, server_default="PENDING")
        )
        batch.add_column(
            sa.Column("channel_links", JSONColumn, nullable=False, server_default=sa.text("'[]'"))
        )
        batch.add_column(sa.Column("decided_at", TZDateTime(), nullable=True))
        batch.add_column(sa.Column("decided_by", sa.String(120), nullable=True))
        batch.create_index("ix_early_access_requests_status", ["status"])


def downgrade():
    with op.batch_alter_table("early_access_requests") as batch:
        batch.drop_index("ix_early_access_requests_status")
        batch.drop_column("decided_by")
        batch.drop_column("decided_at")
        batch.drop_column("channel_links")
        batch.drop_column("status")
    with op.batch_alter_table("tenants") as batch:
        batch.drop_column("is_test")
