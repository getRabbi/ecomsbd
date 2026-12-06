"""V5 M6 (WP-M6.4): sponsored deals. One party table: a seller's flat fee for a
creator's post, reserved from the ESCROW wallet at the offer and released on
post approval (or returned). Amounts in paisa (BIGINT), no float column.
RLS on, client roles revoked."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import party_columns, protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a56002"
down_revision = "a56001"
branch_labels = None
depends_on = None

_TABLES = ["market_sponsorships"]


def upgrade():
    op.create_table(
        "market_sponsorships",
        sa.Column("id", GUID, primary_key=True),
        sa.Column("created_at", TZDateTime(), nullable=False, index=True),
        sa.Column("updated_at", TZDateTime(), nullable=False),
        *party_columns(),
        sa.Column(
            "listing_id",
            GUID,
            sa.ForeignKey("market_listings.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "thread_id",
            GUID,
            sa.ForeignKey("market_threads.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("message_id", GUID, nullable=False),
        sa.Column("contract_id", GUID, nullable=True, index=True),
        sa.Column("state", sa.String(16), nullable=False, index=True),
        sa.Column("end_reason", sa.String(20), nullable=True),
        sa.Column("fee_paisa", Paisa, nullable=False),
        sa.Column("platform_fee_paisa", Paisa, nullable=False),
        sa.Column("fee_bps", sa.Integer(), nullable=False),
        sa.Column("tds_paisa", Paisa, nullable=False),
        sa.Column("reserved_paisa", Paisa, nullable=False),
        sa.Column("released_paisa", Paisa, nullable=False),
        sa.Column("refunded_paisa", Paisa, nullable=False),
        sa.Column("terms", JSONColumn, nullable=True),
        sa.Column("brief", sa.String(500), nullable=False),
        sa.Column("brief_masked", sa.Boolean(), nullable=False),
        sa.Column("post_due_days", sa.Integer(), nullable=False),
        sa.Column("offered_by_user_id", GUID, nullable=True),
        sa.Column("offer_expires_at", TZDateTime(), nullable=False),
        sa.Column("accepted_at", TZDateTime(), nullable=True),
        sa.Column("post_due_at", TZDateTime(), nullable=True),
        sa.Column("post_id", GUID, nullable=True),
        sa.Column("post_url", sa.String(300), nullable=True),
        sa.Column("post_platform", sa.String(24), nullable=True),
        sa.Column("submitted_at", TZDateTime(), nullable=True),
        sa.Column("review_due_at", TZDateTime(), nullable=True),
        sa.Column("change_requests", sa.Integer(), nullable=False),
        sa.Column("change_note", sa.String(300), nullable=True),
        sa.Column("disputed_from", sa.String(16), nullable=True),
        sa.Column("dispute_id", GUID, nullable=True),
        sa.Column("ended_at", TZDateTime(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("message_id", name="uq_market_sponsorships_message"),
        sa.CheckConstraint("fee_paisa > 0", name="ck_market_sponsorships_fee_positive"),
        sa.CheckConstraint(
            "reserved_paisa >= 0 AND released_paisa >= 0 AND refunded_paisa >= 0",
            name="ck_market_sponsorships_amounts_not_negative",
        ),
    )
    protect_tables(_TABLES)


def downgrade():
    for table in reversed(_TABLES):
        op.drop_table(table)
