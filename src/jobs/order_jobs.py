import html
import random
from datetime import datetime, timedelta
from typing import List

from sqlalchemy.orm import Session

from src import scheduler, config
from src.logger import logger

from src.accounts.schemas import AccountCreate, AccountModify
from src.activity.actor import as_job
from src.activity.changes import diff, snapshot
from src.activity.models import ActivityLog
from src.activity.service import record, record_now
from src.accounts.service import (
    create_account,
    reset_traffic,
    update_account,
    get_accounts,
)
from src.commerce.schemas import OrderStatus
from src.commerce.service import (
    complete_order,
    get_orders,
    start_delivery,
    stop_delivery,
)
from src.database import GetDB
from src.hosts.models import HostZone
from src.messages import (
    ORDER_WAITING_CAPACITY_ADMIN,
    ORDER_WAITING_CAPACITY_NOTIFICATION,
)
from src.notification.models import Notification
from src.notification.schemas import NotificationCreate, NotificationType
from src.notification.service import create_notification
from src.telegram import utils
from src.telegram.utils import get_random_string


def _get_random_available_host_zone(
    db: Session, host_zones: List[HostZone], preferred_host_zone: HostZone
) -> HostZone:
    random.shuffle(host_zones)

    for db_host_zone in host_zones:
        if (
            preferred_host_zone is not None
            and preferred_host_zone.id == db_host_zone.id
        ):
            logger.warn(f"Preferred host zone {preferred_host_zone.name} selected.")
            return db_host_zone

    for db_host_zone in host_zones:
        db_accounts, count = get_accounts(
            db=db, filter_enable=True, enable=True, host_zone_id=db_host_zone.id
        )
        if count < db_host_zone.max_account:
            return db_host_zone
        else:
            logger.warn(
                f"Host zone {db_host_zone.name} is Full! {count} accounts are this zone!"
            )

    return None


def _notify_waiting_for_capacity(db: Session, db_order, db_service, db_user):
    """Tell the customer and the admin once per order; the marker row survives restarts."""
    marker = f"waiting_for_capacity:{db_order.id}"
    if (
        db.query(Notification.id)
        .filter(Notification.type == NotificationType.order)
        .filter(Notification.details == marker)
        .first()
    ):
        return

    title = html.escape(db_service.name)
    try:
        utils.send_message_to_admin(
            message=ORDER_WAITING_CAPACITY_ADMIN.format(title=title, id=db_order.id)
        )
    except Exception as error:
        # no marker yet, so the next run tries again
        logger.error(
            f"Could not alert admin about order {db_order.id}: {utils.safe_error_text(error)}"
        )
        return

    record(
        db,
        "order.waiting_capacity",
        user_id=db_user.id,
        order_id=db_order.id,
        summary=f"Order {db_order.id} waits for server capacity, {db_service.name}",
    )
    create_notification(
        db=db,
        db_user=db_user,
        notification=NotificationCreate(
            user_id=db_user.id,
            approve=True,
            level=0,
            type=NotificationType.order,
            details=marker,
            message=ORDER_WAITING_CAPACITY_NOTIFICATION.format(
                title=title, id=db_order.id, admin_id=config.TELEGRAM_ADMIN_USER_NAME
            ),
        ),
    )


def _report_failed_order(db: Session, order_id: int, user_id: int, error: Exception):
    """Tell the admin once a day per order. Without a working log it repeats: an
    alert may come twice, but is never lost."""
    try:
        reported = (
            db.query(ActivityLog.details)
            .filter(
                ActivityLog.action == "order.failed",
                ActivityLog.order_id == order_id,
                ActivityLog.created_at > datetime.utcnow() - timedelta(days=1),
            )
            .all()
        )
    except Exception as log_error:
        db.rollback()
        logger.error(f"activity log not read: {type(log_error).__name__}")
        reported = []
    if any((details or {}).get("alerted") for (details,) in reported):
        return

    try:
        alerted = utils.send_message_to_admin(
            message=f"Error in process order {order_id}"
        )
    except Exception as send_error:  # Telegram not reached: the log still says it
        logger.error(f"order {order_id}: no alert, {type(send_error).__name__}")
        alerted = False
    if reported and not alerted:
        return  # already in the log; the alert is tried again on the next run
    record_now(
        "order.failed",
        db=db,
        user_id=user_id,
        order_id=order_id,
        result="failed",
        summary=f"Order {order_id} not delivered",
        details={"reason": type(error).__name__, "alerted": bool(alerted)},
    )


@as_job("orders")
def process_paid_orders():
    logger.info("Process Paid Orders")

    with GetDB() as db:
        for db_order in get_orders(
            db=db, status=OrderStatus.paid, return_with_count=False
        ):
            order_id, user_id = db_order.id, db_order.user_id
            try:
                logger.info(f"Process order with id: {db_order.id}")
                if db_order.service_id:

                    # an admin may have canceled it since the list was read
                    db.refresh(db_order)
                    if db_order.status != OrderStatus.paid:
                        continue

                    db_account = db_order.account
                    db_user = db_order.user

                    # fresh rows: a ban may have come since they were loaded
                    for row in (db_user, db_account):
                        if row is not None:
                            db.refresh(row)
                    # a reserve is not used up during a ban, nor right after it
                    if db_user.banned or (
                        db_account is not None and db_account.disabled_by_ban
                    ):
                        logger.info(f"Order {db_order.id} waits: customer is banned")
                        continue

                    db_service = db_order.service

                    if not db_service.host_zones:
                        logger.error(f"Host zone is empty in service {db_service.name}")

                    db_host_zone = _get_random_available_host_zone(
                        db=db,
                        host_zones=db_service.host_zones or [],
                        preferred_host_zone=(
                            None if db_account is None else db_account.host_zone
                        ),
                    )
                    if db_host_zone is None:
                        logger.error(
                            f"All host zones in service {db_service.name} are Full!"
                        )
                        # a reserve on a live account is not due yet: nothing to tell
                        if db_account is None or not db_account.enable:
                            _notify_waiting_for_capacity(
                                db, db_order, db_service, db_user
                            )
                        continue

                    today = datetime.now()
                    expired_at = today + timedelta(days=db_order.duration)

                    if db_account:
                        if db_account.enable:
                            logger.info("Account is enable, Skip to recharge now!")
                        else:
                            if not start_delivery(db, db_order):
                                continue
                            logger.info(f"Recharge account {db_account.email}")

                            reset_traffic(db=db, db_account=db_account)

                            account_modify = AccountModify(
                                id=db_account.id,
                                user_id=db_account.user_id,
                                host_zone_id=db_host_zone.id,
                                uuid=db_account.uuid,
                                service_title=db_service.name,
                                user_title=db_account.user_title,
                                data_limit=db_order.data_limit,
                                ip_limit=db_order.ip_limit,
                                email=db_account.email,
                                enable=True,
                                expired_at=expired_at,
                                started_at=today,
                            )

                            changes = diff(
                                "account",
                                snapshot("account", db_account),
                                account_modify,
                            )
                            record(
                                db,
                                "account.extended",
                                user_id=db_order.user_id,
                                order_id=db_order.id,
                                account_id=db_account.id,
                                summary=f"Account {db_account.email} extended "
                                f"by {db_order.duration} days, {db_service.name}",
                                details=changes,
                            )
                            db_account = update_account(
                                db=db,
                                db_account=db_account,
                                modify=account_modify,
                                db_host_zone=db_host_zone,
                            )

                            complete_order(
                                db=db, db_order=db_order, db_account=db_account
                            )

                    else:
                        if not start_delivery(db, db_order):
                            continue
                        logger.info(f"Create new account")

                        # the free plan makes a test account (prefix = is_test); only new ones
                        email = get_random_string(6)
                        if (
                            config.TEST_SERVICE_ID > 0
                            and db_order.service_id == config.TEST_SERVICE_ID
                        ):
                            email = config.TEST_ACCOUNT_EMAIL_PREFIX + email

                        account = AccountCreate(
                            host_zone_id=db_host_zone.id,
                            user_id=db_order.user_id,
                            ip_limit=db_order.ip_limit,
                            data_limit=db_service.data_limit,
                            email=email,
                            service_title=db_service.name,
                            enable=True,
                            expired_at=expired_at,
                            started_at=today,
                        )

                        db_account = create_account(
                            db=db,
                            db_user=db_user,
                            account=account,
                            db_host_zone=db_host_zone,
                        )

                        complete_order(db=db, db_order=db_order, db_account=db_account)

                else:
                    # TODO
                    logger.warn("Not implemented yet")
            except Exception as error:
                # a failed write must not poison the next order
                db.rollback()
                logger.error(error)
                try:
                    stop_delivery(db, order_id)
                except Exception as mark_error:
                    db.rollback()
                    logger.error(mark_error)
                try:
                    _report_failed_order(db, order_id, user_id, error)
                except Exception as alert_error:
                    logger.error(utils.safe_error_text(alert_error))


if config.ENABLE_ORDER_JOBS:
    scheduler.add_job(
        func=process_paid_orders,
        max_instances=1,
        trigger="interval",
        seconds=config.PROCESS_PAID_ORDERS_INTERVAL,
    )
else:
    logger.warn("Order JOBS are disabled!")
