"""TikTok: which app a connection was made through, the account's own profile, the tracked
numbers of a chosen video, and their readings. Only adds; one text column gets longer."""

import sqlalchemy as sa
from alembic import op

from app.db.rls import protect_tables
from app.db.types import GUID, TZDateTime

revision = "a86001"
down_revision = "a85001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "social_connections",
        sa.Column("environment", sa.String(12), nullable=False, server_default="PRODUCTION"),
    )
    op.add_column("social_connections", sa.Column("last_synced_at", TZDateTime, nullable=True))
    op.add_column("social_channels", sa.Column("bio", sa.String(300), nullable=True))
    op.add_column("social_channels", sa.Column("is_verified", sa.Boolean, nullable=True))
    op.add_column("social_channels", sa.Column("following", sa.BigInteger, nullable=True))
    op.add_column("social_channels", sa.Column("likes_total", sa.BigInteger, nullable=True))
    # TikTok's picture links are longer than 500 characters. A longer VARCHAR rewrites nothing.
    with op.batch_alter_table("social_channels") as batch:
        batch.alter_column(
            "thumbnail_url",
            existing_type=sa.String(500),
            type_=sa.String(1000),
            existing_nullable=True,
        )

    op.add_column("portfolio_items", sa.Column("shares", sa.BigInteger, nullable=True))
    op.add_column("portfolio_items", sa.Column("duration_seconds", sa.Integer, nullable=True))
    op.add_column("portfolio_items", sa.Column("cover_url", sa.Text, nullable=True))
    op.add_column("portfolio_items", sa.Column("cover_read_at", TZDateTime, nullable=True))
    op.add_column("portfolio_items", sa.Column("next_read_at", TZDateTime, nullable=True))
    op.add_column(
        "portfolio_items",
        sa.Column("read_failures", sa.Integer, nullable=False, server_default="0"),
    )
    op.add_column("portfolio_items", sa.Column("read_error", sa.String(40), nullable=True))
    op.create_index("ix_portfolio_items_next_read_at", "portfolio_items", ["next_read_at"])

    op.create_table(
        "video_readings",
        sa.Column("id", GUID, primary_key=True),
        sa.Column(
            "tenant_id",
            GUID,
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "item_id",
            GUID,
            sa.ForeignKey("portfolio_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("views", sa.BigInteger, nullable=True),
        sa.Column("likes", sa.BigInteger, nullable=True),
        sa.Column("comments", sa.BigInteger, nullable=True),
        sa.Column("shares", sa.BigInteger, nullable=True),
        sa.Column("read_at", TZDateTime, nullable=False),
        sa.Column("created_at", TZDateTime, nullable=False),
        sa.Column("updated_at", TZDateTime, nullable=False),
        sa.UniqueConstraint("item_id", "read_at", name="uq_video_readings_item"),
    )
    protect_tables(["video_readings"])


def downgrade() -> None:
    op.drop_table("video_readings")
    op.drop_index("ix_portfolio_items_next_read_at", table_name="portfolio_items")
    for column in (
        "read_error",
        "read_failures",
        "next_read_at",
        "cover_read_at",
        "cover_url",
        "duration_seconds",
        "shares",
    ):
        op.drop_column("portfolio_items", column)
    with op.batch_alter_table("social_channels") as batch:
        batch.alter_column(
            "thumbnail_url",
            existing_type=sa.String(1000),
            type_=sa.String(500),
            existing_nullable=True,
            postgresql_using="left(thumbnail_url, 500)",
        )
    for column in ("likes_total", "following", "is_verified", "bio"):
        op.drop_column("social_channels", column)
    op.drop_column("social_connections", "last_synced_at")
    op.drop_column("social_connections", "environment")
