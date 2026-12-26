from datetime import datetime, timedelta
from typing import Callable, List, Optional, Tuple, Union

from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from src.activity.actor import Actor
from src.activity.service import record_now
from src.admins import audit
from src.admins.models import AdminAccount, AdminAuditLog, AdminLinkCode, AdminRole
from src.admins.passwords import (
    check_password,
    hash_password,
    password_problem,
    temporary_password,
)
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
    who: Union[str, int],
    address: str,
    row: Optional[AdminAccount],
    limit_username: bool = True,
) -> None:
    """Counts a password about to be checked, or refuses to check it."""
    attempt = throttle.begin(who, address, limit_username=limit_username)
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
    # the database may match spellings that Python keeps apart: one limit for all
    name = row.username if row else username
    # Strangers must not be able to keep an admin out by using up the limit that
    # counts all addresses. A temporary password is random: it cannot be guessed.
    trusted = row is not None and (
        row.must_change_password or _signed_in_from(db, row.id, address)
    )
    _count_try(db, name, address, row, limit_username=not trusted)

    # read together with the password: if that is reset now, this session ends too
    session_version = row.session_version if row else None
    correct = check_password(password, row.hashed_password if row else None)
    if not correct or not row.enable:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    throttle.succeed(name, address, limit_username=not trusted)
    row.last_login_at = datetime.utcnow()
    audit.record(db, "sign_in", actor_id=row.id, ip=address)
    admin_id, actor = row.id, Actor("admin", row.username)
    db.commit()
    record_now("admin.signed_in", db=db, actor=actor, summary="Admin signed in")
    return create_admin_token(admin_id, session_version)


def locked_admin(db: Session, admin_id: int) -> AdminAccount:
    """The admin as saved now. Nobody else can change them until the commit.

    Whoever also changes their link codes locks the admin first: always in the
    same order, so that two requests cannot wait for each other.
    """
    row = (
        db.query(AdminAccount)
        .filter(AdminAccount.id == admin_id)
        .with_for_update(key_share=True)
        .populate_existing()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Admin not found"
        )
    return row


def confirm_password(
    db: Session, admin_id: int, password: str, address: str, *, lock: bool = False
) -> AdminAccount:
    """Asks someone who is signed in for their password again.

    lock: the password stays the confirmed one until the commit.
    400 and not 401: the panel signs out on every 401.
    """
    row = db.get(AdminAccount, admin_id)
    # counted by id, so that strangers at the sign-in page cannot use this limit up
    _count_try(db, admin_id, address, row)
    if lock:
        row = locked_admin(db, admin_id)
    if not check_password(password, row.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your current password is wrong",
        )
    throttle.succeed(admin_id, address)
    return row


def cancel_codes(db: Session, admin_id: int) -> None:
    """Without a commit. An unused code must not outlive the login that made it."""
    db.query(AdminLinkCode).filter(
        AdminLinkCode.admin_id == admin_id, AdminLinkCode.used_at.is_(None)
    ).update({"used_at": datetime.utcnow()}, synchronize_session=False)


def unlink_telegram(
    db: Session, row: AdminAccount, *, actor_id: int, ip: str
) -> Optional[int]:
    """Without a commit. Returns the Telegram ID that was linked."""
    cancel_codes(db, row.id)
    old_id = row.telegram_id
    if old_id is not None:
        row.telegram_id = None
        row.telegram_username = None
        audit.record(
            db,
            "telegram_unlinked",
            actor_id=actor_id,
            target_id=row.id,
            details={"old": old_id, "new": None},
            ip=ip,
        )
    return old_id


def end_sessions(row: AdminAccount) -> None:
    # counted by the database, so that two changes at once both count
    row.session_version = AdminAccount.session_version + 1


def first_telegram_id(setting: Optional[int]) -> Optional[int]:
    """TELEGRAM_ADMIN_ID of before admins had accounts, for the first owner."""
    return setting if setting and setting > 0 else None


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def _write(db: Session, write: Callable[[], None]) -> None:
    """A value another admin already has becomes a 409."""
    try:
        write()
    except IntegrityError as error:
        db.rollback()
        text = str(error.orig)
        for index, what in (
            ("ux_admin_username_lower", "username"),
            ("ux_admin_email_lower", "email"),
            ("ux_admin_telegram_id", "Telegram account"),
        ):
            if index in text:
                raise _conflict(f"Another admin already has this {what}")
        raise


def get_admin(db: Session, admin_id: int) -> AdminAccount:
    row = db.get(AdminAccount, admin_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Admin not found"
        )
    return row


def list_admins(db: Session) -> List[AdminAccount]:
    return db.query(AdminAccount).order_by(AdminAccount.id).all()


def _edit(db: Session, row: AdminAccount, fields: dict, actor_id: int, ip: str) -> None:
    changes = audit.differences({name: getattr(row, name) for name in fields}, fields)
    if not changes:
        return
    for name in changes:
        setattr(row, name, fields[name])
    audit.record(
        db,
        "admin_edited",
        actor_id=actor_id,
        target_id=row.id,
        details=changes,
        ip=ip,
    )


def update_profile(
    db: Session, admin_id: int, fields: dict, *, ip: str
) -> AdminAccount:
    row = get_admin(db, admin_id)
    _edit(db, row, fields, actor_id=admin_id, ip=ip)
    _write(db, db.commit)
    return row


def change_password(
    db: Session, admin_id: int, current: str, new: str, *, ip: str
) -> str:
    """Ends all sessions and returns the token of a new one."""
    row = confirm_password(db, admin_id, current, ip, lock=True)
    problem = password_problem(new, row.username)
    if problem is None and new == current:
        problem = "The new password must differ from the current one"
    if problem:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=problem)
    row.hashed_password = hash_password(new)
    row.must_change_password = False
    end_sessions(row)
    cancel_codes(db, row.id)
    audit.record(db, "password_changed", actor_id=row.id, target_id=row.id, ip=ip)
    db.flush()
    # read before the commit: a reset right after it ends this session too
    session_version = row.session_version
    db.commit()
    return create_admin_token(admin_id, session_version)


def sign_out_everywhere(db: Session, admin_id: int, *, ip: str) -> None:
    row = get_admin(db, admin_id)
    end_sessions(row)
    audit.record(db, "signed_out_everywhere", actor_id=row.id, target_id=row.id, ip=ip)
    db.commit()


def create_admin(
    db: Session, fields: dict, *, actor_id: int, ip: str
) -> Tuple[AdminAccount, str]:
    """Returns the admin and the temporary password, which is kept nowhere."""
    password = temporary_password()
    row = AdminAccount(
        **fields, hashed_password=hash_password(password), must_change_password=True
    )
    db.add(row)
    _write(db, db.flush)  # gives the id for the log
    audit.record(
        db, "admin_created", actor_id=actor_id, target_id=row.id, details=fields, ip=ip
    )
    _write(db, db.commit)
    return row, password


def _keep_an_owner(db: Session, target_id: int) -> None:
    """Locks the owners: two who demote each other at once must not both succeed."""
    owners = (
        db.query(AdminAccount)
        .filter(
            AdminAccount.role == AdminRole.owner.value, AdminAccount.enable.is_(True)
        )
        .order_by(AdminAccount.id)
        .with_for_update(key_share=True)
        .populate_existing()
        .all()
    )
    ids = [owner.id for owner in owners]
    if target_id in ids and len(ids) == 1:
        db.rollback()  # releases the lock
        raise _conflict("At least one enabled owner is needed")


def change_admin(
    db: Session, admin_id: int, fields: dict, *, actor_id: int, ip: str
) -> AdminAccount:
    """fields: only what was sent. A changed role must have been confirmed."""
    fields = dict(fields)
    get_admin(db, admin_id)
    if fields.get("role") == AdminRole.admin.value or fields.get("enable") is False:
        _keep_an_owner(db, admin_id)
    row = locked_admin(db, admin_id)
    role = fields.pop("role", row.role)
    enable = fields.pop("enable", row.enable)
    if admin_id == actor_id and (role, enable) != (row.role, row.enable):
        db.rollback()
        raise _conflict("You cannot disable yourself or change your own role")

    log = {"actor_id": actor_id, "target_id": admin_id, "ip": ip}
    _edit(db, row, fields, actor_id=actor_id, ip=ip)
    if role != row.role:
        audit.record(db, "role_changed", details={"old": row.role, "new": role}, **log)
        row.role = role
    if enable != row.enable:
        row.enable = enable
        audit.record(db, "admin_enabled" if enable else "admin_disabled", **log)
        if not enable:
            end_sessions(row)
            cancel_codes(db, admin_id)
    _write(db, db.commit)
    return row


def reset_password(
    db: Session, admin_id: int, *, actor_id: int, ip: str
) -> Tuple[AdminAccount, str, Optional[int]]:
    """Returns the admin, the temporary password and the unlinked Telegram ID.

    Whoever knew the old password may have linked their own Telegram.
    """
    if admin_id == actor_id:
        raise _conflict("Change your own password in your profile")
    password = temporary_password()
    hashed_password = hash_password(password)
    row = locked_admin(db, admin_id)
    row.hashed_password = hashed_password
    row.must_change_password = True
    end_sessions(row)
    audit.record(db, "password_reset", actor_id=actor_id, target_id=admin_id, ip=ip)
    old_id = unlink_telegram(db, row, actor_id=actor_id, ip=ip)
    db.commit()
    return row, password, old_id


def list_activity(
    db: Session, *, offset: int, limit: int, admin_id: Optional[int] = None
) -> Tuple[List[dict], int]:
    actor, target = aliased(AdminAccount), aliased(AdminAccount)
    query = db.query(AdminAuditLog)
    if admin_id is not None:
        query = query.filter(
            or_(AdminAuditLog.actor_id == admin_id, AdminAuditLog.target_id == admin_id)
        )
    total = query.count()
    rows = (
        query.outerjoin(actor, actor.id == AdminAuditLog.actor_id)
        .outerjoin(target, target.id == AdminAuditLog.target_id)
        .with_entities(AdminAuditLog, actor.username, target.username)
        .order_by(AdminAuditLog.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    activity = [
        {
            "id": row.id,
            "created_at": row.created_at,
            "actor": actor_name,
            "target": target_name,
            "action": row.action,
            "details": row.details,
            "ip": row.ip,
        }
        for row, actor_name, target_name in rows
    ]
    return activity, total
