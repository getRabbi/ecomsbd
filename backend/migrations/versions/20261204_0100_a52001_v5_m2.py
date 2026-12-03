"""V5 M2 (deals): contracts, applications, invites, deal threads and messages,
tracking links, promo codes, link clicks, contract posts and sample requests.
Every table is party-owned (seller + creator). RLS on, client roles revoked.
``orders.channel`` gains the value SEEDING (a VARCHAR, no DDL)."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import party_columns, protect_tables
from app.db.types import GUID, JSONColumn, TZDateTime

revision = "a52001"
down_revision = "a51001"
branch_labels = None
depends_on = None

_TABLES = [
    "market_contracts",
    "market_applications",
    "market_invites",
    "market_threads",
    "market_messages",
    "market_tracking_links",
    "market_promo_codes",
    "market_link_clicks",
    "market_contract_posts",
    "market_sample_requests",
]


def _base():
    return [
        sa.Column("id", GUID, primary_key=True),
        sa.Column("created_at", TZDateTime(), nullable=False, index=True),
        sa.Column("updated_at", TZDateTime(), nullable=False),
        *party_columns(),
    ]


def _listing():
    return sa.Column(
        "listing_id",
        GUID,
        sa.ForeignKey("market_listings.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )


def _contract():
    return sa.Column(
        "contract_id",
        GUID,
        sa.ForeignKey("market_contracts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


def upgrade():
    op.create_table(
        "market_contracts",
        *_base(),
        _listing(),
        sa.Column("terms_version", sa.Integer(), nullable=False),
        sa.Column("terms_snapshot", JSONColumn, nullable=False),
        sa.Column("terms_origin", sa.String(12), nullable=False),
        sa.Column("pending_terms_version", sa.Integer(), nullable=True),
        sa.Column("pending_terms_snapshot", JSONColumn, nullable=True),
        sa.Column("pending_effective_at", TZDateTime(), nullable=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, index=True),
        sa.Column("started_at", TZDateTime(), nullable=False),
        sa.Column("paused_at", TZDateTime(), nullable=True),
        sa.Column("paused_by", sa.String(12), nullable=True),
        sa.Column("pause_reason", sa.String(200), nullable=True),
        sa.Column("ended_at", TZDateTime(), nullable=True),
        sa.Column("ended_by", sa.String(12), nullable=True),
        sa.Column("end_reason", sa.String(200), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_market_contracts_version_positive"),
    )
    op.create_index(
        "ix_market_contracts_listing_creator",
        "market_contracts",
        ["listing_id", "creator_tenant_id", "status"],
    )

    op.create_table(
        "market_applications",
        *_base(),
        _listing(),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("state", sa.String(12), nullable=False, index=True),
        sa.Column("rule", sa.String(12), nullable=True),
        sa.Column("decided_by_user_id", GUID, nullable=True),
        sa.Column("decided_at", TZDateTime(), nullable=True),
        sa.Column("decline_reason", sa.String(200), nullable=True),
        sa.Column("contract_id", GUID, nullable=True),
    )
    op.create_index(
        "ix_market_applications_listing_state", "market_applications", ["listing_id", "state"]
    )

    op.create_table(
        "market_invites",
        *_base(),
        _listing(),
        sa.Column("terms", JSONColumn, nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("state", sa.String(12), nullable=False, index=True),
        sa.Column("expires_at", TZDateTime(), nullable=False),
        sa.Column("invited_by_user_id", GUID, nullable=True),
        sa.Column("decided_at", TZDateTime(), nullable=True),
        sa.Column("contract_id", GUID, nullable=True),
    )

    op.create_table(
        "market_threads",
        *_base(),
        _listing(),
        sa.Column("contract_id", GUID, nullable=True),
        sa.Column("last_message_at", TZDateTime(), nullable=True),
        sa.Column("seller_unread", sa.Integer(), nullable=False),
        sa.Column("creator_unread", sa.Integer(), nullable=False),
        sa.UniqueConstraint("listing_id", "creator_tenant_id", name="uq_market_threads_pair"),
    )

    op.create_table(
        "market_messages",
        *_base(),
        sa.Column(
            "thread_id",
            GUID,
            sa.ForeignKey("market_threads.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("sender_tenant_id", GUID, nullable=True),
        sa.Column("sender_user_id", GUID, nullable=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("body_masked", sa.Boolean(), nullable=False),
        sa.Column("offer_terms", JSONColumn, nullable=True),
        sa.Column("offer_state", sa.String(12), nullable=True),
        sa.Column("offer_reply_to", GUID, nullable=True),
        sa.Column("attachments", JSONColumn, nullable=False),
    )
    op.create_index(
        "ix_market_messages_thread_created", "market_messages", ["thread_id", "created_at"]
    )

    op.create_table(
        "market_tracking_links",
        *_base(),
        _contract(),
        sa.Column("code", sa.String(7), nullable=False),
        sa.Column("channel_tag", sa.String(24), nullable=True),
        sa.Column("disabled_at", TZDateTime(), nullable=True),
        sa.UniqueConstraint("code", name="uq_market_tracking_links_code"),
    )

    op.create_table(
        "market_promo_codes",
        *_base(),
        _contract(),
        sa.Column("code", sa.String(12), nullable=False),
        sa.Column("edited_at", TZDateTime(), nullable=True),
        sa.Column("disabled_at", TZDateTime(), nullable=True),
        sa.UniqueConstraint("seller_tenant_id", "code", name="uq_market_promo_codes_seller_code"),
    )

    op.create_table(
        "market_link_clicks",
        *_base(),
        sa.Column(
            "link_id",
            GUID,
            sa.ForeignKey("market_tracking_links.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("clicked_at", TZDateTime(), nullable=False, index=True),
        sa.Column("ip_hash", sa.String(32), nullable=False),
        sa.Column("ua_family", sa.String(24), nullable=False),
        sa.Column("is_bot", sa.Boolean(), nullable=False),
        sa.Column("bot_reason", sa.String(16), nullable=True),
        sa.Column("referrer_host", sa.String(120), nullable=True),
        sa.Column("vid_hash", sa.String(32), nullable=True),
    )
    op.create_index(
        "ix_market_link_clicks_link_clicked", "market_link_clicks", ["link_id", "clicked_at"]
    )
    op.create_index(
        "ix_market_link_clicks_link_ip", "market_link_clicks", ["link_id", "ip_hash", "clicked_at"]
    )

    op.create_table(
        "market_contract_posts",
        *_base(),
        _contract(),
        sa.Column("url", sa.String(300), nullable=False),
        sa.Column("platform", sa.String(24), nullable=False),
        sa.Column("posted_at", TZDateTime(), nullable=False),
    )

    op.create_table(
        "market_sample_requests",
        *_base(),
        _listing(),
        sa.Column("contract_id", GUID, nullable=True),
        sa.Column("state", sa.String(12), nullable=False, index=True),
        sa.Column("order_id", GUID, sa.ForeignKey("orders.id", ondelete="SET NULL"), nullable=True),
        sa.Column("shipping_enc", sa.Text(), nullable=True),
        sa.Column("district", sa.String(40), nullable=True),
        sa.Column("consent_at", TZDateTime(), nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("decided_by_user_id", GUID, nullable=True),
        sa.Column("decided_at", TZDateTime(), nullable=True),
        sa.Column("decline_reason", sa.String(200), nullable=True),
    )
    op.create_index(
        "ix_market_sample_requests_listing_state",
        "market_sample_requests",
        ["listing_id", "state"],
    )

    protect_tables(_TABLES)


def downgrade():
    for table in reversed(_TABLES):
        op.drop_table(table)
