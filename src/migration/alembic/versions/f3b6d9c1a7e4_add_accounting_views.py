"""who verified a payment, and the bank account on every payment transaction

Revision ID: f3b6d9c1a7e4
Revises: d4e8a2c6f0b3
Create Date: 2026-12-22 18:00:00

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "f3b6d9c1a7e4"
down_revision = "d4e8a2c6f0b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payment", sa.Column("verified_by", sa.String(128), nullable=True))
    op.add_column("payment", sa.Column("verified_at", sa.DateTime(), nullable=True))
    # payments entered in the panel did not copy their bank account to the ledger
    op.execute(
        'UPDATE "transaction" SET payment_account_id = ('
        "SELECT payment.payment_account_id FROM payment "
        'WHERE payment.id = "transaction".payment_id) '
        "WHERE payment_id IS NOT NULL AND payment_account_id IS NULL"
    )


def downgrade() -> None:
    # the filled bank accounts are right and stay
    with op.batch_alter_table("payment") as batch:
        batch.drop_column("verified_at")
        batch.drop_column("verified_by")
