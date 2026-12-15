"""Who each automatic message goes to. Reads only; sending is service.py.

Every kind runs a fixed number of queries however many customers match: the
rows are loaded once, with only the columns needed, and the dates are worked out
in Python so SQLite and PostgreSQL agree.
"""

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from src import config
from src.accounts.models import Account
from src.auto_message.models import AutoMessage, AutoMessageSend
from src.auto_message.schemas import AutoMessageKind
from src.campaign.segments import reachable_condition
from src.commerce.models import Order
from src.commerce.schemas import OrderStatus
from src.discount.rules import PURCHASE_STATUSES, past_purchase
from src.notification.models import Notification
from src.notification.schemas import NotificationType
from src.users.models import User
from src.users.service import active_account_condition

PLAIN_REMINDER_DAYS = 14  # a reminder this recent means the term was reminded
RENEW_REPEAT_DAYS = 7  # at most one renew_early per service in this time
RENEW_MAX_DAYS = 14  # the largest `days` the setting allows
TEST_WINDOW_DAYS = 30  # older tests are left to campaigns
WIN_BACK_REPEAT_DEFAULT = 90
WIN_BACK_MAX_MESSAGES = 3
TEST_OCCASION = "test"


@dataclass(frozen=True)
class Match:
    user_id: int
    occasion: str
    account_id: Optional[int] = None  # renew_early only
    service_name: Optional[str] = None
    days_left: Optional[int] = None  # rounded up, at least 1


def matches(db: Session, setting: AutoMessage, now: datetime) -> List[Match]:
    """Customers the message goes to, in sending order, already-sent ones left out.

    `now` is the clock the caller works on: local time for renew_early (the clock
    `expired_at` is written with), UTC for the others.
    """
    kind = AutoMessageKind(getattr(setting.kind, "value", setting.kind))
    if kind == AutoMessageKind.renew_early:
        return _renew_early(db, setting.days, now)
    if kind == AutoMessageKind.test_to_paid:
        return _test_to_paid(db, setting.days, now)
    return _win_back(db, setting.days, setting.repeat_days, now)


def _end(created_at: datetime, duration: Optional[int]) -> datetime:
    return created_at + timedelta(days=duration or 0)


def _no_active_account(now: datetime):
    return ~exists().where(Account.user_id == User.id, active_account_condition(now))


def _no_purchase():
    return ~exists().where(Order.user_id == User.id, past_purchase())


# ---- renew_early ----------------------------------------------------------


def _renew_early(db: Session, days: int, now: datetime) -> List[Match]:
    rows = (
        db.query(
            Account.id,
            Account.user_id,
            Account.service_title,
            Account.email,
            Account.expired_at,
        )
        .join(User, User.id == Account.user_id)
        .filter(
            reachable_condition(),
            active_account_condition(now),
            Account.expired_at > now,
            Account.expired_at <= now + timedelta(days=days),
            ~Account.email.startswith(
                config.TEST_ACCOUNT_EMAIL_PREFIX, autoescape=True
            ),
            # a renewal bought early stays a paid order until the service ends
            ~exists().where(
                Order.account_id == Account.id, Order.status == OrderStatus.paid
            ),
            ~exists().where(
                Notification.account_id == Account.id,
                Notification.type == NotificationType.expire_time,
                Notification.created_at >= now - timedelta(days=PLAIN_REMINDER_DAYS),
            ),
        )
        .order_by(Account.expired_at, Account.id)
        .all()
    )
    if not rows:
        return []

    # a send for this end date was at most RENEW_MAX_DAYS before it (whatever
    # `days` was then), so a window a little wider holds every send that matters
    sends = (
        db.query(AutoMessageSend.occasion, AutoMessageSend.created_at)
        .filter(
            AutoMessageSend.kind == AutoMessageKind.renew_early,
            AutoMessageSend.created_at >= now - timedelta(days=RENEW_MAX_DAYS + 2),
        )
        .all()
    )
    sent_occasions = {occasion for occasion, _ in sends}
    # the account id is the part before the colon: 1 must not match 11
    recent_accounts = {
        occasion.split(":", 1)[0]
        for occasion, created_at in sends
        if created_at >= now - timedelta(days=RENEW_REPEAT_DAYS)
    }

    result = []
    for account_id, user_id, service_title, email, expired_at in rows:
        occasion = f"{account_id}:{expired_at:%Y%m%d%H%M%S}"
        if occasion in sent_occasions or str(account_id) in recent_accounts:
            continue
        left = max(1, math.ceil((expired_at - now).total_seconds() / 86400))
        result.append(  # a service without a title is named by its email
            Match(user_id, occasion, account_id, service_title or email, left)
        )
    return result


# ---- test_to_paid ---------------------------------------------------------


def _test_to_paid(db: Session, days: int, now: datetime) -> List[Match]:
    if not config.TEST_SERVICE_ID:
        return []
    rows = (
        db.query(Order.user_id, Order.created_at, Order.duration)
        .filter(
            Order.service_id == config.TEST_SERVICE_ID,
            Order.status.in_(PURCHASE_STATUSES),
            # a subquery: Order cannot be both the outer table and inside a
            # correlated EXISTS
            Order.user_id.in_(
                select(User.id).where(
                    reachable_condition(),
                    _no_purchase(),
                    _no_active_account(now),
                    ~exists().where(
                        AutoMessageSend.kind == AutoMessageKind.test_to_paid,
                        AutoMessageSend.user_id == User.id,
                        AutoMessageSend.occasion == TEST_OCCASION,
                    ),
                )
            ),
        )
        .all()
    )
    last_end: Dict[int, datetime] = {}
    for user_id, created_at, duration in rows:
        end = _end(created_at, duration)
        if user_id not in last_end or end > last_end[user_id]:
            last_end[user_id] = end

    latest = now - timedelta(days=days)
    oldest = now - timedelta(days=TEST_WINDOW_DAYS)
    found = [
        (end, user_id) for user_id, end in last_end.items() if oldest <= end <= latest
    ]
    found.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [Match(user_id, TEST_OCCASION) for _, user_id in found]


# ---- win_back -------------------------------------------------------------


def _win_back(
    db: Session, days: int, repeat_days: Optional[int], now: datetime
) -> List[Match]:
    candidates = select(User.id).where(
        reachable_condition(),
        ~_no_purchase(),
        _no_active_account(now),
        ~exists().where(Order.user_id == User.id, Order.status == OrderStatus.paid),
    )
    purchases = (
        db.query(Order.user_id, Order.id, Order.created_at, Order.duration)
        .filter(past_purchase(), Order.user_id.in_(candidates))
        .all()
    )
    if not purchases:
        return []
    # (end, order id) of the latest purchase; the order id breaks a tie
    last: Dict[int, Tuple[datetime, int]] = {}
    for user_id, order_id, created_at, duration in purchases:
        item = (_end(created_at, duration), order_id)
        if user_id not in last or item > last[user_id]:
            last[user_id] = item
    last_purchase_id: Dict[int, int] = {}
    newest_created: Dict[int, Tuple[datetime, int]] = {}
    for user_id, order_id, created_at, _ in purchases:
        if (
            user_id not in newest_created
            or (created_at, order_id) > newest_created[user_id]
        ):
            newest_created[user_id] = (created_at, order_id)
            last_purchase_id[user_id] = order_id

    # the end of a service the customer still has an account for counts too
    account_ends = (
        db.query(Account.user_id, Account.expired_at)
        .filter(Account.expired_at.isnot(None), Account.user_id.in_(candidates))
        .all()
    )
    last_end = {user_id: end for user_id, (end, _) in last.items()}
    for user_id, expired_at in account_ends:
        if user_id in last_end and expired_at > last_end[user_id]:
            last_end[user_id] = expired_at

    sends = (
        db.query(
            AutoMessageSend.user_id,
            AutoMessageSend.occasion,
            AutoMessageSend.created_at,
        )
        .filter(
            AutoMessageSend.kind == AutoMessageKind.win_back,
            AutoMessageSend.user_id.isnot(None),
        )
        .all()
    )
    latest_send: Dict[int, datetime] = {}
    per_purchase: Dict[Tuple[int, str], int] = defaultdict(int)
    for user_id, occasion, created_at in sends:
        if user_id not in latest_send or created_at > latest_send[user_id]:
            latest_send[user_id] = created_at
        per_purchase[(user_id, occasion.split(":", 1)[0])] += 1

    ended_by = now - timedelta(days=days)
    repeat = timedelta(days=repeat_days or WIN_BACK_REPEAT_DEFAULT)
    found = []
    for user_id, end in last_end.items():
        if end > ended_by:
            continue
        if user_id in latest_send and now - latest_send[user_id] < repeat:
            continue
        order_id = last_purchase_id[user_id]
        number = per_purchase[(user_id, str(order_id))] + 1
        if number > WIN_BACK_MAX_MESSAGES:
            continue
        found.append((end, user_id, f"{order_id}:{number}"))
    found.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [Match(user_id, occasion) for _, user_id, occasion in found]
