from __future__ import annotations

import hashlib

from telebot import types

from src import config
from src.logger import logger
from src.database import GetDB
from src.telegram import bot, payment_bot, utils
from src.telegram.topup.messenger import TelebotMessenger
from src.telegram.user import captions, discount_messages, purchase
from src.telegram.user.keyboard import BotUserKeyboard
from src.topup import accounts as topup_accounts
from src.topup import admin as topup_admin
from src.topup import flow, messages, service
from src.topup.bonus import parse_toman_amount
from src.topup.messenger import Button
from src.topup.receipt import receipt_ref_from_message

messenger = TelebotMessenger(bot)
admin_messenger = TelebotMessenger(payment_bot) if payment_bot else None
ADMIN_IDS = {config.TELEGRAM_ADMIN_ID}
CANCEL_WORDS = {"/cancel", "انصراف"}
REPROMPT_CONTENT_TYPES = [
    "text", "sticker", "video", "audio", "voice", "animation", "video_note", "contact", "location",
]


def _step(chat_id):
    with GetDB() as db:
        row = flow.get_step(db, chat_id, "customer")
        return row.step if row else None


def _fmt(amount):
    return f"{amount:,}"


admin = (
    topup_admin.TopupAdmin(GetDB, ADMIN_IDS, messenger, admin_messenger)
    if admin_messenger is not None else None
)
accounts = (
    topup_accounts.AccountAdmin(GetDB, ADMIN_IDS, admin_messenger)
    if admin_messenger is not None else None
)


def _admin_step(chat_id):
    with GetDB() as db:
        row = flow.get_step(db, chat_id, "admin")
        return row.step if row else None


def post_admin_card(payment):
    try:
        if admin is None:
            raise RuntimeError("payment bot is not configured")
        admin.post_card(payment.id)
    except Exception:
        # the customer was already told "submitted": the admin must hear about it another way
        logger.exception("could not post top-up card %s", payment.id)
        try:
            utils.send_message_to_admin(messages.ADMIN_CARD_FAILED.format(
                id=payment.id, user_id=payment.user_id, amount=_fmt(payment.submitted_amount)))
        except Exception:
            logger.exception("could not alert the admin about top-up %s", payment.id)


def _waiting_at(message, step):
    """The chat is at `step` and this message belongs to it. A menu button or command
    passes through to its own handler. At the amount step it also clears the step, so
    later text is not read as an amount; the receipt step stays open (money may
    already be sent) because text is never read as an amount there."""
    if _step(message.chat.id) != step:
        return False
    text = message.text or ""
    if text in CANCEL_WORDS:
        return False
    if text in purchase.MENU_CAPTIONS or text.startswith("/"):
        if step == "ENTER_AMOUNT":
            with GetDB() as db:
                flow.clear(db, message.chat.id, "customer")
        return False
    return True


@bot.message_handler(regexp=captions.PAYMENT, is_subscribed_user=True)
def topup_start(message):
    user = utils.add_or_get_user(telegram_user=message.from_user)
    with GetDB() as db:
        flow.clear(db, message.chat.id, "customer")  # whatever step was open is stale now
        if service.has_open_topup(db, user.id):
            return messenger.send_text(message.chat.id, messages.ALREADY_OPEN)
    accounts = utils.get_available_payment_accounts(user_id=user.id)
    if not accounts:
        return messenger.send_html(message.chat.id, messages.no_destination(config.TELEGRAM_ADMIN_USER_NAME))
    with GetDB() as db:
        flow.set_step(db, message.chat.id, "customer", "CHOOSE_DEST")
    buttons = [[Button(label=messages.destination_label(a), token=f"tu:dest:{a.id}")]
               for a in accounts]
    messenger.send_text(message.chat.id, messages.CHOOSE_DEST, buttons)


@bot.callback_query_handler(func=lambda c: c.data.startswith("tu:dest:"), is_subscribed_user=True)
def topup_pick(call):
    account_id = int(call.data.split(":")[2])
    # only what topup_start offered: button data can be forged
    user = utils.add_or_get_user(telegram_user=call.from_user)
    offered = utils.get_available_payment_accounts(user_id=user.id)
    account = next((a for a in offered if a.id == account_id), None)
    if account is None:
        return bot.answer_callback_query(call.id)
    with GetDB() as db:
        flow.set_step(db, call.message.chat.id, "customer", "ENTER_AMOUNT", {"account_id": account_id})
    bot.answer_callback_query(call.id)
    messenger.send_html(call.message.chat.id, messages.account_details(account))
    messenger.send_text(call.message.chat.id, messages.ASK_AMOUNT)


@bot.message_handler(func=lambda m: _waiting_at(m, "ENTER_AMOUNT"))
def topup_amount(message):
    amount = parse_toman_amount(message.text or "")
    if amount is None:
        return messenger.send_text(message.chat.id, messages.BAD_AMOUNT)
    with GetDB() as db:
        flow.set_step(db, message.chat.id, "customer", "UPLOAD_RECEIPT", {"amount": amount})
    messenger.send_text(message.chat.id, messages.ASK_RECEIPT)


@bot.message_handler(content_types=["photo", "document"],
                     func=lambda m: _step(m.chat.id) == "UPLOAD_RECEIPT")
def topup_receipt(message):
    ref = receipt_ref_from_message(message)
    if ref is None:
        return messenger.send_text(message.chat.id, messages.BAD_RECEIPT)
    try:
        data = messenger.download_receipt(ref)
    except Exception:
        logger.exception("could not download the receipt of chat %s", message.chat.id)
        return messenger.send_text(message.chat.id, messages.RECEIPT_DOWNLOAD_FAILED)  # step stays open
    fingerprint = hashlib.sha256(data).hexdigest()
    user = utils.add_or_get_user(telegram_user=message.from_user)
    with GetDB() as db:
        state = flow.get_step(db, message.chat.id, "customer")
        if state is None:
            return messenger.send_text(message.chat.id, messages.EXPIRED)
        try:
            payment = service.submit_topup(
                db, chat_id=message.chat.id, user_id=user.id,
                account_id=state.payload["account_id"], submitted_amount=state.payload["amount"],
                receipt_file_id=ref, receipt_fingerprint=fingerprint,
            )
        except service.StaleStep:
            return  # duplicate update: the first submit already consumed the step
        except service.OpenTopupExists:
            return messenger.send_text(message.chat.id, messages.ALREADY_OPEN)
    messenger.send_text(message.chat.id, messages.SUBMITTED.format(
        id=payment.id, amount=_fmt(payment.submitted_amount)))
    post_admin_card(payment)


@bot.message_handler(content_types=REPROMPT_CONTENT_TYPES,
                     func=lambda m: _waiting_at(m, "UPLOAD_RECEIPT"))
def topup_receipt_reprompt(message):
    messenger.send_text(message.chat.id, messages.BAD_RECEIPT)


# A receipt with no open top-up (expired, or never started): say how to start one.
@bot.message_handler(content_types=["photo", "document"],
                     func=lambda m: m.chat.type == "private" and _step(m.chat.id) != "UPLOAD_RECEIPT",
                     is_subscribed_user=True)
def topup_receipt_without_topup(message):
    bot.send_message(message.chat.id, messages.no_open_topup(config.TELEGRAM_ADMIN_USER_NAME),
                     parse_mode="HTML", reply_markup=BotUserKeyboard.main_menu())


@bot.message_handler(func=lambda m: m.text in CANCEL_WORDS and _step(m.chat.id) is not None)
def topup_cancel(message):
    with GetDB() as db:
        step = _step(message.chat.id)
        flow.clear(db, message.chat.id, "customer")
    # typing a discount code is not a top-up: do not talk about one
    if step == purchase.STEP:
        return messenger.send_text(message.chat.id, discount_messages.CODE_CANCELLED)
    messenger.send_text(message.chat.id, messages.CANCELLED)


# Admin cards are posted by the payment bot, so admin callbacks arrive there.
def topup_admin_callback(call):
    text = admin.handle_callback(user_id=call.from_user.id, chat_id=call.message.chat.id, data=call.data,
                                 message_id=call.message.message_id)
    payment_bot.answer_callback_query(call.id, text=text or None)


def topup_admin_pending(message):
    admin.list_pending(message.from_user.id, message.chat.id)


def topup_admin_menu(message):
    accounts.menu(message.from_user.id, message.chat.id)


def topup_admin_cancel(message):
    accounts.cancel(message.chat.id)


def topup_admin_start(message):
    accounts.start(message.from_user.id, message.chat.id)


def topup_admin_help(message):
    accounts.help(message.from_user.id, message.chat.id)


def register_payment_bot_commands():
    """Fill the Telegram command menu: full list for admins, start/help for everyone else."""
    def to_commands(pairs):
        return [types.BotCommand(name, description) for name, description in pairs]

    try:
        payment_bot.set_my_commands(to_commands(messages.PUBLIC_COMMANDS),
                                    scope=types.BotCommandScopeDefault())
        for admin_id in ADMIN_IDS:
            payment_bot.set_my_commands(to_commands(messages.ADMIN_COMMANDS),
                                        scope=types.BotCommandScopeChat(admin_id))
    except Exception:
        logger.exception("could not set payment bot command menu")


def topup_account_callback(call):
    if call.data == "ta:pend":
        admin.list_pending(call.from_user.id, call.message.chat.id)
    else:
        accounts.handle_callback(user_id=call.from_user.id, chat_id=call.message.chat.id, data=call.data)
    payment_bot.answer_callback_query(call.id)


def topup_account_text(message):
    accounts.handle_edit_input(message.chat.id, message.text)


def topup_admin_adjust_text(message):
    admin.handle_adjust_input(message.chat.id, message.text)


if payment_bot is not None and admin is not None:
    payment_bot.callback_query_handler(func=lambda c: c.data.startswith("tu:"))(topup_admin_callback)
    payment_bot.message_handler(func=lambda m: _admin_step(m.chat.id) == "ADJUST_AMOUNT" and not (m.text or "").startswith("/"))(topup_admin_adjust_text)
    payment_bot.message_handler(commands=["start"])(topup_admin_start)
    payment_bot.message_handler(commands=["help"])(topup_admin_help)
    payment_bot.message_handler(commands=["pending"])(topup_admin_pending)
    payment_bot.message_handler(commands=["admin"])(topup_admin_menu)
    payment_bot.message_handler(commands=["cancel"])(topup_admin_cancel)
    payment_bot.callback_query_handler(func=lambda c: c.data.startswith("ta:"))(topup_account_callback)
    payment_bot.message_handler(func=lambda m: _admin_step(m.chat.id) in topup_accounts.EDIT_STEPS
                                and (m.text or "")[:1] != "/")(topup_account_text)
    register_payment_bot_commands()
