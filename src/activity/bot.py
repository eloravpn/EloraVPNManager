"""One entry for every message and button tap in the customer bot, with its result."""

from contextvars import ContextVar
from datetime import datetime
from typing import Callable, Dict, Optional, Set, Tuple

from telebot import types
from telebot.handler_backends import BaseMiddleware

from src.activity.actor import Actor, reset_actor, set_actor
from src.activity.service import record_now
from src.database import GetDB
from src.logger import logger
from src.topup.flow import get_step

_ACCOUNT = ("account_id",)
_SERVICE_ACCOUNT = ("service_id", "account_id")
_PAYMENT = ("payment_id",)
_NOTIFICATION = ("notification_id",)

# What the numbers after a button's name mean, in order. Whatever else the button
# carries is not kept: it may be a discount code or a part of an account's link.
BUTTONS: Dict[str, Tuple[str, ...]] = {
    "my_services": (),
    "buy_or_recharge_service": (),
    "main_menu": (),
    "online_payment": (),
    "buy_service": (),
    "recharge_service": (),
    "history": (),
    "user_info": (),
    "help_links": (),
    "dc:use": (),
    "report_account_usage": (),
    "account_usage_detail": (),
    "report_orders": (),
    "report_transaction": (),
    "recharge_service_1": _ACCOUNT,
    "change_service_name": _ACCOUNT,
    "qrcode": _ACCOUNT,
    "replace_link": _ACCOUNT,
    "replace_link_ok": _ACCOUNT,
    "account_detail": _ACCOUNT,
    "cancel_reserve": _ACCOUNT,
    "dc:renew": _ACCOUNT,
    "buy_service_step_1": _SERVICE_ACCOUNT,
    "buy_service_step_2": _SERVICE_ACCOUNT,
    "dc:enter": _SERVICE_ACCOUNT,
    "dc:remove": _SERVICE_ACCOUNT,
    "tu:start": _SERVICE_ACCOUNT,
    "tu:buy": _SERVICE_ACCOUNT,
    "cancel_reserve_ok": ("account_id", "order_id"),
    "tu:cx": _PAYMENT,
    "tu:cy": _PAYMENT,
    "tu:cn": _PAYMENT,
    "tu:dest": ("payment_account_id",),
    "approve_notification": _NOTIFICATION,
    "decline_notification": _NOTIFICATION,
}
COMMANDS = {"help", "game", "admin", "cancel"}
COLUMNS = {"account_id", "order_id", "payment_id"}  # the rest goes in details
RANK = {"ok": 0, "refused": 1, "failed": 2}


class _Update:
    def __init__(self, arrived: datetime):
        self.arrived = arrived
        self.actor = None
        self.token = None
        self.result = "ok"
        self.reason = None


_update: ContextVar[Optional[_Update]] = ContextVar("bot_update", default=None)


def _report(result: str, reason: str) -> None:
    update = _update.get()
    if update is not None and RANK[result] > RANK[update.result]:
        update.result, update.reason = result, reason


def refused(reason: str) -> None:
    """The customer was turned down. `reason` is a class name or a fixed word."""
    _report("refused", reason)


def failed(error: Exception) -> None:
    """A handler caught this error and told the customer to try again."""
    _report("failed", type(error).__name__)


def _number(text: str) -> Optional[int]:
    if text.isascii() and text.isdecimal() and len(text) <= 18:
        return int(text) or None
    return None


def _describe_button(data: Optional[str]) -> Tuple[str, str, dict]:
    parts = (data or "").split(":")
    size = 2 if parts[0] in ("dc", "tu") else 1
    name = ":".join(parts[:size])
    if name not in BUTTONS:
        return "bot.button", "Button unknown", {"details": {"button": "unknown"}}
    fields, details, summary = {}, {"button": name}, f"Button {name}"
    for meaning, text in zip(BUTTONS[name], parts[size:]):
        number = _number(text)
        if number is not None:
            (fields if meaning in COLUMNS else details)[meaning] = number
            summary += f", {meaning[:-3].replace('_', ' ')} {number}"
    return "bot.button", summary, {**fields, "details": details}


def describe(update, menu: Set[str]) -> Tuple[str, str, dict]:
    """(action, summary, fields for the entry). What the customer typed is never in them."""
    if hasattr(update, "data"):
        return _describe_button(update.data)
    if update.content_type != "text":
        kind = update.content_type
        return "bot.file", f"Sent: {kind}", {"details": {"type": kind}}
    text = update.text or ""
    if text in menu:
        return "bot.menu", text, {"details": {"menu": text}}
    if not text.startswith("/"):
        return "bot.text", "Sent a text", {}

    words = text.split()
    command = words[0][1:].split("@")[0]
    if command != "start":
        command = command if command in COMMANDS else "unknown"
        return "bot.command", f"Command {command}", {"details": {"command": command}}
    argument = words[1] if len(words) == 2 else ""
    if argument.startswith("c_"):
        return (
            "bot.start",
            "Started with a discount code",
            {"details": {"discount_code": True}},
        )
    inviter = _number(argument)
    if inviter:
        return (
            "bot.start",
            f"Started by invitation of customer {inviter}",
            {"details": {"inviter_id": inviter}},
        )
    return "bot.start", "Started the bot", {}


def _step(chat_id: int) -> Optional[str]:
    try:
        with GetDB() as db:
            row = get_step(db, chat_id, "customer")
            return row.step if row else None
    except Exception as error:
        logger.error(f"activity: no bot step: {type(error).__name__}")
        return None


class BotActivity(BaseMiddleware):
    """Nothing here may raise: TeleBot would then not run the handler."""

    def __init__(self, menu: Set[str], admin_name: Callable[[int], Optional[str]]):
        super().__init__()
        self.update_types = ["message", "callback_query"]
        self.menu = menu
        self.admin_name = admin_name  # None for a customer

    def pre_process(self, message, data):
        try:
            update = _Update(datetime.utcnow())
            _update.set(update)
            sender = message.from_user.id
            update.actor = Actor("customer", str(sender))
            name = self.admin_name(sender)
            if name:
                update.actor = Actor("admin", name)
            update.token = set_actor(update.actor)
        except Exception as error:
            logger.error(f"activity: bot update: {type(error).__name__}")

    def post_process(self, message, data, exception):
        # after the handler, so a new customer is already saved
        update = _update.get()
        try:
            if update is None:
                return
            if exception is not None:
                failed(exception)
            action, summary, fields = describe(message, self.menu)
            details = dict(fields.pop("details", {}))
            if update.reason:
                details["reason"] = update.reason
            sender = message.from_user.id
            is_tap = isinstance(message, types.CallbackQuery)
            step = _step(sender if is_tap else message.chat.id)
            if step:
                details["step"] = step
            record_now(
                action,
                actor=update.actor,
                telegram_id=sender,
                result=update.result,
                summary=summary,
                details=details,
                created_at=update.arrived,
                **fields,
            )
        except Exception as error:
            logger.error(f"activity: bot update: {type(error).__name__}")
        finally:
            _update.set(None)
            if update is not None and update.token is not None:
                reset_actor(update.token)
