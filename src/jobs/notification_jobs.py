import re
import html
import logging
from datetime import datetime, timedelta
from typing import Optional

from telebot import types

from src import scheduler, config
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
            # account_expire_time = account.expired_at.timestamp() * 1000s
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
    today = now or datetime.now()
    min_days_later = today + timedelta(days=min_days)
    max_days_later = today + timedelta(days=max_days)

    logger.info(
        f"Run days_to_expire_notification_job from {min_days} to {max_days} days later"
    )
    logger.info(f"Min days later: {min_days_later}")
    logger.info(f"Max days later: {max_days_later}")

    level = NotificationExpireTimeLevel.three_day

    with GetDB() as db:
        try:
            # services that already got a discount message for this term
            covered = auto_service.covered_accounts(db, today)
        except Exception as error:
            # a lost expiry reminder is worse than a customer getting both
            logger.error(f"covered_accounts failed: {error}")
            db.rollback()
            covered = set()

        for account in get_accounts(
            db=db, filter_enable=True, enable=True, return_with_count=False
        ):
            if account.id in covered:
                continue
            if account.expired_at and account.expired_at < max_days_later:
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
                    db_notification = create_notification(
                        db=db,
                        db_user=account.user,
                        db_account=account,
                        notification=NotificationCreate(
                            user_id=account.user.id,
                            message=messages.EXPIRE_TIME_NOTIFICATION.format(
                                service_title=html.escape(
                                    account.service_title or captions.NO_NAME
                                ),
                                account_email=account.email,
                                days=max_days,
                            ),
                            approve=True,
                            level=level.value,
                            type=NotificationType.expire_time,
                            keyboard=renew_keyboard(account),
                        ),
                    )
                    # utils.send_approval_message(account, db_notification)


def _without_subscription_link(message: str) -> str:
    """The admin copy never carries a customer's subscription link."""
    if not config.SUBSCRIPTION_BASE_URL:
        return message
    link = re.escape(html.escape(config.SUBSCRIPTION_BASE_URL))
    return re.sub(rf"<code>{link}/[^<]*</code>", "<code>…</code>", message)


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
                        )
                    except Exception as error:
                        # the user already got the message; never flip the row
                        logging.error(error)

            except Exception as error:
                logging.error(error)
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
    days_to_expire_notification_job(min_days=0, max_days=3, now=now)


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
