"""add discount offers, codes, uses, saved codes and campaign.discount_offer_id

Revision ID: c5e8a1f3b7d2
Revises: 9d41c7a2e5b8
Create Date: 2026-12-15 00:00:00

"""

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = "c5e8a1f3b7d2"
down_revision = "9d41c7a2e5b8"
branch_labels = None
depends_on = None

KIND_VALUES = ("shared", "personal")
TYPE_VALUES = ("percent", "fixed")


def upgrade() -> None:
    op.create_table(
        "discount_offer",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("kind", sa.Enum(*KIND_VALUES, name="offerkind"), nullable=False),
        sa.Column(
            "discount_type", sa.Enum(*TYPE_VALUES, name="discounttype"), nullable=False
        ),
        sa.Column("discount_value", sa.BigInteger(), nullable=False),
        sa.Column("max_discount", sa.BigInteger(), nullable=True),
        sa.Column("starts_at", sa.DateTime(), nullable=True),
        sa.Column("ends_at", sa.DateTime(), nullable=True),
        sa.Column("all_services", sa.Boolean(), nullable=False),
        sa.Column("min_order_amount", sa.BigInteger(), nullable=True),
        sa.Column("max_order_amount", sa.BigInteger(), nullable=True),
        sa.Column("min_total_spent", sa.BigInteger(), nullable=True),
        sa.Column("max_total_spent", sa.BigInteger(), nullable=True),
        sa.Column("min_purchases", sa.Integer(), nullable=True),
        sa.Column("max_purchases", sa.Integer(), nullable=True),
        sa.Column("min_balance", sa.BigInteger(), nullable=True),
        sa.Column("max_balance", sa.BigInteger(), nullable=True),
        sa.Column("min_member_days", sa.Integer(), nullable=True),
        sa.Column("max_member_days", sa.Integer(), nullable=True),
        sa.Column("channel", sa.String(length=64), nullable=True),
        sa.Column(
            "stacks_with_service_discount",
            sa.Boolean(),
            server_default="true",
            nullable=False,
        ),
        sa.Column("max_uses", sa.Integer(), nullable=True),
        sa.Column(
            "max_uses_per_user", sa.Integer(), server_default="1", nullable=False
        ),
        sa.Column("valid_days", sa.Integer(), nullable=True),
        sa.Column("used_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("modified_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_discount_offer_id"), "discount_offer", ["id"])

    op.create_table(
        "discount_offer_service",
        sa.Column("offer_id", sa.Integer(), nullable=False),
        sa.Column("service_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["offer_id"], ["discount_offer.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["service_id"], ["service.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("offer_id", "service_id"),
    )
    op.create_index(
        op.f("ix_discount_offer_service_service_id"),
        "discount_offer_service",
        ["service_id"],
    )

    op.create_table(
        "discount_code",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("offer_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("campaign_id", sa.Integer(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["offer_id"], ["discount_offer.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaign.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_discount_code_code"),
    )
    op.create_index(op.f("ix_discount_code_id"), "discount_code", ["id"])
    op.create_index(op.f("ix_discount_code_offer_id"), "discount_code", ["offer_id"])
    op.create_index(op.f("ix_discount_code_user_id"), "discount_code", ["user_id"])
    op.create_index(
        op.f("ix_discount_code_campaign_id"), "discount_code", ["campaign_id"]
    )

    op.create_table(
        "discount_use",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("offer_id", sa.Integer(), nullable=False),
        sa.Column("code_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("gross", sa.BigInteger(), nullable=False),
        sa.Column("service_discount", sa.BigInteger(), nullable=False),
        sa.Column("code_discount", sa.BigInteger(), nullable=False),
        sa.Column("paid", sa.BigInteger(), nullable=False),
        sa.Column("first_purchase", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["offer_id"], ["discount_offer.id"]),
        sa.ForeignKeyConstraint(["code_id"], ["discount_code.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["order_id"], ["order.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_id", name="uq_discount_use_order_id"),
    )
    op.create_index(op.f("ix_discount_use_id"), "discount_use", ["id"])
    op.create_index(op.f("ix_discount_use_offer_id"), "discount_use", ["offer_id"])
    op.create_index(op.f("ix_discount_use_code_id"), "discount_use", ["code_id"])
    op.create_index(op.f("ix_discount_use_user_id"), "discount_use", ["user_id"])

    op.create_table(
        "discount_saved_code",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("code_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["code_id"], ["discount_code.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_index(
        op.f("ix_discount_saved_code_code_id"), "discount_saved_code", ["code_id"]
    )

    # batch mode so the foreign key also works on SQLite
    with op.batch_alter_table("campaign") as batch:
        batch.add_column(sa.Column("discount_offer_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_campaign_discount_offer_id",
            "discount_offer",
            ["discount_offer_id"],
            ["id"],
        )
    op.create_index(
        op.f("ix_campaign_discount_offer_id"), "campaign", ["discount_offer_id"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_campaign_discount_offer_id"), table_name="campaign")
    with op.batch_alter_table("campaign") as batch:
        batch.drop_constraint("fk_campaign_discount_offer_id", type_="foreignkey")
        batch.drop_column("discount_offer_id")

    op.drop_table("discount_saved_code")
    op.drop_table("discount_use")
    op.drop_table("discount_code")
    op.drop_table("discount_offer_service")
    op.drop_table("discount_offer")
    # drop_table does not remove the enum types on PostgreSQL
    bind = op.get_bind()
    sa.Enum(name="offerkind").drop(bind, checkfirst=True)
    sa.Enum(name="discounttype").drop(bind, checkfirst=True)
