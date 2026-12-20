"""Typing a new service name. Registered before user_handlers.py, so its regexp menu
handlers and the fallback never take a name. Loaded once by src.telegram: nothing
imports this module."""

import unicodedata

from telebot import types

from src.telegram import bot, utils
from src.telegram.user import messages, purchase
from src.telegram.user.keyboard import BotUserKeyboard
from src.topup import flow

STEP = purchase.RENAME_STEP
NAME_MAX = 40


def _waiting(message: types.Message) -> bool:
    text = message.text or ""
    if not text or text in purchase.CANCEL_WORDS:  # the cancel handler answers
        return False
    with utils.GetDB() as db:
        row = flow.get_step(db, message.chat.id, "customer")
        if row is None or row.step != STEP:
            return False
        if text.startswith("/") or text in purchase.MENU_CAPTIONS:
            # the exact button or a command: it leaves the rename and goes on to its own handler
            flow.clear(db, message.chat.id, "customer")
            return False
    return True


def valid_name(text: str):
    """The trimmed name, or None. A control character also covers a second line."""
    name = (text or "").strip()
    if not 1 <= len(name) <= NAME_MAX:
        return None
    if any(unicodedata.category(c) == "Cc" for c in name):
        return None
    return name


@bot.message_handler(func=_waiting, is_subscribed_user=True)
def name_typed(message: types.Message):
    chat_id = message.chat.id
    name = valid_name(message.text)
    if name is None:
        bot.send_message(chat_id, messages.RENAME_BAD_NAME)
        return  # stays in the step: the customer can type another
    with utils.GetDB() as db:
        row = flow.get_step(db, chat_id, "customer")
        account_id = (row.payload or {}).get("account_id") if row else None
        flow.clear(db, chat_id, "customer")
    # the owner is checked again: the service may be gone or the step forged
    if utils.get_own_account(message.from_user, account_id) is None:
        bot.send_message(chat_id, messages.RENAME_ACCOUNT_GONE)
        return
    utils.update_account_user_title(account_id=int(account_id), title=name)
    bot.send_message(
        chat_id,
        messages.CHANGE_SERVICE_NAME_SUCCESS,
        reply_markup=BotUserKeyboard.main_menu(),
    )
