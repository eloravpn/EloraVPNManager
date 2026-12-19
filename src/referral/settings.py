import re
from typing import List, Literal
from urllib.parse import quote

from pydantic import BaseModel, Field, ValidationError, validator
from sqlalchemy.orm import Session

from src.campaign.schemas import MAX_URL_LENGTH, CampaignContent
from src.config_setting import service as config_setting_service
from src.config_setting.utils import get_config

SETTING_KEYS = {
    "levels": "REFERRAL_LEVELS",
    "friend_bonus": "REFERRAL_FRIEND_BONUS",
    "friend_pay_on": "REFERRAL_FRIEND_PAY_ON",
    "order_percent": "REFERRAL_ORDER_SCORE_PERCENT",
    "monthly_cap": "REFERRAL_MONTHLY_CAP",
    "invite_message": "INVITE_MESSAGE_TEMPLATE",
    "share_text": "INVITE_SHARE_TEXT",
    "button_label": "INVITE_BUTTON_LABEL",
}

DEFAULT_INVITE_MESSAGE = (
    "سلام {first_name}\n"
    "دوستانتان را با لینک زیر به Elora VPN دعوت کنید و هدیه بگیرید. "
    "مقدار و شرایط هدیه را در «👤 پروفایل من» ببینید.\n"
    "{invite_link}"
)
DEFAULT_SHARE_TEXT = "بیا با هم از Elora VPN استفاده کنیم! از این لینک وارد شو"
DEFAULT_BUTTON_LABEL = "اشتراک‌گذاری با دوستان"


# the longest invite link: a 32 character bot name and a 19 digit user id
LONGEST_INVITE_LINK = f"https://t.me/{'x' * 32}?start={'9' * 19}"


def share_url(link: str, share_text: str) -> str:
    # Telegram always puts `url` before `text`, so to place the link anywhere
    # else the whole message has to travel as `url`
    if "{invite_link}" in share_text:
        message = share_text.replace("{invite_link}", link)
        return f"https://t.me/share/url?url={quote(message, safe='')}"
    return (
        "https://t.me/share/url"
        f"?url={quote(link, safe='')}&text={quote(share_text, safe='')}"
    )


# sanity cap only; .env values were uncapped before and can be large when CLUB_SCORE_PRICE is small
MAX_POINTS = 1_000_000


# "join": the friend is in the channel; "purchase": their first paid order completed
PayOn = Literal["join", "purchase"]


class ReferralLevel(BaseModel):
    from_count: int = Field(..., ge=0)
    points: int = Field(..., ge=0, le=MAX_POINTS)
    pay_on: PayOn = "purchase"


class ReferralSettings(BaseModel):
    levels: List[ReferralLevel] = Field(..., min_items=1)
    friend_bonus: int = Field(..., ge=0, le=MAX_POINTS)
    friend_pay_on: PayOn = "purchase"
    order_percent: int = Field(..., ge=0, le=100)
    monthly_cap: int = Field(..., ge=0, le=100000)
    invite_message: str = Field(..., min_length=1)
    share_text: str = Field(..., min_length=1)
    button_label: str = Field(..., min_length=1, max_length=64)

    @validator("levels")
    def _levels_ascend(cls, levels):
        counts = [level.from_count for level in levels]
        if counts[0] != 0:
            raise ValueError("the first level must start at 0")
        if any(b <= a for a, b in zip(counts, counts[1:])):
            raise ValueError("level from_count values must strictly ascend")
        return levels

    @validator("share_text")
    def _share_text_fits(cls, text):
        # percent-encoding makes one Persian letter six characters of the link
        if len(share_url(LONGEST_INVITE_LINK, text)) > MAX_URL_LENGTH:
            raise ValueError("share text is too long for the share button")
        if "{invite_link}" in text:
            # anything glued to the link becomes part of it, and the invite is lost
            if re.search(
                r"\w\{invite_link\}|\{invite_link\}(?:[\w/=&#%+~-]|[.?]\w)", text
            ):
                raise ValueError("put a space or new line around {invite_link}")
            # Telegram Desktop ignores a share link whose url starts with @
            if text.lstrip().startswith("@"):
                raise ValueError("share text with {invite_link} cannot start with @")
        return text

    @validator("invite_message")
    def _invite_message_fits(cls, message):
        if "{invite_link}" not in message:
            raise ValueError("invite message must contain {invite_link}")
        # check the length as it will be sent: the real link is inserted at send time
        probe = message.replace("{invite_link}", "x" * 64)
        try:
            CampaignContent(message=probe)
        except ValidationError as e:
            raise ValueError(str(e))
        return message


def default_settings() -> ReferralSettings:
    return ReferralSettings(
        levels=[
            ReferralLevel(
                from_count=0, points=get_config("REFERRAL_SCORE_0_TO_30", 5, int)
            ),
            ReferralLevel(
                from_count=31, points=get_config("REFERRAL_SCORE_30_TO_80", 15, int)
            ),
            ReferralLevel(
                from_count=81, points=get_config("REFERRAL_SCORE_80_TO_1000", 25, int)
            ),
        ],
        friend_bonus=5,
        order_percent=get_config("REFERRAL_ORDER_SCORE_PERCENT", 5, int),
        monthly_cap=50,
        invite_message=DEFAULT_INVITE_MESSAGE,
        share_text=DEFAULT_SHARE_TEXT,
        button_label=DEFAULT_BUTTON_LABEL,
    )


def load_settings(db: Session) -> ReferralSettings:
    """Stored value per field; a missing or invalid one falls back to the default."""
    values = default_settings().dict()
    for field, key in SETTING_KEYS.items():
        raw = config_setting_service.get_setting(db, key)
        if raw is None:
            continue
        try:
            ReferralSettings(**dict(values, **{field: raw}))
        except ValidationError:
            continue
        values[field] = raw
    return ReferralSettings(**values)


def save_settings(db: Session, settings: ReferralSettings) -> None:
    data = settings.dict()
    for field, key in SETTING_KEYS.items():
        config_setting_service.set_setting(db, key, data[field])
