import re
import html
import logging
from datetime import datetime, timedelta
from typing import Optional

from telebot import types

from src.admins.directory import AlertKind
from src import scheduler, config, messages as common_messages
from src.logger import logger

from src.accounts.service import (
    get_accounts,
)
from src.auto_message import service as auto_service
from src.auto_message.schemas import AutoMessageKind
from src.commerce.service import get_reserved_order
from src.database import GetDB
from src.notification.schemas import (
    NotificationUsedTrafficLevel,
    NotificationCreate,
    NotificationType,
    NotificationExpireTimeLevel,
    NotificationStatus,
)
from src.notification.service import (
    create_notification,
    get_notifications,
    renew_keyboard,
    update_status,
    NotificationSortingOptions,
)
from src.telegram import utils
from src.telegram.user import captions, messages
from src.telegram.user.keyboard import BotUserKeyboard
from src.users.service import get_user
from src.utils.telebot import KeyboardFactory


def percent_used_traffic_notification_job(min_percent: int, max_percent: int):
    logger.info(
        f"Run percent_used_traffic_notification_job from {min_percent} to {max_percent}"
    )

    level = NotificationUsedTrafficLevel.full_percent_used

    if min_percent == 80:
        level = NotificationUsedTrafficLevel.eighty_percent
    elif min_percent == 95:
        level = NotificationUsedTrafficLevel.ninety_five_percent

    with GetDB() as db:
        for account in get_accounts(
            db=db, filter_enable=True, enable=True, return_with_count=False
        ):
            # the text asks for a reserve purchase, which a test cannot have
            if account.is_test:
                continue
            if (
                min_percent <= account.used_traffic_percent < max_percent
                and account.data_limit != 0
            ):
                logger.info(f"Account: {account.user.full_name}/ {account.email} ")
                logger.info(f"Used traffic percent: {account.used_traffic_percent}")

                notifications, count = get_notifications(
                    db=db,
                    account_id=account.id,
                    notification_type=NotificationType.used_traffic.value,
                    level=level.value,
                )

                logger.info(f"Notification Count: {count}")

                # a paid reserve renews it; not recorded, so a later cancel brings it back
                if count == 0 and not get_reserved_order(db, account.id):
                    db_notification = create_notification(
                        db=db,
                        db_user=account.user,
                        db_account=account,
                        notification=NotificationCreate(
                            user_id=account.user.id,
                            message=messages.USED_TRAFFIC_NOTIFICATION.format(
                                admin_id=config.TELEGRAM_ADMIN_USER_NAME,
                                account_email=account.email,
                                service_title=html.escape(
                                    account.service_title or captions.NO_NAME
                                ),
                                used_traffic_percent=min_percent,
                            ),
                            level=level.value,
                            approve=True,
                            type=NotificationType.used_traffic,
                            keyboard=renew_keyboard(account),
                        ),
                    )
                    # utils.send_approval_message(account, db_notification)


def days_to_expire_notification_job(
    min_days: int, max_days: int, now: Optional[datetime] = None
):
    """Remind enabled accounts that end in [now+min_days, now+max_days).

    A window that ends within a day is the last-day reminder, a longer one the three-day one.
    """
    today = now or datetime.now()
    window_start = today + timedelta(days=min_days)
    window_end = today + timedelta(days=max_days)
    last_day = max_days <= 1

    logger.info(
        f"Run days_to_expire_notification_job from {min_days} to {max_days} days later"
    )

    level = (
        NotificationExpireTimeLevel.one_day
        if last_day
        else NotificationExpireTimeLevel.three_day
    )

    with GetDB() as db:
        covered = set()
        if not last_day:
            try:
                # services that already got a discount message for this term
                covered = auto_service.covered_accounts(db, today)
            except Exception as error:
                # a lost expiry reminder is worse than a customer getting both
                logger.error(f"covered_accounts failed: {type(error).__name__}")
                db.rollback()

        for account in get_accounts(
            db=db, filter_enable=True, enable=True, return_with_count=False
        ):
            # the text asks for a reserve purchase, which a test cannot have
            if account.id in covered or account.is_test:
                continue
            if account.expired_at and window_start <= account.expired_at < window_end:
                logger.info(f"Account: {account.user.full_name}/ {account.email} ")
                logger.info(f"Account expire date: {account.expired_at}")

                notifications, count = get_notifications(
                    db=db,
                    account_id=account.id,
                    notification_type=NotificationType.expire_time.value,
                    level=level.value,
                )
                logger.info(f"Notification Count: {count}")

                # a paid reserve renews it; not recorded, so a later cancel brings it back
                if count == 0 and not get_reserved_order(db, account.id):
                    service_title = html.escape(
                        account.service_title or captions.NO_NAME
                    )
                    if last_day:
                        message = (
                            common_messages.EXPIRE_TIME_LAST_DAY_NOTIFICATION.format(
                                service_title=service_title, account_email=account.email
                            )
                        )
                    else:
                        message = messages.EXPIRE_TIME_NOTIFICATION.format(
                            service_title=service_title,
                            account_email=account.email,
                            days=max_days,
                        )
                    create_notification(
                        db=db,
                        db_user=account.user,
                        db_account=account,
                        notification=NotificationCreate(
                            user_id=account.user.id,
                            message=message,
                            approve=True,
                            level=level.value,
                            type=NotificationType.expire_time,
                            keyboard=renew_keyboard(account),
                        ),
                    )


def _without_subscription_link(message: str) -> str:
    """The admin copy never carries a link, whatever the base URL was when it was stored."""
    return re.sub(r"<code>\s*https?://[^<]*</code>", "<code>…</code>", message)


def process_pending_notifications():
    logger.info("Process Pending and approved notifications")
    with GetDB() as db:
        notifications, count = get_notifications(
            db=db,
            limit=config.SEND_PENDING_NOTIFICATION_LIMIT,
            status=NotificationStatus.pending,
            approve=1,
            sort=[
                NotificationSortingOptions["system_first"],
                NotificationSortingOptions["modified"],
            ],
        )

        for db_notification in notifications:
            try:
                # a campaign can be canceled while this batch is loading
                db.refresh(db_notification)
                if db_notification.status != NotificationStatus.pending:
                    continue

                db_user = (
                    get_user(db=db, user_id=db_notification.user_id)
                    if db_notification.user_id
                    else None
                )
                if db_user is None or not db_user.telegram_chat_id:
                    update_status(
                        db=db,
                        db_notification=db_notification,
                        status=NotificationStatus.failed,
                        approve=True,
                    )
                    continue

                keyboard = KeyboardFactory.from_json_string(db_notification.keyboard)
                reply_markup = (
                    BotUserKeyboard.main_menu() if keyboard is None else keyboard
                )

                if db_notification.photo_url:
                    result = utils.send_photo_to_user(
                        chat_id=db_user.telegram_chat_id,
                        caption=db_notification.message,
                        photo_url=db_notification.photo_url,
                        parse_mode="html",
                        keyboard=reply_markup,
                    )
                else:
                    result = utils.send_message_to_user(
                        chat_id=db_user.telegram_chat_id,
                        message=db_notification.message,
                        parse_mode="html",
                        keyboard=reply_markup,
                    )

                if result == utils.SEND_RETRY:
                    # rate limited: leave the rest pending for the next run
                    break

                if result == utils.SEND_FAILED:
                    update_status(
                        db=db,
                        db_notification=db_notification,
                        status=NotificationStatus.failed,
                        approve=True,
                    )
                    continue

                update_status(
                    db=db,
                    db_notification=db_notification,
                    status=NotificationStatus.sent,
                    approve=True,
                )

                if db_notification.send_to_admin:
                    try:
                        # built here: a failure in it must not mark the sent message as failed
                        admin_message = messages.ADMIN_NOTIFICATION.format(
                            type=db_notification.type.value,
                            user_detail=f"{db_user.telegram_profile_full}",
                            message=_without_subscription_link(db_notification.message),
                        )
                        utils.send_message_to_admin(
                            message=admin_message,
                            parse_mode="html",
                            disable_notification=True,
                            kind=AlertKind.messages,
                        )
                    except Exception as error:
                        # the user already got the message; never flip the row
                        logging.error(utils.safe_error_text(error))

            except Exception as error:
                logging.error(utils.safe_error_text(error))
                # the session may hold a half-done write; clear it before marking
                db.rollback()
                update_status(
                    db=db,
                    db_notification=db_notification,
                    status=NotificationStatus.failed,
                    approve=True,
                )


def expire_time_notification_job(now: Optional[datetime] = None):
    now = now or datetime.now()
    try:
        with GetDB() as db:
            auto_service.run(db, AutoMessageKind.renew_early, now=now)
    except Exception as error:
        # the plain reminder below must go out whatever happens here
        logger.error(f"renew_early failed: {error}")
    # non-overlapping windows; one failing must not stop the other
    for min_days, max_days in ((1, 3), (0, 1)):
        try:
            days_to_expire_notification_job(min_days, max_days, now=now)
        except Exception as error:
            logger.error(f"expire reminder {max_days} failed: {type(error).__name__}")


def used_traffic_notification_job():
    percent_used_traffic_notification_job(min_percent=80, max_percent=95)
    percent_used_traffic_notification_job(min_percent=95, max_percent=100)


if config.ENABLE_NOTIFICATION_SEND_PENDING_JOBS:
    scheduler.add_job(
        func=process_pending_notifications,
        max_instances=1,
        trigger="interval",
        seconds=config.SEND_PENDING_NOTIFICATION_INTERVAL,
    )

if config.ENABLE_NOTIFICATION_JOBS:
    scheduler.add_job(
        func=used_traffic_notification_job,
        max_instances=1,
        trigger="interval",
        seconds=config.USED_TRAFFIC_NOTIFICATION_INTERVAL,
    )

    scheduler.add_job(
        func=expire_time_notification_job,
        max_instances=1,
        trigger="interval",
        seconds=config.EXPIRE_TIME_NOTIFICATION_INTERVAL,
    )


else:
    logger.warn("Notification jobs are disabled!")
