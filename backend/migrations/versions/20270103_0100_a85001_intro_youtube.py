"""The intro video is a YouTube video: its id, on the row and on the public page. Only adds."""

import sqlalchemy as sa
from alembic import op

revision = "a85001"
down_revision = "a84001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("creator_intro_videos", sa.Column("youtube_id", sa.String(11), nullable=True))
    op.add_column(
        "market_public_creators", sa.Column("intro_youtube_id", sa.String(11), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("market_public_creators", "intro_youtube_id")
    op.drop_column("creator_intro_videos", "youtube_id")
