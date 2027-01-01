"""Withdrawals sent by hand: what staff set on their desk, and one TrxID for one withdrawal.
Only adds: a new table and an index that covers no row of today."""

import sqlalchemy as sa
from alembic import op

from app.db.rls import protect_tables
from app.db.types import GUID, Paisa, TZDateTime

revision = "a91001"
down_revision = "a90001"
branch_labels = None
depends_on = None

DESK = "market_payout_desk"
REF = "uq_market_rail_operations_manual_ref"


def upgrade() -> None:
    op.create_table(
        "market_payout_desk",
        sa.Column("id", GUID, primary_key=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("amount_paisa", Paisa, nullable=True),
        sa.Column("note", sa.String(400), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZDateTime, nullable=False),
        sa.Column("updated_at", TZDateTime, nullable=False),
    )
    op.create_index(f"ix_{DESK}_created_at", DESK, ["created_at"])
    protect_tables([DESK])
    op.create_index(
        REF,
        "market_rail_operations",
        ["provider_ref"],
        unique=True,
        postgresql_where=sa.text("rail = 'manual'"),
        sqlite_where=sa.text("rail = 'manual'"),
    )


def downgrade() -> None:
    op.drop_index(REF, table_name="market_rail_operations")
    op.drop_table(DESK)
