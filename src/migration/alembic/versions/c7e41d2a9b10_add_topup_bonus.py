"""Add top-up bonus fields, flow_state and bonus_audit_log

Revision ID: c7e41d2a9b10
Revises: b89acf39a86a
Create Date: 2026-12-09 00:00:00

"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "c7e41d2a9b10"
down_revision = "b89acf39a86a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("payment") as batch:
        batch.add_column(sa.Column("source", sa.String(length=16), nullable=False, server_default="ADMIN"))
        batch.add_column(sa.Column("submitted_amount", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("receipt_file_id", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("receipt_fingerprint", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("bonus_amount", sa.BigInteger(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("bonus_threshold_applied", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("bonus_percent_applied", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("reviewed_by_admin_id", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("reviewed_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("reject_reason", sa.String(length=300), nullable=True))
    op.create_index("ix_payment_receipt_fingerprint", "payment", ["receipt_fingerprint"])

    with op.batch_alter_table("payment_account") as batch:
        batch.add_column(sa.Column("bonus_threshold", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("bonus_percent", sa.Integer(), nullable=True))

    op.create_table(
        "flow_state",
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("role", sa.String(length=8), nullable=False),
        sa.Column("step", sa.String(length=32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("chat_id", "role"),
    )

    op.create_table(
        "bonus_audit_log",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("admin_id", sa.BigInteger(), nullable=False),
        sa.Column("entity", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("old_value", sa.JSON(), nullable=True),
        sa.Column("new_value", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bonus_audit_log_id", "bonus_audit_log", ["id"])
    op.create_index("ix_bonus_audit_log_entity", "bonus_audit_log", ["entity", "entity_id"])

    # Refuse to build the transaction index over duplicate ledger rows.
    bind = op.get_bind()
    dupes = bind.execute(sa.text(
        'SELECT payment_id, type, COUNT(*) FROM "transaction" '
        "WHERE payment_id IS NOT NULL GROUP BY payment_id, type HAVING COUNT(*) > 1"
    )).fetchall()
    if dupes:
        raise RuntimeError(f"duplicate ledger rows block ux_transaction_payment_type: {dupes}")

    op.create_index(
        "ux_payment_one_open_bot_topup", "payment", ["user_id"], unique=True,
        sqlite_where=sa.text("status = 'pending' AND source = 'BOT_TOPUP'"),
        postgresql_where=sa.text("status = 'pending' AND source = 'BOT_TOPUP'"),
    )
    op.create_index(
        "ux_transaction_payment_type", "transaction", ["payment_id", "type"], unique=True,
        sqlite_where=sa.text("payment_id IS NOT NULL"),
        postgresql_where=sa.text("payment_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ux_transaction_payment_type", table_name="transaction")
    op.drop_index("ux_payment_one_open_bot_topup", table_name="payment")
    op.drop_index("ix_bonus_audit_log_entity", table_name="bonus_audit_log")
    op.drop_index("ix_bonus_audit_log_id", table_name="bonus_audit_log")
    op.drop_table("bonus_audit_log")
    op.drop_table("flow_state")

    with op.batch_alter_table("payment_account") as batch:
        batch.drop_column("bonus_percent")
        batch.drop_column("bonus_threshold")

    op.drop_index("ix_payment_receipt_fingerprint", table_name="payment")
    with op.batch_alter_table("payment") as batch:
        for col in [
            "reject_reason", "reviewed_at", "reviewed_by_admin_id", "bonus_percent_applied",
            "bonus_threshold_applied", "bonus_amount", "receipt_fingerprint",
            "receipt_file_id", "submitted_amount", "source",
        ]:
            batch.drop_column(col)
