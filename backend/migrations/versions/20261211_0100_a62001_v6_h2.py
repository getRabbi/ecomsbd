"""V6 H2 (campaigns, bids, direct hire): campaign briefs and their items, sealed
bids and applications, counters, invites; hires with their events, milestones and
orders; V5 threads, links and promo codes may belong to a hire. RLS on, client roles
revoked, every table."""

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
    "hires",
    "hire_events",
    "hire_milestones",
    "hire_orders",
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
        "hire_campaigns",
        "created_at",
        "tenant_id",
        "category",
        "state",
        "apply_until",
        "published_at",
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
        sa.UniqueConstraint(
            "item_id", "creator_tenant_id", name="uq_hire_campaign_bids_item_creator"
        ),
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
        sa.UniqueConstraint(
            "campaign_id", "creator_tenant_id", name="uq_hire_campaign_invites_creator"
        ),
    )
    _indexes("hire_campaign_invites", "created_at", "campaign_id")
    _hires()
    _v5_tables()
    protect_tables(_TABLES)


def _hire_fk():
    return sa.Column("hire_id", GUID, sa.ForeignKey("hires.id", ondelete="CASCADE"), nullable=False)


def _hires():
    op.create_table(
        "hires",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        sa.Column(
            "campaign_id",
            GUID,
            sa.ForeignKey("hire_campaigns.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("bid_id", GUID, nullable=True),
        sa.Column("source", sa.String(12), nullable=False),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("format", sa.String(24), nullable=False),
        sa.Column("platform", sa.String(24), nullable=True),
        sa.Column("brief", JSONColumn, nullable=False),
        sa.Column("terms", JSONColumn, nullable=False),
        sa.Column("pricing_model", sa.String(16), nullable=False),
        sa.Column("licence", sa.String(16), nullable=True),
        sa.Column("funding_paisa", Paisa, nullable=False),
        sa.Column("seller_fee_bps", sa.Integer(), nullable=False),
        sa.Column("seller_fee_paisa", Paisa, nullable=False),
        sa.Column("creator_fee_bps", sa.Integer(), nullable=False),
        sa.Column("protection", sa.String(20), nullable=False),
        sa.Column("seller_unprotected_ok_at", TZDateTime(), nullable=True),
        sa.Column("creator_unprotected_ok_at", TZDateTime(), nullable=True),
        sa.Column("advance_paisa", Paisa, nullable=False),
        sa.Column("reserved_paisa", Paisa, nullable=False),
        sa.Column("refunded_paisa", Paisa, nullable=False),
        sa.Column("product_id", GUID, nullable=True),
        sa.Column("listing_id", GUID, nullable=True),
        sa.Column("revisions_allowed", sa.Integer(), nullable=False),
        sa.Column("respond_by", TZDateTime(), nullable=False),
        sa.Column("fund_by", TZDateTime(), nullable=True),
        sa.Column("draft_due_at", TZDateTime(), nullable=False),
        sa.Column("publish_from", TZDateTime(), nullable=True),
        sa.Column("publish_by", TZDateTime(), nullable=True),
        sa.Column("accepted_at", TZDateTime(), nullable=True),
        sa.Column("started_at", TZDateTime(), nullable=True),
        sa.Column("ended_at", TZDateTime(), nullable=True),
        sa.Column("ended_by", sa.String(12), nullable=True),
        sa.Column("end_reason", sa.String(300), nullable=True),
        sa.Column("draft_reminded_at", TZDateTime(), nullable=True),
        sa.Column("v5_contract_id", GUID, nullable=True),
        sa.Column("contract_owned", sa.Boolean(), nullable=False),
        sa.Column("link_id", GUID, nullable=True),
        sa.Column("promo_id", GUID, nullable=True),
        sa.Column("thread_id", GUID, nullable=True),
        sa.Column("offered_by_user_id", GUID, nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("bid_id", name="uq_hires_bid"),
        sa.CheckConstraint(
            "funding_paisa >= 0 AND seller_fee_paisa >= 0", name="ck_hires_amounts_not_negative"
        ),
        sa.CheckConstraint(
            "reserved_paisa >= 0 AND refunded_paisa >= 0", name="ck_hires_escrow_not_negative"
        ),
    )
    _indexes("hires", "created_at", "campaign_id", "state", "v5_contract_id")
    op.create_index("ix_hires_creator_state", "hires", ["creator_tenant_id", "state"])

    op.create_table(
        "hire_events",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        _hire_fk(),
        sa.Column("event", sa.String(32), nullable=False),
        sa.Column("actor", sa.String(12), nullable=False),
        sa.Column("from_state", sa.String(20), nullable=True),
        sa.Column("to_state", sa.String(20), nullable=False),
        sa.Column("data", JSONColumn, nullable=False),
    )
    _indexes("hire_events", "created_at")
    op.create_index("ix_hire_events_hire_created", "hire_events", ["hire_id", "created_at"])

    op.create_table(
        "hire_milestones",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        _hire_fk(),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("amount_paisa", Paisa, nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("due_at", TZDateTime(), nullable=False),
        sa.Column("trx_ref", sa.String(40), nullable=True),
        sa.Column("marked_at", TZDateTime(), nullable=True),
        sa.Column("confirmed_at", TZDateTime(), nullable=True),
        sa.Column("refused_at", TZDateTime(), nullable=True),
        sa.UniqueConstraint("hire_id", "kind", name="uq_hire_milestones_kind"),
        sa.CheckConstraint("amount_paisa > 0", name="ck_hire_milestones_amount_positive"),
    )
    _indexes("hire_milestones", "created_at")

    op.create_table(
        "hire_orders",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        _hire_fk(),
        sa.Column("order_id", GUID, sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("method", sa.String(8), nullable=False),
        sa.Column("order_number", sa.String(40), nullable=False),
        sa.Column("order_created_at", TZDateTime(), nullable=False),
        sa.Column("item_revenue_paisa", Paisa, nullable=False),
        sa.UniqueConstraint("order_id", name="uq_hire_orders_order"),
    )
    _indexes("hire_orders", "created_at", "hire_id")


def _v5_tables():
    """A thread without a listing; a link or a code without a contract (§2.10.1-2)."""
    with op.batch_alter_table("market_threads") as batch:
        batch.alter_column("listing_id", existing_type=GUID, nullable=True)
        batch.add_column(sa.Column("campaign_id", GUID, nullable=True))
        batch.add_column(sa.Column("hire_id", GUID, nullable=True))
        batch.create_unique_constraint(
            "uq_market_threads_campaign", ["campaign_id", "creator_tenant_id"]
        )
    for table in ("market_tracking_links", "market_promo_codes"):
        with op.batch_alter_table(table) as batch:
            batch.alter_column("contract_id", existing_type=GUID, nullable=True)
            batch.add_column(sa.Column("hire_id", GUID, nullable=True))
            batch.create_index(f"ix_{table}_hire_id", ["hire_id"])


def _v5_tables_back():
    """Rows that exist only for a hire cannot keep the V5 NOT NULL columns."""
    for statement in (
        "DELETE FROM market_link_clicks WHERE link_id IN "
        "(SELECT id FROM market_tracking_links WHERE contract_id IS NULL)",
        "DELETE FROM market_messages WHERE thread_id IN "
        "(SELECT id FROM market_threads WHERE listing_id IS NULL)",
        "DELETE FROM market_promo_codes WHERE contract_id IS NULL",
        "DELETE FROM market_tracking_links WHERE contract_id IS NULL",
        "DELETE FROM market_threads WHERE listing_id IS NULL",
    ):
        op.execute(statement)
    for table in ("market_promo_codes", "market_tracking_links"):
        with op.batch_alter_table(table) as batch:
            batch.drop_index(f"ix_{table}_hire_id")
            batch.drop_column("hire_id")
            batch.alter_column("contract_id", existing_type=GUID, nullable=False)
    with op.batch_alter_table("market_threads") as batch:
        batch.drop_constraint("uq_market_threads_campaign", type_="unique")
        batch.drop_column("hire_id")
        batch.drop_column("campaign_id")
        batch.alter_column("listing_id", existing_type=GUID, nullable=False)


def downgrade():
    _v5_tables_back()
    for table in reversed(_TABLES):
        op.drop_table(table)
