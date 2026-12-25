import json
from enum import Enum
from typing import List, Tuple, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

import src.accounts.service as account_service
import src.users.service as user_service
from src import messages
from src.accounts.models import Account
from src.activity.changes import diff, snapshot
from src.activity.service import record
from src.notification.models import Notification
from src.notification.schemas import (
    NotificationStatus,
    NotificationType,
    NotificationCreate,
    NotificationModify,
)
from src.users.models import User

NotificationSortingOptions = Enum(
    "NotificationSortingOptions",
    {
        "created": Notification.created_at.asc(),
        "-created": Notification.created_at.desc(),
        "modified": Notification.modified_at.asc(),
        "-modified": Notification.modified_at.desc(),
        "system_first": Notification.campaign_id.isnot(None).asc(),
        "type": Notification.type.asc(),
        "-type": Notification.type.desc(),
        "engine": Notification.engine.asc(),
        "-engine": Notification.engine.desc(),
        "level": Notification.level.asc(),
        "-level": Notification.level.desc(),
        "status": Notification.status.asc(),
        "-status": Notification.status.desc(),
        "approve": Notification.approve.asc(),
        "-approve": Notification.approve.desc(),
    },
)


def create_notification(
    db: Session,
    notification: NotificationCreate,
    db_account: Optional[Account] = None,
    db_user: Optional[User] = None,
):
    db_notification = Notification(
        account_id=None if db_account is None else db_account.id,
        user_id=None if db_user is None else db_user.id,
        level=notification.level,
        message=notification.message,
        details=notification.details,
        approve=notification.approve,
        status=notification.status,
        engine=notification.engine,
        type=notification.type,
        keyboard=(json.loads(notification.keyboard) if notification.keyboard else None),
        photo_url=notification.photo_url,
    )

    db.add(db_notification)
    db.commit()
    db.refresh(db_notification)
    return db_notification


def create_bulk_notification(
    db: Session,
    user_ids: Optional[List[int]],
    notification: NotificationCreate,
):
    for user_id in user_ids:
        db_notification = Notification(
            account_id=None,
            user_id=user_id,
            level=notification.level,
            message=notification.message,
            details=notification.details,
            approve=notification.approve,
            status=notification.status,
            engine=notification.engine,
            type=notification.type,
            keyboard=(
                json.loads(notification.keyboard)
                if notification.keyboard is not None
                else None
            ),
            photo_url=notification.photo_url,
        )

        db.add(db_notification)

    db.commit()


def update_status(
    db: Session,
    db_notification: Notification,
    status: NotificationStatus,
    approve: bool,
):
    db_notification.status = status.value
    db_notification.approve = approve

    db.commit()
    db.refresh(db_notification)

    return db_notification


def claim_decision(
    db: Session, notification_id: int, *, status: NotificationStatus, approve: bool
) -> bool:
    """An admin's decision about a waiting message. False when it is already decided.

    Approve with the status `sent`, before sending: a row that is pending and
    approved belongs to the notification job, which would send it a second time.
    """
    claimed = (
        db.query(Notification)
        .filter(
            Notification.id == notification_id,
            Notification.status == NotificationStatus.pending,
            or_(Notification.approve.is_(None), Notification.approve.is_(False)),
        )
        .update({"status": status, "approve": approve}, synchronize_session=False)
    )
    db.commit()
    return bool(claimed)


def get_notifications(
    db: Session,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
    sort: Optional[List[NotificationSortingOptions]] = [
        NotificationSortingOptions["-modified"]
    ],
    q: str = None,
    approve: int = -1,
    user_id: int = 0,
    account_id: int = 0,
    notification_type: NotificationType = None,
    level: int = 0,
    status: NotificationStatus = None,
    return_with_count: bool = True,
    campaign_id: int = 0,
) -> Tuple[List[Notification], int]:
    query = db.query(Notification)

    if approve >= 0:
        query = query.filter(Notification.approve == (True if approve > 0 else False))

    if account_id > 0:
        query = query.filter(Notification.account_id == account_id)

    if campaign_id > 0:
        query = query.filter(Notification.campaign_id == campaign_id)

    if user_id > 0:
        query = query.filter(Notification.user_id == user_id)

    if level > 0:
        query = query.filter(Notification.level == level)

    if notification_type:
        query = query.filter(Notification.type == notification_type)

    if status:
        query = query.filter(Notification.status == status)

    if q:
        query = query.filter(
            or_(
                Notification.message.ilike(f"%{q}%"),
                Notification.details.ilike(f"%{q}%"),
            )
        )

    if sort:
        query = query.order_by(*(opt.value for opt in sort))

    count = query.count()

    if offset:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)

    if return_with_count:
        return query.all(), count
    else:
        return query.all()


def _validate_notification(
    db: Session,
    db_user: User,
    db_notification: Notification,
    modify: NotificationModify,
):
    db_account = account_service.get_account(db=db, account_id=modify.account_id)

    if db_account and db_account.user_id != db_user.id:
        # TODO: create new exception
        raise Exception


def _record_notification(
    db: Session, action: str, row: Notification, changes: Optional[dict] = None
) -> None:
    record(
        db,
        action,
        user_id=row.user_id,
        account_id=row.account_id,
        summary=f"Notification {row.id} {action.split('.')[1]}",
        details={"notification_id": row.id, **(changes or {})},
    )


def update_notification(
    db: Session, db_notification: Notification, modify: NotificationModify
):
    db_user = user_service.get_user(db, db_notification.user_id)

    _validate_notification(
        db=db, db_user=db_user, db_notification=db_notification, modify=modify
    )

    before = snapshot("notification", db_notification)
    db_notification.account_id = modify.account_id
    db_notification.user_id = modify.user_id
    db_notification.level = modify.level
    db_notification.message = modify.message
    db_notification.approve = modify.approve
    db_notification.engine = modify.engine
    db_notification.status = modify.status
    db_notification.type = modify.type

    db_notification.keyboard = (
        json.loads(modify.keyboard) if modify.keyboard is not None else None
    )
    db_notification.photo_url = modify.photo_url

    changes = diff("notification", before, db_notification)
    if changes:
        _record_notification(db, "notification.edited", db_notification, changes)
    db.commit()
    db.refresh(db_notification)

    return db_notification


def remove_notification(db: Session, db_notification: Notification):
    _record_notification(db, "notification.deleted", db_notification)
    db.delete(db_notification)
    db.commit()
    return db_notification


def get_notification(db: Session, notification_id: int) -> Notification:
    return db.query(Notification).filter(Notification.id == notification_id).first()


def renew_keyboard(account):
    """The "renew this service" button of a reminder, as NotificationCreate takes it."""
    if getattr(account, "is_test", False):
        return None
    button = {
        "text": messages.RENEW_SERVICE_BUTTON,
        "callback_data": f"recharge_service_1:{account.id}",
    }
    return json.dumps([[button]])
