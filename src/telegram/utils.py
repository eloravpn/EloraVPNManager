import datetime
import html
import random
import string
import threading
from typing import List, Optional

import humanize as humanize
import requests
import pytz
from sqlalchemy.exc import IntegrityError
from persiantools.jdatetime import JalaliDateTime
from telebot import types
from telebot.apihelper import ApiException, ApiTelegramException

import src.accounts.service as account_service
import src.commerce.service as commerce_service
import src.users.service as user_service
from src.referral.service import invited_count, register_referral
from src import config
from src.activity.bot import failed, refused
from src.activity.service import record_now
from src.discount import service as discount_service
from src.discount.exc import DiscountRefused
from src.exc import EloraApplicationError
from src.logger import logger
from src.accounts.models import Account
from src.admins import directory
from src.admins.directory import AlertKind
from src.accounts.schemas import (
    AccountUsedTrafficReportResponse,
)
from src.commerce.exc import AccountOwnershipError
from src.commerce.models import Service, Order, PaymentAccount
from src.commerce.schemas import (
    OrderCreate,
    OrderStatus,
    TransactionType,
    PaymentStatus,
)
from src.database import GetDB
from src.notification.models import Notification
from src.telegram import bot
from src.telegram.admin import messages
from src.telegram.user import captions
from src.users.models import User
from src.users.schemas import UserCreate, UserResponse


# from src.users.service import create_user, get_user_by_telegram_chat_id


def safe_error_text(error: Exception) -> str:
    """Class name, plus Telegram's own description for its API errors. Never str(error)
    otherwise: a connection error carries the request URL, which contains the bot token.
    """
    text = type(error).__name__
    if isinstance(error, ApiTelegramException):
        text += f": {str(error.description)[:200]}"
    return text


def send_message_to_admin(
    message: str,
    parse_mode="html",
    keyboard=None,
    disable_notification: bool = False,
    kind: AlertKind = AlertKind.system,
) -> bool:
    """Send to every admin who wants this kind of alert. True when one of them got it.

    Raises only when nobody got it and trying again may help.
    """
    if not bot:
        return False
    sent, lost = False, None
    for chat_id in directory.recipients(kind):
        try:
            bot.send_message(
                chat_id,
                text=message,
                parse_mode=parse_mode,
                reply_markup=keyboard,
                disable_notification=disable_notification,
            )
            sent = True
        except ApiTelegramException as error:
            # Telegram refused, for example because this admin blocked the bot
            logger.error(safe_error_text(error))
        except Exception as error:
            logger.error(safe_error_text(error))
            lost = error
    if lost is not None and not sent:
        raise lost
    return sent


def service_detail(account):
    expired_at = (
        captions.UNLIMITED
        if not account.expired_at
        else get_jalali_date(account.expired_at.timestamp())
    )
    data_limit = (
        get_readable_size_short(account.data_limit)
        if (account.data_limit or 0) > 0
        else captions.UNLIMITED
    )
    service_name = captions.ACCOUNT_LIST_ITEM.format(
        data_limit,
        expired_at,
        captions.ENABLE if account.enable else captions.DISABLE,
    )
    if account.user_title:
        service_name = f"{account.user_title} [{data_limit}]"
    return service_name


SEND_OK = "ok"
SEND_RETRY = "retry"
SEND_FAILED = "failed"


def _send_result(error: Exception) -> str:
    """Map a Telegram send error to a delivery result for the job."""
    logger.error(safe_error_text(error))
    if isinstance(error, ApiException):
        # a gateway error page is not JSON, so it carries only the HTTP status
        code = getattr(error, "error_code", None) or getattr(
            error.result, "status_code", None
        )
        # rate limited, or Telegram is down. A rare duplicate beats a lost message
        return SEND_RETRY if code in (429, 502, 503) else SEND_FAILED
    # a read timeout may come after Telegram accepted the message: don't resend
    if isinstance(error, requests.exceptions.ReadTimeout):
        return SEND_FAILED
    if isinstance(
        error, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)
    ):
        return SEND_RETRY
    return SEND_FAILED


def send_message_to_user(
    message: str,
    parse_mode="html",
    keyboard=None,
    disable_notification: bot = False,
    chat_id=int,
):
    if not bot:
        return SEND_RETRY  # misconfigured for now, not a permanent failure
    try:
        bot.send_message(
            chat_id=chat_id,
            text=message,
            parse_mode=parse_mode,
            reply_markup=keyboard,
            disable_notification=disable_notification,
        )
        return SEND_OK
    except Exception as e:
        return _send_result(e)


def send_photo_to_user(
    caption: str,
    photo_url: str,
    parse_mode="html",
    keyboard=None,
    disable_notification: bot = False,
    chat_id=int,
):
    if not bot:
        return SEND_RETRY  # misconfigured for now, not a permanent failure
    try:
        bot.send_photo(
            chat_id=chat_id,
            caption=caption,
            photo=photo_url,
            parse_mode=parse_mode,
            reply_markup=keyboard,
            disable_notification=disable_notification,
        )
        return SEND_OK
    except Exception as e:
        return _send_result(e)


def edit_or_send(call, text: str, reply_markup, parse_mode: str = "html") -> None:
    """Edit the callback's message, or send a new one for photo messages.

    Telegram refuses to edit a photo message into text, so photo promos get a
    fresh message instead.
    """
    if call.message.content_type == "photo":
        bot.send_message(
            call.message.chat.id,
            text=text,
            reply_markup=reply_markup,
            parse_mode=parse_mode,
        )
    else:
        bot.edit_message_text(
            text=text,
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            reply_markup=reply_markup,
            parse_mode=parse_mode,
        )


def _html_name(user: User) -> str:
    # not User.full_name: that one is Markdown-escaped, these messages are HTML
    return html.escape(" ".join(filter(None, [user.first_name, user.last_name])))


def send_approval_message(account: Account, db_notification: Notification):
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    keyboard.add(
        types.InlineKeyboardButton(
            text="Approve",
            callback_data=f"approve_notification:{db_notification.id}",
        ),
        types.InlineKeyboardButton(
            text="Decline!",
            callback_data=f"decline_notification:{db_notification.id}",
        ),
    )
    send_message_to_admin(
        message=f"Send notification to {_html_name(account.user)}/ <code>{account.email}</code> \n"
        + db_notification.message,
        keyboard=keyboard,
        kind=AlertKind.messages,
    )


def send_approval_message_to_admin_by_user(
    db_user: User, db_notification: Notification
):
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    keyboard.add(
        types.InlineKeyboardButton(
            text="Approve",
            callback_data=f"approve_notification:{db_notification.id}",
        ),
        types.InlineKeyboardButton(
            text="Decline!",
            callback_data=f"decline_notification:{db_notification.id}",
        ),
    )
    send_message_to_admin(
        message=f"Send notification to {_html_name(db_user)}/ <code>{db_user.telegram_chat_id}</code> \n"
        + db_notification.message,
        keyboard=keyboard,
        kind=AlertKind.messages,
    )


def is_free_plan(service_id) -> bool:
    """The free test plan: sold only through its own button, never bought or renewed."""
    return config.TEST_SERVICE_ID > 0 and service_id == config.TEST_SERVICE_ID


class FreeServiceRenewalError(EloraApplicationError):
    """The free test plan was asked for an existing service."""


def get_available_service():
    try:
        with GetDB() as db:
            services = commerce_service.get_services(
                db=db,
                limit=20,
                return_with_count=False,
                enable=1,
                sort=[
                    commerce_service.ServiceSortingOptions["duration"],
                    commerce_service.ServiceSortingOptions["data_limit"],
                ],
            )
            return [s for s in services if not is_free_plan(s.id)]
    except Exception as err:
        logger.error(err)
        return None


def get_service(service_id: int) -> Service:
    try:
        with GetDB() as db:
            return commerce_service.get_service(db=db, service_id=service_id)
    except Exception as err:
        logger.error(err)
        return None


# shortcut: per process and forgotten on restart; a DB key if the bot gets more than one poller
_used_purchase_buttons = set()
_purchase_lock = threading.Lock()


def place_paid_order_once(
    chat_id: int,
    message_id: int,
    account_id: int,
    service_id: int,
    shown: Optional[int] = None,
) -> Optional[Order]:
    """Buy once per confirmation message; None if this one is already used."""
    button = (chat_id, message_id)
    with _purchase_lock:
        if button in _used_purchase_buttons:
            return None
        _used_purchase_buttons.add(button)
    try:
        return place_paid_order(
            chat_id=chat_id, account_id=account_id, service_id=service_id, shown=shown
        )
    except EloraApplicationError:
        # a refusal, so nothing was bought; any other error may come after the debit
        _used_purchase_buttons.discard(button)
        raise


def check_channel(channel: str, chat_id: int) -> Optional[bool]:
    """Is the customer in the channel? None when Telegram cannot say."""
    try:
        member = bot.get_chat_member(f"@{channel}", chat_id)
        if member.status == "restricted":
            return bool(member.is_member)
        return member.status in ("member", "administrator", "creator")
    except Exception as error:
        logger.error(safe_error_text(error))
        return None


def purchase_refused(
    chat_id: int, account_id: int, service_id: int, reason: str
) -> None:
    refused(reason)
    record_now(
        "order.refused",
        telegram_id=chat_id,
        account_id=account_id or None,
        result="refused",
        summary=f"Purchase of service {service_id} refused, {reason}",
        details={"reason": reason, "service_id": service_id},
    )


def place_paid_order(
    chat_id: int, account_id: int, service_id: int, shown: Optional[int] = None
) -> Order:
    """`shown` is the amount on the confirmation the customer pressed.

    Without it (old buttons, the free test service) no code is used. With it the
    saved code is tried; a refused code gives way to the full price, and an order
    that would cost more than `shown` is refused (PriceChangedError).
    """
    try:
        return _place_paid_order(chat_id, account_id, service_id, shown)
    except EloraApplicationError as error:
        purchase_refused(chat_id, account_id, service_id, type(error).__name__)
        raise
    except Exception as error:
        failed(error)
        reason = type(error).__name__
        record_now(
            "order.failed",
            telegram_id=chat_id,
            account_id=account_id or None,
            result="failed",
            summary=f"Purchase of service {service_id} failed, {reason}",
            details={"reason": reason, "service_id": service_id},
        )
        raise


def _place_paid_order(chat_id, account_id, service_id, shown) -> Order:
    if account_id > 0 and is_free_plan(service_id):
        raise FreeServiceRenewalError()  # a forged button must not renew for free
    code_id = channel = None
    if shown is not None:
        with GetDB() as db:
            db_user = user_service.get_user_by_telegram_chat_id(
                db=db, telegram_chat_id=chat_id
            )
            db_service = commerce_service.get_service(db=db, service_id=service_id)
            saved = (
                discount_service.saved_code(db, db_user.id)
                if db_user and db_service and (db_service.price or 0) > 0
                else None
            )
            if saved:
                code_id, channel = saved[0].id, saved[1].channel

    if code_id is not None:
        # Telegram is asked before any lock is taken
        channel_ok = check_channel(channel, chat_id) if channel else None
        try:
            return _place(chat_id, account_id, service_id, code_id, channel_ok, shown)
        except DiscountRefused as refused:
            logger.info(f"Saved code not used for {chat_id}: {refused.reason.value}")
    return _place(chat_id, account_id, service_id, None, None, shown)


def _place(chat_id, account_id, service_id, code_id, channel_ok, shown) -> Order:
    # One session: create_order reads the balance of the user loaded here.
    with GetDB() as db:
        db_account = None

        db_user = user_service.get_user_by_telegram_chat_id(
            db=db, telegram_chat_id=chat_id
        )

        db_service = commerce_service.get_service(db=db, service_id=service_id)

        if account_id > 0:
            db_account = account_service.get_account(db, account_id=account_id)
            if (
                db_account is None
            ):  # deleted since the confirmation: never buy a new one
                raise AccountOwnershipError()
            # owner only: create_order answers for another customer's account
            if db_account.user_id == db_user.id and db_account.is_test:
                raise FreeServiceRenewalError()  # a free service is never renewed

        order = OrderCreate(user_id=db_user.id, status=OrderStatus.paid)

        return commerce_service.create_order(
            db=db,
            db_user=db_user,
            db_account=db_account,
            db_service=db_service,
            order=order,
            discount_code_id=code_id,
            channel_ok=channel_ok,
            max_payable=shown,
        )


def get_user_referral_count(telegram_user) -> int:
    try:
        with GetDB() as db:
            db_user = user_service.get_user_by_telegram_chat_id(
                db=db, telegram_chat_id=telegram_user.id
            )

            return invited_count(db, db_user.id)
    except Exception as error:
        logger.error(error)

    return 0


def add_or_get_user(telegram_user, referral_user: User = None) -> UserResponse:
    # The chat ID is the only identity; usernames never match or merge rows.
    try:
        referral_id = referral_user.id if referral_user else None
        if referral_user:
            logger.info(f"Referral User is 👤 {referral_user.full_name}")
        tg_username = telegram_user.username or None  # NULL, not "", so no clash

        with GetDB() as db:
            for attempt in (1, 2):
                try:
                    db_user = user_service.get_user_by_telegram_chat_id(
                        db=db, telegram_chat_id=telegram_user.id
                    )
                    # Clear the old holder first; the commit below saves both.
                    user_service.release_telegram_username(
                        db, tg_username, keep_user_id=db_user.id if db_user else None
                    )

                    if not db_user:
                        logger.info("Create telegram user for:" + str(telegram_user))
                        user = UserCreate(
                            username=user_service.pick_free_username(
                                db, tg_username, telegram_user.id
                            ),
                            referral_user_id=referral_id,
                            first_name=telegram_user.first_name,
                            last_name=telegram_user.last_name,
                            telegram_chat_id=telegram_user.id,
                            telegram_username=tg_username,
                            password=get_random_string(10),
                            enable=True,
                        )
                        db_user = user_service.create_user(db=db, user=user)
                        if referral_id:
                            try:
                                register_referral(db, referral_id, db_user.id)
                            except Exception as error:
                                db.rollback()
                                logger.error(error)
                    else:
                        db_user = user_service.update_user_info(
                            db=db,
                            db_user=db_user,
                            username=db_user.username,
                            first_name=telegram_user.first_name,
                            last_name=telegram_user.last_name,
                            telegram_username=tg_username,
                        )

                        logger.info(
                            f"Telegram user info updated for 👤 {db_user.full_name} ({db_user.telegram_username}/{db_user.telegram_chat_id})"
                        )

                    return UserResponse.from_orm(db_user)
                except IntegrityError as error:
                    # Lost a race (same insert or name): undo, read again, retry once.
                    db.rollback()
                    logger.warning(f"add_or_get_user attempt {attempt}: {error}")

            db_user = user_service.get_user_by_telegram_chat_id(
                db=db, telegram_chat_id=telegram_user.id
            )
            if db_user:
                return UserResponse.from_orm(db_user)
    except Exception as err:
        logger.error(err)


def get_all_account_usage(delta: int):
    result = 0

    with GetDB() as db:
        data_usage = account_service.get_all_accounts_used_traffic(db=db, delta=delta)
        if data_usage.download is not None:
            result += data_usage.download

        if data_usage.upload is not None:
            result += data_usage.upload

    return result


def get_all_account_usage_report(delta: int) -> List[AccountUsedTrafficReportResponse]:
    with GetDB() as db:
        return account_service.get_account_used_traffic_report(
            db=db, start_date=_get_date(delta)
        )


def get_accounts(enable: bool, test_account: bool):
    with GetDB() as db:
        return account_service.get_accounts(
            db=db, filter_enable=True, enable=enable, test_account=test_account
        )


def get_available_payment_accounts(user_id: int) -> List[PaymentAccount]:
    with GetDB() as db:
        payment_accounts = commerce_service.get_available_payment_accounts_for_bot(
            db=db, user_id=user_id
        )

        return payment_accounts


def get_payment_account(payment_account_id: int) -> PaymentAccount:
    with GetDB() as db:
        payment_account = commerce_service.get_payment_account(db, payment_account_id)

        return payment_account


def get_orders(
    delta: int = 0,
    status: OrderStatus = None,
    account_id: int = 0,
    return_with_count: bool = True,
):
    with GetDB() as db:
        start_date = None

        if delta > 0:
            start_date = _get_date(delta=delta)

        return commerce_service.get_orders(
            db=db,
            start_date=start_date,
            status=status,
            account_id=account_id,
            return_with_count=return_with_count,
        )


def get_reserved_order(account_id: int) -> Optional[Order]:
    with GetDB() as db:
        return commerce_service.get_reserved_order(db=db, account_id=account_id)


def get_reserve_refund(order) -> int:
    with GetDB() as db:
        return commerce_service.get_order_refund(db, order)


def cancel_own_reserve(telegram_user, account_id: int, order_id: int) -> int:
    """Cancel the caller's own reserve; the amount returned to the balance."""
    with GetDB() as db:
        db_user = user_service.get_user_by_telegram_chat_id(
            db=db, telegram_chat_id=telegram_user.id
        )
        return commerce_service.cancel_own_reserve(db, db_user, account_id, order_id)


def get_transaction_sum(
    delta: int = 0,
    type_: TransactionType = None,
) -> int:
    with GetDB() as db:
        return commerce_service.get_transactions_sum(
            db=db, start_date=_get_date(delta=delta) if delta > 0 else None, type_=type_
        )


def get_random_string(length):
    # choose from all lowercase letter
    letters = string.ascii_lowercase
    result_str = "".join(random.choice(letters) for i in range(length))
    return result_str


def get_my_accounts(user_id: int):
    with GetDB() as db:
        accounts = account_service.get_my_accounts(db=db, user_id=user_id)

        return accounts


def get_account(account_id: int):
    with GetDB() as db:
        account = account_service.get_account(db=db, account_id=account_id)

        return account


def get_own_account(telegram_user, account_id) -> Optional[Account]:
    """The account, only if it belongs to the caller. Button data can be forged."""
    with GetDB() as db:
        db_user = user_service.get_user_by_telegram_chat_id(
            db=db, telegram_chat_id=telegram_user.id
        )
        db_account = None
        if str(account_id).isdecimal() and len(str(account_id)) < 19:
            db_account = account_service.get_account(db, account_id=int(account_id))

        if db_user and db_account and db_account.user_id == db_user.id:
            return db_account

    logger.warning(f"User {telegram_user.id} asked for account {account_id!r}")
    return None


def replace_account_uuid(account_id: int, uuid_prefix: str) -> Optional[str]:
    with GetDB() as db:
        return account_service.replace_account_uuid(db, account_id, uuid_prefix)


def update_account_user_title(account_id: int, title: str):
    with GetDB() as db:
        db_account = account_service.get_account(db=db, account_id=account_id)
        new_db_account = account_service.update_account_user_title(
            db=db, db_account=db_account, title=title
        )

        return new_db_account


def get_user(user_id=0) -> User:
    with GetDB() as db:
        account = user_service.get_user(db=db, user_id=user_id)

        return account


def allow_to_get_new_test_service(user_id: int) -> bool:
    with GetDB() as db:
        db_user = user_service.get_user(db=db, user_id=user_id)
        orders, count = commerce_service.get_orders(
            db=db,
            start_date=_get_date(config.TEST_ACCOUNT_LIMIT_INTERVAL_DAYS),
            user_id=db_user.id,
            service_id=config.TEST_SERVICE_ID,
        )

        if count > 0:
            return False
        else:
            return True


def get_readable_size(size: int):
    return humanize.naturalsize(size, binary=True, format="%.2f")


SIZE_UNITS_FA = {
    "Byte": "بایت",
    "Bytes": "بایت",
    "KiB": "کیلوبایت",
    "MiB": "مگابایت",
    "GiB": "گیگابایت",
    "TiB": "ترابایت",
}


def get_readable_size_fa(size: int) -> str:
    """For customers; the admin reports use get_readable_size."""
    value, unit = get_readable_size(size or 0).split(" ")
    return f"{value} {SIZE_UNITS_FA.get(unit, unit)}"


def get_readable_size_short(size: int):
    return humanize.naturalsize(size, binary=True, gnu=True, format="%.0f")


def get_jalali_datetime(ts: float) -> str:
    return JalaliDateTime.fromtimestamp(ts, pytz.timezone("Asia/Tehran")).strftime(
        "%Y/%m/%d %H:%M"
    )


def get_jalali_date(ms: int):
    return JalaliDateTime.fromtimestamp(ms, pytz.timezone("Asia/Tehran")).strftime(
        "%Y/%m/%d"
    )


def get_price_readable(price):
    if price:
        return f"{price :,}"
    else:
        return 0


def _get_date(delta: int, before: bool = True):
    today = datetime.datetime.utcnow()

    if before:
        return today - datetime.timedelta(days=delta)
    else:
        return today + datetime.timedelta(days=delta)
