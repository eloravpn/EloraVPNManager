import datetime
import logging
from uuid import uuid4
from enum import Enum
from typing import List, Tuple, Optional

from sqlalchemy import and_, func, or_, String, cast, desc, distinct
from sqlalchemy.orm import Session

from src import config
from src.accounts.models import Account, AccountUsedTraffic
from src.activity.service import record
from src.accounts.schemas import (
    AccountCreate,
    AccountModify,
    AccountUsedTrafficResponse,
    AccountUsedTrafficReportResponse,
    AccountUedTrafficTrunc,
)
from src.hosts.models import HostZone
from src.notification.models import Notification
from src.users.models import User

AccountSortingOptions = Enum(
    "AccountSortingOptions",
    {
        "expire": Account.expired_at.asc(),
        "-expire": Account.expired_at.desc(),
        "created": Account.created_at.asc(),
        "-created": Account.created_at.desc(),
        "modified": Account.modified_at.asc(),
        "-modified": Account.modified_at.desc(),
        "used-traffic": Account.used_traffic.asc(),
        "-used-traffic": Account.used_traffic.desc(),
        "data-limit": Account.data_limit.asc(),
        "-data-limit": Account.data_limit.desc(),
        "used-traffic-percent": Account.used_traffic_percent.asc(),
        "-used-traffic-percent": Account.used_traffic_percent.desc(),
    },
)


def create_account(
    db: Session, db_user: User, account: AccountCreate, db_host_zone: HostZone = None
):
    db_account = Account(
        host_zone_id=1 if db_host_zone is None else db_host_zone.id,
        user_id=db_user.id,
        uuid=account.uuid,
        email=account.email,
        user_title=account.user_title,
        service_title=account.service_title,
        ip_limit=account.ip_limit,
        data_limit=account.data_limit,
        expired_at=account.expired_at,
        started_at=account.started_at,
        enable=account.enable,
    )

    db.add(db_account)
    db.flush()
    record(
        db,
        "account.created",
        user_id=db_account.user_id,
        account_id=db_account.id,
        summary=f"Account {db_account.email} created, {db_account.service_title or '-'}",
    )
    db.commit()
    db.refresh(db_account)
    return db_account


def create_account_used_traffic(
    db: Session, db_account: Account, download: int, upload: int
):
    db_account_used_traffic = AccountUsedTraffic(
        account_id=db_account.id,
        host_zone_id=db_account.host_zone_id,
        download=download,
        upload=upload,
    )

    db.add(db_account_used_traffic)
    db.commit()
    db.refresh(db_account_used_traffic)
    return db_account_used_traffic


def create_bulk_account_used_traffic(
    db: Session, accounts_used_traffic: List[AccountUsedTraffic]
):
    db.bulk_save_objects(accounts_used_traffic)
    db.commit()


def update_account(
    db: Session,
    db_account: Account,
    modify: AccountModify,
    db_host_zone: HostZone = None,
):

    db_account.uuid = modify.uuid
    db_account.host_zone_id = db_host_zone.id
    db_account.email = modify.email
    db_account.user_title = modify.user_title
    db_account.service_title = (
        db_account.service_title
        if modify.service_title is None
        else modify.service_title
    )
    db_account.data_limit = modify.data_limit
    db_account.ip_limit = modify.ip_limit
    db_account.started_at = modify.started_at
    db_account.expired_at = modify.expired_at
    db_account.modified_at = datetime.datetime.utcnow()

    db_account.enable = modify.enable

    db.commit()
    db.refresh(db_account)

    return db_account


def update_account_used_traffic(db: Session, db_account: Account, used_traffic: int):
    db_account.used_traffic = used_traffic

    db.commit()
    db.refresh(db_account)

    return db_account


def reset_traffic(db: Session, db_account: Account):
    db.query(Notification).filter(Notification.account_id == db_account.id).delete()

    db_account.used_traffic = 0
    db_account.modified_at = datetime.datetime.utcnow()

    db.commit()
    db.refresh(db_account)

    return db_account


def update_account_status(db: Session, db_account: Account, enable: bool = True):
    db_account.enable = enable
    db_account.modified_at = datetime.datetime.utcnow()

    db.commit()
    db.refresh(db_account)

    return db_account


def update_account_user_title(db: Session, db_account: Account, title: str):
    db_account.user_title = title
    # without the name: the customer typed it
    record(
        db,
        "account.renamed",
        user_id=db_account.user_id,
        account_id=db_account.id,
        summary=f"Account {db_account.email} renamed",
    )
    db.commit()
    db.refresh(db_account)

    return db_account


def replace_account_uuid(
    db: Session, account_id: int, uuid_prefix: str
) -> Optional[str]:
    """New link for an enabled account that still has the UUID the customer was shown.

    One conditional update: a second tap finds the prefix gone and changes nothing.
    Returns the new UUID, or None when nothing was replaced.
    """
    if len(uuid_prefix) < 8:
        return None
    new_uuid = str(uuid4())
    changed = (
        db.query(Account)
        .filter(
            Account.id == account_id,
            Account.enable.is_(True),
            Account.uuid.startswith(uuid_prefix, autoescape=True),
        )
        .update(
            {Account.uuid: new_uuid, Account.modified_at: datetime.datetime.utcnow()},
            synchronize_session=False,
        )
    )
    if changed == 1:
        user_id, email = (
            db.query(Account.user_id, Account.email)
            .filter(Account.id == account_id)
            .one()
        )
        record(
            db,
            "account.link_replaced",
            user_id=user_id,
            account_id=account_id,
            summary=f"Link of account {email} replaced",
        )
    db.commit()
    return new_uuid if changed == 1 else None


def get_accounts(
    db: Session,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
    sort: Optional[List[AccountSortingOptions]] = None,
    filter_enable: bool = False,
    enable: bool = True,
    host_zone_id: Optional[int] = 0,
    test_account: bool = True,
    user_id: int = 0,
    return_with_count: bool = True,
    q: str = None,
) -> Tuple[List[Account], int]:
    query = db.query(Account)

    if filter_enable:
        if not test_account:
            query = query.filter(
                Account.email.notlike(f"{config.TEST_ACCOUNT_EMAIL_PREFIX}%")
            )
        query = query.filter(Account.enable == enable)

    if sort:
        query = query.order_by(*(opt.value for opt in sort))

    if q:
        query = query.join(User, Account.user_id == User.id)
        query = query.filter(
            or_(
                Account.email.ilike(f"%{q}%"),
                Account.user_title.ilike(f"%{q}%"),
                Account.service_title.ilike(f"%{q}%"),
                Account.uuid.ilike(f"%{q}%"),
                User.first_name.ilike(f"%{q}%"),
                User.last_name.ilike(f"%{q}%"),
                User.username.ilike(f"%{q}%"),
                User.telegram_username.ilike(f"%{q}%"),
                cast(User.telegram_chat_id, String).ilike(f"%{q}%"),
            )
        )

    if user_id > 0:
        query = query.filter(Account.user_id == user_id)

    if host_zone_id > 0:
        query = query.filter(Account.host_zone_id == host_zone_id)

    count = query.count()

    if offset:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)

    if return_with_count:
        return query.all(), count
    else:
        return query.all()


def get_user_last_test_account(
    db: Session, db_user: User, return_with_count: bool = True
) -> Account:
    query = db.query(Account)

    query = query.order_by(Account.created_at.desc())

    query = query.filter(
        and_(
            Account.email.like(f"{config.TEST_ACCOUNT_EMAIL_PREFIX}%"),
            Account.user_id == db_user.id,
        )
    )

    return query.first()


def get_account_used_traffic(
    db: Session, db_account: Account, delta: int = 3
) -> AccountUsedTrafficResponse:
    today = datetime.datetime.utcnow()
    n_days_ago = today - datetime.timedelta(days=delta)

    query = db.query(
        func.sum(AccountUsedTraffic.download).label("total_download"),
        func.sum(AccountUsedTraffic.upload).label("total_upload"),
    ).filter(
        and_(
            AccountUsedTraffic.account_id == db_account.id,
        )
    )

    if delta > 0:
        query = query.filter(AccountUsedTraffic.created_at >= n_days_ago)

    sum_result = query.one()

    if query:
        return AccountUsedTrafficResponse(
            account_id=db_account.id,
            download=sum_result[0] or 0,
            upload=sum_result[1] or 0,
        )

    else:
        return AccountUsedTrafficResponse(account_id=db_account.id)


def get_all_accounts_used_traffic(db: Session, delta: int = 3) -> AccountUsedTraffic:
    today = datetime.datetime.now()
    n_days_ago = today - datetime.timedelta(days=delta)

    logging.info("Generate Account used traffic report from " + str(n_days_ago))

    query = db.query(
        func.sum(AccountUsedTraffic.download).label("total_download"),
        func.sum(AccountUsedTraffic.upload).label("total_upload"),
    ).filter(and_(AccountUsedTraffic.created_at >= n_days_ago))

    sum_result = query.one()

    if query:
        return AccountUsedTrafficResponse(
            account_id=0, download=sum_result[0], upload=sum_result[1]
        )

    else:
        return AccountUsedTrafficResponse(account_id=0)


def get_account_used_traffic_report(
    db: Session,
    account_id: int = 0,
    start_date: datetime.datetime = None,
    end_date: datetime.datetime = None,
    trunc: AccountUedTrafficTrunc = AccountUedTrafficTrunc.HOUR,
    host_zone_id: int = 0,
) -> List[AccountUsedTrafficReportResponse]:
    created_at = AccountUsedTraffic.created_at
    if trunc != AccountUedTrafficTrunc.HOUR:
        # stored as naive UTC; days, months and years are the ones of Tehran
        created_at = func.timezone("Asia/Tehran", func.timezone("UTC", created_at))
    date = func.date_trunc(trunc, created_at)

    query = db.query(
        date.label("date"),
        func.sum(AccountUsedTraffic.download).label("total_download"),
        func.sum(AccountUsedTraffic.upload).label("total_upload"),
        func.count(distinct(AccountUsedTraffic.account_id)).label("count"),
    ).group_by(date)

    if host_zone_id > 0:
        query = query.filter(AccountUsedTraffic.host_zone_id == host_zone_id)

    if end_date:
        query = query.filter(
            and_(
                AccountUsedTraffic.created_at <= end_date,
            )
        )

    if start_date:
        query = query.filter(
            and_(
                AccountUsedTraffic.created_at >= start_date,
            )
        )

    if account_id > 0:
        query = query.filter(
            and_(
                AccountUsedTraffic.account_id == account_id,
            )
        )

    query = query.order_by(desc("date"))

    db_result = query.all()

    result = []

    for res in db_result:
        result.append(
            AccountUsedTrafficReportResponse(
                date=res[0], download=res[1], upload=res[2], count=res[3]
            )
        )

    return result


def remove_account(db: Session, db_account: Account):
    # lazy: src.commerce.service imports this package
    from src.commerce.exc import HasHistoryError
    from src.commerce.service import get_reserved_order

    if get_reserved_order(db, db_account.id):
        raise HasHistoryError(
            "This service has a paid reserve. Cancel that order first"
        )

    db.query(Notification).filter(Notification.account_id == db_account.id).delete()

    record(
        db,
        "account.deleted",
        user_id=db_account.user_id,
        account_id=db_account.id,
        summary=f"Account {db_account.email} deleted",
    )
    db.delete(db_account)
    db.commit()
    return db_account


def get_account(db: Session, account_id: int):
    return db.query(Account).filter(Account.id == account_id).first()


def get_account_by_uuid(db: Session, uuid: str) -> Account:
    return db.query(Account).filter(Account.uuid == uuid).first()


def get_account_by_uuid_and_email(db: Session, uuid: str, email: str) -> Account:
    return (
        db.query(Account)
        .filter(and_(Account.uuid == uuid, Account.email == email))
        .first()
    )


def get_account_by_email(db: Session, email: str) -> Account:
    return db.query(Account).filter(Account.email == email).first()
