"""V6 H4 (swarm, gamification, growth): swarm campaigns (fixed price x slots, funded
at publish) and their slots; earned badges on the public creator projection; result
cards on hires (creator asks, seller consents). RLS on, client roles revoked, every
new table."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import party_columns, protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a64001"
down_revision = "a63001"
branch_labels = None
depends_on = None

_TABLES = ["swarm_slots"]
_SWARM_COLUMNS = (
    "slots",
    "slots_filled",
    "swarm_fee_bps",
    "swarm_funded_paisa",
    "swarm_pool_paisa",
    "swarm_refunded_paisa",
)


def _swarm():
    with op.batch_alter_table("hire_campaigns") as batch:
        batch.add_column(sa.Column("slots", sa.Integer(), nullable=True))
        batch.add_column(
            sa.Column("slots_filled", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(sa.Column("swarm_fee_bps", sa.Integer(), nullable=True))
        for name in ("swarm_funded_paisa", "swarm_pool_paisa", "swarm_refunded_paisa"):
            batch.add_column(sa.Column(name, Paisa, nullable=False, server_default="0"))
        batch.create_check_constraint(
            op.f("ck_hire_campaigns_swarm_money_not_negative"),
            "slots_filled >= 0 AND swarm_pool_paisa >= 0 AND swarm_funded_paisa >= 0",
        )
    op.create_table(
        "swarm_slots",
        sa.Column("id", GUID, primary_key=True),
        sa.Column("created_at", TZDateTime(), nullable=False),
        sa.Column("updated_at", TZDateTime(), nullable=False),
        *party_columns(),
        sa.Column(
            "campaign_id",
            GUID,
            sa.ForeignKey("hire_campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("platform", sa.String(24), nullable=True),
        sa.Column("hire_id", GUID, nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("joined_at", TZDateTime(), nullable=False),
        sa.Column("released_at", TZDateTime(), nullable=True),
        sa.UniqueConstraint("campaign_id", "creator_tenant_id", name="uq_swarm_slots_creator"),
    )
    op.create_index("ix_swarm_slots_created_at", "swarm_slots", ["created_at"])
    op.create_index("ix_swarm_slots_campaign_id", "swarm_slots", ["campaign_id"])
    op.create_index("ix_swarm_slots_hire_id", "swarm_slots", ["hire_id"])


def _growth():
    with op.batch_alter_table("market_public_creators") as batch:
        batch.add_column(
            sa.Column("badges", JSONColumn, nullable=False, server_default=sa.text("'[]'"))
        )
    with op.batch_alter_table("hires") as batch:
        batch.add_column(sa.Column("result_card", sa.String(10), nullable=True))
        batch.add_column(sa.Column("result_card_at", TZDateTime(), nullable=True))


def upgrade():
    _swarm()
    _growth()
    protect_tables(_TABLES)


def downgrade():
    with op.batch_alter_table("hires") as batch:
        batch.drop_column("result_card_at")
        batch.drop_column("result_card")
    with op.batch_alter_table("market_public_creators") as batch:
        batch.drop_column("badges")
    op.drop_table("swarm_slots")
    with op.batch_alter_table("hire_campaigns") as batch:
        batch.drop_constraint(op.f("ck_hire_campaigns_swarm_money_not_negative"), type_="check")
        for name in reversed(_SWARM_COLUMNS):
            batch.drop_column(name)
