"""One optional video per listing: its object key and length, also on the public projection.
Only adds."""

import sqlalchemy as sa
from alembic import op

revision = "a81001"
down_revision = "a80001"
branch_labels = None
depends_on = None

TABLES = ("market_listings", "market_public_listings")


def upgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("video_key", sa.String(200), nullable=True))
            batch.add_column(sa.Column("video_seconds", sa.Integer, nullable=True))


def downgrade() -> None:
    for table in reversed(TABLES):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("video_seconds")
            batch.drop_column("video_key")
