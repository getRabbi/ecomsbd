"""Fees program P3: SMS credit packs, the promotion ledger, and packs paid by TrxID.

Additive. ``sms_credit_packs`` mirrors ``voice_credit_packs``. ``promotion_ledger`` is
append-only and starts with the ad bonus; promotions (P4) write to it too.
``billing_payment_submissions.pack`` is the pack a payment is for, as it was sold (NULL for
every other payment). Downgrade drops all three.
"""

from alembic import op
import sqlalchemy as sa

from app.db.rls import protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a75001"
down_revision = "a74001"
branch_labels = None
depends_on = None


def _owned(table):
    return [
        sa.Column("id", GUID, nullable=False),
        sa.Column(
            "tenant_id", GUID, sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("created_at", TZDateTime, nullable=False),
        sa.Column("updated_at", TZDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


def upgrade():
    op.create_table(
        "sms_credit_packs",
        sa.Column("units", sa.Integer, nullable=False),
        sa.Column("remaining", sa.Integer, nullable=False),
        sa.Column("expires_at", TZDateTime, nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("grant_key", sa.String(80), nullable=False),
        sa.Column(
            "payment_submission_id",
            GUID,
            sa.ForeignKey("billing_payment_submissions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("granted_by", sa.String(120), nullable=False),
        sa.Column("reason", sa.String(400), nullable=False),
        *_owned("sms_credit_packs"),
        sa.UniqueConstraint("tenant_id", "grant_key", name="uq_sms_credit_packs_grant_key"),
        sa.UniqueConstraint("payment_submission_id", name="uq_sms_credit_packs_payment"),
        sa.CheckConstraint("units > 0", name="units_positive"),
        sa.CheckConstraint("remaining >= 0 AND remaining <= units", name="remaining_in_range"),
    )
    op.create_index("ix_sms_credit_packs_tenant_id", "sms_credit_packs", ["tenant_id"])
    op.create_index("ix_sms_credit_packs_created_at", "sms_credit_packs", ["created_at"])
    op.create_index(
        "ix_sms_credit_packs_tenant_expires", "sms_credit_packs", ["tenant_id", "expires_at"]
    )

    op.create_table(
        "promotion_ledger",
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("type", sa.String(24), nullable=False),
        sa.Column("promotion_id", GUID, nullable=True),
        sa.Column("amount_paisa", Paisa, nullable=False),
        sa.Column("sms_segments", sa.Integer, nullable=False),
        sa.Column("calls", sa.Integer, nullable=False),
        sa.Column(
            "pricing_version_id",
            GUID,
            sa.ForeignKey("pricing_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("dedupe_key", sa.String(120), nullable=False),
        sa.Column("context", JSONColumn, nullable=False),
        *_owned("promotion_ledger"),
        sa.UniqueConstraint("dedupe_key", name="uq_promotion_ledger_dedupe_key"),
        sa.CheckConstraint(
            "amount_paisa >= 0 AND sms_segments >= 0 AND calls >= 0",
            name="amounts_non_negative",
        ),
    )
    op.create_index("ix_promotion_ledger_tenant_id", "promotion_ledger", ["tenant_id"])
    op.create_index("ix_promotion_ledger_created_at", "promotion_ledger", ["created_at"])
    op.create_index("ix_promotion_ledger_promotion", "promotion_ledger", ["promotion_id", "kind"])
    protect_tables(["sms_credit_packs", "promotion_ledger"])

    op.add_column("billing_payment_submissions", sa.Column("pack", JSONColumn, nullable=True))


def downgrade():
    op.drop_column("billing_payment_submissions", "pack")
    op.drop_table("promotion_ledger")
    op.drop_table("sms_credit_packs")
