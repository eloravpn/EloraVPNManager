"""join the admin accounts and the activity log migrations

Both were added after b7d2f4a9c6e1, and `alembic upgrade head` needs one head.

Revision ID: e9b4c2d7a1f6
Revises: 65e9366c89f7, c4a8e1f7d3b9
Create Date: 2026-12-25 00:00:00

"""

# revision identifiers, used by Alembic.
revision = "e9b4c2d7a1f6"
down_revision = ("65e9366c89f7", "c4a8e1f7d3b9")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
