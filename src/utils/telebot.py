from typing import List, Optional

from pydantic import BaseModel

from telebot import types


class Keyboard(BaseModel):
    text: str
    callback_data: str = None
    url: str = None

    def to_json(self):
        return {"text": self.text, "callback_data": self.callback_data, "url": self.url}


class KeyboardFactory:
    @staticmethod
    def from_keyboard(keyboards: List[Keyboard]):
        json_keyboards = []
        for keyboard in keyboards:
            json_keyboards.append(keyboard.to_json())

        return json_keyboards

    @staticmethod
    def from_json_string(keyboards_dict) -> Optional[types.InlineKeyboardMarkup]:
        """Accept a flat list of buttons (one row) or a list of rows.

        Empty or None means no markup, so the caller falls back to its default.
        """
        if not keyboards_dict:
            return None
        rows = (
            keyboards_dict if isinstance(keyboards_dict[0], list) else [keyboards_dict]
        )
        return types.InlineKeyboardMarkup(
            [
                [
                    types.InlineKeyboardButton(
                        text=button["text"],
                        url=button.get("url"),
                        callback_data=button.get("callback_data"),
                    )
                    for button in row
                ]
                for row in rows
            ]
        )
