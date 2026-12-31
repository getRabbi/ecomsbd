"""Withdrawals: the number is kept on each request, and when the number was changed. Only adds."""

import sqlalchemy as sa
from alembic import op

revision = "a90001"
down_revision = "a88001"
branch_labels = None
depends_on = None

OPERATIONS = "market_rail_operations"
PROFILES = "creator_profiles"


def upgrade() -> None:
    op.add_column(OPERATIONS, sa.Column("destination_enc", sa.Text, nullable=True))
    op.add_column(OPERATIONS, sa.Column("destination_masked", sa.String(40), nullable=True))
    op.add_column(OPERATIONS, sa.Column("note", sa.String(300), nullable=True))
    op.add_column(
        PROFILES,
        sa.Column("receive_method_changed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column(PROFILES, "receive_method_changed_at")
    op.drop_column(OPERATIONS, "note")
    op.drop_column(OPERATIONS, "destination_masked")
    op.drop_column(OPERATIONS, "destination_enc")
