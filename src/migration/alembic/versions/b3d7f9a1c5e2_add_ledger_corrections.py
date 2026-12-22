"""corrections in the ledger instead of deleted rows

Revision ID: b3d7f9a1c5e2
Revises: c6f1d8a3e5b2
Create Date: 2026-12-22 00:00:00

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "b3d7f9a1c5e2"
down_revision = "c6f1d8a3e5b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # SQLite stores the type as plain text and needs nothing
    if op.get_bind().dialect.name == "postgresql":
        # a new enum value cannot be used in the transaction that adds it
        with op.get_context().autocommit_block():
            op.execute(
                "ALTER TYPE transactiontype ADD VALUE IF NOT EXISTS 'adjustment'"
            )

    with op.batch_alter_table("transaction") as batch:
        batch.add_column(sa.Column("created_by", sa.String(128), nullable=True))
        batch.add_column(sa.Column("reason", sa.String(300), nullable=True))
        batch.add_column(
            sa.Column("reverses_transaction_id", sa.Integer(), nullable=True)
        )
        batch.add_column(sa.Column("request_id", sa.String(64), nullable=True))
        batch.create_foreign_key(
            "fk_transaction_reverses_transaction_id",
            "transaction",
            ["reverses_transaction_id"],
            ["id"],
        )
        batch.create_unique_constraint(
            "uq_transaction_reverses_transaction_id", ["reverses_transaction_id"]
        )
        batch.create_unique_constraint("uq_transaction_request_id", ["request_id"])

    with op.batch_alter_table("order") as batch:
        batch.add_column(sa.Column("delivery_started_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("canceled_by", sa.String(128), nullable=True))
        batch.add_column(sa.Column("cancel_reason", sa.String(300), nullable=True))


def downgrade() -> None:
    # An older version cannot read adjustment rows, and dropping them would change
    # what customers own without a trace: refuse instead of losing money records.
    used = (
        op.get_bind()
        .execute(
            sa.text("SELECT COUNT(*) FROM \"transaction\" WHERE type = 'adjustment'")
        )
        .scalar()
    )
    if used:
        raise RuntimeError(f"{used} adjustment rows exist, cannot downgrade")

    with op.batch_alter_table("order") as batch:
        batch.drop_column("cancel_reason")
        batch.drop_column("canceled_by")
        batch.drop_column("delivery_started_at")

    with op.batch_alter_table("transaction") as batch:
        batch.drop_constraint("uq_transaction_request_id", type_="unique")
        batch.drop_constraint("uq_transaction_reverses_transaction_id", type_="unique")
        batch.drop_constraint(
            "fk_transaction_reverses_transaction_id", type_="foreignkey"
        )
        for column in ("request_id", "reverses_transaction_id", "reason", "created_by"):
            batch.drop_column(column)
    # PostgreSQL cannot remove an enum value; an unused one does no harm
