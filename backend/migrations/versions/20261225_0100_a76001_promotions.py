"""Fees program P4: the promotions engine.

Five new tables (campaigns, codes, what a shop holds, who used what, proved phones), the
discount on every deal, statement and invoice, and a referral reward that follows a settled
deal instead of a plan payment. The three first promotions are written as DRAFT: nothing is
given away until an admin switches one on.

The new money columns are NOT NULL with a server default of 0, so the previous build keeps
inserting until the deploy. Downgrade drops all of it.
"""

import json

from alembic import op
import sqlalchemy as sa

from app.core.clock import utc_now
from app.db.rls import protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime
from app.promotions.seed import seed_rows

revision = "a76001"
down_revision = "a75001"
branch_labels = None
depends_on = None

_TABLES = (
    "promotions",
    "coupon_codes",
    "promotion_claims",
    "promotion_redemptions",
    "promotion_phones",
)
#: Table -> the discount columns it gets.
_DISCOUNTS = {
    "market_sponsorships": ("fee_discount_paisa",),
    "market_commissions": ("fee_discount_paisa",),
    "market_statements": ("fee_discount_paisa",),
    "market_fee_invoices": ("discount_paisa", "promo_credit_paisa"),
    "hires": ("fee_discount_paisa",),
    "hire_settlements": ("fee_discount_paisa",),
}
_WITH_PROMOTION = ("market_sponsorships", "market_commissions", "hires")

_STATE_BEFORE = (
    "(state = 'PENDING' AND rewarded_at IS NULL)"
    " OR (state = 'REWARDED' AND rewarded_at IS NOT NULL"
    " AND qualifying_submission_id IS NOT NULL)"
    " OR (state = 'VOID' AND void_reason IS NOT NULL)"
)
_STATE_AFTER = (
    "(state = 'PENDING' AND rewarded_at IS NULL)"
    " OR (state = 'REWARDED' AND rewarded_at IS NOT NULL)"
    " OR (state = 'VOID' AND void_reason IS NOT NULL)"
)


def _ref(target, *, nullable=False, ondelete="RESTRICT"):
    return (GUID, sa.ForeignKey(target, ondelete=ondelete)), {"nullable": nullable}


def _base(table, *, owned=True):
    columns = [
        sa.Column("id", GUID, nullable=False),
        sa.Column("created_at", TZDateTime, nullable=False),
        sa.Column("updated_at", TZDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]
    if owned:
        args, kwargs = _ref("tenants.id")
        columns.insert(1, sa.Column("tenant_id", *args, **kwargs))
    return columns


def _fk(name, target, **kw):
    args, kwargs = _ref(target, **kw)
    return sa.Column(name, *args, **kwargs)


def upgrade():
    promotions = op.create_table(
        "promotions",
        sa.Column("type", sa.String(24), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("name_en", sa.String(80), nullable=False),
        sa.Column("name_bn", sa.String(80), nullable=False),
        sa.Column("rule_en", sa.String(200), nullable=False),
        sa.Column("rule_bn", sa.String(200), nullable=False),
        sa.Column("audience", JSONColumn, nullable=False),
        sa.Column("benefit", JSONColumn, nullable=False),
        sa.Column("conditions", JSONColumn, nullable=False),
        sa.Column("valid_from", TZDateTime, nullable=False),
        sa.Column("valid_to", TZDateTime, nullable=False),
        sa.Column("max_redemptions", sa.Integer, nullable=False),
        sa.Column("per_shop_limit", sa.Integer, nullable=False),
        sa.Column("budget_paisa", Paisa, nullable=False),
        sa.Column("used_paisa", Paisa, nullable=False),
        sa.Column("redemption_count", sa.Integer, nullable=False),
        sa.Column("advertised", sa.Boolean, nullable=False),
        sa.Column("holdout_bps", sa.Integer, nullable=False),
        sa.Column("channel", sa.String(40), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("activated_at", TZDateTime, nullable=True),
        *_base("promotions", owned=False),
        sa.CheckConstraint("used_paisa >= 0 AND used_paisa <= budget_paisa", name="budget"),
        sa.CheckConstraint(
            "redemption_count >= 0 AND redemption_count <= max_redemptions", name="redemptions"
        ),
    )
    op.create_index("ix_promotions_status_type", "promotions", ["status", "type"])

    op.create_table(
        "coupon_codes",
        _fk("promotion_id", "promotions.id"),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("code_normalised", sa.String(16), nullable=False),
        sa.Column("single_use", sa.Boolean, nullable=False),
        sa.Column("used_count", sa.Integer, nullable=False),
        sa.Column("channel", sa.String(40), nullable=True),
        *_base("coupon_codes", owned=False),
        sa.UniqueConstraint("code_normalised", name="uq_coupon_codes_code_normalised"),
    )
    op.create_index("ix_coupon_codes_promotion_id", "coupon_codes", ["promotion_id"])

    op.create_table(
        "promotion_claims",
        _fk("promotion_id", "promotions.id"),
        _fk("coupon_code_id", "coupon_codes.id", nullable=True),
        sa.Column("claim_key", sa.String(120), nullable=False),
        sa.Column("expires_at", TZDateTime, nullable=False),
        sa.Column("used_at", TZDateTime, nullable=True),
        *_base("promotion_claims"),
        sa.UniqueConstraint("claim_key", name="uq_promotion_claims_claim_key"),
    )
    op.create_index("ix_promotion_claims_promotion_id", "promotion_claims", ["promotion_id"])

    op.create_table(
        "promotion_redemptions",
        _fk("promotion_id", "promotions.id"),
        _fk("claim_id", "promotion_claims.id", nullable=True),
        _fk("coupon_code_id", "coupon_codes.id", nullable=True),
        sa.Column("person_key", sa.String(64), nullable=True),
        sa.Column("deal_type", sa.String(12), nullable=False),
        sa.Column("deal_id", GUID, nullable=False),
        sa.Column("creator_tenant_id", GUID, nullable=True),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("to_bps", sa.Integer, nullable=False),
        sa.Column("reserved_paisa", Paisa, nullable=False),
        sa.Column("consumed_paisa", Paisa, nullable=False),
        sa.Column("credited_paisa", Paisa, nullable=False),
        sa.Column("credited_at", TZDateTime, nullable=True),
        sa.Column("credited_to", sa.String(8), nullable=True),
        sa.Column("by_credit", sa.Boolean, nullable=False),
        sa.Column("settled_amount_paisa", Paisa, nullable=True),
        sa.Column("window_ends_at", TZDateTime, nullable=True),
        sa.Column("closed_at", TZDateTime, nullable=True),
        sa.Column("flags", JSONColumn, nullable=False),
        sa.Column("decided_by", sa.String(120), nullable=True),
        sa.Column("decided_at", TZDateTime, nullable=True),
        sa.Column("decision_reason", sa.String(300), nullable=True),
        *_base("promotion_redemptions"),
        sa.CheckConstraint(
            "consumed_paisa >= 0 AND reserved_paisa >= consumed_paisa", name="amounts"
        ),
    )
    op.create_index(
        "uq_promotion_redemptions_deal",
        "promotion_redemptions",
        ["deal_type", "deal_id"],
        unique=True,
        postgresql_where=sa.text("state <> 'HOLDOUT'"),
        sqlite_where=sa.text("state <> 'HOLDOUT'"),
    )
    for name, columns in (
        ("promotion_state", ["promotion_id", "state"]),
        ("person", ["promotion_id", "person_key"]),
        ("creator", ["creator_tenant_id", "created_at"]),
    ):
        op.create_index(f"ix_promotion_redemptions_{name}", "promotion_redemptions", columns)

    op.create_table(
        "promotion_phones",
        _fk("user_id", "users.id", ondelete="CASCADE"),
        sa.Column("person_key", sa.String(64), nullable=False),
        sa.Column("last2", sa.String(2), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("code_expires_at", TZDateTime, nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False),
        sa.Column("verified_at", TZDateTime, nullable=True),
        *_base("promotion_phones"),
    )
    op.create_index("ix_promotion_phones_person_key", "promotion_phones", ["person_key"])

    for table in _TABLES:
        op.create_index(f"ix_{table}_created_at", table, ["created_at"])
    for table in ("promotion_claims", "promotion_redemptions", "promotion_phones"):
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])
    protect_tables(_TABLES)
    op.bulk_insert(promotions, json_safe(seed_rows(utc_now())))

    with op.batch_alter_table("promotion_ledger") as batch:
        batch.create_foreign_key(
            "fk_promotion_ledger_promotion_id_promotions",
            "promotions",
            ["promotion_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    for table, columns in _DISCOUNTS.items():
        with op.batch_alter_table(table) as batch:
            for column in columns:
                batch.add_column(sa.Column(column, Paisa, nullable=False, server_default="0"))
            if table in _WITH_PROMOTION:
                batch.add_column(sa.Column("promotion_id", GUID, nullable=True))
            if table == "hires":
                batch.add_column(sa.Column("promo_to_bps", sa.Integer, nullable=True))
    with op.batch_alter_table("billing_payment_submissions") as batch:
        batch.add_column(sa.Column("payer_key", sa.String(64), nullable=True))
    with op.batch_alter_table("referrals") as batch:
        batch.add_column(sa.Column("qualifying_deal", sa.String(60), nullable=True))
        batch.drop_constraint("ck_referrals_state", type_="check")
        batch.create_check_constraint("ck_referrals_state", _STATE_AFTER)


def json_safe(rows):
    """Plain JSON values, as the column type binds them."""
    for row in rows:
        for key in ("audience", "benefit", "conditions"):
            row[key] = json.loads(json.dumps(row[key]))
    return rows


def downgrade():
    op.execute(
        "DELETE FROM referrals WHERE state = 'REWARDED' AND qualifying_submission_id IS NULL"
    )
    with op.batch_alter_table("referrals") as batch:
        batch.drop_constraint("ck_referrals_state", type_="check")
        batch.create_check_constraint("ck_referrals_state", _STATE_BEFORE)
        batch.drop_column("qualifying_deal")
    with op.batch_alter_table("billing_payment_submissions") as batch:
        batch.drop_column("payer_key")
    for table, columns in reversed(_DISCOUNTS.items()):
        with op.batch_alter_table(table) as batch:
            if table == "hires":
                batch.drop_column("promo_to_bps")
            if table in _WITH_PROMOTION:
                batch.drop_column("promotion_id")
            for column in reversed(columns):
                batch.drop_column(column)
    with op.batch_alter_table("promotion_ledger") as batch:
        batch.drop_constraint("fk_promotion_ledger_promotion_id_promotions", type_="foreignkey")
    for table in reversed(_TABLES):
        op.drop_table(table)
