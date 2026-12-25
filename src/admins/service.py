from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from src.admins import audit
from src.admins.models import AdminAccount, AdminAuditLog
from src.admins.passwords import check_password
from src.admins.throttle import throttle
from src.utils.jwt import create_admin_token

KNOWN_ADDRESS_DAYS = 30
LONGEST_USERNAME = AdminAccount.username.type.length


def find_by_username(db: Session, username: str) -> Optional[AdminAccount]:
    # PostgreSQL refuses NUL in a text with an error
    if "\0" in username or len(username) > LONGEST_USERNAME:
        return None
    return (
        db.query(AdminAccount)
        .filter(func.lower(AdminAccount.username) == func.lower(username))
        .first()
    )


def _signed_in_from(db: Session, admin_id: int, address: str) -> bool:
    since = datetime.utcnow() - timedelta(days=KNOWN_ADDRESS_DAYS)
    return (
        db.query(AdminAuditLog.id)
        .filter(
            AdminAuditLog.actor_id == admin_id,
            AdminAuditLog.action == "sign_in",
            AdminAuditLog.created_at >= since,
            AdminAuditLog.ip == address,
        )
        .first()
        is not None
    )


def _count_try(
    db: Session,
    username: str,
    address: str,
    row: Optional[AdminAccount],
    limit_username: bool,
) -> None:
    """Counts a password about to be checked, or refuses to check it."""
    attempt = throttle.begin(username, address, limit_username=limit_username)
    if attempt.report:
        # the typed name is left out: people type their password there by mistake
        audit.record(
            db, "sign_in_throttled", actor_id=row.id if row else None, ip=address
        )
        db.commit()
    if attempt.wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many tries. Try again in {attempt.wait} seconds.",
            headers={"Retry-After": str(attempt.wait)},
        )


def sign_in(db: Session, username: str, password: str, address: str) -> str:
    """Returns a token. Unknown, wrong and disabled all get the same answer."""
    row = find_by_username(db, username)
    # Strangers must not be able to keep an admin out by using up the limit that
    # counts all addresses. A temporary password is random: it cannot be guessed.
    trusted = row is not None and (
        row.must_change_password or _signed_in_from(db, row.id, address)
    )
    _count_try(db, username, address, row, limit_username=not trusted)

    correct = check_password(password, row.hashed_password if row else None)
    if not correct or not row.enable:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    throttle.succeed(username, address, limit_username=not trusted)
    row.last_login_at = datetime.utcnow()
    audit.record(db, "sign_in", actor_id=row.id, ip=address)
    db.commit()
    return create_admin_token(row.id, row.session_version)


def confirm_password(
    db: Session, admin_id: int, password: str, address: str
) -> AdminAccount:
    """Asks someone who is signed in for their password again.

    400 and not 401: the panel signs out on every 401.
    """
    row = db.get(AdminAccount, admin_id)
    _count_try(db, row.username, address, row, limit_username=False)
    if not check_password(password, row.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your current password is wrong",
        )
    throttle.succeed(row.username, address, limit_username=False)
    return row
