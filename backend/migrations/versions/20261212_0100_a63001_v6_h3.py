"""V6 H3 (deliverables, verification, settlement): what a creator hands in for a hire,
drafts to the live link and its live check; overlay kits; API readings (append-only)
and view-integrity flags; settlements; V5 disputes may be about a hire. RLS on, client
roles revoked, every table."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import party_columns, protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a63001"
down_revision = "a62001"
branch_labels = None
depends_on = None

_TABLES = [
    "hire_deliverables",
    "overlay_assets",
    "metric_snapshots",
    "metric_flags",
    "hire_settlements",
]


def _stamps():
    return [
        sa.Column("created_at", TZDateTime(), nullable=False),
        sa.Column("updated_at", TZDateTime(), nullable=False),
    ]


def _hire_fk():
    return sa.Column("hire_id", GUID, sa.ForeignKey("hires.id", ondelete="CASCADE"), nullable=False)


def _deliverables():
    op.create_table(
        "hire_deliverables",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        _hire_fk(),
        sa.Column("format", sa.String(24), nullable=False),
        sa.Column("platform", sa.String(24), nullable=True),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("draft_url", sa.String(500), nullable=True),
        sa.Column("draft_images", JSONColumn, nullable=False),
        sa.Column("draft_note", sa.String(500), nullable=True),
        sa.Column("draft_submitted_at", TZDateTime(), nullable=True),
        sa.Column("review_due_at", TZDateTime(), nullable=True),
        sa.Column("revision_count", sa.Integer(), nullable=False),
        sa.Column("revision_note", sa.String(1000), nullable=True),
        sa.Column("timestamps", JSONColumn, nullable=False),
        sa.Column("approved_at", TZDateTime(), nullable=True),
        sa.Column("approved_by", sa.String(12), nullable=True),
        sa.Column("publish_due_at", TZDateTime(), nullable=True),
        sa.Column("publish_reminded_at", TZDateTime(), nullable=True),
        sa.Column("files_url", sa.String(500), nullable=True),
        sa.Column("files_delivered_at", TZDateTime(), nullable=True),
        sa.Column("published_url", sa.String(500), nullable=True),
        sa.Column("content_ref", JSONColumn, nullable=True),
        sa.Column("channel_row_id", GUID, nullable=True),
        sa.Column("published_at", TZDateTime(), nullable=True),
        sa.Column("published_late", sa.Boolean(), nullable=False),
        sa.Column("disclosure_confirmed", sa.Boolean(), nullable=False),
        sa.Column("keep_live_until", TZDateTime(), nullable=True),
        sa.Column("live_check", sa.String(8), nullable=True),
        sa.Column("live_check_due_at", TZDateTime(), nullable=True),
        sa.Column("live_checked_at", TZDateTime(), nullable=True),
        sa.Column("fix_by", TZDateTime(), nullable=True),
        sa.Column("seller_confirm_due_at", TZDateTime(), nullable=True),
        sa.Column("seller_confirmed_at", TZDateTime(), nullable=True),
        sa.Column("seller_confirmed_by", sa.String(12), nullable=True),
        sa.Column("evidence", JSONColumn, nullable=False),
        sa.Column("upload_count", sa.Integer(), nullable=False),
        sa.Column("next_reading_at", TZDateTime(), nullable=True),
        sa.Column("last_read_at", TZDateTime(), nullable=True),
        sa.Column("missing_since", TZDateTime(), nullable=True),
        sa.Column("removed_at", TZDateTime(), nullable=True),
        sa.Column("integrity_hold", sa.Boolean(), nullable=False),
        sa.Column("integrity_checked_at", TZDateTime(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("hire_id", name="uq_hire_deliverables_hire"),
        sa.CheckConstraint(
            "revision_count >= 0", name="ck_hire_deliverables_revisions_not_negative"
        ),
    )
    op.create_index("ix_hire_deliverables_created_at", "hire_deliverables", ["created_at"])
    op.create_index("ix_hire_deliverables_state", "hire_deliverables", ["state"])
    op.create_index(
        "ix_hire_deliverables_next_reading_at", "hire_deliverables", ["next_reading_at"]
    )


def _overlays():
    op.create_table(
        "overlay_assets",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        sa.Column("hire_id", GUID, sa.ForeignKey("hires.id", ondelete="CASCADE"), nullable=True),
        sa.Column("contract_id", GUID, nullable=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("price_paisa", Paisa, nullable=True),
        sa.Column("code", sa.String(12), nullable=True),
        sa.Column("link_code", sa.String(12), nullable=False),
        sa.Column("message", sa.String(60), nullable=True),
        sa.Column("photo_key", sa.String(400), nullable=True),
        sa.Column("made_by", sa.String(12), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("hire_id", name="uq_overlay_assets_hire"),
        sa.UniqueConstraint("contract_id", name="uq_overlay_assets_contract"),
        sa.CheckConstraint(
            "(hire_id IS NULL) <> (contract_id IS NULL)", name="ck_overlay_assets_one_source"
        ),
    )
    op.create_index("ix_overlay_assets_created_at", "overlay_assets", ["created_at"])


def _deliverable_fk():
    return sa.Column(
        "deliverable_id",
        GUID,
        sa.ForeignKey("hire_deliverables.id", ondelete="CASCADE"),
        nullable=False,
    )


def _metrics():
    op.create_table(
        "metric_snapshots",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        _hire_fk(),
        _deliverable_fk(),
        sa.Column("platform", sa.String(24), nullable=False),
        sa.Column("content_id", sa.String(64), nullable=False),
        sa.Column("source_level", sa.String(2), nullable=False),
        sa.Column("purpose", sa.String(12), nullable=False),
        sa.Column("available", sa.Boolean(), nullable=False),
        sa.Column("views", sa.BigInteger(), nullable=True),
        sa.Column("likes", sa.BigInteger(), nullable=True),
        sa.Column("comments", sa.BigInteger(), nullable=True),
        sa.Column("shares", sa.BigInteger(), nullable=True),
        sa.Column("raw_hash", sa.String(64), nullable=True),
        sa.Column("read_at", TZDateTime(), nullable=False),
    )
    op.create_index("ix_metric_snapshots_created_at", "metric_snapshots", ["created_at"])
    op.create_index("ix_metric_snapshots_hire_id", "metric_snapshots", ["hire_id"])
    op.create_index(
        "ix_metric_snapshots_deliverable_read", "metric_snapshots", ["deliverable_id", "read_at"]
    )

    op.create_table(
        "metric_flags",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        _hire_fk(),
        _deliverable_fk(),
        sa.Column("code", sa.String(24), nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("details", JSONColumn, nullable=False),
        sa.Column("raised_at", TZDateTime(), nullable=False),
        sa.Column("decided_at", TZDateTime(), nullable=True),
        sa.Column("decided_by", sa.String(64), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.UniqueConstraint("deliverable_id", "code", name="uq_metric_flags_code"),
    )
    op.create_index("ix_metric_flags_created_at", "metric_flags", ["created_at"])
    op.create_index("ix_metric_flags_hire_id", "metric_flags", ["hire_id"])
    op.create_index("ix_metric_flags_state", "metric_flags", ["state"])


def _settlements():
    op.create_table(
        "hire_settlements",
        sa.Column("id", GUID, primary_key=True),
        *_stamps(),
        *party_columns(),
        _hire_fk(),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("protection", sa.String(20), nullable=False),
        sa.Column("settled_at", TZDateTime(), nullable=False),
        sa.Column("quote", JSONColumn, nullable=False),
        *(
            sa.Column(name, Paisa, nullable=False)
            for name in (
                "gross_paisa",
                "fee_seller_paisa",
                "fee_creator_paisa",
                "tds_paisa",
                "holdback_paisa",
                "payable_now_paisa",
                "refund_seller_paisa",
                "fee_seller_refund_paisa",
                "cpa_paisa",
                "kill_fee_paisa",
                "direct_fee_paisa",
            )
        ),
        sa.Column("views_settle", sa.BigInteger(), nullable=True),
        sa.Column("clicks_verified", sa.Integer(), nullable=True),
        sa.Column("recheck_due_at", TZDateTime(), nullable=True),
        sa.Column("recheck_state", sa.String(20), nullable=True),
        sa.Column("recheck", JSONColumn, nullable=True),
        sa.Column("released_holdback_paisa", Paisa, nullable=False),
        sa.Column("holdback_refund_paisa", Paisa, nullable=False),
        sa.Column("rechecked_at", TZDateTime(), nullable=True),
        sa.UniqueConstraint("hire_id", name="uq_hire_settlements_hire"),
        sa.CheckConstraint(
            "gross_paisa >= 0 AND holdback_paisa >= 0 AND kill_fee_paisa >= 0",
            name="ck_hire_settlements_amounts_not_negative",
        ),
    )
    op.create_index("ix_hire_settlements_created_at", "hire_settlements", ["created_at"])
    op.create_index(
        "ix_hire_settlements_recheck", "hire_settlements", ["recheck_state", "recheck_due_at"]
    )


def _v5_disputes():
    """A V5 dispute may be about a hire (spec §6.1 new kinds; WP-H3.5)."""
    with op.batch_alter_table("market_disputes") as batch:
        batch.add_column(sa.Column("hire_id", GUID, nullable=True))
        batch.add_column(sa.Column("hire_from_state", sa.String(20), nullable=True))
        batch.create_index("ix_market_disputes_hire_id", ["hire_id"])


def _v5_disputes_back():
    op.execute(
        "DELETE FROM market_dispute_events WHERE dispute_id IN "
        "(SELECT id FROM market_disputes WHERE hire_id IS NOT NULL)"
    )
    op.execute("DELETE FROM market_disputes WHERE hire_id IS NOT NULL")
    with op.batch_alter_table("market_disputes") as batch:
        batch.drop_index("ix_market_disputes_hire_id")
        batch.drop_column("hire_from_state")
        batch.drop_column("hire_id")


def upgrade():
    _deliverables()
    _overlays()
    _metrics()
    _settlements()
    _v5_disputes()
    protect_tables(_TABLES)


def downgrade():
    _v5_disputes_back()
    for table in reversed(_TABLES):
        op.drop_table(table)
