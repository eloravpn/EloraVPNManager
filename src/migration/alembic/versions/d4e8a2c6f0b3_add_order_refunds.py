"""refunds of completed orders and returned discount codes

Revision ID: d4e8a2c6f0b3
Revises: b3d7f9a1c5e2
Create Date: 2026-12-22 12:00:00

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "d4e8a2c6f0b3"
down_revision = "b3d7f9a1c5e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "order",
        sa.Column(
            "refunded_amount", sa.BigInteger(), nullable=False, server_default="0"
        ),
    )
    op.add_column(
        "discount_use", sa.Column("returned_at", sa.DateTime(), nullable=True)
    )


def downgrade() -> None:
    # the refunds themselves are rows of "transaction" and stay
    with op.batch_alter_table("discount_use") as batch:
        batch.drop_column("returned_at")
    with op.batch_alter_table("order") as batch:
        batch.drop_column("refunded_amount")
