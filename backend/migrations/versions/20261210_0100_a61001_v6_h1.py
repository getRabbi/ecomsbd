"""V6 H1 (profiles, social connections, Explore): creators' social channels with
ownership proof, their OAuth connections (encrypted tokens), portfolio, rate cards,
media kits and the sellers' shortlists; V6 columns on creator profiles and the public creator projection.
RLS on, client roles revoked, every table."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a61001"
down_revision = "a57001"
branch_labels = None
depends_on = None

_TABLES = [
    "social_channels",
    "social_connections",
    "portfolio_items",
    "rate_cards",
    "rate_card_packages",
    "media_kits",
    "seller_shortlists",
    "seller_shortlist_items",
]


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

    op.create_table(
        "portfolio_items",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column("channel_row_id", GUID, nullable=True),
        sa.Column("platform", sa.String(24), nullable=False),
        sa.Column("content_id", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("url", sa.String(300), nullable=False),
        sa.Column("title", sa.String(200), nullable=True),
        sa.Column("published_at", TZDateTime(), nullable=True),
        sa.Column("views", sa.BigInteger(), nullable=True),
        sa.Column("likes", sa.BigInteger(), nullable=True),
        sa.Column("comments", sa.BigInteger(), nullable=True),
        sa.Column("source_level", sa.String(2), nullable=False),
        sa.Column("stats_read_at", TZDateTime(), nullable=True),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("available", sa.Boolean(), nullable=False),
        sa.Column("hidden", sa.Boolean(), nullable=False),
        sa.Column("featured", sa.Boolean(), nullable=False),
        sa.Column("sponsored", sa.Boolean(), nullable=False),
        sa.Column("hire_id", GUID, nullable=True),
        sa.UniqueConstraint(
            "tenant_id", "platform", "content_id", name="uq_portfolio_items_content"
        ),
    )
    _indexes("portfolio_items", "created_at", "tenant_id", "channel_row_id")

    op.create_table(
        "rate_cards",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column("published", sa.Boolean(), nullable=False),
        sa.Column("note_en", sa.String(300), nullable=True),
        sa.Column("note_bn", sa.String(300), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("tenant_id", name="uq_rate_cards_tenant_id"),
    )
    _indexes("rate_cards", "created_at", "tenant_id")

    op.create_table(
        "rate_card_packages",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column(
            "rate_card_id",
            GUID,
            sa.ForeignKey("rate_cards.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("format", sa.String(24), nullable=False),
        sa.Column("platform", sa.String(24), nullable=True),
        sa.Column("title", sa.String(120), nullable=True),
        sa.Column("terms", JSONColumn, nullable=False),
        sa.Column("delivery_days", sa.Integer(), nullable=False),
        sa.Column("revisions", sa.Integer(), nullable=False),
        sa.Column("extras", JSONColumn, nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    _indexes("rate_card_packages", "created_at", "tenant_id", "rate_card_id")

    op.create_table(
        "media_kits",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column("published", sa.Boolean(), nullable=False),
        sa.Column("headline_en", sa.String(160), nullable=True),
        sa.Column("headline_bn", sa.String(160), nullable=True),
        sa.Column("brands", JSONColumn, nullable=False),
        sa.Column("show_brands", sa.Boolean(), nullable=False),
        sa.Column("style_tags", JSONColumn, nullable=False),
        sa.UniqueConstraint("tenant_id", name="uq_media_kits_tenant_id"),
    )
    _indexes("media_kits", "created_at", "tenant_id")

    op.create_table(
        "seller_shortlists",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column("name", sa.String(80), nullable=False),
    )
    _indexes("seller_shortlists", "created_at", "tenant_id")

    op.create_table(
        "seller_shortlist_items",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column(
            "shortlist_id",
            GUID,
            sa.ForeignKey("seller_shortlists.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "creator_tenant_id",
            GUID,
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("note", sa.String(300), nullable=True),
        sa.UniqueConstraint(
            "shortlist_id", "creator_tenant_id", name="uq_seller_shortlist_items_creator"
        ),
    )
    _indexes(
        "seller_shortlist_items", "created_at", "tenant_id", "shortlist_id", "creator_tenant_id"
    )

    with op.batch_alter_table("creator_profiles") as batch:
        batch.add_column(
            sa.Column("max_active_hires", sa.Integer(), nullable=False, server_default="3")
        )
        batch.add_column(
            sa.Column("availability_status", sa.String(8), nullable=False, server_default="OPEN")
        )
        batch.add_column(sa.Column("available_from", TZDateTime(), nullable=True))
        batch.add_column(sa.Column("adult_attested_at", TZDateTime(), nullable=True))
    with op.batch_alter_table("market_public_creators") as batch:
        batch.add_column(
            sa.Column("channel_stats", JSONColumn, nullable=False, server_default=sa.text("'[]'"))
        )
        batch.add_column(
            sa.Column("videos", JSONColumn, nullable=False, server_default=sa.text("'[]'"))
        )
        batch.add_column(sa.Column("rate_card", JSONColumn, nullable=True))
        batch.add_column(sa.Column("rate_from_paisa", Paisa, nullable=True))
        batch.add_column(sa.Column("availability", JSONColumn, nullable=True))
        batch.add_column(sa.Column("about", JSONColumn, nullable=True))
    protect_tables(_TABLES)


def downgrade():
    with op.batch_alter_table("market_public_creators") as batch:
        for column in (
            "about",
            "availability",
            "rate_from_paisa",
            "rate_card",
            "videos",
            "channel_stats",
        ):
            batch.drop_column(column)
    with op.batch_alter_table("creator_profiles") as batch:
        for column in (
            "adult_attested_at",
            "available_from",
            "availability_status",
            "max_active_hires",
        ):
            batch.drop_column(column)
    for table in reversed(_TABLES):
        op.drop_table(table)
