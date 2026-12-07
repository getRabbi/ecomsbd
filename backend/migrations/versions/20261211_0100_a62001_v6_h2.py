"""V6 H2 (campaigns, bids, direct hire): campaign briefs and their items, sealed
bids and applications, counters, invites. RLS on, client roles revoked, every table."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import party_columns, protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a62001"
down_revision = "a61001"
branch_labels = None
depends_on = None

_TABLES = [
    "hire_campaigns",
    "hire_campaign_items",
    "hire_campaign_bids",
    "hire_campaign_counters",
    "hire_campaign_invites",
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
        "hire_campaigns",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("objective", sa.String(12), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("visibility", sa.String(12), nullable=False),
        sa.Column("pricing_mode", sa.String(8), nullable=False),
        sa.Column("brief", JSONColumn, nullable=False),
        sa.Column("budget_paisa", Paisa, nullable=False),
        sa.Column("per_creator_max_paisa", Paisa, nullable=False),
        sa.Column("settle_days", sa.Integer(), nullable=False),
        sa.Column("apply_until", TZDateTime(), nullable=False),
        sa.Column("template_key", sa.String(40), nullable=True),
        sa.Column("moderation_reason", sa.String(200), nullable=True),
        sa.Column("published_at", TZDateTime(), nullable=True),
        sa.Column("closed_at", TZDateTime(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("budget_paisa > 0", name="ck_hire_campaigns_budget_positive"),
        sa.CheckConstraint(
            "per_creator_max_paisa > 0 AND per_creator_max_paisa <= budget_paisa",
            name="ck_hire_campaigns_per_creator_within_budget",
        ),
    )
    _indexes(
        "hire_campaigns", "created_at", "tenant_id", "category", "state", "apply_until", "published_at"
    )

    op.create_table(
        "hire_campaign_items",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        _tenant(),
        sa.Column(
            "campaign_id",
            GUID,
            sa.ForeignKey("hire_campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("product_id", GUID, nullable=True),
        sa.Column("listing_id", GUID, nullable=True),
        sa.Column("format", sa.String(24), nullable=False),
        sa.Column("platforms", JSONColumn, nullable=False),
    )
    _indexes("hire_campaign_items", "created_at", "tenant_id", "campaign_id")

    op.create_table(
        "hire_campaign_bids",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        sa.Column(
            "campaign_id",
            GUID,
            sa.ForeignKey("hire_campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item_id", GUID, nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("format", sa.String(24), nullable=False),
        sa.Column("platform", sa.String(24), nullable=True),
        sa.Column("terms", JSONColumn, nullable=False),
        sa.Column("pricing_model", sa.String(16), nullable=False),
        sa.Column("funding_paisa", Paisa, nullable=False),
        sa.Column("delivery_date", sa.Date(), nullable=False),
        sa.Column("revisions", sa.Integer(), nullable=False),
        sa.Column("pitch", sa.String(1000), nullable=False),
        sa.Column("samples", JSONColumn, nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("edit_count", sa.Integer(), nullable=False),
        sa.Column("agreed_at", TZDateTime(), nullable=True),
        sa.Column("decline_reason", sa.String(300), nullable=True),
        sa.Column("hire_id", GUID, nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("item_id", "creator_tenant_id", name="uq_hire_campaign_bids_item_creator"),
        sa.CheckConstraint("funding_paisa >= 0", name="ck_hire_campaign_bids_funding_not_negative"),
    )
    _indexes("hire_campaign_bids", "created_at", "campaign_id", "state")

    op.create_table(
        "hire_campaign_counters",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        sa.Column(
            "bid_id",
            GUID,
            sa.ForeignKey("hire_campaign_bids.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("terms", JSONColumn, nullable=False),
        sa.Column("message", sa.String(500), nullable=True),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("offered_by_user_id", GUID, nullable=True),
        sa.Column("expires_at", TZDateTime(), nullable=False),
        sa.Column("answered_at", TZDateTime(), nullable=True),
    )
    _indexes("hire_campaign_counters", "created_at", "bid_id")

    op.create_table(
        "hire_campaign_invites",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        sa.Column(
            "campaign_id",
            GUID,
            sa.ForeignKey("hire_campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("note", sa.String(300), nullable=True),
        sa.UniqueConstraint("campaign_id", "creator_tenant_id", name="uq_hire_campaign_invites_creator"),
    )
    _indexes("hire_campaign_invites", "created_at", "campaign_id")
    protect_tables(_TABLES)


def downgrade():
    for table in reversed(_TABLES):
        op.drop_table(table)
