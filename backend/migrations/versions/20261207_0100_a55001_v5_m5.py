"""V5 M5 (discovery): daily counters, sampled training rows, the viewer's
meaningful interactions, posterior stats, embeddings and sketches, neighbours,
k-means clusters, the ranker model registry and experiments. Every table is a
system table except ``discovery_interactions`` (the viewer's own). No float
column: weights, propensities and similarities are scaled integers. RLS on,
client roles revoked, every new table."""

from alembic import op
import sqlalchemy as sa
from app.db.rls import protect_tables
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

revision = "a55001"
down_revision = "a54001"
branch_labels = None
depends_on = None

_TABLES = [
    "discovery_item_daily",
    "discovery_samples",
    "discovery_interactions",
    "discovery_entity_stats",
    "discovery_embeddings",
    "discovery_neighbors",
    "discovery_clusters",
    "discovery_models",
    "discovery_experiments",
]


def _stamps():
    return [
        sa.Column("id", GUID, primary_key=True),
        sa.Column("created_at", TZDateTime(), nullable=False, index=True),
        sa.Column("updated_at", TZDateTime(), nullable=False),
    ]


def _counter(name):
    return sa.Column(name, sa.Integer(), nullable=False, server_default="0")


def upgrade():
    op.create_table(
        "discovery_item_daily",
        *_stamps(),
        sa.Column("day", sa.Date(), nullable=False, index=True),
        sa.Column("entity_type", sa.String(16), nullable=False),
        sa.Column("entity_id", GUID, nullable=False),
        sa.Column("surface", sa.String(16), nullable=False),
        *[
            _counter(name)
            for name in (
                "impressions",
                "opens",
                "saves",
                "shares",
                "takes",
                "applies",
                "hides",
                "clicks",
                "orders",
                "delivered",
                "returns",
            )
        ],
        sa.Column("delivered_value_paisa", Paisa, nullable=False, server_default="0"),
        sa.UniqueConstraint(
            "day", "entity_type", "entity_id", "surface", name="uq_discovery_item_daily_key"
        ),
    )
    op.create_index(
        "ix_discovery_item_daily_entity_day",
        "discovery_item_daily",
        ["entity_type", "entity_id", "day"],
    )

    op.create_table(
        "discovery_samples",
        *_stamps(),
        sa.Column("head", sa.String(8), nullable=False),
        sa.Column("viewer_tenant_id", GUID, nullable=False, index=True),
        sa.Column("listing_id", GUID, nullable=False),
        sa.Column("feature_ids", JSONColumn, nullable=False),
        sa.Column("label", sa.Integer(), nullable=False),
        sa.Column("weight_milli", sa.Integer(), nullable=False, server_default="1000"),
        sa.Column("position", sa.Integer(), nullable=True),
        sa.Column("model_version", sa.String(40), nullable=True),
        sa.Column("propensity_ppm", sa.Integer(), nullable=True),
        sa.Column("exposure_days", sa.Integer(), nullable=True),
        sa.Column("base_milli", sa.Integer(), nullable=True),
        sa.Column("served_at", TZDateTime(), nullable=False),
    )
    op.create_index(
        "ix_discovery_samples_head_served", "discovery_samples", ["head", "served_at"]
    )

    op.create_table(
        "discovery_interactions",
        *_stamps(),
        sa.Column(
            "tenant_id",
            GUID,
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("user_id", GUID, nullable=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("listing_id", GUID, nullable=True, index=True),
        sa.Column("target_tenant_id", GUID, nullable=True),
        sa.Column("reason", sa.String(24), nullable=True),
        sa.Column("surface", sa.String(16), nullable=True),
        sa.Column("occurred_at", TZDateTime(), nullable=False, index=True),
    )
    op.create_index(
        "ix_discovery_interactions_tenant_kind",
        "discovery_interactions",
        ["tenant_id", "kind", "occurred_at"],
    )

    op.create_table(
        "discovery_entity_stats",
        *_stamps(),
        sa.Column("entity_type", sa.String(16), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("params", JSONColumn, nullable=False),
        sa.Column("windows", JSONColumn, nullable=False),
        sa.UniqueConstraint("entity_type", "entity_id", name="uq_discovery_entity_stats_key"),
    )

    op.create_table(
        "discovery_embeddings",
        *_stamps(),
        sa.Column("entity_type", sa.String(20), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("model", sa.String(60), nullable=False),
        sa.Column("dim", sa.Integer(), nullable=False),
        sa.Column("vector", sa.LargeBinary(), nullable=True),
        sa.Column("sketch", sa.LargeBinary(), nullable=False),
        sa.Column("sketch_version", sa.Integer(), nullable=False),
        sa.Column("text_hash", sa.String(64), nullable=False, server_default=""),
        sa.Column("cluster", sa.Integer(), nullable=True, index=True),
        sa.UniqueConstraint("entity_type", "entity_id", name="uq_discovery_embeddings_key"),
    )

    op.create_table(
        "discovery_neighbors",
        *_stamps(),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("entity_id", GUID, nullable=False),
        sa.Column("neighbor_id", GUID, nullable=False),
        sa.Column("score_e4", sa.Integer(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.UniqueConstraint(
            "kind", "entity_id", "neighbor_id", name="uq_discovery_neighbors_pair"
        ),
    )
    op.create_index(
        "ix_discovery_neighbors_entity", "discovery_neighbors", ["kind", "entity_id", "rank"]
    )

    op.create_table(
        "discovery_clusters",
        *_stamps(),
        sa.Column("cluster_no", sa.Integer(), nullable=False),
        sa.Column("centroid", sa.LargeBinary(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("index_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("sketch_version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("cluster_no", name="uq_discovery_clusters_no"),
    )

    op.create_table(
        "discovery_models",
        *_stamps(),
        sa.Column("head", sa.String(8), nullable=False),
        sa.Column("version", sa.String(40), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, index=True),
        sa.Column("params", sa.LargeBinary(), nullable=True),
        sa.Column("metrics", JSONColumn, nullable=False),
        sa.Column("trained_from", sa.Date(), nullable=True),
        sa.Column("trained_to", sa.Date(), nullable=True),
        sa.Column("status_changed_at", TZDateTime(), nullable=True),
        sa.Column("history", JSONColumn, nullable=False),
        sa.UniqueConstraint("head", "version", name="uq_discovery_models_version"),
    )

    op.create_table(
        "discovery_experiments",
        *_stamps(),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("variants", JSONColumn, nullable=False),
        sa.Column("traffic_bps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(12), nullable=False, server_default="DRAFT"),
        sa.Column("started_at", TZDateTime(), nullable=True),
        sa.Column("stopped_at", TZDateTime(), nullable=True),
        sa.UniqueConstraint("key", name="uq_discovery_experiments_key"),
    )

    protect_tables(_TABLES)


def downgrade():
    for table in reversed(_TABLES):
        op.drop_table(table)
