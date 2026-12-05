"""V5 M6 (trust and growth): double-blind reviews between a seller and a
creator, the creator's level history, creator referrals (rewarded with a
visibility boost; the rules are WP-M6.3's) and the creator's leaderboard
opt-in. No float column: the level's lower bound is stored in basis points.
RLS on, client roles revoked, every new table."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import party_columns, protect_tables
from app.db.types import GUID, JSONColumn, TZDateTime

revision = "a56001"
down_revision = "a55001"
branch_labels = None
depends_on = None

_TABLES = [
    "market_reviews",
    "creator_level_history",
    "market_referrals",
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
    with op.batch_alter_table("creator_profiles") as batch:
        batch.add_column(
            sa.Column("leaderboard_opt_in", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    op.create_table(
        "market_reviews",
        *_stamps(),
        *party_columns(),
        sa.Column(
            "contract_id",
            GUID,
            sa.ForeignKey("market_contracts.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("author_side", sa.String(8), nullable=False),
        sa.Column("author_user_id", GUID, nullable=True),
        sa.Column("stars", sa.Integer(), nullable=False),
        sa.Column("tags", JSONColumn, nullable=False),
        sa.Column("text", sa.String(500), nullable=True),
        sa.Column("text_masked", sa.Boolean(), nullable=False),
        sa.Column("submitted_at", TZDateTime(), nullable=False),
        sa.Column("reveal_due_at", TZDateTime(), nullable=False, index=True),
        sa.Column("revealed_at", TZDateTime(), nullable=True, index=True),
        sa.UniqueConstraint("contract_id", "author_side", name="uq_market_reviews_contract_side"),
        sa.CheckConstraint("stars BETWEEN 1 AND 5", name="ck_market_reviews_stars_range"),
    )

    op.create_table(
        "creator_level_history",
        *_stamps(),
        _tenant(),
        sa.Column("from_level", sa.Integer(), nullable=False),
        sa.Column("to_level", sa.Integer(), nullable=False),
        sa.Column("delivered", sa.Integer(), nullable=False),
        sa.Column("failed", sa.Integer(), nullable=False),
        sa.Column("lower_bound_bp", sa.Integer(), nullable=False),
        sa.Column("upheld_disputes", sa.Integer(), nullable=False),
        sa.Column("changed_at", TZDateTime(), nullable=False),
    )

    op.create_table(
        "market_referrals",
        *_stamps(),
        _tenant(),
        sa.Column(
            "referred_tenant_id",
            GUID,
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("state", sa.String(12), nullable=False, index=True),
        sa.Column("reward_kind", sa.String(8), nullable=False),
        sa.Column("qualified_at", TZDateTime(), nullable=True),
        sa.Column("rewarded_at", TZDateTime(), nullable=True),
        sa.Column("reward_until", TZDateTime(), nullable=True),
        sa.Column("void_reason", sa.String(40), nullable=True),
        sa.UniqueConstraint("referred_tenant_id", name="uq_market_referrals_referred"),
    )

    protect_tables(_TABLES)


def downgrade():
    for table in reversed(_TABLES):
        op.drop_table(table)
    with op.batch_alter_table("creator_profiles") as batch:
        batch.drop_column("leaderboard_opt_in")
