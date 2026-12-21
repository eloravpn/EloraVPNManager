"""account.disabled_by_ban

Revision ID: a2c5e8b1d4f7
Revises: f1a4b7c9d2e3
Create Date: 2026-12-20 00:00:00

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "a2c5e8b1d4f7"
down_revision = "f1a4b7c9d2e3"
branch_labels = None
depends_on = None


def upgrade():
    # a constant default: PostgreSQL adds the column without rewriting the table
    op.add_column(
        "account",
        sa.Column(
            "disabled_by_ban",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade():
    op.drop_column("account", "disabled_by_ban")
