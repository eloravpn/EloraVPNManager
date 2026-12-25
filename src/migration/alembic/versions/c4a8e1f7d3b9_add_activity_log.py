"""Add the activity log

One new table, so nothing that is in use is locked.

Revision ID: c4a8e1f7d3b9
Revises: b7d2f4a9c6e1
Create Date: 2026-12-25 12:00:00

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "c4a8e1f7d3b9"
down_revision = "b7d2f4a9c6e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "activity_log",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            primary_key=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("actor_type", sa.String(16), nullable=False),
        sa.Column("actor_name", sa.String(256), nullable=True),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("user_name", sa.String(256), nullable=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=True),
        sa.Column("order_id", sa.BigInteger(), nullable=True),
        sa.Column("payment_id", sa.BigInteger(), nullable=True),
        sa.Column("account_id", sa.BigInteger(), nullable=True),
        sa.Column("amount", sa.BigInteger(), nullable=True),
        sa.Column("result", sa.String(8), nullable=False),
        sa.Column("summary", sa.String(500), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("search_text", sa.Text(), nullable=False),
    )
    op.create_index(
        "ix_activity_log_created_at_id", "activity_log", ["created_at", "id"]
    )
    op.create_index(
        "ix_activity_log_kind_created_at_id",
        "activity_log",
        ["kind", "created_at", "id"],
    )
    op.create_index(
        "ix_activity_log_action_created_at", "activity_log", ["action", "created_at"]
    )
    op.create_index(
        "ix_activity_log_user_id_created_at", "activity_log", ["user_id", "created_at"]
    )
    for name in ("order_id", "payment_id", "account_id"):
        op.create_index(
            f"ix_activity_log_{name}",
            "activity_log",
            [name],
            postgresql_where=sa.text(f"{name} IS NOT NULL"),
        )
    if op.get_bind().dialect.name == "postgresql":
        # src/activity/service.py searches with this same expression
        op.execute(
            "CREATE INDEX ix_activity_log_search ON activity_log "
            "USING gin (to_tsvector('simple'::regconfig, search_text))"
        )


def downgrade() -> None:
    op.drop_table("activity_log")
