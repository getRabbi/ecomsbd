"""V6 H6 (hardening): a V5 review may be about a hire instead of a contract (exactly
one of the two, one review per side); the public creator projection carries the
creator's hire record (finished hires, on time, reviews from k = 5)."""

from alembic import op
import sqlalchemy as sa
from app.db.types import GUID, JSONColumn

revision = "a66001"
down_revision = "a65001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("market_reviews") as batch:
        batch.alter_column("contract_id", existing_type=GUID, nullable=True)
        batch.add_column(sa.Column("hire_id", GUID, nullable=True))
        batch.create_foreign_key(
            op.f("fk_market_reviews_hire_id_hires"),
            "hires",
            ["hire_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch.create_unique_constraint("uq_market_reviews_hire_side", ["hire_id", "author_side"])
        batch.create_check_constraint(
            op.f("ck_market_reviews_one_subject"), "(contract_id IS NULL) <> (hire_id IS NULL)"
        )
    op.create_index("ix_market_reviews_hire_id", "market_reviews", ["hire_id"])
    with op.batch_alter_table("market_public_creators") as batch:
        batch.add_column(sa.Column("hire_record", JSONColumn, nullable=True))


def downgrade():
    with op.batch_alter_table("market_public_creators") as batch:
        batch.drop_column("hire_record")
    op.drop_index("ix_market_reviews_hire_id", table_name="market_reviews")
    # A hire's review has no contract to go back to.
    op.execute(sa.text("DELETE FROM market_reviews WHERE contract_id IS NULL"))
    with op.batch_alter_table("market_reviews") as batch:
        batch.drop_constraint(op.f("ck_market_reviews_one_subject"), type_="check")
        batch.drop_constraint("uq_market_reviews_hire_side", type_="unique")
        batch.drop_constraint(op.f("fk_market_reviews_hire_id_hires"), type_="foreignkey")
        batch.drop_column("hire_id")
        batch.alter_column("contract_id", existing_type=GUID, nullable=False)
