"""add referral ledger table, seed referral settings, backfill legacy referrals

Revision ID: 3bb3af4670ca
Revises: a7c2e9b4d1f0
Create Date: 2026-12-12 00:00:00

"""

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = "3bb3af4670ca"
down_revision = "a7c2e9b4d1f0"
branch_labels = None
depends_on = None

# Seed values are frozen copies of the defaults at the time of this revision.
# Each key is inserted only when absent, so a value edited in the panel survives.
SETTING_SEEDS = [
    (
        "REFERRAL_LEVELS",
        '[{"from_count": 0, "points": 5}, {"from_count": 31, "points": 15}, {"from_count": 81, "points": 25}]',
        "list",
    ),
    ("REFERRAL_FRIEND_BONUS", "5", "int"),
    ("REFERRAL_ORDER_SCORE_PERCENT", "5", "int"),
    ("REFERRAL_MONTHLY_CAP", "50", "int"),
    (
        "INVITE_MESSAGE_TEMPLATE",
        "سلام {first_name}\nدوستت رو به Elora VPN دعوت کن. با لینک زیر وارد ربات شو؛ با اولین خریدت هدیه می\u200cگیری و دوستت هم پاداش می\u200cگیره.\n{invite_link}",
        "str",
    ),
    (
        "INVITE_SHARE_TEXT",
        "بیا با هم از Elora VPN استفاده کنیم! از این لینک وارد شو",
        "str",
    ),
    ("INVITE_BUTTON_LABEL", "اشتراک\u200cگذاری با دوستان", "str"),
]


def upgrade() -> None:
    op.create_table(
        "referral",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("inviter_id", sa.Integer(), nullable=False),
        sa.Column("friend_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("rewarded_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["inviter_id"], ["user.id"]),
        sa.ForeignKeyConstraint(["friend_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_referral_id"), "referral", ["id"], unique=False)
    op.create_index(
        op.f("ix_referral_inviter_id"), "referral", ["inviter_id"], unique=False
    )
    op.create_index(
        op.f("ix_referral_friend_id"), "referral", ["friend_id"], unique=True
    )

    # Insert-from-select keeps this valid SQL in offline (--sql) mode and on both dialects.
    cfg = sa.table(
        "config_settings",
        sa.column("key", sa.String),
        sa.column("value", sa.String),
        sa.column("value_type", sa.String),
        sa.column("updated_at", sa.DateTime),
    )
    for key, value, value_type in SETTING_SEEDS:
        op.execute(
            sa.insert(cfg).from_select(
                ["key", "value", "value_type", "updated_at"],
                sa.select(
                    sa.literal(key),
                    sa.literal(value),
                    sa.literal(value_type),
                    sa.func.now(),
                ).where(~sa.exists().where(cfg.c.key == key)),
            )
        )

    # One row per existing referred user. Rewarded means a legacy ReferralCampaign
    # score already exists for the friend; the rest are legacy and never paid.
    user = sa.table(
        "user",
        sa.column("id", sa.Integer),
        sa.column("referral_user_id", sa.Integer),
        sa.column("created_at", sa.DateTime),
    )
    inviter = user.alias("inviter")
    club_score = sa.table(
        "club_score",
        sa.column("unique_id", sa.String),
        sa.column("campaign_key", sa.String),
    )
    legacy_paid = sa.exists().where(
        club_score.c.campaign_key == "ReferralCampaign",
        club_score.c.unique_id == sa.cast(user.c.id, sa.String),
    )
    referral = sa.table(
        "referral",
        sa.column("inviter_id", sa.Integer),
        sa.column("friend_id", sa.Integer),
        sa.column("status", sa.String),
        sa.column("created_at", sa.DateTime),
    )
    backfill = sa.select(
        user.c.referral_user_id,
        user.c.id,
        sa.case((legacy_paid, "rewarded"), else_="legacy"),
        user.c.created_at,
    ).where(
        user.c.referral_user_id > 0,
        user.c.referral_user_id != user.c.id,
        sa.exists().where(inviter.c.id == user.c.referral_user_id),
    )
    op.execute(
        sa.insert(referral).from_select(
            ["inviter_id", "friend_id", "status", "created_at"], backfill
        )
    )


def downgrade() -> None:
    # Settings rows are left in place: they are user-editable configuration.
    op.drop_index(op.f("ix_referral_friend_id"), table_name="referral")
    op.drop_index(op.f("ix_referral_inviter_id"), table_name="referral")
    op.drop_index(op.f("ix_referral_id"), table_name="referral")
    op.drop_table("referral")
