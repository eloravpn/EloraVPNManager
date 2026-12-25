from __future__ import annotations

from typing import List, Optional

from telebot import types

from src.topup.messenger import Button


def _markup(buttons: Optional[List[List[Button]]]):
    if not buttons:
        return None
    return types.InlineKeyboardMarkup(
        keyboard=[
            [
                types.InlineKeyboardButton(text=b.label, callback_data=b.token)
                for b in row
            ]
            for row in buttons
        ]
    )


class TelebotMessenger:
    """Implements src.topup.messenger.Messenger on top of a telebot.TeleBot."""

    def __init__(self, bot):
        self._bot = bot

    def send_text(self, chat_id, text, buttons=None):
        self._bot.send_message(chat_id, text, reply_markup=_markup(buttons))

    def send_html(self, chat_id, html_text):
        self._bot.send_message(chat_id, html_text, parse_mode="HTML")

    def edit_text(self, chat_id, message_id, text):
        self._bot.edit_message_text(
            text=text, chat_id=chat_id, message_id=message_id, reply_markup=None
        )

    def send_photo(self, chat_id, photo_ref, caption, buttons=None):
        self._bot.send_photo(
            chat_id, photo_ref, caption=caption, reply_markup=_markup(buttons)
        )

    def send_document(self, chat_id, data, filename, caption, buttons=None):
        self._bot.send_document(
            chat_id,
            data,
            caption=caption,
            reply_markup=_markup(buttons),
            visible_file_name=filename,
        )

    def download_receipt(self, photo_ref):
        file_info = self._bot.get_file(photo_ref)
        return self._bot.download_file(file_info.file_path)
