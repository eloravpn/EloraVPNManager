"""add the columns of the new host form

Revision ID: c4f7a1d9b2e6
Revises: b6d1e8c3a7f2
Create Date: 2026-12-26 12:00:00.000000

"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "c4f7a1d9b2e6"
down_revision = "b6d1e8c3a7f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("host", sa.Column("link_address", sa.String(128), nullable=True))
    op.add_column("inbound", sa.Column("accounts_off", sa.String(16), nullable=True))
    op.add_column("inbound", sa.Column("flow_pending", sa.Boolean(), nullable=True))
    # an ip stands in for a domain already; the domain is unique
    op.execute(
        "UPDATE host SET domain = ip "
        "WHERE (domain IS NULL OR domain = '') AND ip <> '' "
        "AND NOT EXISTS (SELECT 1 FROM host AS other WHERE other.domain = host.ip)"
    )


def downgrade() -> None:
    op.drop_column("inbound", "flow_pending")
    op.drop_column("inbound", "accounts_off")
    op.drop_column("host", "link_address")
