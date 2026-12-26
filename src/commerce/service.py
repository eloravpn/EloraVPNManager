import datetime
import html
import json
import math
import traceback
from dataclasses import dataclass
from enum import Enum
from typing import Callable, List, Tuple, Optional, Union

from sqlalchemy import or_, String, case, cast, and_, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

import src.users.service as user_service
from src import config, messages
from src.logger import logger
from src.admins import audit
from src.accounts.models import Account
from src.activity.changes import diff, snapshot
from src.activity.service import record
from src.commerce.exc import (
    DuplicateRequestError,
    HasHistoryError,
    InvalidDiscountError,
    OrderInDeliveryError,
    OrderNeedsAccountError,
    OrderNeedsServiceError,
    PaymentNotReversibleError,
    MaxOpenOrderError,
    MaxPendingOrderError,
    NoEnoughBalanceError,
    PaymentPaidStatusError,
    PaymentProcessingError,
    OrderNotEditableError,
    OrderStatusConflictError,
    AccountOwnershipError,
    PriceChangedError,
    RefundTooHighError,
    ReserveAlreadyExistsError,
    ReserveNotFoundError,
    ReserveStartingError,
    UserBannedError,
)
from src.commerce.models import Transaction, Order, Payment, Service, PaymentAccount
from src.commerce.reports import booked_as
from src.commerce.schemas import (
    ManualTransactionCreate,
    TransactionCreate,
    ServiceCreate,
    OrderCreate,
    OrderModify,
    OrderPay,
    OrderRefund,
    PaymentCreate,
    PaymentModify,
    PaymentWithOrderCreate,
    PaymentMethod,
    PaymentStatus,
    OrderStatus,
    TransactionType,
    PaymentAccountCreate,
    PaymentAccountModify,
)
from src.discount import service as discount_service
from src.discount.exc import DiscountRefused
from src.discount.schemas import DiscountReason
from src.hosts.models import HostZone
from src.messages import PAYMENT_METHODS
from src.notification.schemas import NotificationType, NotificationCreate
from src.notification.service import create_notification
from src.hosts import service as host_service
from src.exc import EloraApplicationError
from src.topup import resume, service as topup_service
from src.users.models import User

TransactionSortingOptions = Enum(
    "TransactionSortingOptions",
    {
        "created": Transaction.created_at.asc(),
        "-created": Transaction.created_at.desc(),
        "modified": Transaction.modified_at.asc(),
        "-modified": Transaction.modified_at.desc(),
    },
)

ServiceSortingOptions = Enum(
    "ServiceSortingOptions",
    {
        "created": Service.created_at.asc(),
        "-created": Service.created_at.desc(),
        "modified": Service.modified_at.asc(),
        "-modified": Service.modified_at.desc(),
        "price": Service.price.asc(),
        "-price": Service.price.desc(),
        "duration": Service.duration.asc(),
        "-duration": Service.duration.desc(),
        "data_limit": Service.data_limit.asc(),
        "-data_limit": Service.data_limit.desc(),
        "name": Service.name.asc(),
        "-name": Service.name.desc(),
    },
)

OrderSortingOptions = Enum(
    "OrderSortingOptions",
    {
        "created": Order.created_at.asc(),
        "-created": Order.created_at.desc(),
        "modified": Order.modified_at.asc(),
        "-modified": Order.modified_at.desc(),
        "total": Order.total.asc(),
        "-total": Order.total.desc(),
        "status": Order.status.asc(),
        "-status": Order.status.desc(),
    },
)

PaymentSortingOptions = Enum(
    "PaymentSortingOptions",
    {
        "created": Payment.created_at.asc(),
        "-created": Payment.created_at.desc(),
        "modified": Payment.modified_at.asc(),
        "-modified": Payment.modified_at.desc(),
        "total": Payment.total.asc(),
        "-total": Payment.total.desc(),
        "status": Payment.status.asc(),
        "-status": Payment.status.desc(),
    },
)


def _refresh_committed(db: Session, *rows):
    """Reload after a commit. The money has moved, so a failure here is only logged."""
    try:
        for row in rows:
            db.refresh(row)
    except Exception as error:
        traceback.print_exception(type(error), error, error.__traceback__)
        db.rollback()


# Transaction CRUDs


def create_transaction(
    db: Session,
    db_user: User,
    transaction: TransactionCreate,
    db_order: Optional[Order] = None,
    db_payment: Optional[Payment] = None,
    require_funds: bool = False,
    notify: bool = True,
    admin: Optional[str] = None,
    reason: Optional[str] = None,
    request_id: Optional[str] = None,
):
    db_transaction = Transaction(
        user_id=db_user.id,
        order_id=None if db_order is None else db_order.id,
        payment_id=None if db_payment is None else db_payment.id,
        payment_account_id=(
            None if db_payment is None else db_payment.payment_account_id
        ),
        description=transaction.description,
        amount=transaction.amount,
        type=transaction.type,
        created_by=admin,
        reason=reason,
        request_id=request_id,
    )

    amount = db_transaction.amount
    if require_funds and amount < 0:
        if not _change_balance(db, db_user.id, amount, minimum=-amount):
            raise NoEnoughBalanceError(total=-amount)
    else:
        # added in SQL: db_user may be stale (long job sessions), and the balance is never recomputed
        db_user.balance = func.coalesce(User.balance, 0) + amount

    db.add(db_transaction)
    db.commit()

    _refresh_committed(db, db_transaction, db_user)

    if notify and amount > 0:
        _send_notification(
            db=db,
            db_user=db_user,
            type_=NotificationType.transaction,
            message=messages.TRANSACTION_DEPOSIT_NOTIFICATION.format(
                amount=transaction.amount_readable, description=transaction.description
            )
            + messages.USER_BALANCE.format(balance=db_user.balance_readable),
        )
    elif notify and amount < 0:
        _send_notification(
            db=db,
            db_user=db_user,
            type_=NotificationType.transaction,
            message=messages.TRANSACTION_WITHDRAW_NOTIFICATION.format(
                amount=transaction.amount_readable, description=transaction.description
            )
            + messages.USER_BALANCE.format(balance=db_user.balance_readable),
        )

    return db_transaction


def _change_balance(
    db: Session, user_id: int, delta: int, minimum: Optional[int] = None
) -> bool:
    """Add delta in one UPDATE; with minimum, only if the balance still covers it."""
    statement = update(User).where(User.id == user_id)
    if minimum is not None:
        statement = statement.where(func.coalesce(User.balance, 0) >= minimum)
    statement = statement.values(
        balance=func.coalesce(User.balance, 0) + delta
    ).execution_options(synchronize_session=False)

    return db.execute(statement).rowcount == 1


def add_manual_transaction(
    db: Session, db_user: User, data: ManualTransactionCreate, admin: str
) -> Transaction:
    """A bonus or a correction by hand. It may leave a debt: the admin confirmed it."""
    description = (
        messages.BONUS_DESCRIPTION
        if data.type == TransactionType.bonus
        else messages.ADJUSTMENT_DESCRIPTION
    ).format(reason=html.escape(data.reason))
    try:
        bonus = data.type == TransactionType.bonus
        record(
            db,
            "balance.bonus" if bonus else "balance.adjusted",
            user_id=db_user.id,
            amount=data.amount,
            summary=f"Balance {'bonus' if bonus else 'adjusted'}, {data.amount:+,}",
            details={"reason": data.reason},
        )
        return create_transaction(
            db,
            db_user=db_user,
            transaction=TransactionCreate(
                user_id=db_user.id,
                description=description,
                amount=data.amount,
                type=data.type,
            ),
            admin=admin,
            reason=data.reason,
            request_id=data.request_id,
        )
    except IntegrityError as error:
        db.rollback()
        _raise_duplicate_request(db, data.request_id, error)


def _raise_duplicate_request(db: Session, request_id: str, error: IntegrityError):
    if _has_rows(db, Transaction, request_id=request_id):
        raise DuplicateRequestError() from error
    raise error


def get_recent_adjustments(db: Session, user_id: int) -> List[Transaction]:
    """Credits and debits booked by hand; before adjustments existed they were bonuses."""
    referral = messages.REFERRAL_BONUS_DESCRIPTION.split("{")[0].strip()
    return (
        db.query(Transaction)
        .filter(
            Transaction.user_id == user_id,
            Transaction.type.in_([TransactionType.adjustment, TransactionType.bonus]),
            Transaction.order_id.is_(None),
            Transaction.payment_id.is_(None),
            Transaction.reverses_transaction_id.is_(None),
            # automatic rewards would push the manual rows out of the list
            func.coalesce(Transaction.description, "").notlike(f"%{referral}%"),
        )
        .order_by(Transaction.id.desc())
        .limit(10)
        .all()
    )


def get_balance_differences(db: Session) -> List[Tuple[int, int, int]]:
    """(user id, balance, sum of transactions) of every customer where they differ."""
    ledger = func.coalesce(func.sum(Transaction.amount), 0)
    balance = func.coalesce(User.balance, 0)
    return [
        tuple(row)
        for row in db.query(User.id, balance, ledger)
        .outerjoin(Transaction, Transaction.user_id == User.id)
        .group_by(User.id, User.balance)
        .having(balance != ledger)
        .order_by(User.id)
    ]


def _has_rows(db: Session, model, **where) -> bool:
    return db.query(model.id).filter_by(**where).first() is not None


def get_transactions(
    db: Session,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
    sort: Optional[List[TransactionSortingOptions]] = [
        TransactionSortingOptions["-modified"]
    ],
    user_id: int = 0,
    order_id: int = 0,
    payment_id: int = 0,
    type_: TransactionType = None,
    return_with_count: bool = True,
    q: str = None,
    start_date: Optional[datetime.datetime] = None,
    end_date: Optional[datetime.datetime] = None,
) -> Tuple[List[Transaction], int]:
    """Rows from start_date up to, not including, end_date."""
    query = db.query(Transaction)

    if user_id > 0:
        query = query.filter(Transaction.user_id == user_id)

    if order_id > 0:
        query = query.filter(Transaction.order_id == order_id)

    if payment_id > 0:
        # a reversal points at the row it undoes, not at the payment
        credit = Transaction.__table__.alias("credit")
        query = query.filter(
            or_(
                Transaction.payment_id == payment_id,
                Transaction.reverses_transaction_id.in_(
                    select(credit.c.id).where(credit.c.payment_id == payment_id)
                ),
            )
        )

    if start_date:
        query = query.filter(Transaction.created_at >= start_date)

    if end_date:
        query = query.filter(Transaction.created_at < end_date)

    if type_:
        query = query.filter(Transaction.type == type_)

    if q:
        query = query.filter(
            or_(
                cast(Transaction.id, String).ilike(f"%{q}%"),
                cast(Transaction.order_id, String).ilike(f"%{q}%"),
                cast(Transaction.payment_id, String).ilike(f"%{q}%"),
                Transaction.description.ilike(f"%{q}%"),
            )
        )

    return _get_query_result(limit, offset, query, return_with_count, sort)


def get_transactions_sum(
    db: Session,
    user_id: int = 0,
    type_: TransactionType = None,
    start_date: datetime.datetime = None,
    end_date: datetime.datetime = None,
) -> int:
    """A reversed payment or bonus leaves the total of its type."""
    query = db.query(
        func.sum(Transaction.amount).label("sum"),
    )

    if user_id > 0:
        query = query.filter(Transaction.user_id == user_id)

    if type_:
        query = query.filter(booked_as() == type_)

    if user_id > 0:
        query = query.filter(Transaction.user_id == user_id)

    if end_date:
        query = query.filter(
            and_(
                Transaction.created_at <= end_date,
            )
        )

    if start_date:
        query = query.filter(
            and_(
                Transaction.created_at >= start_date,
            )
        )

    result = query.one()

    if result:
        return result[0]
    else:
        return 0


def get_transaction(db: Session, transaction_id: int):
    return db.query(Transaction).filter(Transaction.id == transaction_id).first()


# Service CRUDs
def _record_service(
    db: Session, action: str, db_service: Service, changes: Optional[dict] = None
) -> None:
    record(
        db,
        action,
        summary=f"Service {db_service.name} {action.split('.')[1]}",
        details={"service_id": db_service.id, **(changes or {})},
    )


def create_service(db: Session, service: ServiceCreate):
    db_service = Service(
        name=service.name,
        duration=service.duration,
        data_limit=service.data_limit,
        ip_limit=service.ip_limit,
        price=service.price,
        discount=service.discount,
        enable=service.enable,
    )

    for host_zone_id in service.host_zone_ids:
        db_service.host_zones.append(
            host_service.get_host_zone(db=db, host_zone_id=host_zone_id)
        )

    print(db_service)

    db.add(db_service)
    db.flush()
    _record_service(db, "service.created", db_service)
    db.commit()
    db.refresh(db_service)

    return db_service


def update_service(db: Session, db_service: Service, modify: ServiceCreate):
    before = snapshot("service", db_service)
    db_service.host_zones = []

    for host_zone_id in modify.host_zone_ids:
        db_service.host_zones.append(
            host_service.get_host_zone(db=db, host_zone_id=host_zone_id)
        )

    db_service.name = modify.name
    db_service.duration = modify.duration
    db_service.data_limit = modify.data_limit
    db_service.ip_limit = modify.ip_limit
    db_service.price = modify.price
    db_service.discount = modify.discount
    db_service.enable = modify.enable

    changes = diff("service", before, db_service)
    if changes:
        _record_service(db, "service.edited", db_service, changes)
    db.commit()
    db.refresh(db_service)

    return db_service


def remove_service(db: Session, db_service: Service):
    if _has_rows(db, Order, service_id=db_service.id):
        raise HasHistoryError("This service has orders. Disable it instead")
    _record_service(db, "service.deleted", db_service)
    db.delete(db_service)
    db.commit()

    return db_service


def get_services(
    db: Session,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
    sort: Optional[List[ServiceSortingOptions]] = [ServiceSortingOptions["name"]],
    return_with_count: bool = True,
    enable: int = -1,
    q: str = None,
) -> Tuple[List[Service], int]:
    query = db.query(Service)

    if enable >= 0:
        query = query.filter(Service.enable == (True if enable > 0 else False))

    if q:
        query = query.filter(
            or_(
                cast(Service.id, String).ilike(f"%{q}%"),
                Service.name.ilike(f"%{q}%"),
            )
        )

    return _get_query_result(limit, offset, query, return_with_count, sort)


def get_service(db: Session, service_id: int):
    return db.query(Service).filter(Service.id == service_id).first()


# Order CRUDs


def _record_order(
    db: Session,
    action: str,
    db_order: Order,
    amount: int = 0,
    account_id: Optional[int] = None,
    details: Optional[dict] = None,
) -> None:
    if config.TEST_SERVICE_ID and db_order.service_id == config.TEST_SERVICE_ID:
        plan = "free test"
    elif db_order.service:
        plan = db_order.service.name
    else:
        plan = f"{db_order.duration or 0} days"
    money = f", {abs(amount):,}" if amount else ""
    record(
        db,
        action,
        user_id=db_order.user_id,
        order_id=db_order.id,
        account_id=account_id or db_order.account_id,
        amount=amount or None,
        summary=f"Order {db_order.id} {action.split('.')[1]}, {plan}{money}",
        details=details,
    )


def _refuse_banned(db: Session, db_user: User) -> None:
    # a column read: db_user may be an old object, and a ban can come at any time
    if db.query(User.banned).filter(User.id == db_user.id).scalar():
        raise UserBannedError()


def _new_order(
    db_user: User,
    data: Union[OrderCreate, PaymentWithOrderCreate],
    status: OrderStatus,
    db_account: Optional[Account],
    db_service: Optional[Service],
    code_discount: int = 0,
) -> Order:
    """Every new order and its price, so the way it is created cannot change either."""
    plan = db_service or data
    price = (db_service.price if db_service else data.total) or 0
    if db_service:
        # a plan discounted below zero is free, as the bot shows it
        discount = min(db_service.discount or 0, price)
    else:
        discount = data.total_discount_amount or 0
    discount += data.extra_discount + code_discount
    _check_discount(price, discount)
    totals = calculate_payment_order_totals(
        price, discount, payment_discount_percent=data.discount_percent
    )
    if data.price is not None and data.price != totals["final_payable"]:
        raise PriceChangedError(totals["final_payable"])
    return Order(
        user_id=db_user.id,
        account_id=None if db_account is None else db_account.id,
        service_id=None if db_service is None else db_service.id,
        status=status,
        duration=plan.duration,
        data_limit=plan.data_limit,
        ip_limit=plan.ip_limit,
        total=price,
        total_discount_amount=totals["total_discount_amount"],
    )


def create_order(
    db: Session,
    db_user: User,
    order: OrderCreate,
    db_account: Optional[Account] = None,
    db_service: Optional[Service] = None,
    discount_code_id: Optional[int] = None,
    channel_ok: Optional[bool] = None,
    max_payable: Optional[int] = None,
    admin: Optional[str] = None,
):
    """Create (and for paid orders, pay) an order.

    With `discount_code_id` the code is claimed in this same transaction.
    With `max_payable` an order that would cost more is refused, so a customer
    is never charged more than the confirmation showed.
    """
    try:
        _refuse_banned(db, db_user)
        claim = None
        code_discount = 0
        if discount_code_id is not None:
            if db_service is None:
                raise DiscountRefused(DiscountReason.wrong_service)
            claim = discount_service.claim(
                db, db_user, db_service, discount_code_id, channel_ok
            )
            code_discount = claim.quote.code_discount

        db_order = _new_order(
            db_user, order, order.status, db_account, db_service, code_discount
        )

        if max_payable is not None:
            payable = (db_order.total or 0) - (db_order.total_discount_amount or 0)
            if payable > max_payable:
                raise PriceChangedError(payable)

        _validate_order(
            db=db, db_user=db_user, db_order=db_order, allow_debt=order.is_debt
        )

        db.add(db_order)
        db.flush()
        if claim is not None:
            discount_service.record_use(db, claim, db_user, db_order)
        _process_order(
            db=db,
            db_user=db_user,
            db_order=db_order,
            db_service=db_service,
            require_funds=not order.is_debt,
            admin=admin,
        )
    except IntegrityError as error:
        db.rollback()
        _raise_reserve_conflict(error)
    except Exception:
        db.rollback()
        raise
    _refresh_committed(db, db_order)

    return db_order


def update_order(
    db: Session,
    db_order: Order,
    modify: OrderModify,
    db_service: Optional[Service] = None,
    actor_id: Optional[int] = None,
    ip: Optional[str] = None,
) -> Order:
    """Edit an unpaid order. Paying, completing and canceling are their own actions."""
    if db_order.status not in UNPAID:
        raise OrderNotEditableError()
    if modify.status not in UNPAID:
        raise OrderStatusConflictError()

    if db_service is None:
        price = modify.total or 0
        plan = (modify.duration, modify.data_limit, modify.ip_limit)
    elif db_service.id == db_order.service_id:
        # the plan may cost something else today: the order keeps what it was made with
        price = db_order.total or 0
        plan = (db_order.duration, db_order.data_limit, db_order.ip_limit)
    else:
        price = db_service.price or 0
        plan = (db_service.duration, db_service.data_limit, db_service.ip_limit)

    _check_discount(price, modify.total_discount_amount)
    if modify.account_id != db_order.account_id:
        _check_account_owner(db, db_order.user_id, modify.account_id)
    _check_unpaid_limit(db, db_order.user_id, modify.status, db_order.id)

    before = snapshot("order", db_order)
    duration, data_limit, ip_limit = plan
    values = {
        "status": modify.status,
        "account_id": modify.account_id or None,
        "service_id": None if db_service is None else db_service.id,
        "duration": duration,
        "data_limit": data_limit,
        "ip_limit": ip_limit,
        "total": price,
        "total_discount_amount": modify.total_discount_amount,
    }
    changes = audit.differences(
        {name: getattr(db_order, name) for name in values}, values
    )
    # only as it was read: it may have been paid or canceled meanwhile
    claimed = db.execute(
        update(Order)
        .where(Order.id == db_order.id, Order.status == db_order.status)
        .values(**values)
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise OrderStatusConflictError()
    if actor_id is not None and changes:
        audit.record(
            db,
            "order_edited",
            actor_id=actor_id,
            details={"order_id": db_order.id, **changes},
            ip=ip,
        )
    db.refresh(db_order)
    changes = diff("order", before, db_order)
    if changes:
        _record_order(db, "order.edited", db_order, details=changes)
    db.commit()
    return db_order


def order_price(db_order: Order) -> int:
    return max(0, (db_order.total or 0) - (db_order.total_discount_amount or 0))


def pay_order(
    db: Session,
    db_order: Order,
    data: OrderPay,
    db_payment_account: Optional[PaymentAccount] = None,
    admin: Optional[str] = None,
) -> Order:
    """Record the payment (if any), charge the order and mark it paid, all or nothing."""
    status = db_order.status
    if status not in UNPAID:
        raise OrderStatusConflictError()
    db_user = user_service.get_user(db, db_order.user_id)
    if db_user is None:  # deleted by an older version
        raise OrderStatusConflictError()

    try:
        _refuse_banned(db, db_user)
        # claim first, and only at the price the admin saw
        claimed = db.execute(
            update(Order)
            .where(
                Order.id == db_order.id,
                Order.status == status,
                func.coalesce(Order.total, 0)
                - func.coalesce(Order.total_discount_amount, 0)
                == data.price,
            )
            .values(status=OrderStatus.paid)
            .execution_options(synchronize_session=False)
        ).rowcount
        if claimed != 1:
            db.rollback()
            db.refresh(db_order)
            if db_order.status == status:
                raise PriceChangedError(order_price(db_order))
            raise OrderStatusConflictError()
        db.refresh(db_order)
        _check_discount(db_order.total, db_order.total_discount_amount)
        _check_account_owner(db, db_order.user_id, db_order.account_id)
        _check_payable(
            db, db_user, db_order, allow_debt=data.is_debt, credit=data.amount
        )

        db_payment = None
        if data.amount > 0:
            db_payment = Payment(
                user_id=db_user.id,
                order_id=db_order.id,
                payment_account_id=(
                    None if db_payment_account is None else db_payment_account.id
                ),
                paid_at=data.paid_at or datetime.datetime.utcnow(),
                status=PaymentStatus.paid,
                method=data.method,
                total=data.amount,
            )
            db_payment.set_verify(data.verify, admin)
            db.add(db_payment)
            db.flush()
        notify = _book_payment_and_order(
            db, db_user, db_order, db_payment, allow_debt=data.is_debt, admin=admin
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        _raise_reserve_conflict(error)
    except Exception:
        db.rollback()
        raise
    _refresh_committed(db, db_order, db_user)
    notify()

    return db_order


def complete_order(
    db: Session,
    db_order: Order,
    db_account: Optional[Account] = None,
    by_hand: bool = False,
    admin: Optional[str] = None,
) -> Order:
    """Mark a paid order as delivered and send the customer their service.

    `by_hand`: an admin gave the service outside the order job. The job itself
    calls this after its own delivery mark, for accounts it has just written.
    """
    account_id = db_order.account_id if db_account is None else db_account.id
    if by_hand:
        if not account_id:
            raise OrderNeedsAccountError()
        if account_id != db_order.account_id:
            _check_account_owner(db, db_order.user_id, account_id)

    now = datetime.datetime.utcnow()
    values = {"status": OrderStatus.completed, "account_id": account_id}
    claim = [Order.id == db_order.id, Order.status == OrderStatus.paid]
    if by_hand:
        claim.append(_not_in_delivery())
        values["delivery_started_at"] = now
    claimed = db.execute(
        update(Order)
        .where(*claim)
        .values(**values)
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        db.refresh(db_order)
        if by_hand and db_order.status == OrderStatus.paid:
            raise OrderInDeliveryError()
        raise OrderStatusConflictError()
    _record_order(
        db,
        "order.completed",
        db_order,
        account_id=account_id,
        details={"by_hand": by_hand},
    )
    db.commit()
    if by_hand:
        logger.info(f"Order {db_order.id} completed by {admin or 'unknown'}")
    _refresh_committed(db, db_order)

    db_user = user_service.get_user(db, db_order.user_id)
    if db_user is not None:
        title = html.escape(db_order.service.name or "") if db_order.service else ""
        message, keyboard = _completion_notice(db, db_order, db_user, title)
        _send_notification(
            db=db,
            db_user=db_user,
            type_=NotificationType.order,
            message=message,
            keyboard=keyboard,
        )
    return db_order


def get_order_refund(db: Session, db_order: Order) -> int:
    """What canceling the order gives back: never more than is still charged on it."""
    charged = -(
        db.query(func.coalesce(func.sum(Transaction.amount), 0))
        .filter(Transaction.order_id == db_order.id)
        .scalar()
    )
    price = order_price(db_order) - (db_order.refunded_amount or 0)
    return max(0, min(price, charged))


UNPAID = (OrderStatus.open, OrderStatus.pending)
CANCELABLE = (OrderStatus.open, OrderStatus.pending, OrderStatus.paid)
# a delivery takes seconds; an older mark was left by a crash
DELIVERY_LIMIT = datetime.timedelta(minutes=5)


def _not_in_delivery():
    return or_(
        Order.delivery_started_at.is_(None),
        Order.delivery_started_at < datetime.datetime.utcnow() - DELIVERY_LIMIT,
    )


def start_delivery(db: Session, db_order: Order) -> bool:
    """Mark a paid order before touching the account; False if it was canceled."""
    claimed = db.execute(
        update(Order)
        .where(Order.id == db_order.id, Order.status == OrderStatus.paid)
        .values(delivery_started_at=datetime.datetime.utcnow())
        .execution_options(synchronize_session=False)
    ).rowcount
    db.commit()
    return claimed == 1


def stop_delivery(db: Session, order_id: int) -> None:
    """The delivery failed: the order can be canceled again."""
    db.execute(
        update(Order)
        .where(Order.id == order_id)
        .values(delivery_started_at=None)
        .execution_options(synchronize_session=False)
    )
    db.commit()


def cancel_order(
    db: Session, db_order: Order, admin: str = "", reason: Optional[str] = None
) -> Order:
    """Cancel an undelivered order, give back what it charged, tell the customer once."""
    status = db_order.status
    if status not in CANCELABLE:
        raise OrderStatusConflictError

    # claim the status first, so two requests (or the job) cannot both win
    claimed = db.execute(
        update(Order)
        .where(
            Order.id == db_order.id,
            Order.status == status,
            _not_in_delivery(),
        )
        .values(
            status=OrderStatus.canceled,
            canceled_by=admin or None,
            cancel_reason=reason,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        db.refresh(db_order)
        if db_order.status == status:
            raise OrderInDeliveryError()
        raise OrderStatusConflictError

    try:
        db.refresh(db_order)
        db_user = user_service.get_user(db, db_order.user_id)
        # a customer deleted by an older version leaves nobody to refund
        refund = 0 if db_user is None else get_order_refund(db, db_order)
        code = discount_service.return_use(db, db_order)
        title = html.escape(db_order.service.name or "") if db_order.service else ""
        logger.info(
            f"Order {db_order.id} canceled by {admin or 'unknown'}, refund {refund}"
        )
        _record_order(
            db,
            "order.canceled",
            db_order,
            refund,
            details={"reason": reason} if reason else None,
        )
        if refund > 0:
            create_transaction(
                db,
                db_user=db_user,
                db_order=db_order,
                transaction=TransactionCreate(
                    user_id=db_order.user_id,
                    description=messages.ORDER_CANCELED_REFUND_DESCRIPTION.format(
                        id=db_order.id
                    ),
                    amount=refund,
                    type=TransactionType.order,
                ),
                notify=False,  # the one message below carries the refund
                admin=admin or None,
                reason=reason,
            )
        else:
            db.commit()
    except Exception:
        db.rollback()
        raise
    _refresh_committed(db, db_order, *([db_user] if db_user else []))

    if db_user is not None:
        _send_notification(
            db=db,
            db_user=db_user,
            type_=NotificationType.order,
            message=messages.ORDER_CANCELED_NOTIFICATION.format(
                title=title,
                id=db_order.id,
                refund=(
                    messages.ORDER_CANCELED_REFUND_LINE.format(amount=f"{refund:,}")
                    if refund > 0
                    else ""
                ),
                reason=(
                    messages.ORDER_CANCELED_REASON_LINE.format(
                        reason=html.escape(reason)
                    )
                    if reason
                    else ""
                ),
                code=(
                    messages.ORDER_CANCELED_CODE_LINE.format(code=html.escape(code))
                    if code
                    else ""
                ),
                balance=db_user.balance_readable,
            ),
        )

    return db_order


@dataclass
class RefundEffect:
    """What refunding a delivered order does to its account."""

    account: Optional[Account] = None
    turns_off: bool = False
    reserve: Optional[Order] = None  # starts by itself once the account is off


def get_refund_effect(db: Session, db_order: Order, lock: bool = False) -> RefundEffect:
    if not db_order.account_id:
        return RefundEffect()
    query = db.query(Account).filter(Account.id == db_order.account_id)
    if lock:
        # key_share: a purchase on this account must not wait for the refund
        query = query.populate_existing().with_for_update(key_share=True)
    account = query.first()
    if account is None or account.user_id != db_order.user_id:
        return RefundEffect()

    def delivered(order):
        return order.delivery_started_at or order.created_at or datetime.datetime.min

    # before the delivered orders: a reserve completed in between is seen there
    reserve = get_reserved_order(db, account.id)
    others = (
        db.query(Order)
        .filter(
            Order.account_id == account.id,
            Order.id != db_order.id,
            Order.status == OrderStatus.completed,
        )
        .all()
    )
    mine = (delivered(db_order), db_order.id)
    if any((delivered(order), order.id) > mine for order in others):
        return RefundEffect(account=account)  # a later order pays for it now
    # a ban also turns services off, and lifting it would turn this one back on
    turns_off = bool(account.enable or account.disabled_by_ban)
    return RefundEffect(
        account=account,
        turns_off=turns_off,
        reserve=reserve if turns_off else None,
    )


def refund_order(db: Session, db_order: Order, data: OrderRefund, admin: str) -> Order:
    """Give back a delivered order, in full or in part, and turn its service off."""
    if db_order.status != OrderStatus.completed:
        raise OrderStatusConflictError()
    db_user = user_service.get_user(db, db_order.user_id)
    if db_user is None:  # deleted by an older version: nobody to refund
        raise OrderStatusConflictError()
    # a retry that finds the money already returned is told so, not "too high"
    if _has_rows(db, Transaction, request_id=data.request_id):
        raise DuplicateRequestError()

    seen = db_order.refunded_amount or 0
    try:
        limit = get_order_refund(db, db_order)
        if data.amount > limit:
            raise RefundTooHighError(limit)
        # the status stays the same, so the amount read is what makes this happen once
        claimed = db.execute(
            update(Order)
            .where(
                Order.id == db_order.id,
                Order.status == OrderStatus.completed,
                Order.refunded_amount == seen,
            )
            .values(refunded_amount=seen + data.amount)
            .execution_options(synchronize_session=False)
        ).rowcount
        if claimed != 1:
            raise OrderStatusConflictError()

        effect = get_refund_effect(db, db_order, lock=True)
        if effect.turns_off:
            reserve = effect.reserve
            if reserve is not None:
                db.refresh(reserve)
                started = reserve.delivery_started_at
                if started and started > datetime.datetime.utcnow() - DELIVERY_LIMIT:
                    raise OrderInDeliveryError()
            if effect.account.enable:
                record(
                    db,
                    "account.disabled",
                    user_id=db_order.user_id,
                    order_id=db_order.id,
                    account_id=effect.account.id,
                    summary=f"Account {effect.account.email} disabled, "
                    f"order {db_order.id} refunded",
                )
                effect.account.enable = False
                # the sync job sends only recently changed accounts to the servers
                effect.account.modified_at = datetime.datetime.utcnow()
            effect.account.disabled_by_ban = False
            db.flush()

        email = html.escape(effect.account.email) if effect.account else ""
        _record_order(
            db,
            "order.refunded",
            db_order,
            data.amount,
            details={"reason": data.reason},
        )
        create_transaction(
            db,
            db_user=db_user,
            db_order=db_order,
            transaction=TransactionCreate(
                user_id=db_user.id,
                description=messages.ORDER_CANCELED_REFUND_DESCRIPTION.format(
                    id=db_order.id
                ),
                amount=data.amount,
                type=TransactionType.order,
            ),
            notify=False,  # the one message below carries the refund
            admin=admin,
            reason=data.reason,
            request_id=data.request_id,
        )
    except IntegrityError as error:
        db.rollback()
        _raise_duplicate_request(db, data.request_id, error)
    except Exception:
        db.rollback()
        raise
    logger.info(f"Order {db_order.id} refunded by {admin}, amount {data.amount}")
    _refresh_committed(db, db_order, db_user)

    _send_notification(
        db=db,
        db_user=db_user,
        type_=NotificationType.order,
        message=messages.ORDER_REFUNDED_NOTIFICATION.format(
            title=html.escape(db_order.service.name or "") if db_order.service else "",
            id=db_order.id,
            amount=f"{data.amount:,}",
            service=(
                messages.ORDER_REFUNDED_SERVICE_OFF.format(email=email)
                if effect.turns_off
                else ""
            ),
            reason=html.escape(data.reason),
            balance=db_user.balance_readable,
        ),
    )
    return db_order


def cancel_own_reserve(
    db: Session, db_user: User, account_id: int, order_id: int
) -> int:
    """Cancel the customer's own paid reserve; returns what goes back to the balance.

    Account and order are read again: the buttons may be old or forged. Only
    while the service is on: once it has ended the order job may be starting it.
    """
    db_account = (
        db.query(Account).populate_existing().filter(Account.id == account_id).first()
    )
    db_order = db.query(Order).populate_existing().filter(Order.id == order_id).first()
    reserve = get_reserved_order(db, account_id)
    if (
        db_account is None
        or db_account.user_id != db_user.id
        or db_order is None
        or db_order.user_id != db_user.id
        or db_order.account_id != db_account.id
        or db_order.status != OrderStatus.paid
        or reserve is None
        or reserve.id != db_order.id
    ):
        raise ReserveNotFoundError()
    # the order job turns the service on first and completes the order right after
    just_changed = datetime.datetime.utcnow() - datetime.timedelta(minutes=1)
    if not db_account.enable or (
        db_account.modified_at and db_account.modified_at > just_changed
    ):
        raise ReserveStartingError()

    refund = get_order_refund(db, db_order)
    try:
        cancel_order(db, db_order, admin=f"customer {db_user.id}")
    except OrderStatusConflictError as error:  # canceled or started in the meantime
        raise ReserveNotFoundError() from error
    return refund


def get_orders(
    db: Session,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
    sort: Optional[List[OrderSortingOptions]] = [OrderSortingOptions["-modified"]],
    return_with_count: bool = True,
    user_id: int = 0,
    service_id: int = 0,
    account_id: int = 0,
    status: OrderStatus = None,
    q: str = None,
    start_date: datetime.datetime = None,
    end_date: datetime.datetime = None,
) -> Tuple[List[Order], int]:
    query = db.query(Order)

    if user_id > 0:
        query = query.filter(Order.user_id == user_id)

    if account_id > 0:
        query = query.filter(Order.account_id == account_id)

    if service_id > 0:
        query = query.filter(Order.service_id == service_id)

    if status:
        query = query.filter(Order.status == status)

    if q:
        query = query.filter(
            or_(
                cast(Order.id, String).ilike(f"%{q}%"),
                Order.user.has(user_service.matches(q)),
                Order.account.has(Account.email.ilike(f"%{q}%")),
                Order.service.has(Service.name.ilike(f"%{q}%")),
            )
        )
        # digits also match phone numbers: the order with this very ID comes first
        query = query.order_by(case((cast(Order.id, String) == q, 0), else_=1))

    if end_date:
        query = query.filter(
            and_(
                Order.created_at <= end_date,
            )
        )

    if start_date:
        query = query.filter(
            and_(
                Order.created_at >= start_date,
            )
        )
    return _get_query_result(limit, offset, query, return_with_count, sort)


def get_order(db: Session, order_id: int):
    return db.query(Order).filter(Order.id == order_id).first()


RESERVE_INDEX = "uq_order_account_paid"


def _raise_reserve_conflict(error: IntegrityError):
    """Turn the paid-order-per-account index firing into the same refusal as the check."""
    # PostgreSQL drivers name the constraint; SQLite only names the column
    name = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
    if (
        name == RESERVE_INDEX
        or RESERVE_INDEX in str(error)
        or "order.account_id" in str(error)
    ):
        raise ReserveAlreadyExistsError(0) from error
    raise error


def get_reserved_order(
    db: Session, account_id: int, exclude_order_id: Optional[int] = None
) -> Optional[Order]:
    """The oldest paid order of the account (its reserve), if any."""
    if not account_id:
        return None

    query = db.query(Order).filter(
        Order.account_id == account_id, Order.status == OrderStatus.paid
    )
    if exclude_order_id:
        query = query.filter(Order.id != exclude_order_id)
    return query.order_by(Order.created_at, Order.id).first()


def _process_order(
    db: Session,
    db_order: Order,
    db_user: User,
    db_service: Service,
    require_funds: bool,
    admin: Optional[str] = None,
):
    sub_total = db_order.total - db_order.total_discount_amount
    # a free order is paid too
    if db_order.status == OrderStatus.paid:
        _record_order(db, "order.paid", db_order, -sub_total)
    else:
        _record_order(db, "order.created", db_order)

    order_title = ""
    if db_service:
        order_title = html.escape(db_service.name)

    if db_order.status == OrderStatus.paid and (
        db_order.total - db_order.total_discount_amount > 0
    ):
        transaction = TransactionCreate(
            user_id=db_user.id,
            description=messages.ORDER_PAID_DESCRIPTION.format(id=db_order.id),
            amount=-sub_total,
            type=TransactionType.order,
        )

        create_transaction(
            db,
            db_order=db_order,
            db_user=db_user,
            transaction=transaction,
            require_funds=require_funds,
            notify=False,  # the one paid message below carries the charge
            admin=admin,
        )
    else:
        db.commit()

    if db_order.status == OrderStatus.paid and sub_total > 0:
        _send_notification(
            db=db,
            db_user=db_user,
            type_=NotificationType.order,
            message=messages.ORDER_PAID_NOTIFICATION.format(
                title=order_title,
                id=db_order.id,
                amount=f"{sub_total:,}",
                balance=db_user.balance_readable,
            ),
        )


def _completion_notice(db: Session, db_order: Order, db_user: User, title: str):
    """Completion text with link, end date and buttons; today's text if anything is missing."""
    plain = (
        messages.ORDER_COMPLETE_NOTIFICATION.format(title=title, id=db_order.id),
        None,
    )
    try:
        # account_id is set by the status update; db_order.account may be a stale None
        account = db.get(Account, db_order.account_id) if db_order.account_id else None
        if account is None or account.user_id != db_user.id or not account.uuid:
            return plain
        if not config.SUBSCRIPTION_BASE_URL:
            return plain
        # lazy: src.telegram.utils imports this module
        from src.telegram import utils as telegram_utils
        from src.telegram.user import captions

        expired_at = (
            captions.UNLIMITED
            if not account.expired_at
            else telegram_utils.get_jalali_date(account.expired_at.timestamp())
        )
        message = messages.ORDER_COMPLETE_WITH_LINK_NOTIFICATION.format(
            title=title,
            id=db_order.id,
            link=html.escape(account.subscription_url),
            expired_at=expired_at,
        )
        buttons = [
            (messages.ORDER_COMPLETE_QR_BUTTON, f"qrcode:{account.id}"),
            (messages.ORDER_COMPLETE_GUIDE_BUTTON, "help_links"),
            (messages.ORDER_COMPLETE_DETAIL_BUTTON, f"account_detail:{account.id}"),
        ]
        keyboard = [[{"text": t, "callback_data": c}] for t, c in buttons]
        return message, keyboard
    except Exception:
        # the account exists and the money is taken: never fail the completion for a link
        logger.error("completion notice fell back to plain text")
        return plain


def _validate_order(
    db: Session,
    db_user: User,
    db_order: Order,
    allow_debt: Optional[bool] = False,
    credit: int = 0,
):
    """Checks for a new order, before it is saved."""
    _check_account_owner(db, db_user.id, db_order.account_id)
    if db_order.status == OrderStatus.completed:
        raise OrderStatusConflictError
    if db_order.status == OrderStatus.canceled:
        raise OrderNotEditableError
    _check_discount(db_order.total, db_order.total_discount_amount)
    if db_order.status in UNPAID:
        for status in UNPAID:
            _check_unpaid_limit(db, db_user.id, status)
    if db_order.status == OrderStatus.paid:
        _check_payable(db, db_user, db_order, allow_debt, credit)


def _check_account_owner(db: Session, user_id: int, account_id: Optional[int]):
    account = db.get(Account, account_id) if account_id else None
    if account and account.user_id != user_id:
        raise AccountOwnershipError


def _check_discount(price: Optional[int], discount: Optional[int]):
    if not 0 <= (discount or 0) <= (price or 0):
        raise InvalidDiscountError()


def _check_unpaid_limit(
    db: Session, user_id: int, status: OrderStatus, order_id: Optional[int] = None
):
    """One open and one pending order per customer; an edited order is not in its own way."""
    query = db.query(Order).filter(Order.user_id == user_id, Order.status == status)
    if order_id is not None:
        query = query.filter(Order.id != order_id)
    count = query.count()
    if count:
        raise (
            MaxOpenOrderError(count)
            if status == OrderStatus.open
            else MaxPendingOrderError(count)
        )


def _check_payable(
    db: Session, db_user: User, db_order: Order, allow_debt: bool, credit: int = 0
):
    if not db_order.service_id:
        raise OrderNeedsServiceError()
    if db_order.account_id:
        existing = get_reserved_order(
            db, db_order.account_id, exclude_order_id=db_order.id
        )
        if existing:
            raise ReserveAlreadyExistsError(existing.id)
    price = order_price(db_order)
    if price and not allow_debt and (db_user.balance or 0) + credit < price:
        raise NoEnoughBalanceError(total=price)


# Payment CRUDs


def calculate_payment_order_totals(
    gross_total: int,
    service_discount: int = 0,
    extra_discount: int = 0,
    payment_discount_percent: float = 0.0,
) -> dict:
    gross = max(0, int(gross_total or 0))
    base_discount = max(0, int(service_discount or 0))
    fixed_discount = max(0, int(extra_discount or 0))
    pct = min(100.0, max(0.0, float(payment_discount_percent or 0.0)))

    after_fixed = max(0, gross - base_discount - fixed_discount)
    # half up, like Math.round in the panel's preview
    percent_discount_amount = math.floor((after_fixed * pct) / 100.0 + 0.5)
    final_payable = max(0, after_fixed - percent_discount_amount)
    total_discount_amount = gross - final_payable

    return {
        "gross_total": gross,
        "after_fixed": after_fixed,
        "percent_discount_amount": percent_discount_amount,
        "total_discount_amount": total_discount_amount,
        "final_payable": final_payable,
    }


def _record_payment(
    db: Session,
    action: str,
    db_payment: Payment,
    amount: int = 0,
    details: Optional[dict] = None,
) -> None:
    record(
        db,
        action,
        user_id=db_payment.user_id,
        order_id=db_payment.order_id,
        payment_id=db_payment.id,
        amount=amount or None,
        summary=f"Payment {db_payment.id} {action.split('.')[1]}, "
        f"{abs(amount or db_payment.total or 0):,}",
        details=details,
    )


def _record_new_payment(db: Session, db_payment: Payment) -> None:
    if db_payment.status == PaymentStatus.paid:
        _record_payment(db, "payment.paid", db_payment, db_payment.total)
    else:
        _record_payment(db, "payment.created", db_payment)


def create_payment(
    db: Session,
    db_user: User,
    payment: PaymentCreate,
    db_order: Optional[Order] = None,
    db_payment_account: Optional[PaymentAccount] = None,
    admin: Optional[str] = None,
):
    db_payment = Payment(
        user_id=db_user.id,
        order_id=None if db_order is None else db_order.id,
        payment_account_id=(
            None if db_payment_account is None else db_payment_account.id
        ),
        paid_at=payment.paid_at,
        status=payment.status,
        method=payment.method,
        total=payment.total,
    )
    db_payment.set_verify(payment.verify, admin)

    db.add(db_payment)
    db.flush()

    try:
        _record_new_payment(db, db_payment)
        # commits the payment together with its credit
        process_payment(db=db, db_payment=db_payment, db_user=db_user, admin=admin)
        db.commit()
    except Exception as error:
        db.rollback()
        traceback.print_exception(type(error), error, error.__traceback__)
        raise PaymentProcessingError
    _refresh_committed(db, db_payment)

    return db_payment


def create_payment_with_order(
    db: Session,
    db_user: User,
    payload: PaymentWithOrderCreate,
    db_payment_account: Optional[PaymentAccount] = None,
    db_account: Optional[Account] = None,
    db_service: Optional[Service] = None,
    admin: Optional[str] = None,
) -> Tuple[Payment, Order]:
    db_order = _new_order(
        db_user, payload, payload.order_status, db_account, db_service
    )
    price = order_price(db_order)

    try:
        _refuse_banned(db, db_user)
        payment_credit = price if payload.status == PaymentStatus.paid else 0
        _validate_order(
            db=db,
            db_user=db_user,
            db_order=db_order,
            allow_debt=payload.is_debt,
            credit=payment_credit,
        )

        db.add(db_order)
        db.flush()

        db_payment = Payment(
            user_id=db_user.id,
            order_id=db_order.id,
            payment_account_id=(
                None if db_payment_account is None else db_payment_account.id
            ),
            paid_at=payload.paid_at or datetime.datetime.utcnow(),
            status=payload.status,
            method=payload.method,
            total=price,
        )
        db_payment.set_verify(payload.verify, admin)
        db.add(db_payment)
        db.flush()

        notify = _book_payment_and_order(
            db, db_user, db_order, db_payment, allow_debt=payload.is_debt, admin=admin
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        _raise_reserve_conflict(error)
    except Exception:
        db.rollback()
        raise
    _refresh_committed(db, db_order, db_payment, db_user)
    notify()

    return db_payment, db_order


def _book_payment_and_order(
    db: Session,
    db_user: User,
    db_order: Order,
    db_payment: Optional[Payment],
    allow_debt: bool,
    admin: Optional[str] = None,
) -> Callable[[], None]:
    """Credit a paid payment and charge a paid order in one balance change.

    Never commits; returns what tells the customer, to call after the commit.
    """
    credit = debit = 0
    payment_text = ""
    if db_payment is not None and db_payment.status == PaymentStatus.paid:
        credit = db_payment.total
    if credit > 0:
        payment_text = messages.PAYMENT_PAID_DESCRIPTION.format(
            method=PAYMENT_METHODS[db_payment.method.value], id=db_payment.id
        )
        db.add(
            Transaction(
                user_id=db_user.id,
                payment_id=db_payment.id,
                payment_account_id=db_payment.payment_account_id,
                description=payment_text,
                amount=credit,
                type=TransactionType.payment,
                created_by=admin,
            )
        )
    if db_order.status == OrderStatus.paid:
        debit = order_price(db_order)
    if debit > 0:
        db.add(
            Transaction(
                user_id=db_user.id,
                order_id=db_order.id,
                description=messages.ORDER_PAID_DESCRIPTION.format(id=db_order.id),
                amount=-debit,
                type=TransactionType.order,
                created_by=admin,
            )
        )

    if credit or debit:
        if not _change_balance(
            db,
            db_user.id,
            credit - debit,
            minimum=debit - credit if debit and not allow_debt else None,
        ):
            raise NoEnoughBalanceError(total=debit)
    if db_payment is not None:
        _record_new_payment(db, db_payment)
    if db_order.status == OrderStatus.paid:
        _record_order(db, "order.paid", db_order, -debit)
    else:
        _record_order(db, "order.created", db_order)
    db.flush()

    def notify():
        if credit > 0:
            _send_notification(
                db=db,
                db_user=db_user,
                type_=NotificationType.transaction,
                message=messages.TRANSACTION_DEPOSIT_NOTIFICATION.format(
                    amount=f"{credit:,}", description=payment_text
                )
                + messages.USER_BALANCE.format(balance=db_user.balance_readable),
            )
        if debit > 0:
            _send_notification(
                db=db,
                db_user=db_user,
                type_=NotificationType.order,
                message=messages.ORDER_PAID_NOTIFICATION.format(
                    title=(
                        html.escape(db_order.service.name or "")
                        if db_order.service
                        else ""
                    ),
                    id=db_order.id,
                    amount=f"{debit:,}",
                    balance=db_user.balance_readable,
                ),
            )

    return notify


class PaymentDecisionError(EloraApplicationError):
    def __init__(self, message: str):
        self._message = message
        super().__init__(message)


def _decide_bot_topup(
    db: Session,
    db_payment: Payment,
    db_user: User,
    modify: PaymentModify,
    account,
    admin: Optional[str] = None,
):
    """Panel decision on a pending bot top-up: same credit as the payment bot, one message."""
    try:
        if modify.status == PaymentStatus.paid:
            # total <= 0 is refused by approve_topup, never guessed from the submitted amount
            payment = topup_service.approve_topup(
                db,
                payment_id=db_payment.id,
                admin_id=None,  # that column holds Telegram ids; a panel user has none
                final_amount=modify.total,
                payment_account_id=None if account is None else account.id,
                verify=modify.verify,
                paid_at=modify.paid_at,
                created_by=admin,
                reviewed_by=admin,
            )
            text = topup_service.approved_text(payment)
        else:
            payment = topup_service.reject_topup(
                db, payment_id=db_payment.id, admin_id=None, reviewed_by=admin
            )
            text = topup_service.rejected_text(payment)
    except topup_service.AlreadyProcessed:
        raise PaymentPaidStatusError
    except topup_service.InvalidAmount:
        raise PaymentDecisionError(
            "Total must be greater than zero to approve a top-up"
        )
    except topup_service.NotFound:
        raise PaymentDecisionError("Payment or payment account not found")

    # committed: a failure from here on must not reach the admin, who would retry
    keyboard = None
    if modify.status == PaymentStatus.paid:
        try:
            chat_id = db_user.telegram_chat_id
            keyboard = resume.keyboard(db, chat_id) if chat_id else None
        except Exception as error:
            logger.error(f"resume keyboard failed: {error}")
            db.rollback()
    _send_notification(
        db=db,
        db_user=db_user,
        type_=NotificationType.transaction,
        message=text,
        keyboard=keyboard,
    )
    return payment


def update_payment(
    db: Session,
    db_payment: Payment,
    modify: PaymentModify,
    admin: Optional[str] = None,
):
    db_user = user_service.get_user(db=db, user_id=db_payment.user_id)
    db_payment_account = get_payment_account(db, modify.payment_account_id)

    _validate_payment(db_payment=db_payment)

    if (
        db_payment.source == topup_service.BOT_SOURCE
        and db_payment.status == PaymentStatus.pending
        and modify.status in (PaymentStatus.paid, PaymentStatus.canceled)
    ):
        return _decide_bot_topup(
            db, db_payment, db_user, modify, db_payment_account, admin
        )

    before = snapshot("payment", db_payment)
    claim = {"status": modify.status, "total": modify.total}
    if modify.status in (PaymentStatus.paid, PaymentStatus.canceled):
        claim["reviewed_by"] = admin

    # claim the row as it was read: a stale request must not credit it twice,
    # or move a paid payment back to a status that can be approved again
    claimed = db.execute(
        update(Payment)
        .where(Payment.id == db_payment.id, Payment.status == db_payment.status)
        .values(**claim)
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise PaymentPaidStatusError

    db.refresh(db_payment)  # its bank account or verify may have changed since
    # none given keeps the current one: a bot top-up cannot be approved without it
    if db_payment_account is not None:
        db_payment.payment_account_id = db_payment_account.id
    db_payment.paid_at = modify.paid_at
    # verify is on by default: editing or canceling does not confirm the money arrived
    confirms = modify.status == PaymentStatus.paid or not db_payment.verify
    db_payment.set_verify(modify.verify, admin if confirms else None)
    db_payment.total = modify.total
    changes = diff("payment", before, db_payment)

    if db_payment.status == PaymentStatus.paid:
        try:
            db.flush()
            _record_payment(
                db, "payment.paid", db_payment, db_payment.total, details=changes
            )
            process_payment(db=db, db_payment=db_payment, db_user=db_user, admin=admin)
        except Exception as error:
            db.rollback()
            traceback.print_exception(type(error), error, error.__traceback__)
            raise PaymentProcessingError
        _refresh_committed(db, db_payment)
    else:
        if db_payment.status == PaymentStatus.canceled:
            _record_payment(db, "payment.canceled", db_payment, details=changes)
        elif changes:
            _record_payment(db, "payment.edited", db_payment, details=changes)
        db.commit()
        db.refresh(db_payment)

    return db_payment


def set_payment_verify(
    db: Session, db_payment: Payment, verify: bool, admin: str
) -> Payment:
    db.refresh(db_payment, with_for_update=True)  # the first name stays
    # the name too: a bot top-up has verify on before anybody looked at it
    before = (db_payment.verify, db_payment.verified_by)
    db_payment.set_verify(verify, admin)
    if (db_payment.verify, db_payment.verified_by) != before:
        _record_payment(
            db, "payment.verified" if verify else "payment.unverified", db_payment
        )
    db.commit()
    db.refresh(db_payment)
    return db_payment


def _payment_credits(db: Session, db_payment: Payment) -> List[Transaction]:
    """What the payment put on the balance: its amount and its top-up bonus."""
    return (
        db.query(Transaction)
        .filter(Transaction.payment_id == db_payment.id)
        .order_by(Transaction.id)
        .all()
    )


def get_payment_reversal(db: Session, db_payment: Payment) -> int:
    """How much reversing the payment takes off the balance."""
    return sum(row.amount or 0 for row in _payment_credits(db, db_payment))


def reverse_payment(
    db: Session, db_payment: Payment, admin: str, reason: str
) -> Payment:
    """Undo a paid payment: one opposite row per credit, bonus included.

    The balance may go below zero; the admin saw that before confirming.
    """
    if db_payment.status != PaymentStatus.paid:
        raise PaymentNotReversibleError()

    claimed = db.execute(
        update(Payment)
        .where(Payment.id == db_payment.id, Payment.status == PaymentStatus.paid)
        .values(status=PaymentStatus.canceled, reject_reason=reason)
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise PaymentNotReversibleError()

    try:
        taken = 0
        for row in _payment_credits(db, db_payment):
            taken += row.amount or 0
            db.add(
                Transaction(
                    user_id=db_payment.user_id,
                    payment_account_id=db_payment.payment_account_id,
                    description=messages.PAYMENT_REVERSED_DESCRIPTION.format(
                        id=db_payment.id
                    ),
                    amount=-(row.amount or 0),
                    type=TransactionType.adjustment,
                    created_by=admin,
                    reason=reason,
                    reverses_transaction_id=row.id,
                )
            )
        if taken:
            _change_balance(db, db_payment.user_id, -taken)
        _record_payment(
            db, "payment.reversed", db_payment, -taken, details={"reason": reason}
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    logger.info(f"Payment {db_payment.id} reversed by {admin}, taken {taken}")

    db_user = user_service.get_user(db, db_payment.user_id)
    _refresh_committed(db, db_payment, *([db_user] if db_user else []))
    if db_user is not None:
        _send_notification(
            db=db,
            db_user=db_user,
            type_=NotificationType.transaction,
            message=messages.PAYMENT_REVERSED_NOTIFICATION.format(
                id=db_payment.id,
                change=(
                    messages.PAYMENT_REVERSED_CHANGE.format(amount=f"{taken:,}")
                    if taken
                    else ""
                ),
                reason=html.escape(reason),
                balance=db_user.balance_readable,
            ),
        )

    return db_payment


def get_payments(
    db: Session,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
    sort: Optional[List[PaymentSortingOptions]] = [PaymentSortingOptions["-modified"]],
    return_with_count: bool = True,
    order_id: int = 0,
    user_id: int = 0,
    method: PaymentMethod = None,
    status: PaymentStatus = None,
    verify: Optional[bool] = None,
    payment_account_id: int = 0,
    start_date: Optional[datetime.datetime] = None,
    end_date: Optional[datetime.datetime] = None,
    q: str = None,
) -> Tuple[List[Payment], int]:
    # for Payment.reversed
    query = db.query(Payment).options(selectinload(Payment.transactions))

    if user_id > 0:
        query = query.filter(Payment.user_id == user_id)

    if order_id > 0:
        query = query.filter(Payment.order_id == order_id)

    if payment_account_id > 0:
        query = query.filter(Payment.payment_account_id == payment_account_id)

    if method:
        query = query.filter(Payment.method == method)

    if status:
        query = query.filter(Payment.status == status)

    if verify is not None:
        # as in the panel: a bot top-up starts with verify on, before anybody looked at it
        confirmed = Payment.verify.is_(True) & (
            Payment.verified_by.isnot(None) | (Payment.status == PaymentStatus.paid)
        )
        query = query.filter(confirmed if verify else ~confirmed)

    if start_date:
        query = query.filter(Payment.paid_at >= start_date)

    if end_date:
        query = query.filter(Payment.paid_at <= end_date)

    if q:
        query = query.filter(
            or_(
                cast(Payment.id, String).ilike(f"%{q}%"),
            )
        )
    return _get_query_result(limit, offset, query, return_with_count, sort)


def get_payment(db: Session, payment_id: int):
    return db.query(Payment).filter(Payment.id == payment_id).first()


def process_payment(
    db: Session, db_payment: Payment, db_user: User, admin: Optional[str] = None
):
    if db_payment.status == PaymentStatus.paid:
        transaction = TransactionCreate(
            user_id=db_user.id,
            description=messages.PAYMENT_PAID_DESCRIPTION.format(
                method=PAYMENT_METHODS[db_payment.method.value], id=db_payment.id
            ),
            amount=db_payment.total,
            type=TransactionType.payment,
        )

        create_transaction(
            db,
            db_payment=db_payment,
            db_user=db_user,
            transaction=transaction,
            admin=admin,
        )


def _validate_payment(db_payment: Payment, payment: Optional[PaymentModify] = None):
    if db_payment.status != PaymentStatus.pending:
        raise PaymentPaidStatusError


def _get_query_result(limit, offset, query, return_with_count, sort):
    if sort:
        query = query.order_by(*(opt.value for opt in sort))
    count = query.count()
    if offset:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)
    if return_with_count:
        return query.all(), count
    else:
        return query.all()


def _record_payment_account(
    db: Session, action: str, db_account: PaymentAccount, changes: Optional[dict] = None
) -> None:
    # never the card or its owner
    record(
        db,
        action,
        summary=f"Bank account {db_account.id} {action.split('.')[1]}, "
        f"{db_account.bank_name or '-'}",
        details={"payment_account_id": db_account.id, **(changes or {})},
    )


def create_payment_account(db: Session, account: PaymentAccountCreate, db_user: User):
    db_account = PaymentAccount(
        user_id=db_user.id,
        card_number=account.card_number,
        account_number=account.account_number,
        bank_name=account.bank_name,
        shaba=account.shaba,
        owner_name=account.owner_name,
        owner_family=account.owner_family,
        enable=account.enable,
        min_payment_for_bot=account.min_payment_for_bot,
        max_daily_transactions=account.max_daily_transactions,
        min_payment_amount=account.min_payment_amount,
        max_daily_amount=account.max_daily_amount,
        payment_notice=account.payment_notice,
        bonus_threshold=account.bonus_threshold,
        bonus_percent=account.bonus_percent,
    )

    db.add(db_account)
    db.flush()
    _record_payment_account(db, "payment_account.created", db_account)
    db.commit()
    db.refresh(db_account)
    return db_account


def update_payment_account(
    db: Session, db_account: PaymentAccount, modify: PaymentAccountModify
):
    before = snapshot("payment_account", db_account)
    for key, value in modify.dict(exclude_unset=True).items():
        setattr(db_account, key, value)

    changes = diff("payment_account", before, db_account)
    if changes:
        _record_payment_account(db, "payment_account.edited", db_account, changes)

    db.commit()
    db.refresh(db_account)
    return db_account


def get_payment_account(db: Session, account_id: int):
    return db.query(PaymentAccount).filter(PaymentAccount.id == account_id).first()


def get_payment_accounts(
    db: Session,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
    user_id: int = 0,
    enable: Optional[bool] = None,
    q: Optional[str] = None,
) -> Tuple[List[PaymentAccount], int]:
    query = db.query(PaymentAccount)

    if user_id > 0:
        query = query.filter(PaymentAccount.user_id == user_id)

    if enable is not None:
        query = query.filter(PaymentAccount.enable == enable)

    if q:
        query = query.filter(
            or_(
                PaymentAccount.card_number.ilike(f"%{q}%"),
                PaymentAccount.account_number.ilike(f"%{q}%"),
                PaymentAccount.owner_name.ilike(f"%{q}%"),
                PaymentAccount.owner_family.ilike(f"%{q}%"),
            )
        )

    total = query.count()

    if offset:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)

    return query.all(), total


def remove_payment_account(db: Session, db_account: PaymentAccount):
    if _has_rows(db, Payment, payment_account_id=db_account.id) or _has_rows(
        db, Transaction, payment_account_id=db_account.id
    ):
        raise HasHistoryError("This bank account has payments. Disable it instead")
    _record_payment_account(db, "payment_account.deleted", db_account)
    db.delete(db_account)
    db.commit()
    return db_account


def get_available_payment_accounts_for_bot(
    db: Session, user_id: int
) -> List[PaymentAccount]:
    user_payments, user_payments_count = get_payments(
        db=db, user_id=user_id, status=PaymentStatus.paid
    )
    user_payments_amount = sum(payment.total for payment in user_payments)
    valid_payment_accounts = []

    print(f" UP::: {user_payments_amount}")

    payment_accounts, count = get_payment_accounts(db=db, enable=True)

    for payment_account in payment_accounts:
        if (
            payment_account.min_payment_for_bot > 0
            and user_payments_amount < payment_account.min_payment_for_bot
        ):
            continue
        valid_payment_accounts.append(payment_account)

    return valid_payment_accounts


def _send_notification(
    db,
    db_user: User,
    message: str,
    type_: NotificationType,
    level: int = 0,
    keyboard=None,
):
    try:
        create_notification(
            db=db,
            db_user=db_user,
            notification=NotificationCreate(
                user_id=db_user.id,
                approve=True,
                # NotificationCreate takes the JSON text; create_notification decodes it
                keyboard=json.dumps(keyboard) if keyboard else None,
                message=message,
                level=level,
                type=type_,
            ),
        )
    except Exception as ex:
        # no traceback: SQLAlchemy errors echo the statement parameters, which hold the message
        logger.error(f"notification not saved: {type(ex).__name__}")
        # every caller has committed by now; leave the session usable for them
        db.rollback()
