"""One-time codes that link a Telegram account to an admin.

Whoever opens the link in the bot becomes this admin there, so a code is random,
short-lived and usable once, and the database keeps only its hash.
"""

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import NamedTuple, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.admins import audit, service
from src.admins.models import AdminAccount, AdminLinkCode

CODE_LIFETIME = timedelta(minutes=10)


class BadCode(Exception):
    """Unknown, used, cancelled or expired. The bot does not say which."""


class AlreadyLinked(Exception):
    """This Telegram account belongs to another admin."""


class LinkChange(NamedTuple):
    admin_id: int
    username: str
    old_id: Optional[int]
    new_id: Optional[int]


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def create_code(
    db: Session, admin_id: int, *, confirmed: Optional[Tuple[int, int]] = None
) -> str:
    """confirmed: who gave their password for this, and their session_version then."""
    # Locked, so that two requests at once cannot leave two codes that work, and a
    # password reset cannot slip in between. Owners first, as in _keep_an_owner.
    actor_id, session_version = confirmed or (admin_id, None)
    rows = {
        row.id: row
        for row in db.query(AdminAccount)
        .filter(AdminAccount.id.in_((admin_id, actor_id)))
        .order_by(AdminAccount.role.desc(), AdminAccount.id)
        .with_for_update(key_share=True)
        .populate_existing()
    }
    if confirmed and rows[actor_id].session_version != session_version:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has ended. Sign in again.",
        )
    if not rows[admin_id].enable:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="This admin is disabled"
        )
    service.cancel_codes(db, admin_id)
    code = secrets.token_urlsafe(16)
    db.add(
        AdminLinkCode(
            admin_id=admin_id,
            code_hash=_hash(code),
            expires_at=datetime.utcnow() + CODE_LIFETIME,
        )
    )
    db.commit()
    return code


def redeem(
    db: Session, code: str, telegram_id: int, telegram_username: Optional[str]
) -> LinkChange:
    now = datetime.utcnow()
    code_hash = _hash(code)
    owner = (
        db.query(AdminLinkCode.admin_id)
        .filter(AdminLinkCode.code_hash == code_hash)
        .first()
    )
    if owner is None:
        raise BadCode
    row = service.locked_admin(db, owner.admin_id)
    # one conditional update: of two who use the code at once, only one gets it
    taken = (
        db.query(AdminLinkCode)
        .filter(
            AdminLinkCode.code_hash == code_hash,
            AdminLinkCode.used_at.is_(None),
            AdminLinkCode.expires_at > now,
        )
        .update({"used_at": now}, synchronize_session=False)
    )
    if not taken or not row.enable:
        db.rollback()
        raise BadCode

    change = LinkChange(row.id, row.username, row.telegram_id, telegram_id)
    row.telegram_id = telegram_id
    row.telegram_username = telegram_username
    audit.record(
        db,
        "telegram_linked",
        actor_id=row.id,
        target_id=row.id,
        details={"old": change.old_id, "new": telegram_id},
    )
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()  # also gives the code back
        if "telegram_id" in str(error.orig):
            raise AlreadyLinked
        raise
    return change


def unlink(db: Session, admin_id: int, *, actor_id: int, ip: str) -> LinkChange:
    row = service.locked_admin(db, admin_id)
    username = row.username
    old_id = service.unlink_telegram(db, row, actor_id=actor_id, ip=ip)
    db.commit()
    return LinkChange(admin_id, username, old_id, None)
