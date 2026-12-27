"""Today cards: what a shop or a creator shows for a day, and who reported it; when a
creator last opened for work. Only adds."""

import sqlalchemy as sa
from alembic import op

from app.db.rls import protect_tables
from app.db.types import GUID, TZDateTime

revision = "a82001"
down_revision = "a81001"
branch_labels = None
depends_on = None

CARDS, REPORTS = "market_today_cards", "market_today_reports"


def _times() -> list[sa.Column]:
    return [
        sa.Column("created_at", TZDateTime, nullable=False),
        sa.Column("updated_at", TZDateTime, nullable=False),
    ]


def _tenant() -> sa.Column:
    return sa.Column(
        "tenant_id",
        GUID,
        sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )


def upgrade() -> None:
    op.create_table(
        "market_today_cards",
        sa.Column("id", GUID, primary_key=True),
        _tenant(),
        sa.Column("user_id", GUID, nullable=True),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("line", sa.String(60), nullable=False),
        sa.Column("text", sa.String(140), nullable=True),
        sa.Column("image_key", sa.String(400), nullable=False),
        sa.Column(
            "package_id",
            GUID,
            sa.ForeignKey("rate_card_packages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "listing_id",
            GUID,
            sa.ForeignKey("market_listings.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("state", sa.String(8), nullable=False),
        sa.Column("hold_reason", sa.String(8), nullable=True),
        sa.Column("expires_at", TZDateTime, nullable=False),
        sa.Column("ended_at", TZDateTime, nullable=True),
        sa.Column("report_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("decided_at", TZDateTime, nullable=True),
        sa.Column("decided_by", sa.String(120), nullable=True),
        sa.Column("decision_note", sa.String(400), nullable=True),
        *_times(),
    )
    op.create_index("ix_market_today_cards_state_expires", CARDS, ["state", "expires_at"])
    op.create_table(
        "market_today_reports",
        sa.Column("id", GUID, primary_key=True),
        _tenant(),
        sa.Column(
            "card_id", GUID, sa.ForeignKey(f"{CARDS}.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("reason", sa.String(16), nullable=False),
        *_times(),
        sa.UniqueConstraint("card_id", "tenant_id", name="uq_market_today_reports_card_tenant"),
    )
    protect_tables([CARDS, REPORTS])
    with op.batch_alter_table("creator_profiles") as batch:
        batch.add_column(sa.Column("open_since", TZDateTime, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("creator_profiles") as batch:
        batch.drop_column("open_since")
    op.drop_table(REPORTS)
    op.drop_table(CARDS)
