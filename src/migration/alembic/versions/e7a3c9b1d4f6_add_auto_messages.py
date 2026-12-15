"""add automatic messages: settings and send log

Revision ID: e7a3c9b1d4f6
Revises: c5e8a1f3b7d2
Create Date: 2026-12-15 00:00:00

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = "e7a3c9b1d4f6"
down_revision = "c5e8a1f3b7d2"
branch_labels = None
depends_on = None

KINDS = ("renew_early", "test_to_paid", "win_back")


def _kind_type():
    # one enum type shared by both tables: never created by create_table itself
    return postgresql.ENUM(*KINDS, name="automessagekind", create_type=False)


# own literal copy of the defaults (src/auto_message/schemas.py): a migration
# must not change when the application code does
RENEW_EARLY_MESSAGE = """سلام {first_name}
کمتر از {days_left} روز تا پایان سرویس {service_name} شما باقی مانده است.
اگر همین حالا تمدید کنید، با کد زیر تخفیف می‌گیرید:
<code>{discount_code}</code>
بسته جدید بعد از پایان سرویس فعلی شروع می‌شود و هیچ روزی از دست نمی‌رود."""

TEST_TO_PAID_MESSAGE = """سلام {first_name}
امیدواریم از سرویس رایگان راضی بوده باشید.
برای اولین خریدتان این کد تخفیف را هدیه بگیرید:
<code>{discount_code}</code>"""

WIN_BACK_MESSAGE = """سلام {first_name}
مدتی است که سرویس فعالی ندارید و جای شما خالی است.
این کد تخفیف فقط برای شماست:
<code>{discount_code}</code>"""

ROWS = [
    ("renew_early", 3, None, 100, RENEW_EARLY_MESSAGE),
    ("test_to_paid", 1, None, 100, TEST_TO_PAID_MESSAGE),
    ("win_back", 30, 90, 100, WIN_BACK_MESSAGE),
]


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*KINDS, name="automessagekind").create(bind, checkfirst=True)

    settings = op.create_table(
        "auto_message",
        sa.Column("kind", _kind_type(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("offer_id", sa.Integer(), nullable=True),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column("repeat_days", sa.Integer(), nullable=True),
        sa.Column("daily_limit", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(length=4096), nullable=False),
        sa.Column("modified_by", sa.String(length=128), nullable=True),
        sa.Column("modified_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["offer_id"], ["discount_offer.id"]),
        sa.PrimaryKeyConstraint("kind"),
    )
    op.bulk_insert(
        settings,
        [
            dict(
                kind=kind,
                enabled=False,
                days=days,
                repeat_days=repeat_days,
                daily_limit=limit,
                message=message,
            )
            for kind, days, repeat_days, limit, message in ROWS
        ],
    )

    op.create_table(
        "auto_message_send",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", _kind_type(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("occasion", sa.String(length=64), nullable=False),
        sa.Column("code_id", sa.Integer(), nullable=False),
        sa.Column("notification_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["code_id"], ["discount_code.id"]),
        sa.ForeignKeyConstraint(
            ["notification_id"], ["notification.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("kind", "user_id", "occasion", name="uq_auto_message_send"),
    )
    op.create_index(op.f("ix_auto_message_send_id"), "auto_message_send", ["id"])
    op.create_index(
        "ix_auto_message_send_kind_created_at",
        "auto_message_send",
        ["kind", "created_at"],
    )
    op.create_index(
        op.f("ix_auto_message_send_code_id"), "auto_message_send", ["code_id"]
    )
    op.create_index(
        op.f("ix_auto_message_send_notification_id"),
        "auto_message_send",
        ["notification_id"],
    )


def downgrade() -> None:
    op.drop_table("auto_message_send")
    op.drop_table("auto_message")
    # drop_table does not remove the enum type on PostgreSQL
    postgresql.ENUM(name="automessagekind").drop(op.get_bind(), checkfirst=True)
