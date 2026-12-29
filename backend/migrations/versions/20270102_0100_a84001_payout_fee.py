"""The withdrawal fee an operation was requested under. Only adds; every old row is 0."""

import sqlalchemy as sa
from alembic import op

revision = "a84001"
down_revision = "a83001"
branch_labels = None
depends_on = None

TABLE = "market_rail_operations"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("fee_bps", sa.Integer, nullable=False, server_default="0"))
    op.add_column(TABLE, sa.Column("fee_paisa", sa.BigInteger, nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column(TABLE, "fee_paisa")
    op.drop_column(TABLE, "fee_bps")
