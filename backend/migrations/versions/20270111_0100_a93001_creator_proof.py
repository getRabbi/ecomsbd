"""Seller app, final: what a creator's finished work measured, on their public row.
Only adds: one empty column, filled when a row is next written (and every night)."""

import sqlalchemy as sa
from alembic import op

from app.db.types import JSONColumn

revision = "a93001"
down_revision = "a92001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("market_public_creators", sa.Column("proof", JSONColumn, nullable=True))


def downgrade() -> None:
    op.drop_column("market_public_creators", "proof")
