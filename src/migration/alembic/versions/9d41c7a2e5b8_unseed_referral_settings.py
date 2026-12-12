"""remove the untouched referral settings seeded by 3bb3af4670ca

The seeds were fixed numbers that would override a server's .env values.
Without them load_settings falls back to .env until an admin saves in the panel.

Revision ID: 9d41c7a2e5b8
Revises: 3bb3af4670ca
Create Date: 2026-12-12 00:00:01

"""

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = "9d41c7a2e5b8"
down_revision = "3bb3af4670ca"
branch_labels = None
depends_on = None

SEEDED = [
    (
        "REFERRAL_LEVELS",
        '[{"from_count": 0, "points": 5}, {"from_count": 31, "points": 15}, {"from_count": 81, "points": 25}]',
    ),
    ("REFERRAL_FRIEND_BONUS", "5"),
    ("REFERRAL_ORDER_SCORE_PERCENT", "5"),
    ("REFERRAL_MONTHLY_CAP", "50"),
    (
        "INVITE_MESSAGE_TEMPLATE",
        "سلام {first_name}\nدوستت رو به Elora VPN دعوت کن. با لینک زیر وارد ربات شو؛ با اولین خریدت هدیه می\u200cگیری و دوستت هم پاداش می\u200cگیره.\n{invite_link}",
    ),
    (
        "INVITE_SHARE_TEXT",
        "بیا با هم از Elora VPN استفاده کنیم! از این لینک وارد شو",
    ),
    ("INVITE_BUTTON_LABEL", "اشتراک\u200cگذاری با دوستان"),
]


def upgrade() -> None:
    cfg = sa.table(
        "config_settings",
        sa.column("key", sa.String),
        sa.column("value", sa.String),
    )
    # only values still equal to the seed: anything an admin changed is kept
    for key, value in SEEDED:
        op.execute(sa.delete(cfg).where(cfg.c.key == key, cfg.c.value == value))


def downgrade() -> None:
    # nothing to restore: a missing key already means "use the default"
    pass
