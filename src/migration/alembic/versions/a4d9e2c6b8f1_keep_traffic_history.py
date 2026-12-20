"""traffic history outlives its account

account_used_traffic becomes a plain log: no foreign key to account, and each
row stores the zone it was used in. Existing rows get the account's current
zone, the original one was never stored.

Revision ID: a4d9e2c6b8f1
Revises: f1a4b7c9d2e3
Create Date: 2026-12-20 00:00:00

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "a4d9e2c6b8f1"
down_revision = "f1a4b7c9d2e3"
branch_labels = None
depends_on = None

TABLE = "account_used_traffic"
# the name PostgreSQL gave the unnamed key of the baseline migration
FK = "account_used_traffic_account_id_fkey"


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    # SQLite has no name for this key and does not enforce it
    if _is_postgres():
        op.drop_constraint(FK, TABLE, type_="foreignkey")

    op.add_column(TABLE, sa.Column("host_zone_id", sa.Integer(), nullable=True))
    op.execute(
        f"UPDATE {TABLE} SET host_zone_id = (SELECT account.host_zone_id "
        f"FROM account WHERE account.id = {TABLE}.account_id)"
    )
    op.create_index("ix_account_used_traffic_account_id", TABLE, ["account_id"])
    op.create_index("ix_account_used_traffic_created_at", TABLE, ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_account_used_traffic_created_at", table_name=TABLE)
    op.drop_index("ix_account_used_traffic_account_id", table_name=TABLE)
    op.drop_column(TABLE, "host_zone_id")

    # the old key cannot hold the history of deleted accounts
    op.execute(
        f"DELETE FROM {TABLE} WHERE account_id IS NOT NULL "
        "AND account_id NOT IN (SELECT id FROM account)"
    )
    if _is_postgres():
        op.create_foreign_key(FK, TABLE, "account", ["account_id"], ["id"])
