"""The shop's balance: money paid ahead, and renewing a plan from it. Two tables. Only adds."""

import sqlalchemy as sa
from alembic import op

from app.db.rls import protect_tables
from app.db.types import GUID, Paisa, TZDateTime

revision = "a89001"
down_revision = "a88001"
branch_labels = None
depends_on = None

_TABLES = ["shop_balances", "shop_balance_entries"]


def _shop() -> sa.Column:
    return sa.Column(
        "tenant_id",
        GUID,
        sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )


def upgrade() -> None:
    op.create_table(
        "shop_balances",
        sa.Column("id", GUID, primary_key=True),
        _shop(),
        sa.Column("balance_paisa", Paisa, nullable=False),
        sa.Column("auto_renew", sa.Boolean, nullable=False),
        sa.Column("auto_plan_code", sa.String(32), nullable=True),
        sa.Column("auto_months", sa.Integer, nullable=True),
        sa.Column("auto_price_paisa", Paisa, nullable=True),
        sa.Column("auto_set_by", GUID, nullable=True),
        sa.Column("auto_set_at", TZDateTime, nullable=True),
        sa.Column("auto_consent", sa.String(32), nullable=True),
        sa.Column("created_at", TZDateTime, nullable=False),
        sa.Column("updated_at", TZDateTime, nullable=False),
        sa.UniqueConstraint("tenant_id", name="uq_shop_balances_tenant"),
        sa.CheckConstraint("balance_paisa >= 0", name="never_negative"),
    )
    op.create_table(
        "shop_balance_entries",
        sa.Column("id", GUID, primary_key=True),
        _shop(),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("amount_paisa", Paisa, nullable=False),
        sa.Column("balance_after_paisa", Paisa, nullable=False),
        sa.Column("entry_key", sa.String(120), nullable=False),
        sa.Column("payment_submission_id", GUID, nullable=True),
        sa.Column("note", sa.String(400), nullable=True),
        sa.Column("made_by", sa.String(120), nullable=True),
        sa.Column("created_at", TZDateTime, nullable=False),
        sa.Column("updated_at", TZDateTime, nullable=False),
        sa.UniqueConstraint("entry_key", name="uq_shop_balance_entries_key"),
        sa.CheckConstraint("amount_paisa <> 0", name="amount_not_zero"),
        sa.CheckConstraint("balance_after_paisa >= 0", name="after_never_negative"),
    )
    op.create_index(
        "ix_shop_balance_entries_tenant_created",
        "shop_balance_entries",
        ["tenant_id", "created_at"],
    )
    protect_tables(_TABLES)


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_table(table)
