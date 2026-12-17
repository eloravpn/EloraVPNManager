"""one paid order (reserve) per account

Revision ID: f1a4b7c9d2e3
Revises: e7a3c9b1d4f6
Create Date: 2026-12-17 00:00:00

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "f1a4b7c9d2e3"
down_revision = "e7a3c9b1d4f6"
branch_labels = None
depends_on = None

WHERE = sa.text("status = 'paid' AND account_id IS NOT NULL")


def upgrade():
    # Never guess which paid order to drop: they are money the customer paid.
    duplicates = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT account_id FROM \"order\" WHERE status = 'paid' "
                "AND account_id IS NOT NULL GROUP BY account_id HAVING COUNT(*) > 1"
            )
        )
        .fetchall()
    )
    if duplicates:
        ids = ", ".join(str(row[0]) for row in duplicates)
        raise RuntimeError(
            f"Accounts with more than one paid order: {ids}. Complete or cancel "
            "the extra orders, then run the migration again."
        )

    op.create_index(
        "uq_order_account_paid",
        "order",
        ["account_id"],
        unique=True,
        postgresql_where=WHERE,
        sqlite_where=WHERE,
    )


def downgrade():
    op.drop_index("uq_order_account_paid", table_name="order")
