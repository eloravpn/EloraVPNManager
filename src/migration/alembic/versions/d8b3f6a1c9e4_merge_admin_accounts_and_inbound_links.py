"""join the admin accounts and the inbound links migrations

Both were added after b7d2f4a9c6e1, and `alembic upgrade head` needs one head.

Revision ID: d8b3f6a1c9e4
Revises: 65e9366c89f7, a4c8e1f7b2d5
Create Date: 2026-12-25 18:00:00

"""

# revision identifiers, used by Alembic.
revision = "d8b3f6a1c9e4"
down_revision = ("65e9366c89f7", "a4c8e1f7b2d5")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
