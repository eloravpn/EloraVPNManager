"""Index user_id on account, order, payment and transaction

The panel Users list aggregates accounts, orders, payments and bonus
transactions per user, and sorts by invited count / total spent. Without
these indexes each of those is a full table scan.

On PostgreSQL the indexes are built CONCURRENTLY so writes to these tables
are not blocked during the deploy. IF NOT EXISTS keeps the upgrade safe to
re-run if a concurrent build was interrupted (drop any INVALID index first).

Revision ID: d3a8f61c2e47
Revises: c7e41d2a9b10
Create Date: 2026-12-09 00:00:00

"""

from alembic import op


# revision identifiers, used by Alembic.
revision = "d3a8f61c2e47"
down_revision = "c7e41d2a9b10"
branch_labels = None
depends_on = None

# (index name, table) — names follow SQLAlchemy's ix_<table>_<column>,
# matching index=True on the model columns.
INDEXES = [
    ("ix_account_user_id", "account"),
    ("ix_order_user_id", "order"),
    ("ix_payment_user_id", "payment"),
    ("ix_transaction_user_id", "transaction"),
]


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    if _is_postgres():
        # CONCURRENTLY cannot run inside a transaction.
        with op.get_context().autocommit_block():
            for name, table in INDEXES:
                op.execute(
                    f'CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON "{table}" (user_id)'
                )
    else:
        for name, table in INDEXES:
            op.execute(f'CREATE INDEX IF NOT EXISTS {name} ON "{table}" (user_id)')


def downgrade() -> None:
    if _is_postgres():
        with op.get_context().autocommit_block():
            for name, _ in INDEXES:
                op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
    else:
        for name, _ in INDEXES:
            op.execute(f"DROP INDEX IF EXISTS {name}")
