import re
from datetime import datetime
from typing import Optional, Tuple

from sqlalchemy.orm import Session

from src import config
from src.campaign.models import Campaign
from src.campaign.schemas import CampaignCreate, CampaignSegment
from src.campaign.service import create_campaign, render_message
from src.config_setting import service as config_setting_service
from src.exc import EloraApplicationError
from src.referral.settings import ReferralSettings, load_settings, share_url

LINK_PLACEHOLDER = "{invite_link}"


class InviteNotConfiguredError(EloraApplicationError):
    pass


def invite_link(bot_user_name: str, user_id: int) -> str:
    return f"https://t.me/{bot_user_name.lstrip('@')}?start={user_id}"


def bot_user_name(db: Session) -> str:
    # read the DB each time: config.BOT_USER_NAME is frozen at startup
    name = config_setting_service.get_setting(db, "BOT_USER_NAME")
    name = str(name or config.BOT_USER_NAME or "").strip().lstrip("@")
    # a pasted URL or stray text would break every customer's link
    return name if re.fullmatch(r"[A-Za-z0-9_]{5,32}", name) else ""


def render_invite(
    settings: ReferralSettings,
    bot_user_name: str,
    user_id: int,
    first_name: Optional[str],
) -> Tuple[str, list]:
    link = invite_link(bot_user_name, user_id)
    # name first, then the link: the link itself is never escaped or re-filled
    message = render_message(settings.invite_message, first_name).replace(
        LINK_PLACEHOLDER, link
    )
    keyboard = [
        [{"text": settings.button_label, "url": share_url(link, settings.share_text)}]
    ]
    return message, keyboard


def create_invite_campaign(
    db: Session,
    segment: CampaignSegment,
    segment_days: Optional[int],
    admin_username: str,
) -> Campaign:
    name = bot_user_name(db)
    if not name:
        raise InviteNotConfiguredError("Bot username is missing or invalid")
    settings = load_settings(db)
    data = CampaignCreate(
        name=f"Invite Friends {datetime.utcnow().date().isoformat()}",
        segment=segment,
        segment_days=segment_days,
        message=settings.invite_message,
    )

    def personalize(user_id: int, first_name: Optional[str]):
        return render_invite(settings, name, user_id, first_name)

    return create_campaign(db, data, admin_username, personalize=personalize)
