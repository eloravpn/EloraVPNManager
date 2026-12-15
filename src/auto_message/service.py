"""Settings, sending and results of the automatic messages.

Does not import the bot at module level: the jobs deliver what is queued here.
"""

import html
from datetime import datetime, timedelta
from typing import Callable, List, Optional, Set

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.accounts.models import Account
from src.auto_message.audience import (
    RENEW_MAX_DAYS,
    Match,
    matches,
)
from src.auto_message.models import AutoMessage, AutoMessageSend
from src.auto_message.schemas import AutoMessageKind
from src.campaign.service import fill_code, render_message
from src.discount import service as discount_service
from src.discount.exc import DiscountRefused
from src.discount.models import DiscountCode, DiscountOffer
from src.discount.rules import check_customer
from src.discount.schemas import OfferKind, OfferStatus
from src.logger import logger
from src.notification.models import Notification
from src.notification.schemas import NotificationStatus, NotificationType
from src.users.models import User

issue_codes = discount_service.issue_codes  # patched by tests

USE_LABEL = "🎟 استفاده از کد تخفیف"
RENEW_LABEL = "🔄 تمدید با کد تخفیف"
SERVICE_NAME_MAX = 64


def render(
    setting: AutoMessage, match: Match, first_name: Optional[str], code: str
) -> str:
    """The code, days and service first; the customer's own name last, so it is
    never searched for placeholders."""
    text = fill_code(setting.message, code)
    if match.days_left is not None:
        text = text.replace("{days_left}", str(match.days_left))
    if match.service_name is not None:
        name = html.escape(match.service_name[:SERVICE_NAME_MAX])
        text = text.replace("{service_name}", name)
    return render_message(text, first_name)


def keyboard_for(match: Match, code: str) -> list:
    if match.account_id is not None:
        button = {
            "text": RENEW_LABEL,
            "callback_data": f"dc:renew:{match.account_id}:{code}",
        }
    else:
        button = {"text": USE_LABEL, "callback_data": f"dc:use:{code}"}
    return [[button]]


def _sent_last_24h(db: Session, kind: AutoMessageKind, utc: datetime) -> int:
    return (
        db.query(func.count(AutoMessageSend.id))
        .filter(
            AutoMessageSend.kind == kind,
            AutoMessageSend.created_at >= utc - timedelta(hours=24),
        )
        .scalar()
    )


def _usable_offer(
    db: Session, setting: AutoMessage, utc: datetime
) -> Optional[DiscountOffer]:
    """The setting's offer as it is in the database now, if it can send."""
    if setting.offer_id is None:
        return None
    offer = db.get(DiscountOffer, setting.offer_id, populate_existing=True)
    if offer is None or offer.kind != OfferKind.personal:
        return None
    if discount_service.offer_status(offer, utc) != OfferStatus.active:
        return None
    return offer


def run(
    db: Session,
    kind: AutoMessageKind,
    now: Optional[datetime] = None,
    utc_now: Optional[datetime] = None,
) -> int:
    """Queue this kind's messages. Returns how many.

    `now` is the clock the audience works on: server local time for renew_early
    (the clock `expired_at` is written with), UTC for the others. Everything kept
    in the database (offer dates, the log) is UTC: `utc_now`, which is `now`
    itself for the kinds that run on UTC.
    """
    kind = AutoMessageKind(kind)
    if now is None:
        now = (
            datetime.now() if kind == AutoMessageKind.renew_early else datetime.utcnow()
        )
    if utc_now is None and kind != AutoMessageKind.renew_early:
        utc_now = now

    def utc() -> datetime:
        return utc_now or datetime.utcnow()

    setting = db.get(AutoMessage, kind, populate_existing=True)
    if setting is None or not setting.enabled:
        return 0
    if _usable_offer(db, setting, utc()) is None:
        return 0

    # shortcut: the limit is read once per run, so two processes running at the
    # same moment could together send up to twice the limit; the log's unique key
    # still stops double sends. Upgrade with a row lock on the setting if needed.
    remaining = setting.daily_limit - _sent_last_24h(db, kind, utc())
    if remaining <= 0:
        return 0

    sent = 0
    for match in matches(db, setting, now):
        if remaining <= 0:
            break
        # re-read both: an admin may have switched it off, or the offer ended
        setting = db.get(AutoMessage, kind, populate_existing=True)
        if setting is None or not setting.enabled:
            break
        offer = _usable_offer(db, setting, utc())
        if offer is None:
            break
        if _send_one(db, setting, offer, match, utc()):
            sent += 1
            remaining -= 1
    return sent


def _send_one(
    db: Session,
    setting: AutoMessage,
    offer: DiscountOffer,
    match: Match,
    utc: datetime,
) -> bool:
    kind = setting.kind
    user = db.get(User, match.user_id)
    if user is None:
        return False
    try:
        # never added to the session: it only carries the owner for the check
        draft = DiscountCode(offer_id=offer.id, user_id=user.id)
        check_customer(db, offer, draft, user, utc)
    except DiscountRefused:
        return False

    user_id, first_name = user.id, user.first_name
    created: list = []
    try:
        text = issue_codes(db, offer, [user_id])[user_id]
        code = db.query(DiscountCode).filter(DiscountCode.code == text).one()
        created.append(code)
        notification = Notification(
            user_id=user_id,
            type=NotificationType.general,
            level=0,
            status=NotificationStatus.pending,
            approve=True,
            send_to_admin=False,
            message=render(setting, match, first_name, code.code),
            keyboard=keyboard_for(match, code.code),
        )
        db.add(notification)
        created.append(notification)
        db.flush()
        db.add(
            AutoMessageSend(
                kind=kind,
                user_id=user_id,
                occasion=match.occasion,
                code_id=code.id,
                notification_id=notification.id,
                created_at=utc,
            )
        )
        db.flush()  # the unique key decides here
        db.commit()
        return True
    except IntegrityError:
        # another run sent this occasion first: this customer is rolled back
        _rollback(db, created)
        logger.warning(f"auto message {kind.value}: {match.occasion} already sent")
    except Exception as error:
        _rollback(db, created)
        logger.error(
            f"auto message {kind.value} for user {user_id}: {error}", exc_info=True
        )
    return False


def _rollback(db: Session, created: list) -> None:
    db.rollback()
    # rows rolled back may stay in the session's identity map, and a later
    # insert can be given the same id (SQLite reuses them): drop them
    for row in created:
        if row in db:
            db.expunge(row)


def covered_accounts(db: Session, now: datetime) -> Set[int]:
    """Accounts whose current end date already got a renew_early message."""
    sends = (
        db.query(AutoMessageSend.occasion)
        .outerjoin(Notification, Notification.id == AutoMessageSend.notification_id)
        .filter(
            AutoMessageSend.kind == AutoMessageKind.renew_early,
            AutoMessageSend.created_at >= now - timedelta(days=RENEW_MAX_DAYS + 2),
            # a message that failed to reach the customer covers nothing: the
            # plain reminder goes out (the log still stops a second code)
            or_(
                Notification.status.is_(None),
                Notification.status != NotificationStatus.failed,
            ),
        )
        .all()
    )
    occasions = {occasion for (occasion,) in sends}
    ids = set()
    for occasion in occasions:
        head = occasion.split(":", 1)[0]
        if head.isdigit():
            ids.add(int(head))
    covered: Set[int] = set()
    ids_list = sorted(ids)
    for start in range(0, len(ids_list), 500):  # SQLite caps query parameters
        chunk = ids_list[start : start + 500]
        for account_id, expired_at in db.query(Account.id, Account.expired_at).filter(
            Account.id.in_(chunk), Account.expired_at.isnot(None)
        ):
            if f"{account_id}:{expired_at:%Y%m%d%H%M%S}" in occasions:
                covered.add(account_id)
    return covered
