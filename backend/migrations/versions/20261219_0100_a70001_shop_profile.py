"""Network-first P5: the shop profile creators see (``seller_market_settings``).

Logo and cover (object-storage keys from the market image pipeline), about in
English and Bangla, the shop's category, Facebook page, website and city. All
nullable: a shop fills them from Shop profile, with a completeness meter.

Downgrade drops the columns; the images stay in the bucket until its lifecycle rule.
"""

from alembic import op
import sqlalchemy as sa

revision = "a70001"
down_revision = "a69001"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("logo_key", sa.String(300)),
    ("cover_key", sa.String(300)),
    ("about_en", sa.String(1000)),
    ("about_bn", sa.String(1000)),
    ("shop_category", sa.String(60)),
    ("facebook_page", sa.String(200)),
    ("website", sa.String(200)),
    ("city", sa.String(80)),
)


def upgrade():
    with op.batch_alter_table("seller_market_settings") as batch:
        for name, kind in _COLUMNS:
            batch.add_column(sa.Column(name, kind, nullable=True))


def downgrade():
    with op.batch_alter_table("seller_market_settings") as batch:
        for name, _ in reversed(_COLUMNS):
            batch.drop_column(name)
