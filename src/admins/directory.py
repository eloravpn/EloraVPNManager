"""Which Telegram accounts belong to an admin.

Every answer comes from the database at that moment, so a change counts at once.
Only while no admin exists at all, TELEGRAM_ADMIN_ID is still an owner.
"""

import enum
from typing import List, Optional

from sqlalchemy.orm import Session

from src import config
from src.admins import audit
from src.admins.models import AdminAccount, AdminRole
from src.database import GetDB


class AlertKind(str, enum.Enum):
    receipts = "receipts"
    messages = "messages"
    system = "system"


def _is_setting_admin(db: Session, telegram_id: int) -> bool:
    return (
        telegram_id == config.TELEGRAM_ADMIN_ID
        and db.query(AdminAccount.id).first() is None
    )


def _find(db: Session, telegram_id: Optional[int]) -> Optional[AdminAccount]:
    if not telegram_id or telegram_id < 0:
        return None
    return (
        db.query(AdminAccount)
        .filter(AdminAccount.telegram_id == telegram_id, AdminAccount.enable.is_(True))
        .first()
    )


def is_admin(telegram_id: Optional[int]) -> bool:
    if not telegram_id or telegram_id < 0:
        return False
    with GetDB() as db:
        return _find(db, telegram_id) is not None or _is_setting_admin(db, telegram_id)


def is_owner(telegram_id: Optional[int]) -> bool:
    if not telegram_id or telegram_id < 0:
        return False
    with GetDB() as db:
        row = _find(db, telegram_id)
        if row is not None:
            return row.role == AdminRole.owner.value
        return _is_setting_admin(db, telegram_id)


def username_of(telegram_id: Optional[int]) -> Optional[str]:
    with GetDB() as db:
        row = _find(db, telegram_id)
        return row.username if row is not None else None


def log_name(telegram_id: Optional[int]) -> Optional[str]:
    """The name of this admin in the activity log. None for anyone else."""
    if not telegram_id or telegram_id < 0:
        return None
    with GetDB() as db:
        row = _find(db, telegram_id)
        if row is not None:
            return row.username
        return str(telegram_id) if _is_setting_admin(db, telegram_id) else None


def _linked(db: Session) -> List[AdminAccount]:
    return (
        db.query(AdminAccount)
        .filter(AdminAccount.enable.is_(True), AdminAccount.telegram_id.isnot(None))
        .order_by(AdminAccount.id)
        .all()
    )


def _setting_ids(db: Session) -> List[int]:
    setting = config.TELEGRAM_ADMIN_ID
    if setting and setting > 0 and _is_setting_admin(db, setting):
        return [setting]
    return []


def linked_ids(owners_only: bool = False) -> List[int]:
    with GetDB() as db:
        linked = _linked(db)
        if not linked:
            return _setting_ids(db)
        return [
            r.telegram_id
            for r in linked
            if not owners_only or r.role == AdminRole.owner.value
        ]


def recipients(kind: AlertKind) -> List[int]:
    """Who gets this kind of alert. A payment or a failure must not wait unseen, so
    owners get those when nobody wants them."""
    with GetDB() as db:
        linked = _linked(db)
        if not linked:
            return _setting_ids(db)
        wanted = [r.telegram_id for r in linked if getattr(r, f"alert_{kind.value}")]
        if wanted or kind == AlertKind.messages:
            return wanted
        return [r.telegram_id for r in linked if r.role == AdminRole.owner.value]


def record_by_telegram(
    db: Session, telegram_id: int, action: str, details: Optional[dict] = None
) -> None:
    """An activity row for something done in the bot. The caller commits."""
    row = _find(db, telegram_id)
    if row is None:
        details = {**(details or {}), "telegram_id": telegram_id}
    audit.record(
        db, action, actor_id=row.id if row is not None else None, details=details
    )
