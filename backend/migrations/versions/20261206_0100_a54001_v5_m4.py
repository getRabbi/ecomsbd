"""V5 M4 (money): the market double-entry ledger (accounts, journal entries,
journal lines), DIRECT weekly statements, monthly fee invoices, payment rail
operations and recon runs, disputes with their append-only events; statement,
settlement mode and reserve on commissions; applied amounts on adjustments; a
per-seller settlement override; the creator's receive method kind and mask;
the purpose of a manual payment. RLS on, client roles revoked, every new table."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import party_columns, protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a54001"
down_revision = "a53001"
branch_labels = None
depends_on = None

_TABLES = [
    "market_accounts",
    "market_journal_entries",
    "market_journal_lines",
    "market_statements",
    "market_fee_invoices",
    "market_rail_operations",
    "market_recon_runs",
    "market_disputes",
    "market_dispute_events",
]


def _stamps():
    return [
        sa.Column("id", GUID, primary_key=True),
        sa.Column("created_at", TZDateTime(), nullable=False, index=True),
        sa.Column("updated_at", TZDateTime(), nullable=False),
    ]


def _tenant():
    return sa.Column(
        "tenant_id",
        GUID,
        sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )


def upgrade():
    with op.batch_alter_table("market_commissions") as batch:
        batch.add_column(sa.Column("statement_id", GUID, nullable=True))
        batch.add_column(sa.Column("settlement_mode", sa.String(8), nullable=True))
        batch.add_column(sa.Column("reserved_paisa", Paisa, nullable=False, server_default="0"))
        batch.create_index("ix_market_commissions_statement_id", ["statement_id"])
    with op.batch_alter_table("market_commission_adjustments") as batch:
        batch.add_column(sa.Column("applied_paisa", Paisa, nullable=False, server_default="0"))
        batch.add_column(sa.Column("applied_at", TZDateTime(), nullable=True))
        batch.add_column(sa.Column("statement_id", GUID, nullable=True))
        batch.add_column(sa.Column("dispute_id", GUID, nullable=True))
    with op.batch_alter_table("seller_market_settings") as batch:
        batch.add_column(sa.Column("settlement_mode", sa.String(8), nullable=True))
    with op.batch_alter_table("creator_profiles") as batch:
        batch.add_column(sa.Column("receive_method_kind", sa.String(8), nullable=True))
        batch.add_column(sa.Column("receive_method_masked", sa.String(40), nullable=True))
    with op.batch_alter_table("billing_payment_submissions") as batch:
        batch.add_column(sa.Column("purpose", sa.String(16), nullable=False, server_default="PLAN"))
        batch.add_column(sa.Column("market_fee_invoice_id", GUID, nullable=True))

    op.create_table(
        "market_accounts",
        *_stamps(),
        _tenant(),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.UniqueConstraint("tenant_id", "kind", name="uq_market_accounts_tenant_id_kind"),
    )

    op.create_table(
        "market_journal_entries",
        *_stamps(),
        sa.Column("business_key", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False, index=True),
        sa.Column("occurred_at", TZDateTime(), nullable=False),
        sa.Column("memo", sa.String(300), nullable=True),
        sa.Column("created_by", sa.String(60), nullable=False),
        sa.Column("lines_digest", sa.String(64), nullable=False),
        sa.Column("ref_type", sa.String(32), nullable=True),
        sa.Column("ref_id", GUID, nullable=True),
        sa.UniqueConstraint("business_key", name="uq_market_journal_entries_business_key"),
    )
    op.create_index(
        "ix_market_journal_entries_ref", "market_journal_entries", ["ref_type", "ref_id"]
    )

    op.create_table(
        "market_journal_lines",
        *_stamps(),
        _tenant(),
        sa.Column(
            "entry_id",
            GUID,
            sa.ForeignKey("market_journal_entries.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "account_id",
            GUID,
            sa.ForeignKey("market_accounts.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("direction", sa.String(6), nullable=False),
        sa.Column("amount_paisa", Paisa, nullable=False),
        sa.CheckConstraint("amount_paisa >= 0", name="ck_market_journal_lines_amount_non_negative"),
        sa.CheckConstraint(
            "direction IN ('DEBIT', 'CREDIT')", name="ck_market_journal_lines_direction_known"
        ),
    )

    op.create_table(
        "market_statements",
        *_stamps(),
        *party_columns(),
        sa.Column("period_start", TZDateTime(), nullable=False),
        sa.Column("period_end", TZDateTime(), nullable=False),
        sa.Column("commission_count", sa.Integer(), nullable=False),
        sa.Column("gross_paisa", Paisa, nullable=False),
        sa.Column("credit_paisa", Paisa, nullable=False),
        sa.Column("clawback_paisa", Paisa, nullable=False),
        sa.Column("amount_paisa", Paisa, nullable=False),
        sa.Column("tds_paisa", Paisa, nullable=False),
        sa.Column("fee_paisa", Paisa, nullable=False),
        sa.Column("fee_credit_paisa", Paisa, nullable=False),
        sa.Column("state", sa.String(12), nullable=False, index=True),
        sa.Column("trx_ref", sa.String(40), nullable=True),
        sa.Column("marked_at", TZDateTime(), nullable=True),
        sa.Column("marked_by_user_id", GUID, nullable=True),
        sa.Column("confirmed_at", TZDateTime(), nullable=True),
        sa.Column("confirmed_by", sa.String(60), nullable=True),
        sa.Column("settled_reason", sa.String(24), nullable=True),
        sa.Column("due_at", TZDateTime(), nullable=False),
        sa.Column("overdue_at", TZDateTime(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint(
            "seller_tenant_id",
            "creator_tenant_id",
            "period_end",
            name="uq_market_statements_pair_period",
        ),
        sa.CheckConstraint("amount_paisa >= 0", name="ck_market_statements_amount_non_negative"),
    )
    op.create_index("ix_market_statements_state_due", "market_statements", ["state", "due_at"])

    op.create_table(
        "market_fee_invoices",
        *_stamps(),
        _tenant(),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("fees_paisa", Paisa, nullable=False),
        sa.Column("credits_paisa", Paisa, nullable=False),
        sa.Column("amount_paisa", Paisa, nullable=False),
        sa.Column("state", sa.String(12), nullable=False, index=True),
        sa.Column("issued_at", TZDateTime(), nullable=False),
        sa.Column("due_at", TZDateTime(), nullable=False),
        sa.Column("paid_at", TZDateTime(), nullable=True),
        sa.Column("payment_submission_id", GUID, nullable=True),
        sa.UniqueConstraint("tenant_id", "month", name="uq_market_fee_invoices_tenant_id_month"),
        sa.CheckConstraint("amount_paisa >= 0", name="ck_market_fee_invoices_amount_non_negative"),
    )

    op.create_table(
        "market_rail_operations",
        *_stamps(),
        _tenant(),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("rail", sa.String(32), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, index=True),
        sa.Column("amount_paisa", Paisa, nullable=False),
        sa.Column("provider_ref", sa.String(80), nullable=True),
        sa.Column("idempotency_key", sa.String(120), nullable=False),
        sa.Column("redirect_url", sa.String(500), nullable=True),
        sa.Column("failure_reason", sa.String(80), nullable=True),
        sa.Column("completed_at", TZDateTime(), nullable=True),
        sa.UniqueConstraint("idempotency_key", name="uq_market_rail_operations_idempotency_key"),
        sa.CheckConstraint("amount_paisa > 0", name="ck_market_rail_operations_amount_positive"),
    )
    op.create_index(
        "ix_market_rail_operations_rail_ref",
        "market_rail_operations",
        ["rail", "provider_ref"],
    )

    op.create_table(
        "market_recon_runs",
        *_stamps(),
        sa.Column("rail", sa.String(32), nullable=False),
        sa.Column("day", sa.String(10), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("rail_total_paisa", Paisa, nullable=False),
        sa.Column("ledger_total_paisa", Paisa, nullable=False),
        sa.Column("mismatches", JSONColumn, nullable=False),
        sa.Column("ran_at", TZDateTime(), nullable=False),
        sa.UniqueConstraint("rail", "day", name="uq_market_recon_runs_rail_day"),
    )

    op.create_table(
        "market_disputes",
        *_stamps(),
        *party_columns(),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("state", sa.String(16), nullable=False, index=True),
        sa.Column("outcome", sa.String(10), nullable=True),
        sa.Column("opened_by_side", sa.String(8), nullable=False),
        sa.Column("opened_by_user_id", GUID, nullable=True),
        sa.Column("support_opened", sa.Boolean(), nullable=False),
        sa.Column("commission_id", GUID, nullable=True, index=True),
        sa.Column("statement_id", GUID, nullable=True, index=True),
        sa.Column("attribution_id", GUID, nullable=True),
        sa.Column("contract_id", GUID, nullable=True),
        sa.Column("order_id", GUID, nullable=True),
        sa.Column("summary", sa.String(1000), nullable=False),
        sa.Column("respond_by", TZDateTime(), nullable=False),
        sa.Column("responded_at", TZDateTime(), nullable=True),
        sa.Column("escalated_at", TZDateTime(), nullable=True),
        sa.Column("resolved_at", TZDateTime(), nullable=True),
        sa.Column("resolved_by", sa.String(120), nullable=True),
        sa.Column("resolution_note", sa.String(1000), nullable=True),
        sa.Column("adjustment_direction", sa.String(16), nullable=True),
        sa.Column("adjustment_paisa", Paisa, nullable=False),
        sa.Column("reattribute_contract_id", GUID, nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
    )
    op.create_index(
        "ix_market_disputes_state_respond_by", "market_disputes", ["state", "respond_by"]
    )

    op.create_table(
        "market_dispute_events",
        *_stamps(),
        *party_columns(),
        sa.Column(
            "dispute_id",
            GUID,
            sa.ForeignKey("market_disputes.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("actor_side", sa.String(8), nullable=False),
        sa.Column("actor_user_id", GUID, nullable=True),
        sa.Column("body", sa.String(2000), nullable=True),
        sa.Column("attachments", JSONColumn, nullable=False),
    )

    protect_tables(_TABLES)


def downgrade():
    for table in reversed(_TABLES):
        op.drop_table(table)
    with op.batch_alter_table("billing_payment_submissions") as batch:
        batch.drop_column("market_fee_invoice_id")
        batch.drop_column("purpose")
    with op.batch_alter_table("creator_profiles") as batch:
        batch.drop_column("receive_method_masked")
        batch.drop_column("receive_method_kind")
    with op.batch_alter_table("seller_market_settings") as batch:
        batch.drop_column("settlement_mode")
    with op.batch_alter_table("market_commission_adjustments") as batch:
        batch.drop_column("dispute_id")
        batch.drop_column("statement_id")
        batch.drop_column("applied_at")
        batch.drop_column("applied_paisa")
    with op.batch_alter_table("market_commissions") as batch:
        batch.drop_index("ix_market_commissions_statement_id")
        batch.drop_column("reserved_paisa")
        batch.drop_column("settlement_mode")
        batch.drop_column("statement_id")
