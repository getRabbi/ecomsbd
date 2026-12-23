"""Staff panel: what was answered or noted on a support case. RLS on, client roles revoked."""

import sqlalchemy as sa
from alembic import op

from app.db.rls import protect_tables
from app.db.types import GUID, JSONColumn, TZDateTime

revision = "a79001"
down_revision = "a78001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "support_case_messages",
        sa.Column("id", GUID, primary_key=True),
        sa.Column(
            "case_id",
            GUID,
            sa.ForeignKey(
                "support_cases.id",
                name="fk_support_case_messages_case_id_support_cases",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("author", sa.String(120), nullable=False),
        sa.Column("delivery", JSONColumn, nullable=False),
        sa.Column("created_at", TZDateTime, nullable=False),
    )
    op.create_index(
        "ix_support_case_messages_case", "support_case_messages", ["case_id", "created_at"]
    )
    protect_tables(("support_case_messages",))


def downgrade() -> None:
    op.drop_table("support_case_messages")
