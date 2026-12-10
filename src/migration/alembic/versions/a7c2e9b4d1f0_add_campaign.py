"""add campaign table and notification.campaign_id

Revision ID: a7c2e9b4d1f0
Revises: d3a8f61c2e47
Create Date: 2026-12-10 00:00:00

"""

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = "a7c2e9b4d1f0"
down_revision = "d3a8f61c2e47"
branch_labels = None
depends_on = None

SEGMENT_VALUES = (
    "all",
    "active",
    "has_balance",
    "expired_recently",
    "expiring_soon",
    "never_bought",
    "lapsed_buyers",
)
STATUS_VALUES = ("sending", "completed", "canceled")


def upgrade() -> None:
    op.create_table(
        "campaign",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column(
            "segment", sa.Enum(*SEGMENT_VALUES, name="campaignsegment"), nullable=False
        ),
        sa.Column("segment_days", sa.Integer(), nullable=True),
        sa.Column("message", sa.String(length=4096), nullable=False),
        sa.Column("keyboard", sa.JSON(), nullable=True),
        sa.Column("photo_url", sa.String(length=400), nullable=True),
        sa.Column(
            "status",
            sa.Enum(*STATUS_VALUES, name="campaignstatus"),
            nullable=False,
        ),
        sa.Column("total_recipients", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("modified_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_campaign_id"), "campaign", ["id"], unique=False)

    # batch mode so the foreign key also works on SQLite
    with op.batch_alter_table("notification") as batch:
        batch.add_column(sa.Column("campaign_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_notification_campaign_id", "campaign", ["campaign_id"], ["id"]
        )
    op.create_index(
        op.f("ix_notification_campaign_id"),
        "notification",
        ["campaign_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_notification_campaign_id"), table_name="notification")
    with op.batch_alter_table("notification") as batch:
        batch.drop_constraint("fk_notification_campaign_id", type_="foreignkey")
        batch.drop_column("campaign_id")

    op.drop_index(op.f("ix_campaign_id"), table_name="campaign")
    op.drop_table("campaign")
    # drop_table does not remove the enum types on PostgreSQL
    bind = op.get_bind()
    sa.Enum(name="campaignsegment").drop(bind, checkfirst=True)
    sa.Enum(name="campaignstatus").drop(bind, checkfirst=True)
