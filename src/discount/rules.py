"""What a code takes off, and who may use it. No Telegram, no payment."""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Tuple

from sqlalchemy import and_, case, exists, func, or_
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from src.commerce.models import Order, Service
from src.commerce.schemas import OrderStatus
from src.discount.exc import DiscountRefused
from src.discount.models import (
    DiscountCode,
    DiscountOffer,
    DiscountOfferService,
    DiscountUse,
)
from src.discount.schemas import DiscountReason as R
from src.discount.schemas import DiscountType, OfferKind
from src.users.models import User

PURCHASE_STATUSES = (OrderStatus.paid, OrderStatus.completed)


@dataclass(frozen=True)
class Quote:
    gross: int  # service price
    service_discount: int
    code_discount: int
    payable: int


def code_discount(offer: DiscountOffer, base: int) -> int:
    """Amount the code takes off `base` (price after the service discount)."""
    if base <= 0:
        return 0
    if offer.discount_type == DiscountType.percent:
        amount = base * offer.discount_value // 100
        if offer.max_discount is not None:
            amount = min(amount, offer.max_discount)
        return min(amount, base)
    return min(offer.discount_value, base)


def _paid_amount():
    return (
        func.coalesce(Order.total, 0)
        - func.coalesce(Order.total_discount_amount, 0)
        - Order.refunded_amount
    )


def past_purchase() -> ColumnElement:
    """Boolean over Order: paid or completed, cost more than 0 or used a code.

    The second part stops a 100% code leaving someone a "first-time buyer".
    Free test orders never count.
    """
    used_a_code = exists().where(DiscountUse.order_id == Order.id)
    return and_(
        Order.status.in_(PURCHASE_STATUSES),
        or_(_paid_amount() > 0, used_a_code),
    )


def spent_amount():
    """What an order adds to "total spent": nothing until it is paid for."""
    paid = _paid_amount()
    return case(
        (and_(Order.status.in_(PURCHASE_STATUSES), paid > 0), paid),
        else_=0,
    )


def purchase_stats(db: Session, user_id: int) -> Tuple[int, int]:
    """(number of past purchases, total paid for them)."""
    count, spent = (
        db.query(
            func.count(Order.id),
            func.coalesce(func.sum(spent_amount()), 0),
        )
        .filter(Order.user_id == user_id, past_purchase())
        .one()
    )
    return int(count), int(spent)


def check_owner(offer: DiscountOffer, code: DiscountCode, user_id: int) -> None:
    """A code that is not yours looks exactly like one that does not exist."""
    if code.user_id is None:
        mine = offer.kind != OfferKind.personal
    else:
        mine = code.user_id == user_id
    if not mine:
        raise DiscountRefused(R.not_found)


def _outside(value, low, high) -> bool:
    return (low is not None and value < low) or (high is not None and value > high)


def check_customer(
    db: Session,
    offer: DiscountOffer,
    code: DiscountCode,
    user: User,
    now: datetime,
) -> None:
    """Everything that does not depend on the service. Raises DiscountRefused."""

    def refuse(reason):
        raise DiscountRefused(reason, offer)

    check_owner(offer, code, user.id)
    if not offer.active:
        refuse(R.paused)
    if offer.starts_at is not None and now < offer.starts_at:
        refuse(R.not_started)
    if offer.ends_at is not None and now >= offer.ends_at:
        refuse(R.ended)
    if code.expires_at is not None and now >= code.expires_at:
        refuse(R.ended)
    if offer.max_uses is not None and (offer.used_count or 0) >= offer.max_uses:
        refuse(R.used_up)

    if offer.kind == OfferKind.personal:
        used = db.query(DiscountUse.id).filter(
            DiscountUse.code_id == code.id, DiscountUse.returned_at.is_(None)
        )
        allowed = 1
    else:
        used = db.query(DiscountUse.id).filter(
            DiscountUse.offer_id == offer.id,
            DiscountUse.user_id == user.id,
            DiscountUse.returned_at.is_(None),
        )
        allowed = offer.max_uses_per_user
    if used.count() >= allowed:
        refuse(R.already_used)

    if any(
        value is not None
        for value in (
            offer.min_purchases,
            offer.max_purchases,
            offer.min_total_spent,
            offer.max_total_spent,
        )
    ):
        count, spent = purchase_stats(db, user.id)
        if _outside(count, offer.min_purchases, offer.max_purchases):
            refuse(
                R.first_purchase_only if offer.max_purchases == 0 else R.purchase_count
            )
        if _outside(spent, offer.min_total_spent, offer.max_total_spent):
            refuse(R.total_spent)

    if offer.min_member_days is not None or offer.max_member_days is not None:
        if user.created_at is None:
            refuse(R.member_days)
        days = (now - user.created_at).days
        if _outside(days, offer.min_member_days, offer.max_member_days):
            refuse(R.member_days)


def check_order(
    db: Session,
    offer: DiscountOffer,
    code: DiscountCode,
    user: User,
    service: Service,
    channel_ok: Optional[bool],
    now: datetime,
) -> Quote:
    """All checks for one purchase. `channel_ok` is Telegram's answer."""
    check_customer(db, offer, code, user, now)

    def refuse(reason):
        raise DiscountRefused(reason, offer)

    if not offer.all_services:
        listed = (
            db.query(DiscountOfferService)
            .filter_by(offer_id=offer.id, service_id=service.id)
            .first()
        )
        if listed is None:
            refuse(R.wrong_service)

    gross = service.price or 0
    service_discount = service.discount or 0
    base = max(gross - service_discount, 0)
    if base <= 0:
        refuse(R.free_service)
    if not offer.stacks_with_service_discount and service_discount > 0:
        refuse(R.not_with_service_discount)
    if offer.min_order_amount is not None and base < offer.min_order_amount:
        refuse(R.order_too_low)
    if offer.max_order_amount is not None and base > offer.max_order_amount:
        refuse(R.order_too_high)
    if _outside(user.balance or 0, offer.min_balance, offer.max_balance):
        refuse(R.balance)
    if offer.channel:
        if channel_ok is None:
            refuse(R.channel_unknown)
        if not channel_ok:
            refuse(R.channel_required)

    discount = code_discount(offer, base)
    return Quote(
        gross=gross,
        service_discount=service_discount,
        code_discount=discount,
        payable=base - discount,
    )
