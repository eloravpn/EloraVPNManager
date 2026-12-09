from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import delete, func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.commerce.models import Payment, PaymentAccount, Transaction
from src.commerce.schemas import PaymentMethod, PaymentStatus, TransactionType
from src.topup.bonus import BonusRule, calculate_bonus
from src.topup.flow import FlowState
from src.users.models import User

BOT_SOURCE = "BOT_TOPUP"


class TopupError(Exception):
    pass


class InvalidAmount(TopupError):
    pass


class NotFound(TopupError):
    pass


class StaleStep(TopupError):
    """Customer step changed underneath us: duplicate or retried update."""


class OpenTopupExists(TopupError):
    pass


class InvalidBonusRule(TopupError):
    pass


class AlreadyProcessed(TopupError):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


def has_open_topup(db: Session, user_id: int) -> bool:
    return (
        db.query(Payment.id)
        .filter(
            Payment.user_id == user_id,
            Payment.source == BOT_SOURCE,
            Payment.status == PaymentStatus.pending,
        )
        .first()
        is not None
    )


def submit_topup(
    db: Session,
    *,
    chat_id: int,
    user_id: int,
    account_id: int,
    submitted_amount: int,
    receipt_file_id: str,
    receipt_fingerprint: str,
) -> Payment:
    if submitted_amount <= 0:
        raise InvalidAmount()

    consumed = db.execute(
        delete(FlowState).where(
            FlowState.chat_id == chat_id,
            FlowState.role == "customer",
            FlowState.step == "UPLOAD_RECEIPT",
        )
    ).rowcount
    if consumed != 1:
        db.rollback()
        raise StaleStep()

    payment = Payment(
        user_id=user_id,
        payment_account_id=account_id,
        method=PaymentMethod.money_order,
        source=BOT_SOURCE,
        status=PaymentStatus.pending,
        submitted_amount=submitted_amount,
        total=0,
        receipt_file_id=receipt_file_id,
        receipt_fingerprint=receipt_fingerprint,
        paid_at=datetime.utcnow(),
    )
    db.add(payment)
    try:
        db.commit()
    except IntegrityError:  # partial unique index: one open bot top-up per user
        db.rollback()  # also restores the flow_state row
        raise OpenTopupExists()
    db.refresh(payment)
    return payment


def _load_pending(db: Session, payment_id: int) -> tuple[Payment, PaymentAccount]:
    payment = db.get(Payment, payment_id)
    if payment is None or payment.source != BOT_SOURCE:
        raise NotFound()
    if payment.status != PaymentStatus.pending:
        raise AlreadyProcessed(payment.status.value)
    account = db.get(PaymentAccount, payment.payment_account_id)
    return payment, account


def preview_approval(db: Session, *, payment_id: int, amount: int) -> dict:
    """Read-only. Shows what approving `amount` would credit."""
    if amount <= 0:
        raise InvalidAmount()
    _, account = _load_pending(db, payment_id)
    bonus = calculate_bonus(amount, BonusRule(account.bonus_threshold, account.bonus_percent))
    return {"amount": amount, "bonus": bonus, "credited": amount + bonus}


def approve_topup(
    db: Session,
    *,
    payment_id: int,
    admin_id: int,
    final_amount: Optional[int] = None,
) -> Payment:
    """Approve and credit exactly once. final_amount=None approves as submitted."""
    payment, account = _load_pending(db, payment_id)
    amount = payment.submitted_amount if final_amount is None else final_amount
    if amount is None or amount <= 0:
        raise InvalidAmount()

    rule = BonusRule(account.bonus_threshold, account.bonus_percent)
    bonus = calculate_bonus(amount, rule)
    now = datetime.utcnow()

    # The claim: only one caller can flip pending -> paid.
    claimed = db.execute(
        update(Payment)
        .where(
            Payment.id == payment_id,
            Payment.source == BOT_SOURCE,
            Payment.status == PaymentStatus.pending,
        )
        .values(
            status=PaymentStatus.paid,
            total=amount,
            bonus_amount=bonus,
            bonus_threshold_applied=rule.threshold,
            bonus_percent_applied=rule.percent,
            reviewed_by_admin_id=admin_id,
            reviewed_at=now,
            paid_at=now,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise AlreadyProcessed(_status_of(db, payment_id))

    db.add(Transaction(
        user_id=payment.user_id, payment_id=payment_id,
        payment_account_id=payment.payment_account_id,
        amount=amount, type=TransactionType.payment,
        description=f"شارژ #{payment_id}",
    ))
    if bonus:
        db.add(Transaction(
            user_id=payment.user_id, payment_id=payment_id,
            payment_account_id=payment.payment_account_id,
            amount=bonus, type=TransactionType.bonus,
            description=f"بونس شارژ #{payment_id}",
        ))
    # Atomic balance update in SQL, not read-modify-write in Python.
    db.execute(
        update(User)
        .where(User.id == payment.user_id)
        .values(balance=func.coalesce(User.balance, 0) + amount + bonus)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    db.refresh(payment)
    return payment


def adjust_and_approve(
    db: Session, *, payment_id: int, admin_id: int, new_amount: int
) -> Payment:
    """Adjust = approve with a corrected amount. Bonus is recomputed on it."""
    if new_amount <= 0:
        raise InvalidAmount()
    return approve_topup(db, payment_id=payment_id, admin_id=admin_id, final_amount=new_amount)


def reject_topup(
    db: Session, *, payment_id: int, admin_id: int, reason: Optional[str] = None
) -> Payment:
    claimed = db.execute(
        update(Payment)
        .where(
            Payment.id == payment_id,
            Payment.source == BOT_SOURCE,
            Payment.status == PaymentStatus.pending,
        )
        .values(
            status=PaymentStatus.canceled,
            reject_reason=reason,
            reviewed_by_admin_id=admin_id,
            reviewed_at=datetime.utcnow(),
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise AlreadyProcessed(_status_of(db, payment_id))
    db.commit()
    return db.get(Payment, payment_id)


def _status_of(db: Session, payment_id: int) -> str:
    payment = db.get(Payment, payment_id)
    return payment.status.value if payment else "NOT_FOUND"
