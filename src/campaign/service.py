import html
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional, Tuple

import requests
from sqlalchemy import exists, func
from sqlalchemy.orm import Session
from telebot.apihelper import ApiTelegramException

from src.campaign.models import Campaign
from src.campaign.schemas import (  # noqa: F401 (visible_length re-exported)
    NAME_MAX,
    CampaignContent,
    CampaignCreate,
    CampaignResponse,
    CampaignStatus,
    visible_length,
)
from src.campaign.segments import recipients_query
from src.config import TELEGRAM_ADMIN_ID
from src.exc import EloraApplicationError
from src.notification.models import Notification
from src.notification.schemas import NotificationStatus, NotificationType
from src.telegram import utils
from src.users.models import User
from src.utils.telebot import KeyboardFactory

COUNT_KEYS = ("sent", "pending", "failed", "canceled")


class EmptySegmentError(EloraApplicationError):
    pass


class DuplicateCampaignError(EloraApplicationError):
    pass


# a double-clicked "send" or a retried request must not send the promo twice
DUPLICATE_WINDOW = timedelta(minutes=10)


def _ensure_not_duplicate(db: Session, data: CampaignCreate) -> None:
    still_pending = exists().where(
        Notification.campaign_id == Campaign.id,
        Notification.status == NotificationStatus.pending,
    )
    twin = (
        db.query(Campaign.id)
        .filter(
            Campaign.message == data.message,
            Campaign.segment == data.segment,
            Campaign.segment_days == data.segment_days,
            Campaign.photo_url == data.photo_url,
            Campaign.status == CampaignStatus.sending,
            Campaign.created_at >= datetime.utcnow() - DUPLICATE_WINDOW,
            still_pending,
        )
        .first()
    )
    if twin is not None:
        raise DuplicateCampaignError("An identical campaign is already sending")


def render_message(template: str, first_name: Optional[str]) -> str:
    """Fill {first_name} with the escaped, cut-down name.

    str.replace, not .format: messages may contain other braces.
    """
    name = html.escape((first_name or "")[:NAME_MAX])
    return template.replace("{first_name}", name)


def _keyboard_json(keyboard) -> Optional[list]:
    if not keyboard:
        return None
    return [[button.dict(exclude_none=True) for button in row] for row in keyboard]


def create_campaign(
    db: Session,
    data: CampaignCreate,
    admin_username: str,
    personalize: Optional[
        Callable[[int, Optional[str]], Tuple[str, Optional[list]]]
    ] = None,
) -> Campaign:
    rows = (
        recipients_query(db, data.segment, data.segment_days)
        .with_entities(User.id, User.first_name)
        .all()
    )
    if not rows:
        raise EmptySegmentError("No users match this segment")
    _ensure_not_duplicate(db, data)

    keyboard = _keyboard_json(data.keyboard)
    try:
        campaign = Campaign(
            name=data.name,
            segment=data.segment,
            segment_days=data.segment_days,
            message=data.message,
            keyboard=keyboard,
            photo_url=data.photo_url,
            status=CampaignStatus.sending,
            total_recipients=len(rows),
            created_by=admin_username,
        )
        db.add(campaign)
        db.flush()
        notifications = []
        for user_id, first_name in rows:
            if personalize is not None:
                message, user_keyboard = personalize(user_id, first_name)
            else:
                message = render_message(data.message, first_name)
                user_keyboard = keyboard
            notifications.append(
                Notification(
                    user_id=user_id,
                    campaign_id=campaign.id,
                    type=NotificationType.general,
                    level=0,
                    status=NotificationStatus.pending,
                    approve=True,
                    send_to_admin=False,
                    message=message,
                    keyboard=user_keyboard,
                    photo_url=data.photo_url,
                )
            )
        db.add_all(notifications)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return campaign


def _empty_counts() -> Dict[str, int]:
    return {key: 0 for key in COUNT_KEYS}


def campaign_counts(db: Session, campaign_ids: List[int]) -> Dict[int, Dict[str, int]]:
    result = {campaign_id: _empty_counts() for campaign_id in campaign_ids}
    if not campaign_ids:
        return result
    rows = (
        db.query(
            Notification.campaign_id,
            Notification.status,
            func.count(Notification.id),
        )
        .filter(Notification.campaign_id.in_(campaign_ids))
        .group_by(Notification.campaign_id, Notification.status)
        .all()
    )
    for campaign_id, status, count in rows:
        result[campaign_id][getattr(status, "value", status)] = count
    return result


def list_campaigns(db: Session, offset: int, limit: int) -> Tuple[List[Campaign], int]:
    query = db.query(Campaign)
    total = query.count()
    campaigns = (
        query.order_by(Campaign.created_at.desc(), Campaign.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return campaigns, total


def to_response(campaign: Campaign, counts: Dict[str, int]) -> CampaignResponse:
    response = CampaignResponse.from_orm(campaign)
    response.counts = counts
    if campaign.status == CampaignStatus.sending and counts["pending"] == 0:
        response.status = CampaignStatus.completed
    return response


def cancel_campaign(db: Session, campaign: Campaign) -> int:
    changed = (
        db.query(Notification)
        .filter(
            Notification.campaign_id == campaign.id,
            Notification.status == NotificationStatus.pending,
        )
        .update(
            {
                Notification.status: NotificationStatus.canceled,
                Notification.modified_at: datetime.utcnow(),
            },
            synchronize_session=False,
        )
    )
    if changed > 0:
        # a finished campaign keeps its status; only a real cancel relabels it
        campaign.status = CampaignStatus.canceled
    db.commit()
    return changed


def send_test(content: CampaignContent) -> Optional[str]:
    """Send the draft to the admin chat. Returns Telegram's error text, or None."""
    if not (utils.bot and TELEGRAM_ADMIN_ID):
        return "Telegram bot is not configured"
    text = render_message(content.message, "Admin")
    markup = KeyboardFactory.from_json_string(_keyboard_json(content.keyboard))
    try:
        if content.photo_url:
            utils.bot.send_photo(
                TELEGRAM_ADMIN_ID,
                photo=content.photo_url,
                caption=text,
                parse_mode="html",
                reply_markup=markup,
            )
        else:
            utils.bot.send_message(
                TELEGRAM_ADMIN_ID,
                text=text,
                parse_mode="html",
                reply_markup=markup,
            )
    except ApiTelegramException as error:
        return error.description
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
        return "Could not reach Telegram, try again"
    return None
