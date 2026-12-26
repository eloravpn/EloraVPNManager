import html
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional, Tuple

import requests
from sqlalchemy import exists, func
from sqlalchemy.orm import Session
from telebot.apihelper import ApiTelegramException

from src.activity.service import record
from src.campaign.models import Campaign
from src.campaign.schemas import (  # noqa: F401 (visible_length re-exported)
    CODE_PLACEHOLDER,
    NAME_MAX,
    CampaignContent,
    CampaignCreate,
    CampaignResponse,
    CampaignStatus,
    visible_length,
)
from src.campaign.segments import recipients_query
from src.discount import service as discount_service
from src.discount.models import DiscountCode, DiscountOffer
from src.discount.schemas import OfferKind, OfferStatus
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


class DiscountOfferUnusable(EloraApplicationError):
    """The offer is unknown, paused, ended or used up (router answers 400)."""

    def __init__(self, message: str):
        super().__init__(message)
        self._message = message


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
            Campaign.discount_offer_id == data.discount_offer_id,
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


def fill_code(template: str, code: str) -> str:
    """Fill {discount_code}. Always before {first_name}: a customer's own text is
    never searched for placeholders."""
    return template.replace(CODE_PLACEHOLDER, code)


def fill_keyboard(keyboard: Optional[list], code: str) -> Optional[list]:
    """A new keyboard; the shared one stays a template."""
    if not keyboard:
        return keyboard
    return [
        [
            {
                **button,
                **(
                    {"callback_data": fill_code(button["callback_data"], code)}
                    if "callback_data" in button
                    else {}
                ),
            }
            for button in row
        ]
        for row in keyboard
    ]


def usable_offer(db: Session, offer_id: int) -> DiscountOffer:
    offer = db.get(DiscountOffer, offer_id)
    if offer is None:
        raise DiscountOfferUnusable("The discount offer no longer exists")
    status = discount_service.offer_status(offer, datetime.utcnow())
    if status not in (OfferStatus.active, OfferStatus.scheduled):
        raise DiscountOfferUnusable(
            f"The discount offer cannot be sent: {status.value}"
        )
    return offer


def shared_code(db: Session, offer: DiscountOffer) -> str:
    text = (
        db.query(DiscountCode.code)
        .filter(DiscountCode.offer_id == offer.id, DiscountCode.user_id.is_(None))
        .scalar()
    )
    if text is None:
        raise DiscountOfferUnusable("The discount offer has no code")
    return text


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
    offer = (
        None
        if data.discount_offer_id is None
        else usable_offer(db, data.discount_offer_id)
    )

    keyboard = _keyboard_json(data.keyboard)
    try:
        campaign = Campaign(
            name=data.name,
            segment=data.segment,
            segment_days=data.segment_days,
            message=data.message,
            keyboard=keyboard,
            photo_url=data.photo_url,
            discount_offer_id=data.discount_offer_id,
            status=CampaignStatus.sending,
            total_recipients=len(rows),
            created_by=admin_username,
        )
        db.add(campaign)
        db.flush()
        codes: Dict[int, str] = {}
        one_code = None
        if offer is not None:
            if offer.kind == OfferKind.personal:
                codes = discount_service.issue_codes(
                    db, offer, [user_id for user_id, _ in rows], campaign.id
                )
            else:
                one_code = shared_code(db, offer)
        notifications = []
        for user_id, first_name in rows:
            if personalize is not None:
                message, user_keyboard = personalize(user_id, first_name)
            elif offer is not None:
                code = one_code or codes[user_id]
                message = render_message(fill_code(data.message, code), first_name)
                user_keyboard = fill_keyboard(keyboard, code)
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
                    message=message,
                    keyboard=user_keyboard,
                    photo_url=data.photo_url,
                )
            )
        db.add_all(notifications)
        record(
            db,
            "campaign.created",
            summary=f"Campaign {campaign.name} created for {len(rows)} customers",
            details={"campaign_id": campaign.id, "recipients": len(rows)},
        )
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
        record(
            db,
            "campaign.canceled",
            summary=f"Campaign {campaign.name} canceled, {changed} messages not sent",
            details={"campaign_id": campaign.id, "messages": changed},
        )
    db.commit()
    return changed


NO_TELEGRAM_LINK = "Link your Telegram in My profile first"


def _cannot_deliver(chat_id: Optional[int]) -> Optional[str]:
    if not utils.bot:
        return "Telegram bot is not configured"
    return None if chat_id else NO_TELEGRAM_LINK


def send_test(
    content: CampaignContent,
    db: Optional[Session] = None,
    chat_id: Optional[int] = None,
) -> Optional[str]:
    """Send the draft to the admin who asked for it. Returns Telegram's error text, or None.

    Creates nothing: a personal offer shows SAMPLE-CODE, a shared one its real code.
    """
    problem = _cannot_deliver(chat_id)
    if problem:
        return problem
    message = content.message
    keyboard = _keyboard_json(content.keyboard)
    if content.discount_offer_id is not None:
        try:
            offer = usable_offer(db, content.discount_offer_id)
            code = (
                "SAMPLE-CODE"
                if offer.kind == OfferKind.personal
                else shared_code(db, offer)
            )
        except DiscountOfferUnusable as error:
            return error.message()
        message = fill_code(message, code)
        keyboard = fill_keyboard(keyboard, code)
    text = render_message(message, "Admin")
    markup = KeyboardFactory.from_json_string(keyboard)
    return deliver_to_admin(chat_id, text, markup, content.photo_url)


def deliver_to_admin(
    chat_id: Optional[int], text: str, markup, photo_url: Optional[str] = None
) -> Optional[str]:
    """Send one message to an admin's own chat. Returns Telegram's error text, or None."""
    problem = _cannot_deliver(chat_id)
    if problem:
        return problem
    try:
        if photo_url:
            utils.bot.send_photo(
                chat_id,
                photo=photo_url,
                caption=text,
                parse_mode="html",
                reply_markup=markup,
            )
        else:
            utils.bot.send_message(
                chat_id,
                text=text,
                parse_mode="html",
                reply_markup=markup,
            )
    except ApiTelegramException as error:
        return error.description
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
        return "Could not reach Telegram, try again"
    return None
