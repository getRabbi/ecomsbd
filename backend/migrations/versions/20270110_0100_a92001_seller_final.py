"""Seller app, final: a picture as proof of a payment, and notes with a time on a draft.
Only adds: one empty column and one new table."""

import sqlalchemy as sa
from alembic import op

from app.db.rls import party_columns, protect_tables
from app.db.types import GUID, TZDateTime

revision = "a92001"
down_revision = "a91001"
branch_labels = None
depends_on = None

NOTES = "hire_draft_notes"


def upgrade() -> None:
    op.add_column("market_statements", sa.Column("proof_key", sa.String(200), nullable=True))
    op.create_table(
        "hire_draft_notes",
        sa.Column("id", GUID, primary_key=True),
        *party_columns(),
        sa.Column(
            "deliverable_id",
            GUID,
            sa.ForeignKey("hire_deliverables.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("round", sa.Integer, nullable=False),
        sa.Column("at_seconds", sa.Integer, nullable=True),
        sa.Column("body", sa.String(500), nullable=False),
        sa.Column("author_side", sa.String(8), nullable=False),
        sa.Column("author_user_id", GUID, nullable=True),
        sa.Column("created_at", TZDateTime, nullable=False),
        sa.Column("updated_at", TZDateTime, nullable=False),
    )
    op.create_index(f"ix_{NOTES}_deliverable", NOTES, ["deliverable_id", "created_at"])
    protect_tables([NOTES])


def downgrade() -> None:
    op.drop_table(NOTES)
    op.drop_column("market_statements", "proof_key")
