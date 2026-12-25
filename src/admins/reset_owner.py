"""Lets the operator back in: python -m src.admins.reset_owner <username>

Importing src builds the app, but jobs and bots start only in its startup hooks,
so this is safe to run next to a running Elora.
"""

import sys

from sqlalchemy.orm import Session

from src import config
from src.admins import audit, service
from src.admins.models import AdminAccount, AdminRole
from src.admins.passwords import hash_password, temporary_password
from src.admins.schemas import checked_username
from src.database import GetDB


def reset_owner(db: Session, username: str) -> str:
    """Makes this admin an enabled owner and returns a temporary password.

    Creates the admin if there is none of that name. ValueError for a bad new name.
    """
    password = temporary_password()
    hashed_password = hash_password(password)
    row = service.find_by_username(db, username)
    created = row is None
    if created:
        telegram_id = None
        if db.query(AdminAccount.id).first() is None:
            telegram_id = service.first_telegram_id(config.TELEGRAM_ADMIN_ID)
        row = AdminAccount(username=checked_username(username), telegram_id=telegram_id)
        db.add(row)
    else:
        # as saved now: a change at this moment must not undo the recovery
        row = service.locked_admin(db, row.id)
        # whoever took over the account may have linked their own Telegram
        row.telegram_id = None
        row.telegram_username = None
        service.end_sessions(row)
        service.cancel_codes(db, row.id)
    row.role = AdminRole.owner.value
    row.enable = True
    row.hashed_password = hashed_password
    row.must_change_password = True
    db.flush()
    audit.record(db, "owner_recovered", target_id=row.id, details={"created": created})
    db.commit()
    return password


def main() -> int:
    if len(sys.argv) != 2:
        print(
            "Usage: python -m src.admins.reset_owner <username>",
            file=sys.stderr,
        )
        return 2
    username = sys.argv[1]
    try:
        with GetDB() as db:
            password = reset_owner(db, username)
    except ValueError as error:
        print(f"Error: the username {error}", file=sys.stderr)
        return 1
    print(f"Username:  {username}")
    print(f"Password:  {password}")
    print("This password is temporary: it must be changed after signing in.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
