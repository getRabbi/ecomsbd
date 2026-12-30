"""Online payments on EPS's hosted page: one table. Only adds."""

import sqlalchemy as sa
from alembic import op

from app.db.rls import protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a88001"
down_revision = "a86001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "online_payments",
        sa.Column("id", GUID, primary_key=True),
        sa.Column(
            "tenant_id",
            GUID,
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("initiated_by", GUID, nullable=True),
        sa.Column("purpose", sa.String(16), nullable=False),
        sa.Column("order_id", GUID, nullable=False),
        sa.Column("plan_code", sa.String(32), nullable=False),
        sa.Column("months", sa.Integer, nullable=False),
        sa.Column("pack", JSONColumn, nullable=True),
        sa.Column("market_fee_invoice_id", GUID, nullable=True),
        sa.Column("snapshot", JSONColumn, nullable=False),
        sa.Column("amount_paisa", Paisa, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("environment", sa.String(10), nullable=False),
        sa.Column("consent_version", sa.String(32), nullable=False),
        sa.Column("request_key", sa.String(64), nullable=False),
        sa.Column("intent_hash", sa.String(64), nullable=False),
        sa.Column("merchant_txn_id", sa.String(20), nullable=False),
        sa.Column("customer_order_id", sa.String(32), nullable=False),
        sa.Column("initialization_id", sa.String(64), nullable=True),
        sa.Column("eps_txn_id", sa.String(64), nullable=True),
        sa.Column("financial_entity", sa.String(40), nullable=True),
        sa.Column("checkout_enc", sa.Text, nullable=True),
        sa.Column("checkout_expires_at", TZDateTime, nullable=True),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("reason", sa.String(60), nullable=True),
        sa.Column("last_result", sa.String(40), nullable=True),
        sa.Column("checks", sa.Integer, nullable=False),
        sa.Column("last_checked_at", TZDateTime, nullable=True),
        sa.Column("next_check_at", TZDateTime, nullable=True),
        sa.Column("lease_id", GUID, nullable=True),
        sa.Column("lease_until", TZDateTime, nullable=True),
        sa.Column("evidence", JSONColumn, nullable=True),
        sa.Column("paid_at", TZDateTime, nullable=True),
        sa.Column(
            "submission_id",
            GUID,
            sa.ForeignKey("billing_payment_submissions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("refund_requested_at", TZDateTime, nullable=True),
        sa.Column("refunded_at", TZDateTime, nullable=True),
        sa.Column("refund_reference", sa.String(80), nullable=True),
        sa.Column("refund_note", sa.String(400), nullable=True),
        sa.Column("refunded_by", sa.String(120), nullable=True),
        sa.Column("refund_result", JSONColumn, nullable=True),
        sa.Column("closed_at", TZDateTime, nullable=True),
        sa.Column("created_at", TZDateTime, nullable=False),
        sa.Column("updated_at", TZDateTime, nullable=False),
        sa.UniqueConstraint("tenant_id", "request_key", name="uq_online_payments_request_key"),
        sa.UniqueConstraint("merchant_txn_id", name="uq_online_payments_merchant_txn"),
        sa.UniqueConstraint("customer_order_id", name="uq_online_payments_customer_order"),
        sa.UniqueConstraint("eps_txn_id", name="uq_online_payments_eps_txn"),
        sa.UniqueConstraint("submission_id", name="uq_online_payments_submission"),
        sa.CheckConstraint("amount_paisa > 0", name="amount_positive"),
        sa.CheckConstraint("months >= 1 AND months <= 12", name="months_in_range"),
    )
    op.create_index("ix_online_payments_next_check", "online_payments", ["next_check_at"])
    op.create_index(
        "ix_online_payments_tenant_created", "online_payments", ["tenant_id", "created_at"]
    )
    op.create_index("ix_online_payments_state_created", "online_payments", ["state", "created_at"])
    op.create_index("ix_online_payments_order", "online_payments", ["order_id"])
    protect_tables(["online_payments"])


def downgrade() -> None:
    op.drop_table("online_payments")
