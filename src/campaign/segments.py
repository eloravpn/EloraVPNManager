from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import and_, exists
from sqlalchemy.orm import Query, Session

from src.accounts.models import Account
from src.campaign.schemas import SEGMENTS_WITH_DAYS, CampaignSegment
from src.commerce.models import Order
from src.discount.rules import past_purchase
from src.users.models import User
from src.users.service import active_account_condition


def _has_active_account(now: datetime):
    return exists().where(Account.user_id == User.id, active_account_condition(now))


def _has_purchase(since: Optional[datetime] = None):
    conditions = [Order.user_id == User.id, past_purchase()]
    if since is not None:
        conditions.append(Order.created_at >= since)
    return exists().where(*conditions)


def reachable_condition():
    """Boolean over User: enabled, not banned, and has a Telegram chat."""
    return and_(
        User.enable.is_(True),
        User.banned.is_(False),
        User.telegram_chat_id.isnot(None),
    )


def segment_condition(segment: CampaignSegment, days: Optional[int], now: datetime):
    """Boolean over User for a segment, or None for `all`."""
    if segment in SEGMENTS_WITH_DAYS and not days:
        raise ValueError(f"segment {segment.value} needs days")
    if segment == CampaignSegment.all:
        return None
    if segment == CampaignSegment.active:
        return _has_active_account(now)
    if segment == CampaignSegment.has_balance:
        return User.balance > 0
    if segment == CampaignSegment.expired_recently:
        expired_in_window = exists().where(
            Account.user_id == User.id,
            Account.expired_at >= now - timedelta(days=days),
            Account.expired_at <= now,
        )
        return expired_in_window & ~_has_active_account(now)
    if segment == CampaignSegment.expiring_soon:
        return exists().where(
            Account.user_id == User.id,
            active_account_condition(now),
            Account.expired_at <= now + timedelta(days=days),
        )
    if segment == CampaignSegment.never_bought:
        return ~_has_purchase()
    if segment == CampaignSegment.lapsed_buyers:
        return _has_purchase() & ~_has_purchase(since=now - timedelta(days=days))
    raise ValueError(f"unknown segment {segment}")


def recipients_query(
    db: Session,
    segment: CampaignSegment,
    days: Optional[int],
    now: Optional[datetime] = None,
) -> Query:
    now = now or datetime.utcnow()
    query = db.query(User).filter(reachable_condition())
    condition = segment_condition(segment, days, now)
    if condition is not None:
        query = query.filter(condition)
    return query


def count_recipients(db: Session, segment: CampaignSegment, days: Optional[int]) -> int:
    return recipients_query(db, segment, days).count()
