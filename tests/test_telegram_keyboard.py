import unittest

from src.utils.telebot import KeyboardFactory


class TestKeyboardFactory(unittest.TestCase):
    def test_flat_list_is_one_row(self):
        markup = KeyboardFactory.from_json_string(
            [{"text": "a", "url": "https://a", "callback_data": None}]
        )
        self.assertEqual([len(r) for r in markup.keyboard], [1])

    def test_rows_format(self):
        markup = KeyboardFactory.from_json_string(
            [
                [{"text": "a", "callback_data": "main_menu:"}],
                [
                    {"text": "b", "url": "https://b"},
                    {"text": "c", "callback_data": "buy_service"},
                ],
            ]
        )
        self.assertEqual([len(r) for r in markup.keyboard], [1, 2])

    def test_empty_or_none_returns_none(self):
        self.assertIsNone(KeyboardFactory.from_json_string([]))
        self.assertIsNone(KeyboardFactory.from_json_string(None))


if __name__ == "__main__":
    unittest.main()


from types import SimpleNamespace  # noqa: E402
from unittest.mock import MagicMock, patch  # noqa: E402

from src.telegram import utils  # noqa: E402


def _callback(content_type):
    return SimpleNamespace(
        message=SimpleNamespace(
            content_type=content_type,
            chat=SimpleNamespace(id=42),
            message_id=7,
        )
    )


class TestEditOrSend(unittest.TestCase):
    def test_edit_or_send_photo_sends_new(self):
        with patch.object(utils, "bot", MagicMock()) as bot:
            utils.edit_or_send(_callback("photo"), text="hi", reply_markup=None)

        bot.edit_message_text.assert_not_called()
        bot.send_message.assert_called_once()
        self.assertEqual(bot.send_message.call_args.args[0], 42)
        self.assertEqual(bot.send_message.call_args.kwargs["text"], "hi")

    def test_edit_or_send_text_edits(self):
        with patch.object(utils, "bot", MagicMock()) as bot:
            utils.edit_or_send(_callback("text"), text="hi", reply_markup=None)

        bot.send_message.assert_not_called()
        bot.edit_message_text.assert_called_once()
        kwargs = bot.edit_message_text.call_args.kwargs
        self.assertEqual(kwargs["message_id"], 7)
        self.assertEqual(kwargs["chat_id"], 42)
        self.assertEqual(kwargs["text"], "hi")
