"""The command menu of the payment bot: the full list for admins, two for the rest.

Nothing here raises: a menu that could not be changed must not undo anything.
"""

from typing import Optional

from telebot import types

from src import telegram
from src.admins import directory
from src.logger import logger
from src.telegram import utils
from src.topup import messages

_payment_bot_name: Optional[str] = None


def _commands(pairs):
    return [types.BotCommand(name, description) for name, description in pairs]


def _try(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except Exception as error:
        logger.error(f"payment bot command menu: {utils.safe_error_text(error)}")
        return None


def _show_admin_menu(telegram_id: int) -> None:
    _try(
        telegram.payment_bot.set_my_commands,
        _commands(messages.ADMIN_COMMANDS),
        scope=types.BotCommandScopeChat(telegram_id),
    )


def _learn_name() -> None:
    global _payment_bot_name
    if _payment_bot_name is None:
        me = _try(telegram.payment_bot.get_me)
        _payment_bot_name = me.username if me is not None else None


def refresh_all() -> None:
    if telegram.payment_bot is None:
        return
    _learn_name()
    _try(
        telegram.payment_bot.set_my_commands,
        _commands(messages.PUBLIC_COMMANDS),
        scope=types.BotCommandScopeDefault(),
    )
    for telegram_id in _try(directory.linked_ids) or []:
        _show_admin_menu(telegram_id)


def refresh_one(telegram_id: Optional[int]) -> None:
    if telegram.payment_bot is None or telegram_id is None:
        return
    _learn_name()
    admin = _try(directory.is_admin, telegram_id)
    if admin:
        _show_admin_menu(telegram_id)
    elif admin is False:
        _try(
            telegram.payment_bot.delete_my_commands,
            types.BotCommandScopeChat(telegram_id),
        )


def payment_bot_url() -> Optional[str]:
    """Remembered from the start of the bot. Never asks Telegram."""
    if telegram.payment_bot is None or not _payment_bot_name:
        return None
    return f"https://t.me/{_payment_bot_name}"
