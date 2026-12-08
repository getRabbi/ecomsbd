"""V6 H5 (intelligence): per creator-platform view models (log-normal posterior, tier,
quantiles) and price benchmarks per (platform, format, tier, niche) from settled hires;
the day-7 reading of a portfolio video. Both new tables are system tables (no tenant
reads them directly); RLS on, client roles revoked."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import protect_tables
from app.db.types import GUID, TZDateTime

revision = "a65001"
down_revision = "a64001"
branch_labels = None
depends_on = None

_TABLES = ["creator_metric_models", "price_benchmarks"]


def _stamps():
    return [
        sa.Column("id", GUID, primary_key=True),
        sa.Column("created_at", TZDateTime(), nullable=False, index=True),
        sa.Column("updated_at", TZDateTime(), nullable=False),
    ]


def upgrade():
    op.create_table(
        "creator_metric_models",
        *_stamps(),
        sa.Column(
            "creator_tenant_id",
            GUID,
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("platform", sa.String(24), nullable=False),
        sa.Column("tier", sa.String(100), nullable=False),
        sa.Column("prior_key", sa.String(100), nullable=True),
        sa.Column("followers", sa.BigInteger(), nullable=True),
        sa.Column("n", sa.Integer(), nullable=False),
        sa.Column("mu_e6", sa.BigInteger(), nullable=False),
        sa.Column("sigma_e6", sa.BigInteger(), nullable=False),
        sa.Column("p10_views", sa.BigInteger(), nullable=False),
        sa.Column("p25_views", sa.BigInteger(), nullable=False),
        sa.Column("median_views", sa.BigInteger(), nullable=False),
        sa.Column("p75_views", sa.BigInteger(), nullable=False),
        sa.Column("p90_views", sa.BigInteger(), nullable=False),
        sa.Column("computed_at", TZDateTime(), nullable=False),
        sa.UniqueConstraint(
            "creator_tenant_id", "platform", name="uq_creator_metric_models_platform"
        ),
    )
    op.create_table(
        "price_benchmarks",
        *_stamps(),
        sa.Column("platform", sa.String(24), nullable=False),
        sa.Column("format", sa.String(24), nullable=False),
        sa.Column("tier", sa.String(12), nullable=False),
        sa.Column("niche", sa.String(60), nullable=False),
        sa.Column("n", sa.Integer(), nullable=False),
        sa.Column("cpm_p25_paisa", sa.BigInteger(), nullable=False),
        sa.Column("cpm_median_paisa", sa.BigInteger(), nullable=False),
        sa.Column("cpm_p75_paisa", sa.BigInteger(), nullable=False),
        sa.Column("raw_median_paisa", sa.BigInteger(), nullable=False),
        sa.Column("computed_at", TZDateTime(), nullable=False),
        sa.UniqueConstraint("platform", "format", "tier", "niche", name="uq_price_benchmarks_cell"),
    )
    with op.batch_alter_table("portfolio_items") as batch:
        batch.add_column(sa.Column("views_d7", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("views_d7_at", TZDateTime(), nullable=True))
    protect_tables(_TABLES)


def downgrade():
    with op.batch_alter_table("portfolio_items") as batch:
        batch.drop_column("views_d7_at")
        batch.drop_column("views_d7")
    op.drop_table("price_benchmarks")
    op.drop_table("creator_metric_models")
