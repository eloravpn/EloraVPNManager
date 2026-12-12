from datetime import datetime
from typing import Optional, Tuple
from urllib.parse import quote

from sqlalchemy.orm import Session

from src import config
from src.campaign.models import Campaign
from src.campaign.schemas import CampaignCreate, CampaignSegment
from src.campaign.service import create_campaign, render_message
from src.exc import EloraApplicationError
from src.referral.settings import ReferralSettings, load_settings

LINK_PLACEHOLDER = "{invite_link}"


class InviteNotConfiguredError(EloraApplicationError):
    pass


def invite_link(bot_user_name: str, user_id: int) -> str:
    return f"https://t.me/{bot_user_name.lstrip('@')}?start={user_id}"


def share_url(link: str, share_text: str) -> str:
    return (
        "https://t.me/share/url"
        f"?url={quote(link, safe='')}&text={quote(share_text, safe='')}"
    )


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
    bot_user_name = (config.BOT_USER_NAME or "").lstrip("@")
    if not bot_user_name:
        raise InviteNotConfiguredError("Bot username is not configured")
    settings = load_settings(db)
    data = CampaignCreate(
        name=f"Invite Friends {datetime.utcnow().date().isoformat()}",
        segment=segment,
        segment_days=segment_days,
        message=settings.invite_message,
    )

    def personalize(user_id: int, first_name: Optional[str]):
        return render_invite(settings, bot_user_name, user_id, first_name)

    return create_campaign(db, data, admin_username, personalize=personalize)
