"""join the activity log and the inbound links migrations

Both were added after b7d2f4a9c6e1, and `alembic upgrade head` needs one head.

Revision ID: b6d1e8c3a7f2
Revises: e9b4c2d7a1f6, d8b3f6a1c9e4
Create Date: 2026-12-26 12:00:00

"""

# revision identifiers, used by Alembic.
revision = "b6d1e8c3a7f2"
down_revision = ("e9b4c2d7a1f6", "d8b3f6a1c9e4")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
