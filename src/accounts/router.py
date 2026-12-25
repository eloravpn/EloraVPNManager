import datetime
import logging
import math
from typing import List

import humanize
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import src.accounts.service as service
import src.users.service as user_service
from src import config, messages
from src.accounts.schemas import (
    AccountCreate,
    AccountResponse,
    AccountModify,
    AccountsResponse,
    AccountUsedTrafficResponse,
    AccountsReport,
    AccountUsedTrafficReportResponse,
    AccountUedTrafficTrunc,
)
from src.activity.changes import diff, snapshot, take
from src.activity.service import record
from src.admins.schemas import Admin
from src.database import get_db
from src.exc import EloraApplicationError
from src.hosts.service import get_host_zone
from src.notification.schemas import NotificationCreate, NotificationType
from src.notification.service import create_notification
from src.utils.dates import naive_utc

router = APIRouter()

logger = logging.getLogger("uvicorn.error")


@router.put("/accounts/bulk_extend", tags=["Account"])
def bulk_extend_accounts(
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
    pre_message_text: str = "",
    # Bounded so a typo can't shrink accounts or overflow dates halfway through the batch.
    extend_day: int = Query(0, ge=0, le=3650),
    extend_data_limit_percent: int = Query(0, ge=0, le=1000),
):

    if extend_day == 0 and extend_data_limit_percent == 0:
        raise HTTPException(
            status_code=400,
            detail="Set extend_day or extend_data_limit_percent above 0",
        )

    accounts, count = service.get_accounts(
        filter_enable=True, db=db, enable=True, test_account=False
    )

    total_extend_gb = 0

    for db_account in accounts:
        data_limit = db_account.data_limit or 0
        used_traffic = db_account.used_traffic or 0

        expire_date = db_account.expired_at
        # No expiry means unlimited time: keep it that way.
        extend_expire_date = (
            expire_date + datetime.timedelta(days=extend_day) if expire_date else None
        )

        extend_data_limit_gb = 0
        # 0 means unlimited, so an account that isn't extended must keep its current limit.
        extended_data_limit = data_limit

        if data_limit > 0 and extend_data_limit_percent > 0:
            remaining = max(0, data_limit - used_traffic)
            extend_data_limit_gb = math.ceil(
                ((extend_data_limit_percent / 100) * remaining) / pow(1024, 3)
            )
            extended_data_limit = data_limit + (extend_data_limit_gb * pow(1024, 3))

            total_extend_gb += extend_data_limit_gb

            data_limit_readable = humanize.naturalsize(
                data_limit, binary=True, gnu=True, format="%.0f"
            )
            new_data_limit_readable = humanize.naturalsize(
                extended_data_limit, binary=True, gnu=True, format="%.0f"
            )
            logger.info(
                f"Service Traffic with id {db_account.email} owned by user:{db_account.user.full_name} "
                f"Extend from {data_limit_readable} To {new_data_limit_readable}"
            )
            logger.info(
                f"Service Expire Date with id {db_account.email} owned by user:{db_account.user.full_name} "
                f"Extend from {expire_date} To {extend_expire_date}"
            )

        added = []
        if extend_data_limit_gb > 0:
            added.append(messages.EXTENDED_DATA.format(gb=extend_data_limit_gb))
        if extend_day > 0 and expire_date:
            added.append(messages.EXTENDED_DAYS.format(days=extend_day))

        # Nothing to extend: no write, no message.
        if not added:
            continue

        try:
            account_modify = AccountModify(
                id=db_account.id,
                user_id=db_account.user_id,
                host_zone_id=db_account.host_zone_id,
                uuid=db_account.uuid,
                data_limit=extended_data_limit,
                service_title=db_account.service_title,
                user_title=db_account.user_title,
                ip_limit=db_account.ip_limit,
                email=db_account.email,
                enable=True,
                started_at=db_account.started_at,
                expired_at=extend_expire_date,
            )
        except ValidationError as error:
            # One bad legacy row must not abort a batch that commits per account.
            logger.warning(f"Bulk extend skipped account {db_account.id}: {error}")
            continue

        record(
            db,
            "account.extended",
            user_id=db_account.user_id,
            account_id=db_account.id,
            summary=f"Account {db_account.email} extended with all active accounts",
            details=diff("account", snapshot("account", db_account), account_modify),
        )
        service.update_account(
            db=db,
            db_account=db_account,
            modify=account_modify,
            db_host_zone=db_account.host_zone,
        )

        message = pre_message_text + messages.USER_NOTIFICATION_ACCOUNT_EXTENDED.format(
            id=db_account.email,
            added=" و ".join(added),
            admin_id=config.TELEGRAM_ADMIN_USER_NAME,
        )

        create_notification(
            db=db,
            db_user=db_account.user,
            notification=NotificationCreate(
                user_id=db_account.user.id,
                approve=True,
                send_to_admin=False,
                message=message,
                level=0,
                type=NotificationType.account,
            ),
        )

    return {"total": count, "total_extend_gb": total_extend_gb}


@router.post(
    "/accounts/{account_id}/reset_traffic",
    tags=["Account"],
    response_model=AccountResponse,
)
def add_account(
    account_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_account = service.get_account(db, account_id)
    if not db_account:
        raise HTTPException(status_code=404, detail="Account not found")

    # here and not in the service: a renewal resets the traffic too
    record(
        db,
        "account.traffic_reset",
        user_id=db_account.user_id,
        account_id=db_account.id,
        summary=f"Traffic of account {db_account.email} reset",
        details={"used_traffic": db_account.used_traffic},
    )
    return service.reset_traffic(db=db, db_account=db_account)


@router.get(
    "/accounts/{account_id}/used_traffic",
    tags=["Account"],
    response_model=AccountUsedTrafficResponse,
)
def add_account(
    account_id: int,
    delta: int = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_account = service.get_account(db, account_id)
    if not db_account:
        raise HTTPException(status_code=404, detail="Account not found")

    return service.get_account_used_traffic(db=db, db_account=db_account, delta=delta)


@router.get(
    "/accounts/used_traffic",
    tags=["Account"],
    response_model=AccountUsedTrafficResponse,
)
def add_account(
    delta: int = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    return service.get_all_accounts_used_traffic(db=db, delta=delta)


@router.get("/accounts/report", tags=["Account"], response_model=AccountsReport)
def get_accounts_report(
    db: Session = Depends(get_db), admin: Admin = Depends(Admin.get_current)
):
    active_accounts = service.get_accounts(
        db=db, filter_enable=True, enable=True, test_account=False
    )

    disabled_accounts = service.get_accounts(
        db=db, filter_enable=True, enable=False, test_account=False
    )

    total = active_accounts[1] + disabled_accounts[1]

    return AccountsReport(active=active_accounts[1], total=total)


@router.get(
    "/accounts/report_used_traffic",
    tags=["Account"],
    response_model=List[AccountUsedTrafficReportResponse],
)
def get_account_report_used_traffic(
    account_id: int,
    start_date: datetime.datetime = None,
    end_date: datetime.datetime = None,
    trunc: AccountUedTrafficTrunc = AccountUedTrafficTrunc.HOUR,
    host_zone_id: int = 0,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    return service.get_account_used_traffic_report(
        host_zone_id=host_zone_id,
        db=db,
        trunc=trunc,
        start_date=naive_utc(start_date),
        end_date=naive_utc(end_date),
        account_id=account_id,
    )


@router.post("/accounts/", tags=["Account"], response_model=AccountResponse)
def add_account(
    account: AccountCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_user = user_service.get_user(db, account.user_id)
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    db_host_zone = get_host_zone(db, host_zone_id=account.host_zone_id)
    if not db_host_zone:
        raise HTTPException(
            status_code=404,
            detail=f"Host Zone not found with id {account.host_zone_id}",
        )

    try:
        db_account = service.create_account(
            db=db, db_user=db_user, account=account, db_host_zone=db_host_zone
        )
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Account already exists")

    return db_account


@router.put("/accounts/{account_id}", tags=["Account"], response_model=AccountResponse)
def modify_account(
    account_id: int,
    account: AccountModify,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_account = service.get_account(db, account_id)
    if not db_account:
        raise HTTPException(status_code=404, detail="Account not found")

    db_host_zone = get_host_zone(db, host_zone_id=account.host_zone_id)
    if not db_host_zone:
        raise HTTPException(
            status_code=404,
            detail=f"Host Zone not found with id {account.host_zone_id}",
        )

    after = account.dict()
    if after["service_title"] is None:  # update_account keeps the old one
        del after["service_title"]
    changes = diff("account", snapshot("account", db_account), after)
    if take(changes, "enable"):
        record(
            db,
            "account.enabled" if account.enable else "account.disabled",
            user_id=db_account.user_id,
            account_id=db_account.id,
            summary=f"Account {db_account.email} "
            + ("enabled" if account.enable else "disabled"),
        )
    if changes:
        record(
            db,
            "account.edited",
            user_id=db_account.user_id,
            account_id=db_account.id,
            summary=f"Account {db_account.email} edited",
            details=changes,
        )
    return service.update_account(
        db=db, db_account=db_account, modify=account, db_host_zone=db_host_zone
    )


@router.get("/accounts/{account_id}", tags=["Account"], response_model=AccountResponse)
def get_account(
    account_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_account = service.get_account(db, account_id)
    if not db_account:
        raise HTTPException(status_code=404, detail="Account not found")

    return db_account


@router.delete("/accounts/{account_id}", tags=["Account"])
def delete_account(
    account_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_account = service.get_account(db, account_id)
    if not db_account:
        raise HTTPException(status_code=404, detail="Account not found")

    try:
        service.remove_account(db=db, db_account=db_account)
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())
    return {}


@router.get("/accounts/", tags=["Account"], response_model=AccountsResponse)
def get_accounts(
    offset: int = None,
    limit: int = None,
    sort: str = None,
    enable: bool = None,
    user_id: int = 0,
    q: str = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    if sort is not None:
        opts = sort.strip(",").split(",")
        sort = []
        for opt in opts:
            try:
                sort.append(service.AccountSortingOptions[opt])
            except KeyError:
                raise HTTPException(
                    status_code=400, detail=f'"{opt}" is not a valid sort option'
                )

    if enable is None:
        filter_enable = False
    else:
        filter_enable = True

    accounts, count = service.get_accounts(
        filter_enable=filter_enable,
        db=db,
        enable=enable,
        user_id=user_id,
        offset=offset,
        limit=limit,
        sort=sort,
        q=q,
    )

    return {"accounts": accounts, "total": count}
