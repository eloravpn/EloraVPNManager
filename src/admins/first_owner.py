from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src import config
from src.admins import audit
from src.admins.models import AdminAccount, AdminRole
from src.admins.passwords import MAX_BYTES, hash_password
from src.logger import logger


def _any_admin(db: Session) -> bool:
    return db.query(AdminAccount.id).first() is not None


def ensure(db: Session) -> None:
    """Creates the first owner from the login in .env, once, on an empty table."""
    if _any_admin(db):
        if config.SUDOERS:
            logger.info(
                "SUDO_USERNAME and SUDO_PASSWORD are no longer used: admins are "
                "managed in the panel. You can remove both lines from .env."
            )
        return
    if not config.SUDOERS:
        logger.warning(
            "Admin login is disabled: set SUDO_PASSWORD in .env to something "
            "other than 'admin' and restart."
        )
        return
    ((username, password),) = config.SUDOERS.items()
    if len(password.encode()) > MAX_BYTES or "\0" in password:
        logger.warning(
            f"Admin login is disabled: SUDO_PASSWORD is longer than {MAX_BYTES} "
            "bytes. Set a shorter one in .env and restart."
        )
        return
    telegram_id = config.TELEGRAM_ADMIN_ID
    owner = AdminAccount(
        username=username,
        role=AdminRole.owner.value,
        hashed_password=hash_password(password),
        telegram_id=telegram_id if telegram_id and telegram_id > 0 else None,
    )
    try:
        db.add(owner)
        db.flush()
        audit.record(db, "first_owner_created", target_id=owner.id)
        db.commit()
    except IntegrityError:  # another start created it at the same moment
        db.rollback()
        return
    logger.info("Created the first owner from SUDO_USERNAME and SUDO_PASSWORD.")
