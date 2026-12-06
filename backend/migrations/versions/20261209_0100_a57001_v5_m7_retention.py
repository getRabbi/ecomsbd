"""V5 M7 (WP-M7.1 follow-up D1): retention without losing a count.

* ``discovery_item_monthly``: the daily counters older than
  ``MARKET_RETENTION_COUNTER_DAYS`` are added into one row per (month, entity,
  surface) before the daily rows are deleted, so every total stays the same.
  A system table like ``discovery_item_daily``: RLS on, client roles revoked.
* ``market_tracking_links.clicks_total`` / ``clicks_human``: each link's click
  count, kept when the click rows go after ``MARKET_RETENTION_CLICK_DAYS``
  (the contract's click stats and the "first click" notice read these).
  Backfilled from the click rows that exist.
"""

from alembic import op
import sqlalchemy as sa
from app.db.rls import protect_tables
from app.db.types import GUID, Paisa, TZDateTime

revision = "a57001"
down_revision = "a56002"
branch_labels = None
depends_on = None

_TABLES = ["discovery_item_monthly"]
_COUNTERS = (
    "impressions",
    "opens",
    "saves",
    "shares",
    "takes",
    "applies",
    "hides",
    "clicks",
    "orders",
    "delivered",
    "returns",
)


def upgrade():
    op.create_table(
        "discovery_item_monthly",
        sa.Column("id", GUID, primary_key=True),
        sa.Column("created_at", TZDateTime(), nullable=False, index=True),
        sa.Column("updated_at", TZDateTime(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False, index=True),
        sa.Column("entity_type", sa.String(16), nullable=False),
        sa.Column("entity_id", GUID, nullable=False),
        sa.Column("surface", sa.String(16), nullable=False),
        *[sa.Column(name, sa.Integer(), nullable=False, server_default="0") for name in _COUNTERS],
        sa.Column("delivered_value_paisa", Paisa, nullable=False, server_default="0"),
        sa.UniqueConstraint(
            "month", "entity_type", "entity_id", "surface", name="uq_discovery_item_monthly_key"
        ),
    )
    op.create_index(
        "ix_discovery_item_monthly_entity_month",
        "discovery_item_monthly",
        ["entity_type", "entity_id", "month"],
    )
    protect_tables(_TABLES)

    with op.batch_alter_table("market_tracking_links") as batch:
        batch.add_column(
            sa.Column("clicks_total", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(
            sa.Column("clicks_human", sa.Integer(), nullable=False, server_default="0")
        )

    links = sa.table(
        "market_tracking_links",
        sa.column("id", GUID),
        sa.column("clicks_total", sa.Integer()),
        sa.column("clicks_human", sa.Integer()),
    )
    clicks = sa.table(
        "market_link_clicks",
        sa.column("link_id", GUID),
        sa.column("is_bot", sa.Boolean()),
    )
    total = (
        sa.select(sa.func.count())
        .select_from(clicks)
        .where(clicks.c.link_id == links.c.id)
        .scalar_subquery()
    )
    human = (
        sa.select(sa.func.count())
        .select_from(clicks)
        .where(clicks.c.link_id == links.c.id, clicks.c.is_bot.is_(sa.false()))
        .scalar_subquery()
    )
    op.execute(links.update().values(clicks_total=total, clicks_human=human))


def downgrade():
    with op.batch_alter_table("market_tracking_links") as batch:
        batch.drop_column("clicks_human")
        batch.drop_column("clicks_total")
    op.drop_index("ix_discovery_item_monthly_entity_month", table_name="discovery_item_monthly")
    for table in reversed(_TABLES):
        op.drop_table(table)
