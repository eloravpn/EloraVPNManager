"""Discount code helpers for the bot. No handlers here: handler modules are
loaded once each by src.telegram, so shared code lives in a module without any."""

import html
import re
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Optional, Tuple

from telebot.types import InlineKeyboardMarkup

import src.users.service as user_service
from src.discount import service as discount_service
from src.discount.exc import DiscountRefused
from src.discount.models import DiscountUse
from src.discount.rules import check_customer, check_order
from src.discount.schemas import DiscountReason, normalize_code
from src.logger import logger
from src.telegram import utils
from src.telegram.user import captions, discount_messages as dm
from src.telegram.user import messages
from src.telegram.user.keyboard import BotUserKeyboard

STEP = "ENTER_DISCOUNT_CODE"
CANCEL_WORDS = {"/cancel", "انصراف"}
MENU_CAPTIONS = {
    captions.PAYMENT,
    captions.BUY_OR_RECHARGE_SERVICE,
    captions.BUY_NEW_SERVICE,
    captions.RECHARGE_SERVICE,
    captions.GET_TEST_SERVICE,
    captions.MY_SERVICES,
    captions.PRICE_LIST,
    captions.MY_PROFILE,
    captions.HELP,
    captions.SUPPORT,
    captions.OLD_MY_SERVICES,
    captions.OLD_PRICE_LIST,
    captions.OLD_SUPPORT,
}
_LINK = re.compile(r"^/start c_(\S+)$")


def code_from_start(text: Optional[str]) -> Optional[str]:
    match = _LINK.match(text or "")
    return match.group(1) if match else None


def reason_text(refused: DiscountRefused) -> str:
    return dm.REASONS[refused.reason]


# Guessing limit: a chat that gets MAX_MISSES different texts refused as unknown
# within WINDOW seconds is refused everything, without a lookup, until the oldest
# one ages out. Distinct texts, because one message runs try_save several times.
# shortcut: kept in this process's memory, so each worker counts on its own and a
# restart forgets; move to the database if the bot runs as many processes.
MAX_MISSES = 10
WINDOW = 600
MISS_TEXT_MAX = 64
MISS_CHATS_MAX = 10_000
_misses = {}  # chat_id -> {normalized text: time of the miss}
_misses_lock = threading.Lock()


def _now() -> float:
    return time.time()


def _live_misses(chat_id: int, now: float) -> dict:
    """The chat's unexpired misses; caller holds the lock."""
    live = {
        text: at for text, at in _misses.get(chat_id, {}).items() if now - at <= WINDOW
    }
    if live:
        _misses[chat_id] = live
    else:
        _misses.pop(chat_id, None)
    return live


def _blocked(chat_id: int) -> bool:
    with _misses_lock:
        return len(_live_misses(chat_id, _now())) >= MAX_MISSES


def _record_miss(chat_id: int, text: str) -> None:
    now = _now()
    with _misses_lock:
        live = _live_misses(chat_id, now)
        live[normalize_code(text)[:MISS_TEXT_MAX]] = now
        _misses[chat_id] = live
        if len(_misses) > MISS_CHATS_MAX:  # chats that never come back
            for other in list(_misses):
                _live_misses(other, now)


def try_save(chat_id: int, text: str) -> Tuple[bool, str]:
    """Remember a code for this customer. HTML text says what happened."""
    if _blocked(chat_id):
        return False, dm.TOO_MANY_TRIES
    try:
        with utils.GetDB() as db:
            user = user_service.get_user_by_telegram_chat_id(db, chat_id)
            code, offer = discount_service.save_code(db, user, text)
            return True, dm.SAVED.format(
                code=html.escape(code.code), offer=html.escape(offer.name)
            )
    except DiscountRefused as refused:
        if refused.reason == DiscountReason.not_found:
            _record_miss(chat_id, text)
        return False, dm.NOT_SAVED.format(reason=reason_text(refused))
    except Exception as error:
        logger.error(error)
        return False, dm.SAVE_FAILED


def save_code_for(chat_id: int, text: str) -> str:
    return try_save(chat_id, text)[1]


def saved_offer_text(chat_id: int) -> Optional[str]:
    """A reminder for the menu, only while the saved code can still be used."""
    try:
        with utils.GetDB() as db:
            user = user_service.get_user_by_telegram_chat_id(db, chat_id)
            saved = discount_service.saved_code(db, user.id)
            if saved is None:
                return None
            check_customer(db, saved[1], saved[0], user, datetime.utcnow())
            return dm.SAVED_REMINDER.format(code=html.escape(saved[0].code))
    except Exception:  # a refused code or any error: no reminder
        return None


def _look(chat_id: int, service) -> SimpleNamespace:
    """The saved code against this service, as the payment would see it."""
    base = max((service.price or 0) - (service.discount or 0), 0)
    found = SimpleNamespace(
        base=base, balance=0, code=None, offer=None, quote=None, refused=None
    )
    with utils.GetDB() as db:
        user = user_service.get_user_by_telegram_chat_id(db, chat_id)
        if user is None:
            return found
        found.balance = user.balance or 0
        saved = discount_service.saved_code(db, user.id) if base > 0 else None
        if saved is None:
            return found
        found.code, offer = saved
        found.offer = SimpleNamespace(
            channel=offer.channel,
            ends_at=offer.ends_at,
            max_uses=offer.max_uses,
        )
        found.code_text = found.code.code
        found.expires_at = found.code.expires_at
        # Telegram is asked first, before the checks that read the database
        channel_ok = (
            utils.check_channel(offer.channel, chat_id) if offer.channel else None
        )
        try:
            found.quote = check_order(
                db, offer, found.code, user, service, channel_ok, datetime.utcnow()
            )
        except DiscountRefused as refused:
            found.refused = refused
    return found


def confirmation(
    chat_id: int, service, account_id: int, note: str = ""
) -> Tuple[str, InlineKeyboardMarkup]:
    look = _look(chat_id, service)
    join = None
    if look.quote is not None:
        quote = look.quote
        lines = [dm.CONFIRM_TITLE.format(name=html.escape(service.name)), ""]
        lines.append(dm.LINE_PRICE.format(amount=f"{quote.gross:,}"))
        if quote.service_discount:
            lines.append(
                dm.LINE_SERVICE_DISCOUNT.format(amount=f"{quote.service_discount:,}")
            )
        lines.append(
            dm.LINE_CODE_DISCOUNT.format(
                code=html.escape(look.code_text), amount=f"{quote.code_discount:,}"
            )
        )
        lines.append(dm.LINE_PAYABLE.format(amount=f"{quote.payable:,}"))
        lines += ["", dm.CONFIRM_FOOTER]
        text, payable = "\n".join(lines), quote.payable
    else:
        text = messages.BUY_NEW_SERVICE_CONFIRMATION.format(
            html.escape(service.name), service.price_readable
        )
        payable = look.base
        if look.refused is not None:
            text += "\n" + dm.NOT_APPLIED.format(
                code=html.escape(look.code_text), reason=reason_text(look.refused)
            )
            if look.refused.reason.value == "channel_required":
                join = look.offer.channel
    if note:
        text = note + "\n\n" + text
    keyboard = BotUserKeyboard.buy_service_step_1(
        service_id=service.id,
        account_id=account_id,
        payable=payable,
        show_code=look.base > 0,
        has_code=look.code is not None,
        join_channel=join,
    )
    return text, keyboard


def shortfall_text(chat_id: int, service) -> Optional[str]:
    """The not-enough-balance text for a working code, from a fresh quote.

    None when no code applies: the caller shows today's message.
    """
    look = _look(chat_id, service)
    if look.quote is None:
        return None
    lines = [
        dm.NO_BALANCE_WITH_CODE.format(
            code=html.escape(look.code_text),
            payable=f"{look.quote.payable:,}",
            need=f"{max(look.quote.payable - look.balance, 0):,}",
        )
    ]
    if look.offer.max_uses is not None:
        lines.append(dm.LINE_LIMITED)
    ends = [d for d in (look.offer.ends_at, look.expires_at) if d is not None]
    if ends:
        # database times are naive UTC
        until = min(ends).replace(tzinfo=timezone.utc).timestamp()
        lines.append(dm.LINE_UNTIL.format(until=utils.get_jalali_datetime(until)))
    lines += ["", dm.LINE_BALANCE.format(balance=f"{look.balance:,}")]
    return "\n".join(lines)


def saved_by_code(order_id: int) -> int:
    """Only decorates the final message: it runs after the money is taken."""
    try:
        with utils.GetDB() as db:
            use = db.query(DiscountUse).filter(DiscountUse.order_id == order_id).first()
            return 0 if use is None else use.code_discount
    except Exception as error:
        logger.error(error)
        return 0
