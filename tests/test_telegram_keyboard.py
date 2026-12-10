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
