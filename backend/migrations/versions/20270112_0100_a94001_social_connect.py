"""The person's id at the platform behind a connection: Meta's data deletion and
"app removed" calls name it. Only adds one nullable column."""

import sqlalchemy as sa
from alembic import op

revision = "a94001"
down_revision = "a93001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("social_connections", sa.Column("provider_user_id", sa.String(64), nullable=True))
    op.create_index(
        "ix_social_connections_provider_user_id", "social_connections", ["provider_user_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_social_connections_provider_user_id", table_name="social_connections")
    op.drop_column("social_connections", "provider_user_id")
