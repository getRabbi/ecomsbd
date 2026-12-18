"""Fees program P2: the Pricing Book, and the version each deal was made under.

``pricing_versions`` starts with version 1 (what production charged: 20 %, RETIRED) and
version 2 (10 %, ACTIVE from the moment this runs); the numbers come from
``app.pricing.seed``. Every existing contract, sponsored offer, hire and funded swarm
campaign is tied to version 1, so its price never changes. Contracts get their rates
too; the other three already store theirs.

The new columns are nullable: the previous build keeps inserting rows without them until
the deploy. Downgrade drops the table and the columns.
"""

import json

from alembic import op
import sqlalchemy as sa

from app.core.clock import utc_now
from app.db.rls import protect_tables
from app.db.types import GUID, JSONColumn, TZDateTime
from app.pricing.seed import V1_BODY, V1_EFFECTIVE_FROM, V1_ID, V2_BODY, V2_ID

revision = "a74001"
down_revision = "a73001"
branch_labels = None
depends_on = None

_DEALS = ("market_contracts", "market_sponsorships", "hires", "hire_campaigns")


def upgrade():
    table = op.create_table(
        "pricing_versions",
        sa.Column("id", GUID, nullable=False),
        sa.Column("number", sa.Integer, nullable=True),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("effective_from", TZDateTime, nullable=True),
        sa.Column("body", JSONColumn, nullable=False),
        sa.Column("reason", sa.String(300), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("published_by", sa.String(120), nullable=True),
        sa.Column("published_at", TZDateTime, nullable=True),
        sa.Column("created_at", TZDateTime, nullable=False),
        sa.Column("updated_at", TZDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_pricing_versions"),
        sa.UniqueConstraint("number", name="uq_pricing_versions_number"),
    )
    op.create_index(
        "uq_pricing_versions_one_per_state",
        "pricing_versions",
        ["state"],
        unique=True,
        postgresql_where=sa.text("state <> 'RETIRED'"),
        sqlite_where=sa.text("state <> 'RETIRED'"),
    )
    protect_tables(["pricing_versions"])
    now = utc_now()
    stamps = {"created_by": "SYSTEM", "published_by": "SYSTEM", "published_at": now}
    stamps |= {"created_at": now, "updated_at": now}
    op.bulk_insert(
        table,
        [
            {
                "id": V1_ID,
                "number": 1,
                "state": "RETIRED",
                "effective_from": V1_EFFECTIVE_FROM,
                "body": json.loads(json.dumps(V1_BODY)),
                "reason": "What ecomsbd charged before the Pricing Book",
                **stamps,
            },
            {
                "id": V2_ID,
                "number": 2,
                "state": "ACTIVE",
                "effective_from": now,
                "body": json.loads(json.dumps(V2_BODY)),
                "reason": "One fee for every shop; creators pay nothing",
                **stamps,
            },
        ],
    )

    for name in _DEALS:
        with op.batch_alter_table(name) as batch:
            batch.add_column(sa.Column("pricing_version_id", GUID, nullable=True))
            if name == "market_contracts":
                batch.add_column(sa.Column("seller_fee_bps", sa.Integer, nullable=True))
                batch.add_column(sa.Column("creator_fee_bps", sa.Integer, nullable=True))
    version = sa.column("pricing_version_id", GUID)
    contracts = sa.table(
        "market_contracts",
        version,
        sa.column("seller_fee_bps", sa.Integer),
        sa.column("creator_fee_bps", sa.Integer),
    )
    op.execute(
        contracts.update().values(
            pricing_version_id=V1_ID,
            seller_fee_bps=V1_BODY["seller_fee_bps"],
            creator_fee_bps=V1_BODY["creator_fee_bps"],
        )
    )
    for name in ("market_sponsorships", "hires"):
        op.execute(
            sa.table(name, sa.column("pricing_version_id", GUID))
            .update()
            .values(pricing_version_id=V1_ID)
        )
    campaigns = sa.table(
        "hire_campaigns",
        sa.column("pricing_version_id", GUID),
        sa.column("swarm_fee_bps", sa.Integer),
    )
    op.execute(
        campaigns.update()
        .where(campaigns.c.swarm_fee_bps.is_not(None))
        .values(pricing_version_id=V1_ID)
    )


def downgrade():
    for name in reversed(_DEALS):
        with op.batch_alter_table(name) as batch:
            if name == "market_contracts":
                batch.drop_column("creator_fee_bps")
                batch.drop_column("seller_fee_bps")
            batch.drop_column("pricing_version_id")
    op.drop_table("pricing_versions")
