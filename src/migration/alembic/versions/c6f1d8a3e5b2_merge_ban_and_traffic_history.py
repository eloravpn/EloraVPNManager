"""join the ban mark and the traffic history migrations

Both were added after f1a4b7c9d2e3, and `alembic upgrade head` needs one head.

Revision ID: c6f1d8a3e5b2
Revises: a2c5e8b1d4f7, a4d9e2c6b8f1
Create Date: 2026-12-21 00:00:00

"""

# revision identifiers, used by Alembic.
revision = "c6f1d8a3e5b2"
down_revision = ("a2c5e8b1d4f7", "a4d9e2c6b8f1")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
