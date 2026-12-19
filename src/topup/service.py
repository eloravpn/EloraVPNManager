from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import delete, func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.commerce.models import Payment, PaymentAccount, Transaction
from src.commerce.schemas import PaymentMethod, PaymentStatus, TransactionType
from src.topup.bonus import BonusRule, calculate_bonus
from src.topup import messages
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
    if account is None:
        raise NotFound()
    bonus = calculate_bonus(amount, BonusRule(account.bonus_threshold, account.bonus_percent))
    return {"amount": amount, "bonus": bonus, "credited": amount + bonus}


def approve_topup(
    db: Session,
    *,
    payment_id: int,
    admin_id: Optional[int],
    final_amount: Optional[int] = None,
    payment_account_id: Optional[int] = None,
    verify: Optional[bool] = None,
    paid_at: Optional[datetime] = None,
) -> Payment:
    """Approve and credit exactly once. final_amount=None approves as submitted.

    payment_account_id, verify and paid_at (web panel only) are written by the claim
    itself; the bonus rule comes from the account the payment ends up on.
    """
    payment, account = _load_pending(db, payment_id)
    if payment_account_id is not None:
        account = db.get(PaymentAccount, payment_account_id)
    else:
        payment_account_id = payment.payment_account_id
    if account is None:  # no bonus rule to apply, and no account to guess
        raise NotFound()
    amount = payment.submitted_amount if final_amount is None else final_amount
    if amount is None or amount <= 0:
        raise InvalidAmount()

    rule = BonusRule(account.bonus_threshold, account.bonus_percent)
    bonus = calculate_bonus(amount, rule)
    now = datetime.utcnow()
    extra = {} if verify is None else {"verify": verify}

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
            paid_at=paid_at or now,
            payment_account_id=payment_account_id,
            **extra,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise AlreadyProcessed(_status_of(db, payment_id))

    db.add(Transaction(
        user_id=payment.user_id, payment_id=payment_id,
        payment_account_id=payment_account_id,
        amount=amount, type=TransactionType.payment,
        description=f"شارژ #{payment_id}",
    ))
    if bonus:
        db.add(Transaction(
            user_id=payment.user_id, payment_id=payment_id,
            payment_account_id=payment_account_id,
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
    db: Session, *, payment_id: int, admin_id: Optional[int], reason: Optional[str] = None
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
    payment = db.get(Payment, payment_id)
    db.refresh(payment)  # sessions that keep rows after commit would return PENDING
    return payment


def _status_of(db: Session, payment_id: int) -> str:
    payment = db.get(Payment, payment_id)
    return payment.status.value if payment else "NOT_FOUND"


def approved_text(payment: Payment) -> str:
    """Customer message for an approved top-up (adjusted wording if the amount changed)."""
    values = dict(
        id=payment.id, amount=f"{payment.total:,}", bonus=f"{payment.bonus_amount:,}",
        credited=f"{payment.total + payment.bonus_amount:,}",
    )
    if payment.total != payment.submitted_amount:
        return messages.ADJUSTED.format(submitted=f"{payment.submitted_amount:,}", **values)
    return messages.APPROVED.format(**values)


def rejected_text(payment: Payment, reason: Optional[str] = None) -> str:
    return messages.REJECTED.format(
        id=payment.id, reason=messages.REJECT_REASON.format(reason=reason) if reason else ""
    )
