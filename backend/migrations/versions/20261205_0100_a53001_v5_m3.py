"""V5 M3 (attribution and commissions): order attributions and claims,
commissions with their append-only transitions and adjustments, hold segments;
attribution evidence on chat drafts and identities; creator commission and
market fee on profit snapshots. RLS on, client roles revoked, every new table."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import party_columns, protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a53001"
down_revision = "a52001"
branch_labels = None
depends_on = None

_TABLES = [
    "market_order_attributions",
    "market_attribution_claims",
    "market_commissions",
    "market_commission_transitions",
    "market_commission_adjustments",
    "market_hold_segments",
]


def _stamps():
    return [
        sa.Column("id", GUID, primary_key=True),
        sa.Column("created_at", TZDateTime(), nullable=False, index=True),
        sa.Column("updated_at", TZDateTime(), nullable=False),
    ]


def upgrade():
    with op.batch_alter_table("chat_order_drafts") as batch:
        batch.add_column(sa.Column("attribution_code", sa.String(12), nullable=True))
        batch.add_column(sa.Column("attribution_link_code", sa.String(7), nullable=True))
        batch.add_column(sa.Column("promo_code", sa.String(12), nullable=True))
    with op.batch_alter_table("chat_identities") as batch:
        batch.add_column(sa.Column("ref_token", sa.String(64), nullable=True))
        batch.add_column(sa.Column("ref_at", TZDateTime(), nullable=True))
    with op.batch_alter_table("profit_snapshots") as batch:
        batch.add_column(
            sa.Column("creator_commission_paisa", Paisa, nullable=False, server_default="0")
        )
        batch.add_column(sa.Column("market_fee_paisa", Paisa, nullable=False, server_default="0"))

    op.create_table(
        "market_order_attributions",
        *_stamps(),
        *party_columns(),
        sa.Column(
            "order_id",
            GUID,
            sa.ForeignKey("orders.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("active_order_id", GUID, nullable=True),
        sa.Column(
            "contract_id",
            GUID,
            sa.ForeignKey("market_contracts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("listing_id", GUID, nullable=False, index=True),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("evidence", JSONColumn, nullable=False),
        sa.Column("rule_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, index=True),
        sa.Column("revoked_reason", sa.String(40), nullable=True),
        sa.Column("revoked_by", sa.String(60), nullable=True),
        sa.Column("revoked_at", TZDateTime(), nullable=True),
        sa.Column("locked_at", TZDateTime(), nullable=True),
        sa.Column("terms_version", sa.Integer(), nullable=False),
        sa.Column("terms_snapshot", JSONColumn, nullable=False),
        sa.Column("order_number", sa.String(40), nullable=False),
        sa.Column("order_created_at", TZDateTime(), nullable=False),
        sa.Column("district", sa.String(80), nullable=True),
        sa.Column("items_summary", JSONColumn, nullable=False),
        sa.Column("item_revenue_paisa", Paisa, nullable=False),
        sa.Column("last_consignment_status", sa.String(24), nullable=True),
        sa.UniqueConstraint("active_order_id", name="uq_market_order_attributions_active_order"),
    )
    op.create_index(
        "ix_market_order_attributions_contract_created",
        "market_order_attributions",
        ["contract_id", "created_at"],
    )

    op.create_table(
        "market_attribution_claims",
        *_stamps(),
        *party_columns(),
        sa.Column(
            "contract_id",
            GUID,
            sa.ForeignKey("market_contracts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("order_number", sa.String(40), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("state", sa.String(12), nullable=False, index=True),
        sa.Column("decided_by_user_id", GUID, nullable=True),
        sa.Column("decided_at", TZDateTime(), nullable=True),
        sa.Column("decline_reason", sa.String(200), nullable=True),
        sa.Column("attribution_id", GUID, nullable=True),
    )
    op.create_index(
        "ix_market_attribution_claims_seller_state",
        "market_attribution_claims",
        ["seller_tenant_id", "state"],
    )

    op.create_table(
        "market_commissions",
        *_stamps(),
        *party_columns(),
        sa.Column(
            "attribution_id",
            GUID,
            sa.ForeignKey("market_order_attributions.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("contract_id", GUID, nullable=False),
        sa.Column("order_id", GUID, nullable=False, index=True),
        sa.Column("consignment_id", GUID, nullable=True, index=True),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("base_paisa", Paisa, nullable=False),
        sa.Column("rate_bps", sa.Integer(), nullable=False),
        sa.Column("commission_paisa", Paisa, nullable=False),
        sa.Column("bonus_paisa", Paisa, nullable=False),
        sa.Column("fee_bps", sa.Integer(), nullable=False),
        sa.Column("fee_paisa", Paisa, nullable=False),
        sa.Column("tds_paisa", Paisa, nullable=False),
        sa.Column("net_to_creator_paisa", Paisa, nullable=False),
        sa.Column("seller_cost_paisa", Paisa, nullable=False),
        sa.Column("expected_quote", JSONColumn, nullable=False),
        sa.Column("explain", JSONColumn, nullable=False),
        sa.Column("hold_until", TZDateTime(), nullable=True),
        sa.Column("hold_days", sa.Integer(), nullable=True),
        sa.Column("frozen", sa.Boolean(), nullable=False),
        sa.Column("frozen_reason", sa.String(40), nullable=True),
        sa.Column("integrity_hold", sa.Boolean(), nullable=False),
        sa.Column("integrity_reason", sa.String(40), nullable=True),
        sa.Column("review_score_bp", sa.Integer(), nullable=True),
        sa.Column("terms_version", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("pending_reason", sa.String(40), nullable=True),
        sa.Column("void_reason", sa.String(40), nullable=True),
        sa.Column("earned_at", TZDateTime(), nullable=True),
        sa.Column("releasable_at", TZDateTime(), nullable=True),
        sa.Column("released_at", TZDateTime(), nullable=True),
        sa.Column("settled_at", TZDateTime(), nullable=True),
        sa.Column("voided_at", TZDateTime(), nullable=True),
        sa.CheckConstraint("version >= 1", name="ck_market_commissions_version_positive"),
    )
    op.create_index(
        "ix_market_commissions_state_hold", "market_commissions", ["state", "hold_until"]
    )
    op.create_index(
        "ix_market_commissions_contract_earned", "market_commissions", ["contract_id", "earned_at"]
    )

    op.create_table(
        "market_commission_transitions",
        *_stamps(),
        *party_columns(),
        sa.Column(
            "commission_id",
            GUID,
            sa.ForeignKey("market_commissions.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("from_state", sa.String(12), nullable=True),
        sa.Column("to_state", sa.String(12), nullable=False),
        sa.Column("reason_code", sa.String(40), nullable=False),
        sa.Column("actor", sa.String(60), nullable=False),
        sa.Column("business_key", sa.String(200), nullable=False),
        sa.Column("amounts", JSONColumn, nullable=False),
        sa.Column("occurred_at", TZDateTime(), nullable=False),
        sa.UniqueConstraint("business_key", name="uq_market_commission_transitions_key"),
    )

    op.create_table(
        "market_commission_adjustments",
        *_stamps(),
        *party_columns(),
        sa.Column(
            "commission_id",
            GUID,
            sa.ForeignKey("market_commissions.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("direction", sa.String(16), nullable=False),
        sa.Column("amount_paisa", Paisa, nullable=False),
        sa.Column("fee_paisa", Paisa, nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("reason_code", sa.String(40), nullable=False),
        sa.Column("business_key", sa.String(200), nullable=False),
        sa.UniqueConstraint("business_key", name="uq_market_commission_adjustments_key"),
        sa.CheckConstraint(
            "amount_paisa >= 0", name="ck_market_commission_adjustments_amount_non_negative"
        ),
    )

    op.create_table(
        "market_hold_segments",
        *_stamps(),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("zone", sa.String(16), nullable=False),
        sa.Column("method", sa.String(8), nullable=False),
        sa.Column("delivered", sa.Integer(), nullable=False),
        sa.Column("returns", sa.Integer(), nullable=False),
        sa.Column("hold_days", sa.Integer(), nullable=False),
        sa.Column("computed_at", TZDateTime(), nullable=False),
        sa.UniqueConstraint("category", "zone", name="uq_market_hold_segments_segment"),
    )

    protect_tables(_TABLES)


def downgrade():
    for table in reversed(_TABLES):
        op.drop_table(table)
    with op.batch_alter_table("profit_snapshots") as batch:
        batch.drop_column("market_fee_paisa")
        batch.drop_column("creator_commission_paisa")
    with op.batch_alter_table("chat_identities") as batch:
        batch.drop_column("ref_at")
        batch.drop_column("ref_token")
    with op.batch_alter_table("chat_order_drafts") as batch:
        batch.drop_column("promo_code")
        batch.drop_column("attribution_link_code")
        batch.drop_column("attribution_code")
