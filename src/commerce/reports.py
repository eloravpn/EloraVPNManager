"""What the books say: a customer's statement and the money report. Read-only.

A period includes its start and excludes its end, so periods next to each other
miss nothing and count nothing twice.
"""

import html
import re
from datetime import datetime
from typing import List, Optional

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.orm import Session, aliased

from src.commerce.models import Order, Payment, PaymentAccount, Transaction
from src.commerce.schemas import TransactionType
from src.discount.models import DiscountCode, DiscountUse
from src.discount.rules import PURCHASE_STATUSES
from src.users.models import User


def booked_as():
    """The type a transaction counts as: a reversal counts as what it undoes."""
    undone = Transaction.__table__.alias("undone")
    return func.coalesce(
        select(undone.c.type)
        .where(undone.c.id == Transaction.reverses_transaction_id)
        .correlate(Transaction)
        .scalar_subquery(),
        Transaction.type,
    )


def reason_text(row: Transaction) -> str:
    """Rows without a reason have only the HTML the customer was sent."""
    text = re.sub(r"<[^>]*>", "", row.description or "")
    return row.reason or html.unescape(text).strip()


def _booked_by(row: Transaction, reviewer: Optional[int]) -> Optional[str]:
    # a top-up approved in the bot keeps its admin on the payment
    return row.created_by or (f"Telegram {reviewer}" if reviewer else None)


def _period(column, start: Optional[datetime], end: Optional[datetime]) -> list:
    # the column allows NULL: such a row is older than everything else
    when = func.coalesce(column, datetime(1970, 1, 1))
    return [
        *([] if start is None else [when >= start]),
        *([] if end is None else [when < end]),
    ]


def get_statement(
    db: Session,
    db_user: User,
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
) -> dict:
    mine = Transaction.user_id == db_user.id
    opening = 0
    if start is not None:
        opening = int(
            db.query(func.coalesce(func.sum(Transaction.amount), 0))
            .filter(mine, *_period(Transaction.created_at, None, start))
            .scalar()
        )
    running = opening
    rows = []
    # shortcut: not paged, page it when one customer has many thousands of rows
    for row, reviewer in (
        db.query(Transaction, Payment.reviewed_by_admin_id)
        .outerjoin(Payment, Payment.id == Transaction.payment_id)
        .filter(mine, *_period(Transaction.created_at, start, end))
        .order_by(
            func.coalesce(Transaction.created_at, datetime(1970, 1, 1)), Transaction.id
        )
    ):
        running += row.amount or 0
        rows.append(
            {
                "id": row.id,
                "created_at": row.created_at,
                "type": row.type,
                "reason": reason_text(row),
                "amount": row.amount or 0,
                "balance": running,
                "created_by": _booked_by(row, reviewer),
                "order_id": row.order_id,
                "payment_id": row.payment_id,
            }
        )
    # read together: a payment booked in between would look like a difference
    ledger = (
        select(func.coalesce(func.sum(Transaction.amount), 0))
        .where(mine)
        .scalar_subquery()
    )
    balance, booked = (
        db.query(func.coalesce(User.balance, 0), ledger)
        .filter(User.id == db_user.id)
        .one()
    )
    return {
        "user_id": db_user.id,
        "name": db_user.plain_name or db_user.username,
        "opening": opening,
        "rows": rows,
        "closing": running,
        "balance": balance,
        "difference": balance - int(booked),
    }


def set_paid_amounts(db: Session, orders: List[Order]) -> None:
    """What is charged on each order and not given back, in one query for all.

    A payment linked to an order only fills the balance, so it does not count.
    """
    booked = dict(
        db.query(Transaction.order_id, func.sum(Transaction.amount))
        .filter(Transaction.order_id.in_([order.id for order in orders]))
        .group_by(Transaction.order_id)
        .all()
    )
    for order in orders:
        order.paid_amount = -int(booked.get(order.id) or 0)


def get_order_details(db: Session, db_order: Order) -> dict:
    set_paid_amounts(db, [db_order])
    payments = (
        db.query(Payment)
        .filter(Payment.order_id == db_order.id)
        .order_by(Payment.created_at, Payment.id)
        .all()
    )
    # a payment's own row names the payment only, and a reversal only what it undoes
    undone = aliased(Transaction)
    payment_ids = [payment.id for payment in payments]
    ours = [
        or_(row.order_id == db_order.id, row.payment_id.in_(payment_ids))
        for row in (Transaction, undone)
    ]
    transactions = (
        db.query(Transaction, Payment.reviewed_by_admin_id)
        .outerjoin(Payment, Payment.id == Transaction.payment_id)
        .filter(
            or_(
                ours[0],
                Transaction.reverses_transaction_id.in_(
                    select(undone.id).where(ours[1])
                ),
            )
        )
        .order_by(Transaction.created_at, Transaction.id)
    )
    code = (
        db.query(DiscountUse, DiscountCode.code)
        .join(DiscountCode, DiscountCode.id == DiscountUse.code_id)
        .filter(DiscountUse.order_id == db_order.id)
        .first()
    )
    return {
        "order": db_order,
        "payments": [
            {
                "id": row.id,
                "created_at": row.created_at,
                "paid_at": row.paid_at,
                "total": row.total,
                "status": row.status,
                "method": row.method,
                "bank_name": getattr(row.payment_account, "bank_name", None),
                "card_number": getattr(row.payment_account, "card_number", None),
                "verified_by": row.verified_by,
            }
            for row in payments
        ],
        "transactions": [
            {
                "id": row.id,
                "created_at": row.created_at,
                "type": row.type,
                "reason": reason_text(row),
                "amount": row.amount or 0,
                "created_by": _booked_by(row, reviewer),
                "payment_id": row.payment_id,
            }
            for row, reviewer in transactions
        ],
        "code": code
        and {
            "code": code[1],
            "amount": code[0].code_discount,
            "created_at": code[0].created_at,
            "returned_at": code[0].returned_at,
        },
    }


def get_money_report(
    db: Session, start: Optional[datetime] = None, end: Optional[datetime] = None
) -> dict:
    period = _period(Transaction.created_at, start, end)
    amount, kind = Transaction.amount, booked_as()

    def line(*where):
        return func.coalesce(func.sum(case((and_(*where), amount), else_=0)), 0)

    sales, refunds, bonuses, adjustments = (
        int(value)
        for value in db.query(
            line(kind == TransactionType.order, amount < 0),
            line(kind == TransactionType.order, amount > 0),
            line(kind == TransactionType.bonus),
            line(kind == TransactionType.adjustment),
        )
        .filter(*period)
        .one()
    )

    received = (
        db.query(Transaction.payment_account_id, func.coalesce(func.sum(amount), 0))
        .filter(kind == TransactionType.payment, *period)
        .group_by(Transaction.payment_account_id)
        .all()
    )
    accounts = {
        account.id: account
        for account in db.query(PaymentAccount).filter(
            PaymentAccount.id.in_([account_id for account_id, _ in received])
        )
    }
    by_account = [
        {
            "payment_account_id": account_id,
            "amount": int(total),
            **{
                name: getattr(accounts.get(account_id), name, None)
                for name in ("bank_name", "card_number", "owner_name", "owner_family")
            },
        }
        for account_id, total in sorted(received, key=lambda row: -row[1])
    ]

    total_received = sum(row["amount"] for row in by_account)
    change = total_received + sales + refunds + bonuses + adjustments

    customer = (
        select(Transaction.user_id, func.sum(amount).label("balance"))
        .where(*_period(Transaction.created_at, None, end))
        .group_by(Transaction.user_id)
        .subquery()
    )
    owner, balance = customer.c.user_id, customer.c.balance

    def balances(*where):
        return func.coalesce(func.sum(case((and_(*where), balance), else_=0)), 0)

    credit, debt, without_customer = (
        int(value)
        for value in db.query(
            balances(owner.isnot(None), balance > 0),
            balances(owner.isnot(None), balance < 0),
            balances(owner.is_(None)),
        ).one()
    )
    closing = credit + debt + without_customer

    return {
        "received_by_account": by_account,
        "received": total_received,
        "sales": sales,
        "refunds": refunds,
        "bonuses": bonuses,
        "adjustments": adjustments,
        "opening": closing - change,
        "change": change,
        "closing": closing,
        "discounts": _discounts(db, start, end),
        "customer_credit": credit,
        "customer_debt": debt,
        "without_customer": without_customer,
    }


def _discounts(db: Session, start: Optional[datetime], end: Optional[datetime]) -> int:
    """Taken off the orders charged in the period, and off free ones made in it."""
    price = func.coalesce(Order.total, 0)
    discount = func.coalesce(Order.total_discount_amount, 0)
    charged = exists().where(
        Transaction.order_id == Order.id,
        Transaction.type == TransactionType.order,
        Transaction.amount < 0,
        *_period(Transaction.created_at, start, end),
    )
    # an order discounted to 0 is never charged, so it has no transaction
    free = and_(
        Order.status.in_(PURCHASE_STATUSES),
        price <= discount,
        *_period(Order.created_at, start, end),
    )
    given = case((discount > price, price), else_=discount)  # old rows had no limit
    return int(
        db.query(func.coalesce(func.sum(given), 0)).filter(or_(charged, free)).scalar()
    )
