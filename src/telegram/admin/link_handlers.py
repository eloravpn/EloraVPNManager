import html
import re

from telebot import types

from src.admins import link
from src.database import GetDB
from src.logger import logger
from src.telegram import bot
from src.telegram.admin import link_notice
from src.telegram.topup import command_menu

_START = re.compile(r"/start link_([A-Za-z0-9_-]+)")

LINKED = "✅ این حساب تلگرام به مدیر «{username}» وصل شد."
OPEN_PAYMENT_BOT = (
    "\n\nبرای دریافت رسیدها، یک بار ربات پرداخت را باز کنید و «شروع» را بزنید:\n{url}"
)
BAD_CODE = "این لینک معتبر نیست یا منقضی شده است. در پنل یک لینک تازه بسازید."
ALREADY_LINKED = "این حساب تلگرام به مدیر دیگری وصل است."
TRY_AGAIN = "مشکلی پیش آمد. لطفاً دوباره تلاش کنید."


# Loaded before the handlers in user/, so an admin needs neither a customer record
# nor to join the customers' channel. Only in private: a group would see the code.
@bot.message_handler(
    commands=["start"],
    chat_types=["private"],
    func=lambda message: _START.fullmatch(message.text or "") is not None,
)
def link_telegram(message: types.Message):
    code = _START.fullmatch(message.text).group(1)
    user = message.from_user
    try:
        with GetDB() as db:
            change = link.redeem(db, code, user.id, user.username)
    except link.BadCode:
        bot.send_message(message.chat.id, BAD_CODE)
        return
    except link.AlreadyLinked:
        bot.send_message(message.chat.id, ALREADY_LINKED)
        return
    except Exception as error:
        # only the class name: the text of an error may hold the code
        logger.error(f"could not link a Telegram account: {type(error).__name__}")
        bot.send_message(message.chat.id, TRY_AGAIN)
        return

    if change.old_id != change.new_id:
        command_menu.refresh_one(change.old_id)
    command_menu.refresh_one(change.new_id)
    text = LINKED.format(username=html.escape(change.username))
    url = command_menu.payment_bot_url()
    if url:
        text += OPEN_PAYMENT_BOT.format(url=url)
    try:
        bot.send_message(message.chat.id, text, parse_mode="html")
    finally:
        link_notice.link_changed(change)
