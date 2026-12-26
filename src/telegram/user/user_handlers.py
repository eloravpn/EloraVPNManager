import html
import io
import re
import threading
import time
import traceback
from datetime import datetime

import qrcode as qrcode
from telebot import types, custom_filters
from telebot.apihelper import ApiTelegramException
from telebot.custom_filters import IsReplyFilter
from telebot.types import ForceReply

from src import config
from src.activity.bot import failed, refused
from src.activity.service import record_now
from src.campaign.invite import bot_user_name
from src.database import GetDB
from src.logger import logger
from src.referral.service import profile_reward_info
from src.commerce.exc import (
    MaxOpenOrderError,
    MaxPendingOrderError,
    NoEnoughBalanceError,
    AccountOwnershipError,
    PriceChangedError,
    ReserveAlreadyExistsError,
    ReserveNotFoundError,
    ReserveStartingError,
    UserBannedError,
)
from src.telegram import bot, utils
from src.telegram.user import captions, discount_messages, messages, purchase
from src.telegram.user.keyboard import BotUserKeyboard
from src.topup import flow, resume
from src.topup.messages import support_link
from src.users.models import User

# Set on a message once the membership filter has answered it, so the catch-all
# below does not add a second reply.
GATE_REPLIED = "_gate_replied"
CHANNEL_ALERT_EVERY = 600  # seconds between admin alerts about a failing check
_channel_alert_lock = threading.Lock()
_last_channel_alert = None


@bot.message_handler(content_types=["web_app_data"])
def echo_yall(message):
    logger.info(message)
    bot.send_message(message.chat.id, "ممنون از شما!")


class IsSubscribedUser(custom_filters.SimpleCustomFilter):
    # Class will check whether the user is admin or creator in group or not
    key = "is_subscribed_user"

    @staticmethod
    def check(message: types.Message):
        try:
            telegram_user = message.from_user

            referral_user = None

            if isinstance(message, types.Message) and message.text:
                referral_user = IsSubscribedUser.get_referral_user(
                    message_text=message.text
                )

            user = utils.add_or_get_user(
                telegram_user=telegram_user, referral_user=referral_user
            )

            if user.banned:
                return IsSubscribedUser.refuse_banned(message)

            # Saved before the membership check: a link opened by someone who has
            # not joined yet must not lose the code. Silent, and never fatal.
            try:
                IsSubscribedUser.save_code_from(message)
            except Exception as error:
                logger.error(error)

            if not config.TELEGRAM_CHANNEL or not user.force_join_channel:
                return True
            else:
                result = bot.get_chat_member(
                    f"@{config.TELEGRAM_CHANNEL}", user_id=message.from_user.id
                )
                if result.status not in ["administrator", "creator", "member"]:
                    setattr(message, GATE_REPLIED, True)
                    refused("not in channel")
                    bot.send_message(
                        chat_id=message.from_user.id,
                        text=messages.PLEASE_SUBSCRIBE_MESSAGE.format(
                            admin_id=config.TELEGRAM_ADMIN_USER_NAME
                        ),
                        disable_web_page_preview=False,
                        reply_markup=BotUserKeyboard.channel_menu(),
                        parse_mode="markdown",
                    )
                    return False
                else:
                    return True
        except Exception as error:
            logger.error(utils.safe_error_text(error))
            IsSubscribedUser.report_failure(message, error)

        return False

    @staticmethod
    def refuse_banned(message) -> bool:
        """The note, once, and nothing else runs. Support still works."""
        if isinstance(message, types.Message) and (message.text or "").strip() in (
            captions.SUPPORT,
            captions.OLD_SUPPORT,
        ):
            return True
        refused("banned")
        if not getattr(message, GATE_REPLIED, False):
            setattr(message, GATE_REPLIED, True)
            if isinstance(message, types.CallbackQuery):
                bot.answer_callback_query(message.id)  # the button stops loading
            bot.send_message(
                message.from_user.id, messages.banned_note(), parse_mode="html"
            )
        return False

    @staticmethod
    def report_failure(message, error) -> None:
        """The check itself broke: access stays denied, but never in silence."""
        global _last_channel_alert
        failed(error)
        setattr(message, GATE_REPLIED, True)
        try:
            bot.send_message(message.from_user.id, messages.TRY_AGAIN_LATER)
        except Exception as send_error:
            logger.error(utils.safe_error_text(send_error))
        with _channel_alert_lock:
            now = time.monotonic()
            if (
                _last_channel_alert is not None
                and now - _last_channel_alert < CHANNEL_ALERT_EVERY
            ):
                return
            _last_channel_alert = now
        try:
            utils.send_message_to_admin(
                messages.CHANNEL_CHECK_ADMIN_ALERT.format(
                    error=html.escape(utils.safe_error_text(error))
                )
            )
        except Exception as alert_error:
            logger.error(utils.safe_error_text(alert_error))
        record_now(
            "bot.check_failed",
            telegram_id=message.from_user.id,
            result="failed",
            summary="The check at the entrance of the bot failed",
            details={"reason": type(error).__name__},
        )

    @staticmethod
    def save_code_from(update) -> None:
        code = None
        if isinstance(update, types.Message):
            code = purchase.code_from_start(update.text)
        elif isinstance(update, types.CallbackQuery) and (update.data or "").startswith(
            "dc:use:"
        ):
            code = update.data[len("dc:use:") :]
        if code:
            purchase.save_code_for(update.from_user.id, code)

    @staticmethod
    def get_referral_user(message_text) -> User:
        # the secret of an admin, sent in a group for example: keep it out of the log
        if re.match(r"/start\S*\s+link_", message_text):
            return None
        user = None
        try:
            if message_text.startswith("/start") and not (
                purchase.code_from_start(message_text)
            ):
                split_message_text = message_text.split(" ")
                if len(split_message_text) == 2:
                    referral_code = message_text.split(" ")[1]
                    logger.info(f"Referral code: {referral_code}")
                    user = utils.get_user(user_id=int(referral_code))
        except Exception as error:
            logger.error(error)
        return user


def _buy_button():
    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(
        types.InlineKeyboardButton(
            text=discount_messages.BTN_BUY, callback_data="buy_service:"
        )
    )
    return keyboard


def _delete_old_message(call: types.CallbackQuery) -> None:
    """Telegram refuses to delete old messages: the new one must still be sent."""
    try:
        bot.delete_message(chat_id=call.from_user.id, message_id=call.message.id)
    except ApiTelegramException as error:
        logger.warning(error)


def _button_ids(data: str):
    """(service_id, account_id) from `name:<service>:<account>...`; button data can be forged."""
    parts = data.split(":")
    if len(parts) > 2 and all(p.isdecimal() and len(p) < 19 for p in parts[1:3]):
        return int(parts[1]), int(parts[2])
    return None


def _purchase_failed(call: types.CallbackQuery) -> None:
    try:
        bot.edit_message_text(
            message_id=call.message.message_id,
            chat_id=call.message.chat.id,
            text=messages.PURCHASE_UNKNOWN_ERROR,
            parse_mode="html",
        )
    except Exception as error:
        logger.error(utils.safe_error_text(error))
        bot.send_message(
            call.from_user.id, messages.PURCHASE_UNKNOWN_ERROR, parse_mode="html"
        )


def _service_disabled(
    call: types.CallbackQuery, service_id: int, account_id: int
) -> None:
    utils.purchase_refused(
        call.from_user.id, account_id, service_id, "service disabled"
    )
    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(
        types.InlineKeyboardButton(
            text=captions.BUY_OR_RECHARGE_SERVICE,
            callback_data="buy_or_recharge_service:",
        )
    )
    bot.send_message(
        call.from_user.id,
        messages.SERVICE_DISABLED,
        reply_markup=keyboard,
        parse_mode="html",
    )


bot.add_custom_filter(IsSubscribedUser())
bot.add_custom_filter(IsReplyFilter())


@bot.message_handler(commands=["game"], is_subscribed_user=True)
def start_game(message: types.Message):
    keyboard = types.InlineKeyboardMarkup(row_width=1)

    keyboard.add(
        types.InlineKeyboardButton(
            text="🚀 شروع بازی", web_app=types.WebAppInfo(url=config.WEB_APP_URL)
        )
    )

    bot.send_message(
        chat_id=message.from_user.id,
        text="🎮 آماده بازی هستید؟",
        disable_web_page_preview=True,
        reply_markup=keyboard,
        parse_mode="markdown",
    )


# Handle '/start' and '/help'
@bot.message_handler(commands=["help", "start"], is_subscribed_user=True)
def send_welcome(message: types.Message):
    bot.send_message(
        chat_id=message.from_user.id,
        text=messages.WELCOME_MESSAGE.format(
            admin_id=config.TELEGRAM_ADMIN_USER_NAME,
            telegram_channel_url=config.TELEGRAM_CHANNEL_URL,
        ),
        disable_web_page_preview=True,
        reply_markup=BotUserKeyboard.main_menu(),
        parse_mode="markdown",
    )

    # a code is never put in the Markdown text above: "_" would break it
    if purchase.code_from_start(message.text):
        bot.send_message(
            chat_id=message.from_user.id,
            text=purchase.save_code_for(
                message.from_user.id, purchase.code_from_start(message.text)
            ),
            reply_markup=_buy_button(),
            parse_mode="html",
        )


# Handle all other messages with content_type 'text' (content_types defaults to ['text'])
# @bot.message_handler(func=lambda message: True)
# def echo_message(message):
#     bot.reply_to(message, message.text)


def _help_message() -> dict:
    return dict(
        text=messages.USAGE_HELP_MESSAGE,
        reply_markup=BotUserKeyboard.help_links(),
        parse_mode="html",
    )


@bot.message_handler(regexp=captions.HELP, is_subscribed_user=True)
def help_command(message):
    bot.reply_to(message, **_help_message())


# other messages (reminders, receipts) carry this button
@bot.callback_query_handler(
    func=lambda call: call.data.split(":")[0] == "help_links", is_subscribed_user=True
)
def help_links(call: types.CallbackQuery):
    bot.send_message(call.from_user.id, **_help_message())
    bot.answer_callback_query(callback_query_id=call.id)


@bot.message_handler(
    regexp=f"{captions.PRICE_LIST}|{captions.OLD_PRICE_LIST}", is_subscribed_user=True
)
def price_list(message):
    services = utils.get_available_service()
    if not services:
        bot.reply_to(message, messages.NO_SERVICE_FOR_SALE)
        return
    pages = purchase.price_list_pages(services)
    for number, page in enumerate(pages, 1):
        bot.send_message(
            message.chat.id,
            page,
            reply_markup=_buy_button() if number == len(pages) else None,
            parse_mode="html",
        )


@bot.message_handler(regexp=captions.MY_PROFILE, is_subscribed_user=True)
def my_profile(message):
    telegram_user = message.from_user
    user = utils.add_or_get_user(telegram_user=telegram_user)

    friend_bonus, reward_points = 0, 0
    friend_pay_on = reward_pay_on = "purchase"
    bot_name = config.BOT_USER_NAME  # kept if the database read below fails
    try:
        with GetDB() as db:
            bot_name = bot_user_name(db)
            friend_bonus, reward_points, friend_pay_on, reward_pay_on = (
                profile_reward_info(db, user.id)
            )
    except Exception as error:
        logger.error(error)

    bot.reply_to(
        message,
        messages.MY_PROFILE.format(
            user_id=user.id,
            bot_user_name=bot_name,
            full_name=html.escape(telegram_user.full_name),
            balance=user.balance_readable if user.balance_readable else 0,
            referral_count=utils.get_user_referral_count(telegram_user=telegram_user),
            friend_bonus=friend_bonus,
            reward_points=reward_points,
            reward_toman=f"{(reward_points or 0) * config.CLUB_SCORE_PRICE:,}",
            friend_toman=f"{(friend_bonus or 0) * config.CLUB_SCORE_PRICE:,}",
            friend_when=messages.REWARD_WHEN[friend_pay_on],
            reward_when=messages.REWARD_WHEN[reward_pay_on],
        ),
        reply_markup=BotUserKeyboard.history_button(),
        parse_mode="html",
    )


@bot.message_handler(
    regexp=f"{captions.SUPPORT}|{captions.OLD_SUPPORT}", is_subscribed_user=True
)
def support(message):
    bot.reply_to(
        message,
        text=messages.SUPPORT_MESSAGE.format(
            telegram_channel_url=config.TELEGRAM_CHANNEL_URL,
            admin_id=config.TELEGRAM_ADMIN_USER_NAME,
        ),
        parse_mode="markdown",
    )


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("my_services:"), is_subscribed_user=True
)
def my_services_call(call: types.CallbackQuery):

    _delete_old_message(call)

    _my_services(call=call)

    bot.answer_callback_query(callback_query_id=call.id)


@bot.message_handler(
    regexp=f"{captions.MY_SERVICES}|{captions.OLD_MY_SERVICES}", is_subscribed_user=True
)
def my_services(message: types.Message):

    _my_services(message=message)


def _my_services(message: types.Message = None, call: types.CallbackQuery = None):
    if message:
        telegram_user = message.from_user
    else:
        telegram_user = call.from_user

    user = utils.add_or_get_user(telegram_user=telegram_user)

    my_accounts = sorted(user.accounts, key=lambda x: x.modified_at, reverse=True)

    if not my_accounts:
        if call:
            bot.send_message(
                chat_id=call.from_user.id, text=messages.NO_ACCOUNT_MESSAGE
            )
        else:
            bot.reply_to(message, messages.NO_ACCOUNT_MESSAGE)

    else:
        if call:
            bot.send_message(
                chat_id=call.from_user.id,
                text=messages.ACCOUNT_LIST_MESSAGE,
                reply_markup=BotUserKeyboard.my_accounts(accounts=my_accounts),
                parse_mode="markdown",
            )
        else:
            bot.reply_to(
                message=message,
                text=messages.ACCOUNT_LIST_MESSAGE,
                reply_markup=BotUserKeyboard.my_accounts(accounts=my_accounts),
                parse_mode="markdown",
            )


@bot.message_handler(regexp=captions.GET_TEST_SERVICE, is_subscribed_user=True)
def get_test_service(message):
    telegram_user = message.from_user
    user = utils.add_or_get_user(telegram_user=telegram_user)

    if config.TEST_SERVICE_ID <= 0:
        utils.purchase_refused(telegram_user.id, 0, 0, "no free service")
        bot.reply_to(message, messages.GET_TEST_SERVICE_UNAVAILABLE)
        return

    if not utils.allow_to_get_new_test_service(user_id=user.id):
        utils.purchase_refused(
            telegram_user.id, 0, config.TEST_SERVICE_ID, "free service limit"
        )
        bot.reply_to(
            message,
            messages.GET_TEST_SERVICE_NOT_ALLOWED.format(
                day=config.TEST_ACCOUNT_LIMIT_INTERVAL_DAYS,
            ),
            parse_mode="html",
            disable_web_page_preview=True,
        )
        return

    try:
        utils.place_paid_order(
            chat_id=user.telegram_chat_id,
            account_id=0,
            service_id=config.TEST_SERVICE_ID,
        )
    except UserBannedError:
        bot.reply_to(message, messages.banned_note(), parse_mode="html")
        return
    except Exception as error:
        failed(error)
        logger.error(error)
        bot.reply_to(message, messages.GET_TEST_SERVICE_FAILED)
        utils.send_message_to_admin(
            messages.GET_TEST_SERVICE_ERROR_ADMIN_ALERT.format(
                chat_id=telegram_user.id,
                full_name=html.escape(telegram_user.full_name),
            ),
            disable_notification=False,
        )
        return

    bot.reply_to(
        message,
        messages.GET_TEST_SERVICE_SUCCESS,
        parse_mode="html",
        disable_web_page_preview=True,
    )


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("buy_or_recharge_service:"),
    is_subscribed_user=True,
)
def buy_or_recharge_service_call(call: types.CallbackQuery):

    _delete_old_message(call)

    _buy_or_recharge_service(call=call)

    bot.answer_callback_query(callback_query_id=call.id)


@bot.message_handler(regexp=captions.BUY_OR_RECHARGE_SERVICE, is_subscribed_user=True)
def buy_or_recharge_service_message(message):

    _buy_or_recharge_service(message)


def _buy_or_recharge_service(
    message: types.Message = None, call: types.CallbackQuery = None
):
    available_services = utils.get_available_service()
    if not available_services:
        if call:
            bot.send_message(
                chat_id=call.from_user.id, text=messages.NO_SERVICE_FOR_SALE
            )
        else:
            bot.reply_to(message, messages.NO_SERVICE_FOR_SALE)
    else:
        if call:
            bot.send_message(
                chat_id=call.from_user.id,
                text=messages.BUY_OR_RECHARGE_SERVICE,
                reply_markup=BotUserKeyboard.buy_or_recharge_services(
                    available_services=available_services
                ),
                parse_mode="html",
                disable_web_page_preview=True,
            )
        else:
            bot.reply_to(
                message,
                messages.BUY_OR_RECHARGE_SERVICE,
                reply_markup=BotUserKeyboard.buy_or_recharge_services(
                    available_services=available_services
                ),
                parse_mode="html",
                disable_web_page_preview=True,
            )


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("main_menu:"), is_subscribed_user=True
)
def main_menu(call: types.CallbackQuery):

    _delete_old_message(call)

    bot.send_message(
        chat_id=call.from_user.id,
        text=messages.WELCOME_MESSAGE.format(
            telegram_channel_url=config.TELEGRAM_CHANNEL_URL,
            admin_id=config.TELEGRAM_ADMIN_USER_NAME,
        ),
        disable_web_page_preview=True,
        reply_markup=BotUserKeyboard.main_menu(),
        parse_mode="markdown",
    )

    reminder = purchase.saved_offer_text(call.from_user.id)
    if reminder:
        bot.send_message(
            chat_id=call.from_user.id,
            text=reminder,
            reply_markup=_buy_button(),
            parse_mode="html",
        )

    bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("online_payment:"), is_subscribed_user=True
)
def online_payment(call: types.CallbackQuery):
    bot.answer_callback_query(
        callback_query_id=call.id,
        show_alert=True,
        text=messages.ONLINE_PAYMENT_IS_DISABLED,
    )


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("recharge_service_1:"),
    is_subscribed_user=True,
)
def recharge_service_1(call: types.CallbackQuery):
    telegram_user = call.from_user

    account = utils.get_own_account(telegram_user, call.data.split(":")[1])
    if not account:
        bot.answer_callback_query(callback_query_id=call.id)
        return
    account_id = account.id

    if account.is_test:  # as renew_with_code does: a free service is never renewed
        bot.send_message(
            call.from_user.id,
            messages.RENEW_TEST_REFUSED,
            reply_markup=BotUserKeyboard.buy_new_or_back(),
            parse_mode="html",
        )
        bot.answer_callback_query(callback_query_id=call.id)
        return

    if utils.get_reserved_order(account_id) is not None:
        bot.answer_callback_query(
            callback_query_id=call.id,
            text=messages.RESERVE_ALREADY_EXISTS,
            show_alert=True,
        )
        return

    service_detail = html.escape(utils.service_detail(account))

    available_services = utils.get_available_service()

    if not available_services:
        bot.send_message(
            text=messages.NO_SERVICE_FOR_SALE, chat_id=call.message.chat.id
        )
        bot.answer_callback_query(callback_query_id=call.id)
        return

    bot.reply_to(
        message=call.message,
        text=messages.RECHARGE_SERVICE_HELP.format(service_detail=service_detail),
        reply_markup=BotUserKeyboard.available_services(
            available_services=available_services, account_id=account_id
        ),
        parse_mode="html",
        disable_web_page_preview=True,
    )

    bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("recharge_service"),
    is_subscribed_user=True,
)
def recharge_service(call: types.CallbackQuery):
    user = utils.add_or_get_user(telegram_user=call.from_user)

    my_accounts = sorted(user.accounts, key=lambda x: x.modified_at, reverse=True)
    # worked out once: no free service, and no paid reserve already
    paid = [a for a in my_accounts if not a.is_test]
    eligible = [a for a in paid if utils.get_reserved_order(a.id) is None]

    if not my_accounts:
        bot.reply_to(call.message, messages.NO_ACCOUNT_MESSAGE)
    elif not eligible:
        bot.send_message(
            call.from_user.id,
            messages.RENEW_ALL_RESERVED if paid else messages.RENEW_NOTHING,
            reply_markup=BotUserKeyboard.buy_new_or_back(),
            parse_mode="html",
        )
    else:
        bot.reply_to(
            call.message,
            messages.SELECT_ACCOUNT_TO_RECHARGE_MESSAGE,
            reply_markup=BotUserKeyboard.select_account_to_recharge(accounts=eligible),
            parse_mode="markdown",
        )

    bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("buy_service_step_1:"),
    is_subscribed_user=True,
)
def buy_service_step_1(call: types.CallbackQuery):
    ids = _button_ids(call.data)
    service = utils.get_service(service_id=ids[0]) if ids else None

    if not ids:
        bot.send_message(call.from_user.id, discount_messages.ACCOUNT_REFUSED)
    elif service and service.enable:
        text, keyboard = purchase.confirmation(call.from_user.id, service, ids[1])
        try:
            utils.edit_or_send(
                call, text=text, reply_markup=keyboard, parse_mode="html"
            )
        except ApiTelegramException as error:
            if "message is not modified" not in str(error):
                raise
    else:
        _service_disabled(call, ids[0], ids[1])

    bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("buy_service_step_2:"),
    is_subscribed_user=True,
)
def buy_service_step_2(call: types.CallbackQuery):
    telegram_user = call.from_user

    ids = _button_ids(call.data)
    if not ids:
        bot.send_message(telegram_user.id, discount_messages.ACCOUNT_REFUSED)
        bot.answer_callback_query(callback_query_id=call.id)
        return
    parts = call.data.split(":")
    service_id, account_id = ids
    # the amount the customer saw; old buttons have none and never use a code
    shown = int(parts[3]) if len(parts) > 3 and parts[3].isdecimal() else None

    service = utils.get_service(service_id=int(service_id))

    user = utils.add_or_get_user(telegram_user=telegram_user)

    # Button data can be forged: only enabled services (campaign buttons may link
    # any of them), and the free test one keeps the same limit as its own button.
    if not (service and service.enable):
        _service_disabled(call, service_id, account_id)
        bot.answer_callback_query(callback_query_id=call.id)
        return
    if int(account_id) > 0 and utils.is_free_plan(int(service_id)):
        utils.purchase_refused(
            telegram_user.id, account_id, service_id, "free service renewal"
        )
        bot.send_message(telegram_user.id, messages.TEST_PLAN_NOT_RENEWABLE)
        bot.answer_callback_query(callback_query_id=call.id)
        return
    if int(service_id) == config.TEST_SERVICE_ID and not (
        utils.allow_to_get_new_test_service(user_id=user.id)
    ):
        utils.purchase_refused(
            telegram_user.id, account_id, service_id, "free service limit"
        )
        bot.send_message(
            telegram_user.id,
            messages.GET_TEST_SERVICE_NOT_ALLOWED.format(
                day=config.TEST_ACCOUNT_LIMIT_INTERVAL_DAYS
            ),
            parse_mode="html",
        )
        bot.answer_callback_query(callback_query_id=call.id)
        return

    try:
        order = utils.place_paid_order_once(
            chat_id=telegram_user.id,
            message_id=call.message.message_id,
            account_id=int(account_id),
            service_id=int(service_id),
            shown=shown,
        )
        if order is None:  # a second tap on the same confirmation
            bot.answer_callback_query(
                callback_query_id=call.id,
                text=messages.PURCHASE_ALREADY_HANDLED,
                show_alert=True,
            )
            return

        saved = purchase.saved_by_code(order.id) if shown is not None else 0
        extra = (
            "\n" + discount_messages.ORDER_SAVED.format(amount=f"{saved:,}")
            if saved
            else ""
        )
        if int(account_id) > 0:
            bot.edit_message_text(
                text=messages.RECHARGE_SERVICE_FINAL.format(order.id) + extra,
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="html",
            )
        else:
            bot.edit_message_text(
                text=messages.BUY_NEW_SERVICE_FINAL.format(order.id) + extra,
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="html",
            )
    except MaxOpenOrderError as error:
        bot.edit_message_text(
            message_id=call.message.message_id,
            chat_id=call.message.chat.id,
            text=messages.NEW_ORDER_MAX_OPEN_ORDERS.format(total="1"),
            parse_mode="html",
        )
    except UserBannedError:
        bot.edit_message_text(
            message_id=call.message.message_id,
            chat_id=call.message.chat.id,
            text=messages.banned_note(),
            parse_mode="html",
        )
    except AccountOwnershipError:
        # Only a forged or outdated button can name someone else's account.
        logger.warning(
            f"User {telegram_user.id} tried to recharge account {account_id}"
        )
        _purchase_failed(call)
    except MaxPendingOrderError as error:
        bot.edit_message_text(
            message_id=call.message.message_id,
            chat_id=call.message.chat.id,
            text=messages.NEW_ORDER_MAX_OPEN_ORDERS.format(total="1"),
            parse_mode="html",
        )
    except ReserveAlreadyExistsError:
        bot.edit_message_text(
            message_id=call.message.message_id,
            chat_id=call.message.chat.id,
            text=messages.RESERVE_ALREADY_EXISTS,
            parse_mode="html",
        )
    except PriceChangedError:
        # the code ended or the price rose: show what it costs now, never charge more
        text, keyboard = purchase.confirmation(
            telegram_user.id,
            service,
            int(account_id),
            note=discount_messages.PRICE_CHANGED,
        )
        try:
            utils.edit_or_send(
                call, text=text, reply_markup=keyboard, parse_mode="html"
            )
        except ApiTelegramException as error:
            if "message is not modified" not in str(error):
                raise
    except NoEnoughBalanceError:
        # the quote and balance are read again: the button's numbers may be old
        text = purchase.shortfall_text(
            telegram_user.id, service, with_code=shown is not None
        )
        if text is None:  # the balance covers it now: ask again, never "missing 0"
            text, keyboard = purchase.confirmation(
                telegram_user.id,
                service,
                account_id,
                note=discount_messages.BALANCE_CHANGED,
            )
        else:
            keyboard = BotUserKeyboard.low_balance(
                service.id,
                account_id,
                resume.START_PREFIX + f"{service.id}:{account_id}",
            )
        try:
            utils.edit_or_send(
                call, text=text, reply_markup=keyboard, parse_mode="html"
            )
        except ApiTelegramException as error:
            if "message is not modified" not in str(error):
                raise
    except utils.FreeServiceRenewalError:
        bot.edit_message_text(
            message_id=call.message.message_id,
            chat_id=call.message.chat.id,
            text=messages.RENEW_TEST_REFUSED,
            reply_markup=BotUserKeyboard.buy_new_or_back(),
            parse_mode="html",
        )
    except Exception as error:
        failed(error)
        # may come after the debit: the button stays used, and the customer is told to check
        # format_tb has the code lines only, not the error text
        logger.error(
            f"Purchase failed for user {telegram_user.id}: {utils.safe_error_text(error)}\n"
            + "".join(traceback.format_tb(error.__traceback__))
        )
        _purchase_failed(call)

    bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("buy_service"),
    is_subscribed_user=True,
)
def buy_service(call: types.CallbackQuery):
    available_services = utils.get_available_service()

    if not available_services:
        bot.reply_to(call.message, messages.NO_SERVICE_FOR_SALE)
    else:
        bot.reply_to(
            call.message,
            messages.BUY_NEW_SERVICE_HELP,
            reply_markup=BotUserKeyboard.available_services(
                available_services=available_services
            ),
            parse_mode="html",
            disable_web_page_preview=True,
        )

    bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("change_service_name:"),
    is_subscribed_user=True,
)
def change_service_name(call: types.CallbackQuery):
    account = utils.get_own_account(call.from_user, call.data.split(":")[1])
    if not account:
        bot.answer_callback_query(callback_query_id=call.id)
        return

    # the step is kept in the database (a restart keeps it), and it replaces any
    # other open one: a typed name must not be taken as a code or an amount
    with utils.GetDB() as db:
        if purchase.receipt_awaited(db, call.from_user.id):
            bot.send_message(call.from_user.id, messages.RECEIPT_FIRST)
            bot.answer_callback_query(callback_query_id=call.id)
            return
        flow.clear(db, call.from_user.id, "customer")
        flow.set_step(
            db,
            call.from_user.id,
            "customer",
            purchase.RENAME_STEP,
            {"account_id": account.id},
        )

    bot.send_message(
        call.from_user.id,
        messages.PLEASE_ENTER_NEW_SERVICE_NAME,
        reply_markup=ForceReply(),
    )
    bot.answer_callback_query(callback_query_id=call.id)


def _send_qr(chat_id, account) -> None:
    # in memory only: the image holds the subscription link
    picture = io.BytesIO()
    qrcode.make(f"{config.SUBSCRIPTION_BASE_URL}/{account.uuid}").save(picture)
    picture.seek(0)
    bot.send_chat_action(chat_id, "upload_document")
    bot.send_photo(
        caption=captions.ACCOUNT_LIST_ITEM.format(
            (
                utils.get_readable_size_short(account.data_limit)
                if (account.data_limit or 0) > 0
                else captions.UNLIMITED
            ),
            (
                captions.UNLIMITED
                if not account.expired_at
                else utils.get_jalali_date(account.expired_at.timestamp())
            ),
            captions.ENABLE if account.enable else captions.DISABLE,
        ),
        chat_id=chat_id,
        photo=picture,
    )


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("qrcode:"), is_subscribed_user=True
)
def account_qrcode(call: types.CallbackQuery):
    account = utils.get_own_account(call.from_user, call.data.split(":")[1])
    if not account:
        bot.answer_callback_query(callback_query_id=call.id)
        return

    try:
        _send_qr(call.from_user.id, account)
    except Exception as error:
        failed(error)
        # class name only: the text of an error can hold the link
        logger.error(f"QR failed: {type(error).__name__}")
        try:
            bot.send_message(call.from_user.id, messages.QR_FAILED)
        except Exception as send_error:
            logger.error(f"QR failed: {type(send_error).__name__}")
    finally:
        bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("replace_link:"), is_subscribed_user=True
)
def replace_link_ask(call: types.CallbackQuery):
    account = utils.get_own_account(call.from_user, call.data.split(":")[1])
    if not account or not account.enable:
        return _reserve_alert(call, messages.REPLACE_LINK_GONE)

    bot.edit_message_text(
        message_id=call.message.message_id,
        chat_id=call.from_user.id,
        text=messages.REPLACE_LINK_ASK,
        reply_markup=BotUserKeyboard.replace_link_confirm(account.id, account.uuid[:8]),
        parse_mode="html",
    )
    bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("replace_link_ok:"),
    is_subscribed_user=True,
)
def replace_link_confirm(call: types.CallbackQuery):
    parts = call.data.split(":")
    if len(parts) != 3 or not re.fullmatch(r"[0-9a-f]{8}", parts[2]):
        return bot.answer_callback_query(callback_query_id=call.id)
    # read again, owner and state checked again: the button may be old or forged
    account = utils.get_own_account(call.from_user, parts[1])
    if not account or not account.enable:
        return _reserve_alert(call, messages.REPLACE_LINK_GONE)
    try:
        if not utils.replace_account_uuid(account.id, parts[2]):
            return _reserve_alert(call, messages.REPLACE_LINK_GONE)
        account = utils.get_own_account(call.from_user, account.id)
    except Exception as error:
        failed(error)
        logger.error(f"Replace link failed: {type(error).__name__}")
        return _reserve_alert(call, messages.REPLACE_LINK_FAILED)

    try:
        bot.edit_message_text(
            message_id=call.message.message_id,
            chat_id=call.from_user.id,
            text=messages.REPLACE_LINK_DONE.format(
                link=html.escape(f"{config.SUBSCRIPTION_BASE_URL}/{account.uuid}")
            ),
            parse_mode="html",
        )
        _send_qr(call.from_user.id, account)
    except Exception as error:
        failed(error)
        # class name only: the text of an error can hold the link
        logger.error(f"Replace link message failed: {type(error).__name__}")
    bot.answer_callback_query(callback_query_id=call.id)


def _time_left(account, now: datetime) -> str:
    if not account.enable:
        return messages.TIME_DISABLED
    if not account.expired_at:
        return captions.UNLIMITED
    left = account.expired_at - now
    if left.total_seconds() <= 0:
        return messages.TIME_ENDED
    if left.days < 1:
        return messages.LESS_THAN_DAY
    return messages.DAYS_LEFT.format(days=left.days)


def _volume_left(account) -> str:
    if not account.data_limit:
        return captions.UNLIMITED
    left = max(0, account.data_limit - (account.used_traffic or 0))
    return utils.get_readable_size_fa(left) if left else messages.VOLUME_FINISHED


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("account_detail:"), is_subscribed_user=True
)
def account_detail(call: types.CallbackQuery):
    telegram_user = call.from_user

    account = utils.get_own_account(telegram_user, call.data.split(":")[1])
    if not account:
        bot.answer_callback_query(callback_query_id=call.id)
        return

    toast = None  # every tap is answered, with a short note when nothing changed
    try:
        now = datetime.now()  # the clock expired_at is written with
        used_traffic = account.used_traffic or 0
        used = utils.get_readable_size_fa(used_traffic)
        usage = (
            messages.USAGE.format(
                used=used,
                limit=utils.get_readable_size_fa(account.data_limit),
                percent=round((used_traffic / account.data_limit) * 100, 2),
            )
            if (account.data_limit or 0) > 0
            else messages.USAGE_UNLIMITED.format(used=used)
        )
        expired_at = (
            captions.UNLIMITED
            if not account.expired_at
            else utils.get_jalali_date(account.expired_at.timestamp())
        )

        db_order = utils.get_reserved_order(account.id)

        reserved_service_detail = messages.NO_RESERVED_SERVICE
        has_reserved_service = db_order is not None

        if db_order is not None:
            # the plain account label when the plan is gone or was never recorded
            reserved_service_detail = html.escape(str(account.service_title or ""))
            db_service = (
                utils.get_service(service_id=db_order.service_id)
                if (db_order.service_id or 0) > 0
                else None
            )
            if db_service:
                reserved_service_detail = messages.RESERVED_SERVICE_DETAIL.format(
                    name=html.escape(db_service.name or ""),
                    duration=db_order.duration,
                    traffic=(
                        utils.get_readable_size_fa(db_order.data_limit)
                        if db_order.data_limit
                        else captions.UNLIMITED
                    ),
                    date=utils.get_jalali_date(db_order.created_at.timestamp()),
                )

        bot.edit_message_text(
            message_id=call.message.message_id,
            text=messages.MY_ACCOUNT_MESSAGE.format(
                user_title=html.escape(account.user_title or captions.NO_NAME),
                status=captions.ENABLE if account.enable else captions.DISABLE,
                email=html.escape(str(account.email)),
                service_title=html.escape(account.service_title or captions.NO_NAME),
                reserve=reserved_service_detail,
                expired_at=expired_at,
                remaining_time_label=messages.REMAINING_TIME_LABEL,
                remaining_time=_time_left(account, now),
                usage=usage,
                remaining_volume_label=messages.REMAINING_VOLUME_LABEL,
                remaining_volume=_volume_left(account),
                devices_label=messages.DEVICES_LABEL,
                devices=account.ip_limit or captions.UNLIMITED,
                link=f"{config.SUBSCRIPTION_BASE_URL}/{account.uuid}",
                shown_label=messages.SHOWN_LABEL,
                shown_at=utils.get_jalali_datetime(now.timestamp()),
                update_every_label=messages.UPDATE_EVERY_LABEL,
                minutes=max(1, round(config.SYNC_ACCOUNTS_TRAFFIC_INTERVAL / 60)),
            ),
            chat_id=telegram_user.id,
            reply_markup=BotUserKeyboard.my_account(
                account=account, has_reserved_service=has_reserved_service
            ),
            parse_mode="html",
        )
    except ApiTelegramException as error:
        if "message is not modified" in str(error):
            toast = messages.REFRESH_NOT_CHANGED
        else:
            failed(error)
            logger.warning(utils.safe_error_text(error))
            toast = messages.REFRESH_FAILED
    except Exception as error:
        failed(error)
        logger.error(utils.safe_error_text(error))
        toast = messages.REFRESH_FAILED
    finally:
        bot.answer_callback_query(callback_query_id=call.id, text=toast)


def _reserve_alert(call: types.CallbackQuery, text: str) -> None:
    # a toast: nothing is sent or edited, so a second tap adds no message
    bot.answer_callback_query(callback_query_id=call.id, text=text, show_alert=True)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("cancel_reserve:"), is_subscribed_user=True
)
def cancel_reserve_ask(call: types.CallbackQuery):
    account = utils.get_own_account(call.from_user, call.data.split(":")[1])
    order = utils.get_reserved_order(account.id) if account else None
    if order is None:
        return _reserve_alert(call, messages.CANCEL_RESERVE_GONE)
    if not account.enable:
        return _reserve_alert(call, messages.CANCEL_RESERVE_STARTING)

    service = utils.get_service(order.service_id) if order.service_id else None
    bot.edit_message_text(
        message_id=call.message.message_id,
        chat_id=call.from_user.id,
        text=messages.CANCEL_RESERVE_ASK.format(
            plan=html.escape(
                (service.name if service else None)
                or account.service_title
                or captions.NO_NAME
            ),
            amount=f"{utils.get_reserve_refund(order):,}",
        ),
        reply_markup=BotUserKeyboard.cancel_reserve_confirm(account.id, order.id),
        parse_mode="html",
    )
    bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("cancel_reserve_ok:"),
    is_subscribed_user=True,
)
def cancel_reserve_confirm(call: types.CallbackQuery):
    ids = _button_ids(call.data)
    if ids is None:
        return bot.answer_callback_query(callback_query_id=call.id)
    try:
        refund = utils.cancel_own_reserve(call.from_user, *ids)
    except ReserveStartingError:
        return _reserve_alert(call, messages.CANCEL_RESERVE_STARTING)
    except ReserveNotFoundError:
        return _reserve_alert(call, messages.CANCEL_RESERVE_GONE)
    except Exception as error:
        failed(error)
        logger.error(f"Cancel reserve failed: {utils.safe_error_text(error)}")
        return _reserve_alert(call, messages.CANCEL_RESERVE_FAILED)

    # the balance notification is the one new message; this only edits the question
    try:
        bot.edit_message_text(
            message_id=call.message.message_id,
            chat_id=call.from_user.id,
            text=(
                messages.CANCEL_RESERVE_DONE_REFUND.format(amount=f"{refund:,}")
                if refund > 0
                else messages.CANCEL_RESERVE_DONE
            ),
            parse_mode="html",
        )
    except Exception as error:
        logger.warning(utils.safe_error_text(error))
    bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data == "user_info", is_subscribed_user=True
)
def restart_command(call: types.CallbackQuery):
    telegram_user = call.from_user

    logger.info(f"Telegram user {telegram_user.full_name} Call {call.data}")

    bot.edit_message_text(
        call.data,
        call.message.chat.id,
        call.message.message_id,
        reply_markup=BotUserKeyboard.main_menu(),
    )


def _unanswered(message: types.Message) -> bool:
    return message.chat.type == "private" and not getattr(message, GATE_REPLIED, False)


# Keep this last: the first matching handler wins, and this one matches any
# private message. It is registered after every other handler (user_handlers.py
# loads last) and has its own membership gate, so func comes before the filter.
@bot.message_handler(
    content_types=[
        "text",
        "photo",
        "document",
        "sticker",
        "voice",
        "video",
        "audio",
        "animation",
        "video_note",
        "contact",
        "location",
    ],
    func=_unanswered,
    is_subscribed_user=True,
)
def fallback(message: types.Message):
    support = support_link(config.TELEGRAM_ADMIN_USER_NAME)
    bot.send_message(
        message.chat.id,
        messages.FALLBACK_MESSAGE.format(support=f"\n\n{support}" if support else ""),
        parse_mode="html",
        reply_markup=BotUserKeyboard.main_menu(),
        disable_web_page_preview=True,
    )
