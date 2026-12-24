"""The plan a customer was buying when their balance ran out, kept until a top-up is approved."""

from __future__ import annotations

from typing import List, Optional

from sqlalchemy.orm import Session

from src.topup import flow
from src.topup.messenger import Button

ROLE = "resume"
STEP = "PLAN"
START_PREFIX = (
    "tu:start:"  # tu:start:<service_id>:<account_id>, account_id 0 = a new service
)
BUY_PREFIX = "tu:buy:"  # tu:buy:<service_id>:<account_id>
CONTINUE_PURCHASE = "🛍 ادامه خرید"


def remember(db: Session, chat_id: int, service_id: int, account_id: int = 0) -> None:
    flow.set_step(
        db, chat_id, ROLE, STEP, {"service_id": service_id, "account_id": account_id}
    )


def forget(db: Session, chat_id: int) -> None:
    flow.clear(db, chat_id, ROLE)


def buttons(db: Session, chat_id: int) -> Optional[List[List[Button]]]:
    """The "continue purchase" button, or None. It carries no price: that is checked on tap."""
    row = flow.get_step(db, chat_id, ROLE)
    if row is None:
        return None
    plan = row.payload
    token = f"{BUY_PREFIX}{plan['service_id']}:{plan['account_id']}"
    return [[Button(CONTINUE_PURCHASE, token)]]


def keyboard(db: Session, chat_id: int) -> Optional[List[List[dict]]]:
    """The same button in the form a stored notification takes."""
    rows = buttons(db, chat_id)
    return rows and [
        [{"text": b.label, "callback_data": b.token} for b in r] for r in rows
    ]
