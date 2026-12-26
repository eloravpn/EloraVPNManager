"""The history screens: balance changes, orders and payments of the caller.

Loaded once by src.telegram, so nothing imports this module."""

import html
from datetime import timezone

from telebot import types
from telebot.apihelper import ApiTelegramException

import src.commerce.service as commerce_service
import src.users.service as user_service
from src.activity.bot import failed
from src.logger import logger
from src.telegram import bot, utils
from src.telegram.user import history_messages as hm

KINDS = ("tx", "orders", "payments")
LIMIT = 10
TEXT_MAX = 4000  # Telegram refuses more than 4096


def _date(value) -> str:
    # database times are naive UTC
    if value is None:
        return hm.NO_DATE
    return utils.get_jalali_date(value.replace(tzinfo=timezone.utc).timestamp())


def _money(value) -> str:
    return f"{value or 0:,}"


def _clip(text, size: int) -> str:
    return html.escape(str(text or "")[:size])


def _tx_line(row) -> str:
    ref = ""
    if row.order_id:
        ref = hm.REF_ORDER.format(id=row.order_id)
    elif row.payment_id:
        ref = hm.REF_PAYMENT.format(id=row.payment_id)
    return hm.TX_LINE.format(
        kind=hm.TX_TYPE.get(getattr(row.type, "value", row.type), "-"),
        amount=_money(row.amount),
        date=_date(row.created_at),
        ref=ref,
    )


def _order_line(row) -> str:
    service = row.service.name if row.service is not None else None
    return hm.ORDER_LINE.format(
        id=row.id,
        status=hm.ORDER_STATUS.get(getattr(row.status, "value", row.status), "-"),
        total=_money(row.total),
        date=_date(row.created_at),
        service=_clip(service, 40) if service else hm.NO_SERVICE,
    )


def _payment_line(row) -> str:
    status = getattr(row.status, "value", row.status)
    line = hm.PAYMENT_LINE.format(
        id=row.id,
        status=hm.PAYMENT_STATUS.get(status, "-"),
        total=_money(row.total or row.submitted_amount),
        date=_date(row.created_at),
    )
    if status == "CANCELED" and row.reject_reason:
        line += hm.PAYMENT_REASON.format(reason=_clip(row.reject_reason, 100))
    return line


def _view(db, user, kind: str) -> str:
    # user_id=0 would mean "everyone": the caller is checked before this runs
    ask = dict(user_id=user.id, limit=LIMIT, return_with_count=False)
    if kind == "tx":
        rows = commerce_service.get_transactions(
            db,
            sort=[commerce_service.TransactionSortingOptions["-created"]],
            **ask,
        )
        title = hm.TITLE_TX.format(balance=_money(user.balance))
        lines = [_tx_line(row) for row in rows]
    elif kind == "orders":
        rows = commerce_service.get_orders(
            db, sort=[commerce_service.OrderSortingOptions["-created"]], **ask
        )
        title, lines = hm.TITLE_ORDERS, [_order_line(row) for row in rows]
    else:
        rows = commerce_service.get_payments(
            db, sort=[commerce_service.PaymentSortingOptions["-created"]], **ask
        )
        title, lines = hm.TITLE_PAYMENTS, [_payment_line(row) for row in rows]
    lines = lines or [hm.EMPTY]
    while len(lines) > 1 and len("\n\n".join([title, *lines, hm.FOOTER])) > TEXT_MAX:
        lines.pop()
    return "\n\n".join([title, *lines, hm.FOOTER])


def keyboard(kind: str) -> types.InlineKeyboardMarkup:
    labels = {
        "tx": hm.BTN_TX,
        "orders": hm.BTN_ORDERS,
        "payments": hm.BTN_PAYMENTS,
    }
    markup = types.InlineKeyboardMarkup()
    markup.add(
        *(
            types.InlineKeyboardButton(text=labels[k], callback_data=f"history:{k}")
            for k in KINDS
            if k != kind
        )
    )
    return markup


@bot.callback_query_handler(
    func=lambda call: call.data.startswith("history:"), is_subscribed_user=True
)
def history(call: types.CallbackQuery):
    toast = None
    try:
        kind = call.data[len("history:") :]
        if kind in KINDS and call.message is not None:
            with utils.GetDB() as db:
                # always the caller, never an id from the button
                user = user_service.get_user_by_telegram_chat_id(db, call.from_user.id)
                text = _view(db, user, kind) if user else None
            if text:
                bot.edit_message_text(
                    text=text,
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    reply_markup=keyboard(kind),
                    parse_mode="html",
                )
    except ApiTelegramException as error:
        if "message is not modified" in str(error):
            toast = hm.NOT_CHANGED
        else:
            failed(error)
            logger.error(f"history: {type(error).__name__}")
            toast = hm.FAILED
    except Exception as error:
        failed(error)
        logger.error(f"history: {type(error).__name__}")
        toast = hm.FAILED
    finally:
        bot.answer_callback_query(callback_query_id=call.id, text=toast)
