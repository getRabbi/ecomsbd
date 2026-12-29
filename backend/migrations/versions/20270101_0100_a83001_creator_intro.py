"""A creator's intro video, who reported it, and what the public page shows. Only adds."""

import sqlalchemy as sa
from alembic import op

from app.db.rls import protect_tables
from app.db.types import GUID, TZDateTime

revision = "a83001"
down_revision = "a82001"
branch_labels = None
depends_on = None

VIDEOS, REPORTS = "creator_intro_videos", "creator_intro_reports"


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
        "creator_intro_videos",
        sa.Column("id", GUID, primary_key=True),
        _tenant(),
        sa.Column("video_key", sa.String(400), nullable=True),
        sa.Column("video_seconds", sa.Integer, nullable=True),
        sa.Column("uploaded_at", TZDateTime, nullable=True),
        sa.Column("state", sa.String(8), nullable=False),
        sa.Column("hold_reason", sa.String(8), nullable=True),
        sa.Column("needs_check", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("report_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("decided_at", TZDateTime, nullable=True),
        sa.Column("decided_by", sa.String(120), nullable=True),
        sa.Column("decision_note", sa.String(400), nullable=True),
        *_times(),
        sa.UniqueConstraint("tenant_id", name="uq_creator_intro_videos_tenant_id"),
    )
    op.create_table(
        "creator_intro_reports",
        sa.Column("id", GUID, primary_key=True),
        _tenant(),
        sa.Column(
            "intro_id", GUID, sa.ForeignKey(f"{VIDEOS}.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("reason", sa.String(16), nullable=False),
        *_times(),
        sa.UniqueConstraint("intro_id", "tenant_id", name="uq_creator_intro_reports_intro_tenant"),
    )
    protect_tables([VIDEOS, REPORTS])
    with op.batch_alter_table("market_public_creators") as batch:
        batch.add_column(sa.Column("intro_video_key", sa.String(400), nullable=True))
        batch.add_column(sa.Column("intro_video_seconds", sa.Integer, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("market_public_creators") as batch:
        batch.drop_column("intro_video_seconds")
        batch.drop_column("intro_video_key")
    op.drop_table(REPORTS)
    op.drop_table(VIDEOS)
