"""Discount code buttons and typing. Helpers live in purchase.py (no handlers):
this module's handlers must be registered once, so nothing imports it."""

from telebot import types
from telebot.apihelper import ApiTelegramException

import src.users.service as user_service
from src.activity.bot import failed
from src.discount import service as discount_service
from src.logger import logger
from src.telegram import bot, utils
from src.telegram.user import discount_messages as dm
from src.telegram.user import messages, purchase
from src.topup import flow


def _buy_button() -> types.InlineKeyboardMarkup:
    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(
        types.InlineKeyboardButton(text=dm.BTN_BUY, callback_data="buy_service:")
    )
    return keyboard


def _service(data: str):
    """(service, account_id) from `dc:<kind>:<service>:<account>`; button data can be forged."""
    try:
        parts = data.split(":")
        service_id, account_id = int(parts[2]), int(parts[3])
    except (IndexError, ValueError):
        return None
    service = utils.get_service(service_id=service_id)
    if not (service and service.enable and (service.price or 0) > 0) or account_id < 0:
        return None
    return service, account_id


def _show(call, text: str, keyboard) -> None:
    try:
        utils.edit_or_send(call, text=text, reply_markup=keyboard, parse_mode="html")
    except ApiTelegramException as error:
        # nothing changed (a second tap): not worth failing for
        if "message is not modified" not in str(error):
            raise


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("dc:enter:"), is_subscribed_user=True
)
def enter_code(call: types.CallbackQuery):
    try:
        found = _service(call.data)
        if found:
            service, account_id = found
            with utils.GetDB() as db:
                if purchase.receipt_awaited(db, call.from_user.id):
                    bot.send_message(call.from_user.id, messages.RECEIPT_FIRST)
                    return
                # a half-finished top-up or name change must not take the code
                flow.clear(db, call.from_user.id, "customer")
                flow.set_step(
                    db,
                    call.from_user.id,
                    "customer",
                    purchase.STEP,
                    {"service_id": service.id, "account_id": account_id},
                )
            bot.send_message(
                chat_id=call.from_user.id, text=dm.ASK_CODE, parse_mode="html"
            )
    except Exception as error:
        failed(error)
        logger.error(error)
    finally:
        bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("dc:remove:"), is_subscribed_user=True
)
def remove_code(call: types.CallbackQuery):
    try:
        found = _service(call.data)
        if found:
            service, account_id = found
            with utils.GetDB() as db:
                user = user_service.get_user_by_telegram_chat_id(db, call.from_user.id)
                discount_service.remove_saved_code(db, user.id)
            text, keyboard = purchase.confirmation(
                call.from_user.id, service, account_id
            )
            _show(call, text, keyboard)
    except Exception as error:
        failed(error)
        logger.error(error)
    finally:
        bot.answer_callback_query(callback_query_id=call.id)


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("dc:use:"), is_subscribed_user=True
)
def use_code(call: types.CallbackQuery):
    try:
        text = purchase.save_code_for(call.from_user.id, call.data[len("dc:use:") :])
        bot.send_message(
            chat_id=call.from_user.id,
            text=text,
            reply_markup=_buy_button(),
            parse_mode="html",
        )
    except Exception as error:
        failed(error)
        logger.error(error)
    finally:
        bot.answer_callback_query(callback_query_id=call.id)


def _renew_button(account_id: int) -> types.InlineKeyboardMarkup:
    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(
        types.InlineKeyboardButton(
            text=dm.BTN_RENEW, callback_data=f"recharge_service_1:{account_id}"
        )
    )
    return keyboard


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("dc:renew:"), is_subscribed_user=True
)
def renew_with_code(call: types.CallbackQuery):
    """`dc:renew:<account id>:<code>`; the data can be forged, so nothing is trusted."""
    try:
        # at most 4 parts: whatever follows the account id is the code text
        parts = call.data.split(":", 3)
        if len(parts) < 4:
            bot.send_message(
                chat_id=call.from_user.id,
                text=dm.RENEW_UNAVAILABLE,
                reply_markup=_buy_button(),
                parse_mode="html",
            )
        else:
            # the code is saved whatever the account: its owner is checked there,
            # and the service may be gone by now (expired accounts get deleted)
            text = purchase.save_code_for(call.from_user.id, parts[3])
            account = None
            # a real id is short; a huge number would overflow the database column
            if len(parts[2]) <= 9:
                account = utils.get_own_account(call.from_user, parts[2])
            keyboard = (
                _buy_button()
                if account is None or account.is_test
                else _renew_button(account.id)
            )
            bot.send_message(
                chat_id=call.from_user.id,
                text=text,
                reply_markup=keyboard,
                parse_mode="html",
            )
    except Exception as error:
        failed(error)
        logger.error(error)
    finally:
        bot.answer_callback_query(callback_query_id=call.id)


def _waiting(message: types.Message) -> bool:
    text = message.text or ""
    if not text or text.startswith("/") or text in purchase.CANCEL_WORDS:
        return False
    if text in purchase.MENU_CAPTIONS:
        return False
    with utils.GetDB() as db:
        row = flow.get_step(db, message.chat.id, "customer")
        return row is not None and row.step == purchase.STEP


@bot.message_handler(func=_waiting, is_subscribed_user=True)
def code_typed(message: types.Message):
    chat_id = message.chat.id
    with utils.GetDB() as db:
        row = flow.get_step(db, chat_id, "customer")
        payload = {} if row is None else dict(row.payload or {})
    ok, text = purchase.try_save(chat_id, message.text)
    if not ok:
        bot.send_message(chat_id=chat_id, text=text, parse_mode="html")
        return  # stays in the step: the customer can type another
    with utils.GetDB() as db:
        flow.clear(db, chat_id, "customer")
    service = utils.get_service(service_id=int(payload.get("service_id", 0)))
    if not (service and service.enable):
        bot.send_message(
            chat_id=chat_id, text=text, reply_markup=_buy_button(), parse_mode="html"
        )
        return
    text, keyboard = purchase.confirmation(
        chat_id, service, int(payload.get("account_id", 0)), note=text
    )
    bot.send_message(
        chat_id=chat_id, text=text, reply_markup=keyboard, parse_mode="html"
    )
