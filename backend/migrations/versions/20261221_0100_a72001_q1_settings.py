"""Real-user QA Q-1: seller deal defaults and the shop's first-published date.

``seller_market_settings.default_deal_mode`` is who approves applications on a
NEW listing (``OPEN`` or ``APPROVAL``; NULL keeps today's OPEN default).
``seller_market_settings.payout_note`` is the seller's note on every creator
statement ("Paying creators": how and when they pay).
``market_public_listings.shop_first_published_at`` is when the listing's shop
first published any deal, for the creators' "New shops" filter (L10); it is
backfilled here from ``market_listings.published_at`` and kept by the projector.

All three are nullable: additive, safe for the running app. Downgrade drops them.
"""

from alembic import op
import sqlalchemy as sa

from app.db.types import TZDateTime

revision = "a72001"
down_revision = "a71001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("seller_market_settings") as batch:
        batch.add_column(sa.Column("default_deal_mode", sa.String(16), nullable=True))
        batch.add_column(sa.Column("payout_note", sa.String(300), nullable=True))
    with op.batch_alter_table("market_public_listings") as batch:
        batch.add_column(sa.Column("shop_first_published_at", TZDateTime, nullable=True))
    op.execute(
        """
        UPDATE market_public_listings
        SET shop_first_published_at = (
            SELECT MIN(other.published_at)
            FROM market_listings AS mine
            JOIN market_listings AS other ON other.tenant_id = mine.tenant_id
            WHERE mine.id = market_public_listings.id
        )
        """
    )


def downgrade():
    with op.batch_alter_table("market_public_listings") as batch:
        batch.drop_column("shop_first_published_at")
    with op.batch_alter_table("seller_market_settings") as batch:
        batch.drop_column("payout_note")
        batch.drop_column("default_deal_mode")
