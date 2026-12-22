"""Index order_id on transaction and payment

The Orders list sums the transactions of every order it shows, and the order
page reads its payments. Without these indexes each is a full table scan.

On PostgreSQL the indexes are built CONCURRENTLY so writes are not blocked.
An interrupted build leaves an unusable index with the same name, so each one
is dropped first and the upgrade can simply be run again.

Revision ID: b7d2f4a9c6e1
Revises: f3b6d9c1a7e4
Create Date: 2026-12-22 23:00:00

"""

from alembic import op

# revision identifiers, used by Alembic.
revision = "b7d2f4a9c6e1"
down_revision = "f3b6d9c1a7e4"
branch_labels = None
depends_on = None

# matching index=True on the model columns
TABLES = ("transaction", "payment")


def _drop(concurrently: str) -> None:
    for table in TABLES:
        op.execute(f"DROP INDEX {concurrently} IF EXISTS ix_{table}_order_id")


def _create(concurrently: str) -> None:
    for table in TABLES:
        op.execute(
            f'CREATE INDEX {concurrently} ix_{table}_order_id ON "{table}" (order_id)'
        )


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        # CONCURRENTLY cannot run inside a transaction
        with op.get_context().autocommit_block():
            _drop("CONCURRENTLY")
            _create("CONCURRENTLY")
    else:
        _drop("")
        _create("")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            _drop("CONCURRENTLY")
    else:
        _drop("")
