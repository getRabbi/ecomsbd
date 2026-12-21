"""Plans (PLANS_PROMPT.md Q1): the plan a deal was made on, and the Growth trial.

* ``seller_plan_code`` on contracts, sponsored posts and hires: the shop's plan when the deal
  was made, beside the rate it stored. Nullable: older deals were all on one rate.
* The PLAN_TRIAL promotion, ACTIVE: Growth free for the plan's trial days, once per person.

No price lives here: the plans are published as Pricing Book versions through the service.
Downgrade drops the columns and the trial row (and its uses).
"""

import json

import sqlalchemy as sa
from alembic import op

from app.core.clock import utc_now
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime
from app.promotions.seed import TRIAL_ID, trial_row

revision = "a77001"
down_revision = "a76001"
branch_labels = None
depends_on = None

_TABLES = ("market_contracts", "market_sponsorships", "hires")

_promotions = sa.table(
    "promotions",
    sa.column("id", GUID),
    sa.column("type", sa.String),
    sa.column("status", sa.String),
    sa.column("name_en", sa.String),
    sa.column("name_bn", sa.String),
    sa.column("rule_en", sa.String),
    sa.column("rule_bn", sa.String),
    sa.column("audience", JSONColumn),
    sa.column("benefit", JSONColumn),
    sa.column("conditions", JSONColumn),
    sa.column("valid_from", TZDateTime),
    sa.column("valid_to", TZDateTime),
    sa.column("max_redemptions", sa.Integer),
    sa.column("per_shop_limit", sa.Integer),
    sa.column("budget_paisa", Paisa),
    sa.column("used_paisa", Paisa),
    sa.column("redemption_count", sa.Integer),
    sa.column("advertised", sa.Boolean),
    sa.column("holdout_bps", sa.Integer),
    sa.column("channel", sa.String),
    sa.column("created_by", sa.String),
    sa.column("activated_at", TZDateTime),
    sa.column("created_at", TZDateTime),
    sa.column("updated_at", TZDateTime),
)


def upgrade():
    for table in _TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("seller_plan_code", sa.String(16), nullable=True))
    row = trial_row(utc_now())
    for key in ("audience", "benefit", "conditions"):
        row[key] = json.loads(json.dumps(row[key]))
    op.bulk_insert(_promotions, [row])


def downgrade():
    redemptions = sa.table("promotion_redemptions", sa.column("promotion_id", GUID))
    op.execute(sa.delete(redemptions).where(redemptions.c.promotion_id == TRIAL_ID))
    op.execute(sa.delete(_promotions).where(_promotions.c.id == TRIAL_ID))
    for table in reversed(_TABLES):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("seller_plan_code")
