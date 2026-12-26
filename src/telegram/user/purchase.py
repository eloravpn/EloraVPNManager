"""Discount code helpers for the bot. No handlers here: handler modules are
loaded once each by src.telegram, so shared code lives in a module without any."""

import html
import re
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Optional, Tuple

from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

import src.users.service as user_service
from src.activity.bot import failed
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
from src.topup import flow, resume

STEP = "ENTER_DISCOUNT_CODE"
RENAME_STEP = "RENAME_SERVICE"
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
PAGE_MAX = 3500  # Telegram refuses more than 4096
_LINK = re.compile(r"^/start c_(\S+)$")


def receipt_awaited(db, chat_id: int) -> bool:
    """The money may already be sent, so no other step may replace this one."""
    row = flow.get_step(db, chat_id, "customer")
    return row is not None and row.step == "UPLOAD_RECEIPT"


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
        failed(error)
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


def _volume(service) -> str:
    """Zero or NULL volume and device limit both mean no limit: the x-ui client gets
    0 for totalGB and limitIp, and accounts with 0 are shown as unlimited."""
    if service.data_limit:
        return utils.get_readable_size_fa(service.data_limit)
    return captions.UNLIMITED


def _plan_lines(service) -> list:
    return [
        dm.LINE_DURATION.format(days=service.duration),
        dm.LINE_VOLUME.format(volume=_volume(service)),
        dm.LINE_DEVICES.format(devices=service.ip_limit or captions.UNLIMITED),
    ]


def _topup_token(service, account_id: int) -> str:
    return f"{resume.START_PREFIX}{service.id}:{account_id}"


def _refused() -> Tuple[str, InlineKeyboardMarkup]:
    keyboard = InlineKeyboardMarkup()
    keyboard.add(InlineKeyboardButton(text=captions.RETURN, callback_data="main_menu:"))
    return dm.ACCOUNT_REFUSED, keyboard


def confirmation(
    chat_id: int, service, account_id: int, note: str = ""
) -> Tuple[str, InlineKeyboardMarkup]:
    # account_id comes from button data: name the service only if it is theirs
    if account_id and utils.is_free_plan(service.id):
        return _refused()  # the free plan is never a renewal
    if account_id:
        account = utils.get_own_account(SimpleNamespace(id=chat_id), account_id)
        if account is None:
            return _refused()
        if account.is_test:  # stale buttons and resumed top-ups end here
            return messages.RENEW_TEST_REFUSED, BotUserKeyboard.buy_new_or_back()
        target = dm.LINE_RENEW.format(detail=html.escape(utils.service_detail(account)))
    else:
        target = dm.LINE_NEW
    look = _look(chat_id, service)
    join = None
    quote = look.quote
    lines = [dm.CONFIRM_TITLE.format(name=html.escape(service.name or ""))]
    lines += _plan_lines(service) + [target, ""]
    if quote is not None:
        gross, service_discount, payable = (
            quote.gross,
            quote.service_discount,
            quote.payable,
        )
    else:
        gross, service_discount, payable = (
            service.price or 0,
            service.discount or 0,
            look.base,
        )
    lines.append(dm.LINE_PRICE.format(amount=f"{gross:,}"))
    if service_discount:
        lines.append(dm.LINE_SERVICE_DISCOUNT.format(amount=f"{service_discount:,}"))
    if quote is not None:
        lines.append(
            dm.LINE_CODE_DISCOUNT.format(
                code=html.escape(look.code_text), amount=f"{quote.code_discount:,}"
            )
        )
    lines.append(dm.LINE_PAYABLE.format(amount=f"{payable:,}"))
    lines.append(dm.LINE_BALANCE.format(balance=f"{look.balance:,}"))
    need = payable - look.balance
    short = payable > 0 and need > 0
    lines += [
        "",
        dm.LINE_MISSING.format(need=f"{need:,}") if short else dm.CONFIRM_FOOTER,
    ]
    text = "\n".join(lines)
    if quote is None and look.refused is not None:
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
        topup=_topup_token(service, account_id) if short else None,
    )
    return text, keyboard


def shortfall_text(chat_id: int, service, with_code: bool = True) -> Optional[str]:
    """The not-enough-balance text, from a fresh quote and balance.

    The code counts only when `with_code`: a button without an amount never uses
    one. None when the balance now covers the price, so the caller shows the
    confirmation again instead of a missing amount of 0.
    """
    look = _look(chat_id, service)
    quote = look.quote if with_code else None
    payable = quote.payable if quote is not None else look.base
    need = payable - look.balance
    if need <= 0:
        return None
    lines = [
        dm.NO_BALANCE.format(
            name=html.escape(service.name or ""),
            payable=f"{payable:,}",
            balance=f"{look.balance:,}",
            need=f"{need:,}",
        )
    ]
    if quote is not None:
        lines += ["", dm.NO_BALANCE_CODE.format(code=html.escape(look.code_text))]
        if look.offer.max_uses is not None:
            lines.append(dm.LINE_LIMITED)
        ends = [d for d in (look.offer.ends_at, look.expires_at) if d is not None]
        if ends:
            # database times are naive UTC
            until = min(ends).replace(tzinfo=timezone.utc).timestamp()
            lines.append(dm.LINE_UNTIL.format(until=utils.get_jalali_datetime(until)))
    return "\n".join(lines)


def price_list_pages(services) -> list:
    """The price list as HTML pages under Telegram's limit, cut between plans."""
    pages, current = [], dm.PRICE_LIST_TITLE
    for service in services:
        item = dm.PRICE_LIST_ITEM.format(
            name=html.escape(service.name or ""),
            days=service.duration,
            volume=_volume(service),
            devices=service.ip_limit or captions.UNLIMITED,
            price=service.price_readable,
        )
        if len(current) + len(item) + 2 > PAGE_MAX:
            pages.append(current)
            current = ""
        current += ("\n\n" if current else "") + item
    pages.append(current + "\n\n" + dm.PRICE_LIST_FOOTER)
    return pages


def saved_by_code(order_id: int) -> int:
    """Only decorates the final message: it runs after the money is taken."""
    try:
        with utils.GetDB() as db:
            use = db.query(DiscountUse).filter(DiscountUse.order_id == order_id).first()
            return 0 if use is None else use.code_discount
    except Exception as error:
        logger.error(error)
        return 0
