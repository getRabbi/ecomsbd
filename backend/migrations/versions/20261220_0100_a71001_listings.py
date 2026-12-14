"""Listings (L-1, B2): where buyers order for a WEBSITE deal, and the brief.

``market_listings.destination_url`` is the seller's own page (https only) when
``destination`` is WEBSITE; ``brief`` is ``{points[], do, dont, hashtags}``.
``destination`` is String(16) with no check constraint, so WEBSITE needs no
type change. Both columns are nullable: additive, safe for the running app.

Downgrade drops the columns; listings set to WEBSITE go back to FORM first so
the older app never meets a destination it does not know.
"""

from alembic import op
import sqlalchemy as sa

from app.db.types import JSONColumn

revision = "a71001"
down_revision = "a70001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("market_listings") as batch:
        batch.add_column(sa.Column("destination_url", sa.String(300), nullable=True))
        batch.add_column(sa.Column("brief", JSONColumn, nullable=True))


def downgrade():
    op.execute("UPDATE market_listings SET destination = 'FORM' WHERE destination = 'WEBSITE'")
    with op.batch_alter_table("market_listings") as batch:
        batch.drop_column("brief")
        batch.drop_column("destination_url")
