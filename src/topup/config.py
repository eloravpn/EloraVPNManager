from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from src.activity.changes import diff, snapshot
from src.activity.service import record
from src.commerce.models import PaymentAccount
from src.topup import service
from src.topup.audit import BonusAuditLog


def record_edit(db: Session, before: dict, account: PaymentAccount) -> None:
    """`before` is the snapshot taken before the edit. Never commits."""
    changes = diff("payment_account", before, account)
    if changes:
        record(
            db,
            "payment_account.edited",
            summary=f"Bank account {account.id} edited, {account.bank_name or '-'}",
            details={"payment_account_id": account.id, **changes},
        )


def set_bonus_rule(
    db: Session,
    *,
    account_id: int,
    threshold: Optional[int],
    percent: Optional[int],
    admin_id: int,
    admin_username: Optional[str] = None,
) -> PaymentAccount:
    """Set one account's bonus rule and audit the change in the same commit."""
    if threshold is not None and threshold < 0:
        raise service.InvalidBonusRule("threshold must be >= 0")
    if percent is not None and not 0 <= percent <= 100:
        raise service.InvalidBonusRule("percent must be between 0 and 100")

    account = db.get(PaymentAccount, account_id)
    if account is None:
        raise service.NotFound()

    before = snapshot("payment_account", account)
    old = {"threshold": account.bonus_threshold, "percent": account.bonus_percent}
    account.bonus_threshold = threshold
    account.bonus_percent = percent
    db.add(
        BonusAuditLog(
            admin_id=admin_id,
            admin_username=admin_username,
            entity="payment_account",
            entity_id=account_id,
            action="bonus_update",
            old_value=old,
            new_value={"threshold": threshold, "percent": percent},
        )
    )
    record_edit(db, before, account)
    db.commit()
    db.refresh(account)
    return account
