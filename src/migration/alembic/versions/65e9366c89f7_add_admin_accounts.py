"""Admin accounts, one-time link codes and the record of what admins did

The first owner is created from SUDO_USERNAME and SUDO_PASSWORD when the app
starts, not here. `payment` and `bonus_audit_log` also get the admin's username.

Revision ID: 65e9366c89f7
Revises: b7d2f4a9c6e1
Create Date: 2026-12-25 01:49:59.531434

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "65e9366c89f7"
down_revision = "b7d2f4a9c6e1"
branch_labels = None
depends_on = None


def _flag(name: str, on: bool) -> sa.Column:
    default = sa.true() if on else sa.false()
    return sa.Column(name, sa.Boolean(), nullable=False, server_default=default)


def _text(name: str, length: int, default: str) -> sa.Column:
    return sa.Column(name, sa.String(length), nullable=False, server_default=default)


def upgrade() -> None:
    op.create_table(
        "admin",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(128), nullable=False),
        sa.Column("hashed_password", sa.String(128), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        _flag("enable", True),
        _flag("must_change_password", False),
        sa.Column(
            "session_version", sa.Integer(), nullable=False, server_default=sa.text("1")
        ),
        sa.Column("full_name", sa.String(128), nullable=True),
        sa.Column("email_address", sa.String(254), nullable=True),
        sa.Column("phone_number", sa.String(32), nullable=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=True),
        sa.Column("telegram_username", sa.String(64), nullable=True),
        _text("time_zone", 64, "Asia/Tehran"),
        _text("date_format", 16, "jalali"),
        _text("language", 8, "fa"),
        _text("start_page", 32, "dashboard"),
        sa.Column(
            "rows_per_page", sa.Integer(), nullable=False, server_default=sa.text("10")
        ),
        _flag("alert_receipts", True),
        _flag("alert_messages", True),
        _flag("alert_system", True),
        sa.Column("last_login_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "modified_at", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("role IN ('owner', 'admin')", name="ck_admin_role"),
        sa.CheckConstraint("telegram_id > 0", name="ck_admin_telegram_id"),
        sa.CheckConstraint(
            "date_format IN ('gregorian', 'jalali')", name="ck_admin_date_format"
        ),
        sa.CheckConstraint("language IN ('en', 'fa')", name="ck_admin_language"),
    )
    op.create_index(
        "ux_admin_username_lower", "admin", [sa.text("lower(username)")], unique=True
    )
    op.create_index(
        "ux_admin_email_lower", "admin", [sa.text("lower(email_address)")], unique=True
    )
    op.create_index("ux_admin_telegram_id", "admin", ["telegram_id"], unique=True)

    op.create_table(
        "admin_link_code",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("admin_id", sa.Integer(), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["admin_id"], ["admin.id"]),
        sa.UniqueConstraint("code_hash"),
    )
    op.create_index("ix_admin_link_code_admin_id", "admin_link_code", ["admin_id"])

    op.create_table(
        "admin_audit_log",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("target_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["actor_id"], ["admin.id"]),
        sa.ForeignKeyConstraint(["target_id"], ["admin.id"]),
    )
    op.create_index(
        "ix_admin_audit_log_actor",
        "admin_audit_log",
        ["actor_id", "action", "created_at"],
    )
    op.create_index("ix_admin_audit_log_created_at", "admin_audit_log", ["created_at"])

    op.add_column("payment", sa.Column("reviewed_by", sa.String(128), nullable=True))
    op.add_column(
        "bonus_audit_log", sa.Column("admin_username", sa.String(128), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("bonus_audit_log", "admin_username")
    op.drop_column("payment", "reviewed_by")
    op.drop_table("admin_audit_log")
    op.drop_table("admin_link_code")
    op.drop_table("admin")
