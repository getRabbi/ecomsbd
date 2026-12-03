"""V5 M1 (supply): creator profiles and channels, handle redirects, follows,
market listings and their append-only terms, seller market settings, and the
three public projection tables. RLS on, client roles revoked, every table."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a51001"
down_revision = "a50001"
branch_labels = None
depends_on = None

_TABLES = [
    "creator_profiles",
    "creator_channels",
    "market_handle_redirects",
    "market_follows",
    "market_listings",
    "market_listing_terms",
    "seller_market_settings",
    "market_public_listings",
    "market_public_creators",
    "market_public_sellers",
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
        "creator_profiles",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column("handle", sa.String(24), nullable=True),
        sa.Column("handle_changed_at", TZDateTime(), nullable=True),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("bio_en", sa.String(500), nullable=True),
        sa.Column("bio_bn", sa.String(500), nullable=True),
        sa.Column("avatar_key", sa.String(400), nullable=True),
        sa.Column("niches", JSONColumn, nullable=False),
        sa.Column("audience_districts", JSONColumn, nullable=False),
        sa.Column("languages", JSONColumn, nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("level_changed_at", TZDateTime(), nullable=True),
        sa.Column("storefront_enabled", sa.Boolean(), nullable=False),
        sa.Column("onboarding_completed_at", TZDateTime(), nullable=True),
        sa.Column("terms_accepted_version", sa.String(32), nullable=True),
        sa.Column("terms_accepted_at", TZDateTime(), nullable=True),
        sa.Column("receive_method_enc", sa.Text(), nullable=True),
        sa.UniqueConstraint("tenant_id", name="uq_creator_profiles_tenant_id"),
        sa.UniqueConstraint("handle", name="uq_creator_profiles_handle"),
    )
    _indexes("creator_profiles", "created_at", "tenant_id")

    op.create_table(
        "creator_channels",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column("platform", sa.String(24), nullable=False),
        sa.Column("url", sa.String(300), nullable=False),
        sa.Column("followers_declared", sa.Integer(), nullable=False),
        sa.Column("followers_verified", sa.Integer(), nullable=True),
        sa.Column("verified_at", TZDateTime(), nullable=True),
        sa.Column("verified_by", sa.String(120), nullable=True),
        sa.UniqueConstraint("tenant_id", "platform", "url", name="uq_creator_channels_url"),
        sa.CheckConstraint(
            "followers_declared >= 0", name="ck_creator_channels_followers_declared_non_negative"
        ),
    )
    _indexes("creator_channels", "created_at", "tenant_id")

    op.create_table(
        "market_handle_redirects",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        sa.Column("old_handle", sa.String(24), nullable=False),
        sa.Column(
            "tenant_id", GUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("expires_at", TZDateTime(), nullable=False),
        sa.UniqueConstraint("old_handle", name="uq_market_handle_redirects_old"),
    )
    _indexes("market_handle_redirects", "created_at", "tenant_id")

    op.create_table(
        "market_follows",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column(
            "followee_tenant_id",
            GUID,
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.UniqueConstraint("tenant_id", "followee_tenant_id", name="uq_market_follows_pair"),
    )
    _indexes("market_follows", "created_at", "tenant_id", "followee_tenant_id")

    op.create_table(
        "market_listings",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column(
            "product_id", GUID, sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("variant_ids", JSONColumn, nullable=False),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("title_en", sa.String(120), nullable=False),
        sa.Column("title_bn", sa.String(120), nullable=True),
        sa.Column("description_en", sa.Text(), nullable=True),
        sa.Column("description_bn", sa.Text(), nullable=True),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("tags", JSONColumn, nullable=False),
        sa.Column("display_price_paisa", Paisa, nullable=False),
        sa.Column("images", JSONColumn, nullable=False),
        sa.Column("deal_mode", sa.String(16), nullable=False),
        sa.Column("current_terms_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("pause_reason", sa.String(120), nullable=True),
        sa.Column("max_creators", sa.Integer(), nullable=True),
        sa.Column("auto_approve", JSONColumn, nullable=False),
        sa.Column("destination", sa.String(16), nullable=False),
        sa.Column("moderation_state", sa.String(20), nullable=False),
        sa.Column("moderation_reason", sa.String(300), nullable=True),
        sa.Column("published_at", TZDateTime(), nullable=True),
        sa.Column("ends_at", TZDateTime(), nullable=True),
        sa.UniqueConstraint("slug", name="uq_market_listings_slug"),
        sa.CheckConstraint(
            "display_price_paisa >= 0", name="ck_market_listings_display_price_non_negative"
        ),
    )
    _indexes("market_listings", "created_at", "tenant_id", "product_id", "status")
    op.create_index("ix_market_listings_tenant_status", "market_listings", ["tenant_id", "status"])

    op.create_table(
        "market_listing_terms",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column(
            "listing_id",
            GUID,
            sa.ForeignKey("market_listings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("terms", JSONColumn, nullable=False),
        sa.Column("change", sa.String(16), nullable=False),
        sa.Column("created_by_user_id", GUID, nullable=True),
        sa.UniqueConstraint("listing_id", "version", name="uq_market_listing_terms_version"),
    )
    _indexes("market_listing_terms", "created_at", "tenant_id", "listing_id")

    op.create_table(
        "seller_market_settings",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column("default_terms", JSONColumn, nullable=False),
        sa.Column("default_destination", sa.String(16), nullable=False),
        sa.Column("default_max_creators", sa.Integer(), nullable=True),
        sa.Column("public_page_enabled", sa.Boolean(), nullable=False),
        sa.Column("public_slug", sa.String(60), nullable=True),
        sa.Column("public_name", sa.String(120), nullable=True),
        sa.Column("messenger_page_ref", sa.String(120), nullable=True),
        sa.Column("whatsapp_number_enc", sa.Text(), nullable=True),
        sa.Column("max_auto_invites_daily", sa.Integer(), nullable=False),
        sa.Column("terms_accepted_version", sa.String(32), nullable=True),
        sa.Column("terms_accepted_at", TZDateTime(), nullable=True),
        sa.UniqueConstraint("tenant_id", name="uq_seller_market_settings_tenant_id"),
        sa.UniqueConstraint("public_slug", name="uq_seller_market_settings_public_slug"),
    )
    _indexes("seller_market_settings", "created_at", "tenant_id")

    op.create_table(
        "market_public_listings",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("seller_slug", sa.String(60), nullable=True),
        sa.Column("seller_name", sa.String(120), nullable=False),
        sa.Column("title_en", sa.String(120), nullable=False),
        sa.Column("title_bn", sa.String(120), nullable=True),
        sa.Column("description_en", sa.Text(), nullable=True),
        sa.Column("description_bn", sa.Text(), nullable=True),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("tags", JSONColumn, nullable=False),
        sa.Column("display_price_paisa", Paisa, nullable=False),
        sa.Column("commission_display", JSONColumn, nullable=False),
        sa.Column("per_delivered_paisa", Paisa, nullable=False),
        sa.Column("images", JSONColumn, nullable=False),
        sa.Column("badges", JSONColumn, nullable=False),
        sa.Column("creators_earning_band", sa.String(16), nullable=True),
        sa.Column("deal_mode", sa.String(16), nullable=False),
        sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column("published_at", TZDateTime(), nullable=True),
        sa.UniqueConstraint("slug", name="uq_market_public_listings_slug"),
    )
    _indexes("market_public_listings", "created_at", "seller_slug", "category", "published_at")

    op.create_table(
        "market_public_creators",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        sa.Column("handle", sa.String(24), nullable=False),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("bio_en", sa.String(500), nullable=True),
        sa.Column("bio_bn", sa.String(500), nullable=True),
        sa.Column("avatar_key", sa.String(400), nullable=True),
        sa.Column("niches", JSONColumn, nullable=False),
        sa.Column("links", JSONColumn, nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("delivered_band", sa.String(16), nullable=True),
        sa.Column("rating", sa.String(8), nullable=True),
        sa.Column("storefront_items", JSONColumn, nullable=False),
        sa.UniqueConstraint("handle", name="uq_market_public_creators_handle"),
    )
    _indexes("market_public_creators", "created_at")

    op.create_table(
        "market_public_sellers",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        sa.Column("slug", sa.String(60), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("badges", JSONColumn, nullable=False),
        sa.Column("delivered_band", sa.String(16), nullable=True),
        sa.UniqueConstraint("slug", name="uq_market_public_sellers_slug"),
    )
    _indexes("market_public_sellers", "created_at")

    protect_tables(_TABLES)


def downgrade():
    for table in reversed(_TABLES):
        op.drop_table(table)
