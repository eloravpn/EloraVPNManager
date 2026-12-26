from __future__ import annotations

import hashlib
from datetime import timezone
from functools import wraps

from src import config
from src.activity.actor import acting
from src.activity.bot import failed, refused
from src.activity.service import record_now
from src.admins import directory
from src.admins.directory import AlertKind
from src.logger import logger
from src.database import GetDB
from src.telegram import bot, payment_bot, utils
from src.telegram.topup import command_menu
from src.telegram.topup.messenger import TelebotMessenger
from src.telegram.user import captions, discount_messages, purchase
from src.telegram.user import messages as user_messages
from src.telegram.user.keyboard import BotUserKeyboard
from src.topup import accounts as topup_accounts
from src.topup import admin as topup_admin
from src.topup import flow, messages, resume, service
from src.topup.access import AdminAccess
from src.topup.bonus import parse_toman_amount
from src.topup.messenger import Button
from src.topup.receipt import (
    MAX_RECEIPT_BYTES,
    declared_pdf,
    declared_size,
    is_pdf,
    receipt_ref_from_message,
)

messenger = TelebotMessenger(bot)
admin_messenger = TelebotMessenger(payment_bot) if payment_bot else None
admin_access = AdminAccess(
    is_admin=directory.is_admin,
    is_owner=directory.is_owner,
    username_of=directory.username_of,
    receipt_recipients=lambda: directory.recipients(AlertKind.receipts),
    record=directory.record_by_telegram,
)
CANCEL_WORDS = {"/cancel", "انصراف"}
REPROMPT_CONTENT_TYPES = [
    "text",
    "sticker",
    "video",
    "audio",
    "voice",
    "animation",
    "video_note",
    "contact",
    "location",
]


def _step(chat_id):
    with GetDB() as db:
        row = flow.get_step(db, chat_id, "customer")
        return row.step if row else None


def _fmt(amount):
    return f"{amount:,}"


admin = (
    topup_admin.TopupAdmin(GetDB, admin_access, messenger, admin_messenger)
    if admin_messenger is not None
    else None
)
accounts = (
    topup_accounts.AccountAdmin(GetDB, admin_access, admin_messenger)
    if admin_messenger is not None
    else None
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
    except Exception as error:
        # the customer was already told "submitted": the admin must hear about it another way
        logger.exception("could not post top-up card %s", payment.id)
        try:
            utils.send_message_to_admin(
                messages.ADMIN_CARD_FAILED.format(
                    id=payment.id,
                    user_id=payment.user_id,
                    amount=_fmt(payment.submitted_amount),
                )
            )
        except Exception:
            logger.exception("could not alert the admin about top-up %s", payment.id)
        record_now(
            "topup.card_failed",
            user_id=payment.user_id,
            payment_id=payment.id,
            result="failed",
            summary=f"Card of top-up {payment.id} not sent to the admin",
            details={"reason": type(error).__name__},
        )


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


def _ids(data, prefix, count):
    """`count` numbers after `prefix`, or None. Button data can be forged: never raise."""
    parts = data[len(prefix) :].split(":")
    if len(parts) != count or not all(
        p.isascii() and p.isdecimal() and len(p) <= 12 for p in parts
    ):
        return None
    return [int(p) for p in parts]


def _begin_topup(chat_id, telegram_user):
    """The top-up start, from the menu or from a remembered plan."""
    user = utils.add_or_get_user(telegram_user=telegram_user)
    with GetDB() as db:
        step = flow.get_step(db, chat_id, "customer")
        amount = None  # of the top-up whose receipt is awaited
        if step is not None and step.step == "UPLOAD_RECEIPT":
            amount = step.payload["amount"]
        else:
            flow.clear(db, chat_id, "customer")  # any other open step is stale now
        # shown first: while it is open, a receipt would be refused
        open_topup = service.get_open_topup(db, user.id)
        if open_topup is not None:
            return _show_open_request(chat_id, open_topup)
        if amount is not None:
            return messenger.send_text(
                chat_id, messages.RECEIPT_AWAITED.format(amount=_fmt(amount))
            )
    accounts = utils.get_available_payment_accounts(user_id=user.id)
    if not accounts:
        return messenger.send_html(
            chat_id, messages.no_destination(config.TELEGRAM_ADMIN_USER_NAME)
        )
    with GetDB() as db:
        flow.set_step(db, chat_id, "customer", "CHOOSE_DEST")
    buttons = [
        [Button(label=messages.destination_label(a), token=f"tu:dest:{a.id}")]
        for a in accounts
    ]
    messenger.send_text(chat_id, messages.CHOOSE_DEST, buttons)


def _show_open_request(chat_id, payment):
    when = utils.get_jalali_datetime(
        payment.paid_at.replace(tzinfo=timezone.utc).timestamp()
    )
    messenger.send_text(
        chat_id,
        messages.OPEN_REQUEST.format(
            id=payment.id, amount=_fmt(payment.submitted_amount), time=when
        ),
        [[Button(messages.CANCEL_REQUEST, f"tu:cx:{payment.id}")]],
    )


@bot.message_handler(
    regexp=captions.PAYMENT,
    # while a service name is awaited, only the exact button starts a top-up
    func=lambda m: m.text == captions.PAYMENT
    or _step(m.chat.id) != purchase.RENAME_STEP,
    is_subscribed_user=True,
)
def topup_start(message):
    with GetDB() as db:
        # a new menu start is not for a remembered plan; a kept top-up still is
        if not purchase.receipt_awaited(db, message.chat.id):
            resume.forget(db, message.chat.id)
    _begin_topup(message.chat.id, message.from_user)


@bot.callback_query_handler(
    func=lambda c: c.data.startswith(resume.START_PREFIX), is_subscribed_user=True
)
def topup_start_for_plan(call):
    bot.answer_callback_query(call.id)
    ids = _ids(call.data, resume.START_PREFIX, 2)
    if ids is None:
        return
    chat_id = call.message.chat.id
    plan = _plan(call.from_user, *ids)
    _begin_topup(chat_id, call.from_user)
    if plan:
        with GetDB() as db:
            resume.remember(db, chat_id, *ids)


def _plan(telegram_user, service_id, account_id):
    """The enabled service, and an account the caller owns when renewing; else None."""
    found = utils.get_service(service_id=service_id)
    if not (found and found.enable):
        return None
    if account_id and utils.get_own_account(telegram_user, account_id) is None:
        return None
    return found


@bot.callback_query_handler(
    func=lambda c: c.data.startswith(resume.BUY_PREFIX), is_subscribed_user=True
)
def topup_continue_purchase(call):
    bot.answer_callback_query(call.id)
    ids = _ids(call.data, resume.BUY_PREFIX, 2)
    if ids is None:
        return
    found = _plan(call.from_user, *ids)
    if found is None:  # checked now, never taken from the button
        return messenger.send_text(call.message.chat.id, messages.PLAN_UNAVAILABLE)
    text, keyboard = purchase.confirmation(call.from_user.id, found, ids[1])
    bot.send_message(
        call.message.chat.id, text, reply_markup=keyboard, parse_mode="html"
    )


@bot.callback_query_handler(
    func=lambda c: c.data.startswith(("tu:cx:", "tu:cy:", "tu:cn:")),
    is_subscribed_user=True,
)
def topup_cancel_request(call):
    bot.answer_callback_query(call.id)
    action = call.data[:6]
    ids = _ids(call.data, action, 1)
    if ids is None:
        return
    chat_id, payment_id = call.message.chat.id, ids[0]
    if action == "tu:cn:":
        return messenger.send_text(chat_id, messages.CANCEL_KEPT)
    if action == "tu:cx:":
        return messenger.send_text(
            chat_id,
            messages.CANCEL_ASK.format(id=payment_id),
            [
                [
                    Button(messages.CANCEL_YES, f"tu:cy:{payment_id}"),
                    Button(messages.CANCEL_NO, f"tu:cn:{payment_id}"),
                ]
            ],
        )
    user = utils.add_or_get_user(telegram_user=call.from_user)
    with GetDB() as db:
        try:
            payment = service.cancel_topup(db, payment_id=payment_id, user_id=user.id)
        except (
            service.AlreadyProcessed
        ) as error:  # the admin decided first: show the real result
            return messenger.send_text(
                chat_id,
                messages.ALREADY_PROCESSED.format(
                    status=messages.status_label(error.status)
                ),
            )
        except service.NotFound:
            return messenger.send_text(chat_id, messages.NOT_FOUND)
        amount = _fmt(payment.submitted_amount)
    messenger.send_text(chat_id, messages.CANCELLED_BY_CUSTOMER.format(id=payment_id))
    for admin_id in admin_access.receipt_recipients() if admin_messenger else ():
        try:
            admin_messenger.send_text(
                admin_id,
                messages.ADMIN_CUSTOMER_CANCELLED.format(id=payment_id, amount=amount),
            )
        except Exception:
            logger.exception(
                "could not tell the admin about the cancelled top-up %s", payment_id
            )


@bot.callback_query_handler(
    func=lambda c: c.data.startswith("tu:dest:"), is_subscribed_user=True
)
def topup_pick(call):
    ids = _ids(call.data, "tu:dest:", 1)
    if ids is None:
        return bot.answer_callback_query(call.id)
    user = utils.add_or_get_user(telegram_user=call.from_user)
    with GetDB() as db:
        already_started = purchase.receipt_awaited(
            db, call.message.chat.id
        ) or service.has_open_topup(db, user.id)
    if already_started:  # an old bank list: the money may already be sent
        bot.answer_callback_query(call.id)
        return _begin_topup(call.message.chat.id, call.from_user)
    account_id = ids[0]
    # only what topup_start offered: button data can be forged
    offered = utils.get_available_payment_accounts(user_id=user.id)
    account = next((a for a in offered if a.id == account_id), None)
    if account is None:
        return bot.answer_callback_query(call.id)
    with GetDB() as db:
        flow.set_step(
            db,
            call.message.chat.id,
            "customer",
            "ENTER_AMOUNT",
            {"account_id": account_id},
        )
    bot.answer_callback_query(call.id)
    lines = [messages.ASK_AMOUNT]
    minimum = account.min_payment_amount or 0  # NULL or 0: no minimum
    if minimum > 0:
        lines.insert(0, messages.MIN_AMOUNT_LINE.format(minimum=_fmt(minimum)))
    hint = messages.bonus_hint(account)
    if hint:
        lines.insert(0, hint)
    messenger.send_text(call.message.chat.id, "\n".join(lines))


def _refuse_banned(chat_id):
    """A top-up started before the ban ends here: nobody pays for a balance they cannot use."""
    refused("banned")
    with GetDB() as db:
        flow.clear(db, chat_id, "customer")
    messenger.send_html(chat_id, user_messages.banned_note())


@bot.message_handler(func=lambda m: _waiting_at(m, "ENTER_AMOUNT"))
def topup_amount(message):
    amount = parse_toman_amount(message.text or "")
    if amount is None:
        return messenger.send_text(message.chat.id, messages.BAD_AMOUNT)
    user = utils.add_or_get_user(telegram_user=message.from_user)
    if user.banned:
        return _refuse_banned(message.chat.id)
    with GetDB() as db:
        has_open_topup = service.has_open_topup(db, user.id)
    if has_open_topup:  # no bank details: a second receipt would be refused
        return _begin_topup(message.chat.id, message.from_user)
    with GetDB() as db:
        state = flow.get_step(db, message.chat.id, "customer")
        account_id = state.payload.get("account_id") if state else None
    # the account may have been switched off since it was offered
    account = next(
        (
            a
            for a in utils.get_available_payment_accounts(user_id=user.id)
            if a.id == account_id
        ),
        None,
    )
    if account is None:
        with GetDB() as db:
            flow.clear(db, message.chat.id, "customer")
        return messenger.send_text(message.chat.id, messages.ACCOUNT_UNAVAILABLE)
    minimum = account.min_payment_amount or 0
    if amount < minimum:  # equal is accepted; the step stays open
        return messenger.send_html(
            message.chat.id,
            messages.amount_too_low(minimum, config.TELEGRAM_ADMIN_USER_NAME),
        )
    with GetDB() as db:
        flow.set_step(
            db,
            message.chat.id,
            "customer",
            "UPLOAD_RECEIPT",
            # both: another update may have cleared the row since it was read
            {"account_id": account_id, "amount": amount},
        )
    messenger.send_html(message.chat.id, messages.account_details(account))
    messenger.send_text(
        message.chat.id, messages.AMOUNT_ACCEPTED.format(amount=_fmt(amount))
    )


@bot.message_handler(
    content_types=["photo", "document"],
    func=lambda m: _step(m.chat.id) == "UPLOAD_RECEIPT",
)
def topup_receipt(message):
    ref = receipt_ref_from_message(message)
    if ref is None:
        return messenger.send_text(message.chat.id, messages.BAD_RECEIPT)
    size = declared_size(message)
    if size is not None and size > MAX_RECEIPT_BYTES:  # before downloading anything
        return messenger.send_text(message.chat.id, messages.RECEIPT_TOO_LARGE)
    try:
        data = messenger.download_receipt(ref)
    except Exception as error:
        failed(error)
        logger.exception("could not download the receipt of chat %s", message.chat.id)
        return messenger.send_text(
            message.chat.id, messages.RECEIPT_DOWNLOAD_FAILED
        )  # step stays open
    if len(data) > MAX_RECEIPT_BYTES:  # the declared size may be missing or wrong
        return messenger.send_text(message.chat.id, messages.RECEIPT_TOO_LARGE)
    if declared_pdf(message) and not is_pdf(data):
        return messenger.send_text(message.chat.id, messages.BAD_RECEIPT)
    fingerprint = hashlib.sha256(data).hexdigest()
    user = utils.add_or_get_user(telegram_user=message.from_user)
    with GetDB() as db:
        state = flow.get_step(db, message.chat.id, "customer")
        if state is None:
            return messenger.send_text(message.chat.id, messages.EXPIRED)
        try:
            payment = service.submit_topup(
                db,
                chat_id=message.chat.id,
                user_id=user.id,
                account_id=state.payload["account_id"],
                submitted_amount=state.payload["amount"],
                receipt_file_id=ref,
                receipt_fingerprint=fingerprint,
            )
        except service.StaleStep:
            return  # duplicate update: the first submit already consumed the step
        except service.UserBanned:
            return _refuse_banned(message.chat.id)
        except service.OpenTopupExists:
            return messenger.send_text(message.chat.id, messages.ALREADY_OPEN)
    messenger.send_text(
        message.chat.id,
        messages.SUBMITTED.format(id=payment.id, amount=_fmt(payment.submitted_amount)),
    )
    post_admin_card(payment)


@bot.message_handler(
    content_types=REPROMPT_CONTENT_TYPES,
    func=lambda m: _waiting_at(m, "UPLOAD_RECEIPT"),
)
def topup_receipt_reprompt(message):
    messenger.send_text(message.chat.id, messages.BAD_RECEIPT)


# A receipt with no open top-up (expired, or never started): say how to start one.
@bot.message_handler(
    content_types=["photo", "document"],
    func=lambda m: m.chat.type == "private" and _step(m.chat.id) != "UPLOAD_RECEIPT",
    is_subscribed_user=True,
)
def topup_receipt_without_topup(message):
    bot.send_message(
        message.chat.id,
        messages.no_open_topup(config.TELEGRAM_ADMIN_USER_NAME),
        parse_mode="HTML",
        reply_markup=BotUserKeyboard.main_menu(),
    )


@bot.message_handler(
    func=lambda m: m.text in CANCEL_WORDS and _step(m.chat.id) is not None
)
def topup_cancel(message):
    with GetDB() as db:
        step = _step(message.chat.id)
        flow.clear(db, message.chat.id, "customer")
    # typing a discount code is not a top-up: do not talk about one
    if step == purchase.STEP:
        return messenger.send_text(message.chat.id, discount_messages.CODE_CANCELLED)
    if step == purchase.RENAME_STEP:
        return bot.send_message(message.chat.id, user_messages.RENAME_CANCELLED)
    messenger.send_text(message.chat.id, messages.CANCELLED)


def by_payment_admin(handler):
    """What the handler changes is logged under the name of who tapped or typed."""

    @wraps(handler)
    def run(update):
        sender = update.from_user.id
        with acting("admin", directory.log_name(sender) or str(sender)):
            return handler(update)

    return run


# Admin cards are posted by the payment bot, so admin callbacks arrive there.
@by_payment_admin
def topup_admin_callback(call):
    text = admin.handle_callback(
        user_id=call.from_user.id,
        chat_id=call.message.chat.id,
        data=call.data,
        message_id=call.message.message_id,
    )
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


@by_payment_admin
def topup_account_callback(call):
    if call.data == "ta:pend":
        admin.list_pending(call.from_user.id, call.message.chat.id)
    else:
        accounts.handle_callback(
            user_id=call.from_user.id, chat_id=call.message.chat.id, data=call.data
        )
    payment_bot.answer_callback_query(call.id)


@by_payment_admin
def topup_account_text(message):
    accounts.handle_edit_input(message.from_user.id, message.chat.id, message.text)


@by_payment_admin
def topup_admin_adjust_text(message):
    admin.handle_adjust_input(message.chat.id, message.text, message.from_user.id)


@by_payment_admin
def topup_admin_reject_text(message):
    admin.handle_reject_input(message.from_user.id, message.chat.id, message.text)


if payment_bot is not None and admin is not None:
    payment_bot.callback_query_handler(func=lambda c: c.data.startswith("tu:"))(
        topup_admin_callback
    )
    payment_bot.message_handler(
        func=lambda m: _admin_step(m.chat.id) == "ADJUST_AMOUNT"
        and not (m.text or "").startswith("/")
    )(topup_admin_adjust_text)
    payment_bot.message_handler(
        func=lambda m: _admin_step(m.chat.id) == "REJECT_REASON"
        and not (m.text or "").startswith("/")
    )(topup_admin_reject_text)
    payment_bot.message_handler(commands=["start"])(topup_admin_start)
    payment_bot.message_handler(commands=["help"])(topup_admin_help)
    payment_bot.message_handler(commands=["pending"])(topup_admin_pending)
    payment_bot.message_handler(commands=["admin"])(topup_admin_menu)
    payment_bot.message_handler(commands=["cancel"])(topup_admin_cancel)
    payment_bot.callback_query_handler(func=lambda c: c.data.startswith("ta:"))(
        topup_account_callback
    )
    payment_bot.message_handler(
        func=lambda m: _admin_step(m.chat.id) in topup_accounts.EDIT_STEPS
        and (m.text or "")[:1] != "/"
    )(topup_account_text)
    command_menu.refresh_all()
