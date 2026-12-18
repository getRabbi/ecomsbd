"""Fees program D4: keyed hashes of where a user signs in and acts on money.

``link_signals`` holds one row per user, kind (``NETWORK`` / ``DEVICE``) and hash, kept
90 days after it was last seen. Additive. Downgrade drops the table.
"""

from alembic import op
import sqlalchemy as sa

from app.db.rls import protect_tables
from app.db.types import GUID, TZDateTime

revision = "a73001"
down_revision = "a72001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "link_signals",
        sa.Column("id", GUID, nullable=False),
        sa.Column("user_id", GUID, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("value_hash", sa.String(64), nullable=False),
        sa.Column("last_action", sa.String(24), nullable=False),
        sa.Column("first_seen_at", TZDateTime, nullable=False),
        sa.Column("last_seen_at", TZDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_link_signals"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_link_signals_user_id_users", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("user_id", "kind", "value_hash", name="uq_link_signals_user_kind_hash"),
    )
    op.create_index("ix_link_signals_kind_hash", "link_signals", ["kind", "value_hash"])
    op.create_index("ix_link_signals_last_seen_at", "link_signals", ["last_seen_at"])
    protect_tables(["link_signals"])


def downgrade():
    op.drop_table("link_signals")
