"""V6 H3 (deliverables, verification, settlement): what a creator hands in for a hire,
drafts to the live link and its live check; overlay kits. RLS on, client roles revoked,
every table."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import party_columns, protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a63001"
down_revision = "a62001"
branch_labels = None
depends_on = None

_TABLES = ["hire_deliverables", "overlay_assets"]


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
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("hire_id", name="uq_hire_deliverables_hire"),
        sa.CheckConstraint(
            "revision_count >= 0", name="ck_hire_deliverables_revisions_not_negative"
        ),
    )
    op.create_index("ix_hire_deliverables_created_at", "hire_deliverables", ["created_at"])
    op.create_index("ix_hire_deliverables_state", "hire_deliverables", ["state"])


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


def upgrade():
    _deliverables()
    _overlays()
    protect_tables(_TABLES)


def downgrade():
    for table in reversed(_TABLES):
        op.drop_table(table)
