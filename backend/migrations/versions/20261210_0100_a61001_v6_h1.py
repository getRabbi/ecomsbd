"""V6 H1 (profiles, social connections, Explore): creators' social channels with
ownership proof and their OAuth connections (encrypted tokens). RLS on, client
roles revoked, every table."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import protect_tables
from app.db.types import GUID, JSONColumn, TZDateTime

revision = "a61001"
down_revision = "a57001"
branch_labels = None
depends_on = None

_TABLES = ["social_channels", "social_connections"]


def _stamps():
    return [
        sa.Column("created_at", TZDateTime(), nullable=False),
        sa.Column("updated_at", TZDateTime(), nullable=False),
    ]


def _tenant():
    return sa.Column(
        "tenant_id", GUID, sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )


def _indexes(table, *columns):
    for column in columns:
        op.create_index(f"ix_{table}_{column}", table, [column])


def upgrade():
    op.create_table(
        "social_channels",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column("platform", sa.String(24), nullable=False),
        sa.Column("channel_id", sa.String(64), nullable=False),
        sa.Column("url", sa.String(300), nullable=False),
        sa.Column("handle", sa.String(100), nullable=True),
        sa.Column("title", sa.String(200), nullable=True),
        sa.Column("thumbnail_url", sa.String(500), nullable=True),
        sa.Column("followers", sa.BigInteger(), nullable=True),
        sa.Column("video_count", sa.BigInteger(), nullable=True),
        sa.Column("view_count", sa.BigInteger(), nullable=True),
        sa.Column("stats_read_at", TZDateTime(), nullable=True),
        sa.Column("verified_level", sa.String(2), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("ownership_code", sa.String(24), nullable=False),
        sa.Column("ownership_method", sa.String(24), nullable=True),
        sa.Column("ownership_verified_at", TZDateTime(), nullable=True),
        sa.Column("connection_id", GUID, nullable=True),
        sa.UniqueConstraint(
            "tenant_id", "platform", "channel_id", name="uq_social_channels_channel"
        ),
    )
    _indexes("social_channels", "created_at", "tenant_id", "channel_id", "status")

    op.create_table(
        "social_connections",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column("platform", sa.String(24), nullable=False),
        sa.Column("external_account_id", sa.String(64), nullable=False),
        sa.Column("account_name", sa.String(200), nullable=True),
        sa.Column("token_enc", sa.Text(), nullable=True),
        sa.Column("refresh_token_enc", sa.Text(), nullable=True),
        sa.Column("scopes", JSONColumn, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("expires_at", TZDateTime(), nullable=True),
        sa.Column("refresh_expires_at", TZDateTime(), nullable=True),
        sa.Column("last_refreshed_at", TZDateTime(), nullable=True),
        sa.Column("connected_by", GUID, nullable=True),
        sa.Column("last_error", sa.String(40), nullable=True),
        sa.UniqueConstraint(
            "tenant_id", "platform", "external_account_id", name="uq_social_connections_account"
        ),
    )
    _indexes("social_connections", "created_at", "tenant_id", "status", "expires_at")
    protect_tables(_TABLES)


def downgrade():
    for table in reversed(_TABLES):
        op.drop_table(table)
