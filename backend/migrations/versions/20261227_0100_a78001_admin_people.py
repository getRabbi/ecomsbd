"""Staff panel: people come in by e-mail address, not by a token.

``platform_admins.email`` with one live row per address, and ``token_hash`` may be empty:
the login in front of the panel proves the address. Existing rows keep their token.
Downgrade removes the people who have no token, then the column.
"""

import sqlalchemy as sa
from alembic import op

revision = "a78001"
down_revision = "a77001"
branch_labels = None
depends_on = None

_LIVE = sa.text("revoked_at IS NULL")


def upgrade() -> None:
    with op.batch_alter_table("platform_admins") as table:
        table.add_column(sa.Column("email", sa.String(320), nullable=True))
        table.alter_column("token_hash", existing_type=sa.String(64), nullable=True)
    op.create_index(
        "uq_platform_admins_live_email",
        "platform_admins",
        ["email"],
        unique=True,
        postgresql_where=_LIVE,
        sqlite_where=_LIVE,
    )


def downgrade() -> None:
    op.drop_index("uq_platform_admins_live_email", table_name="platform_admins")
    op.execute("DELETE FROM platform_admins WHERE token_hash IS NULL")
    with op.batch_alter_table("platform_admins") as table:
        table.alter_column("token_hash", existing_type=sa.String(64), nullable=False)
        table.drop_column("email")
