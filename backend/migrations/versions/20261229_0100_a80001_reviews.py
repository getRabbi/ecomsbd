"""Ratings and reviews: one reply per review, one report and what staff decided about it;
the plain average next to the rating on the public creator projection. Only adds."""

import sqlalchemy as sa
from alembic import op

from app.db.types import GUID, TZDateTime

revision = "a80001"
down_revision = "a79001"
branch_labels = None
depends_on = None

OPEN_REPORTS = "ix_market_reviews_open_reports"
WAITING = sa.text("reported_at IS NOT NULL AND moderated_at IS NULL")


def upgrade() -> None:
    with op.batch_alter_table("market_reviews") as batch:
        batch.add_column(sa.Column("reply_text", sa.String(300), nullable=True))
        batch.add_column(
            sa.Column("reply_masked", sa.Boolean, nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("reply_at", TZDateTime, nullable=True))
        batch.add_column(sa.Column("reply_user_id", GUID, nullable=True))
        batch.add_column(sa.Column("report_reason", sa.String(16), nullable=True))
        batch.add_column(sa.Column("report_note", sa.String(300), nullable=True))
        batch.add_column(sa.Column("reported_at", TZDateTime, nullable=True))
        batch.add_column(
            sa.Column("moderation_state", sa.String(12), nullable=False, server_default="VISIBLE")
        )
        batch.add_column(sa.Column("moderated_at", TZDateTime, nullable=True))
        batch.add_column(sa.Column("moderated_by", sa.String(120), nullable=True))
        batch.add_column(sa.Column("moderation_note", sa.String(400), nullable=True))
    op.create_index(
        OPEN_REPORTS,
        "market_reviews",
        ["reported_at"],
        postgresql_where=WAITING,
        sqlite_where=WAITING,
    )
    with op.batch_alter_table("market_public_creators") as batch:
        batch.add_column(sa.Column("rating_avg", sa.String(8), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("market_public_creators") as batch:
        batch.drop_column("rating_avg")
    op.drop_index(OPEN_REPORTS, table_name="market_reviews")
    with op.batch_alter_table("market_reviews") as batch:
        for name in (
            "moderation_note",
            "moderated_by",
            "moderated_at",
            "moderation_state",
            "reported_at",
            "report_note",
            "report_reason",
            "reply_user_id",
            "reply_at",
            "reply_masked",
            "reply_text",
        ):
            batch.drop_column(name)
