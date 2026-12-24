import unittest
from unittest.mock import patch

from src import config
from src.telegram.user.keyboard import BotUserKeyboard

SETTINGS = {
    "IPHONE": "IPHONE_HELP_POST_URL",
    "ANDROID": "ANDROID_HELP_POST_URL",
    "WINDOWS": "WINDOWS_HELP_POST_URL",
    "MAC": "MAC_HELP_POST_URL",
    "GUIDE": "CUSTOMER_GUIDE_URL",
}


class HelpKeyboardTest(unittest.TestCase):
    def keyboard(self, **urls):
        values = {name: urls.get(key, "") for key, name in SETTINGS.items()}
        with patch.multiple(config, **values):
            return BotUserKeyboard.help_links()

    def rows(self, **urls):
        return self.keyboard(**urls).keyboard

    def test_guide_button_is_its_own_last_row(self):
        rows = self.rows(
            IPHONE="https://t.me/x/1",
            ANDROID="https://t.me/x/2",
            GUIDE="https://help.example.com/guide",
        )
        self.assertEqual(
            [[b.text for b in r] for r in rows],
            [["آیفون", "اندروید"], ["📖 راهنمای کامل"]],
        )

    def test_unusable_addresses_are_left_out(self):
        rows = self.rows(
            IPHONE="",
            ANDROID=None,
            WINDOWS="   ",
            MAC=" https://t.me/x/4 ",
            GUIDE="help.example.com",
        )
        self.assertEqual(
            [[(b.text, b.url) for b in r] for r in rows],
            [[("مک", "https://t.me/x/4")]],
        )

    def test_malformed_addresses_are_left_out(self):
        for url in ("https://", "https:// a.com", "https://a b.com/x", "https://[a"):
            with self.subTest(url):
                self.assertIsNone(self.keyboard(GUIDE=url))
        self.assertIsNotNone(self.keyboard(GUIDE="HTTPS://a.com/guide"))

    def test_no_address_means_no_keyboard(self):
        self.assertIsNone(self.keyboard())


if __name__ == "__main__":
    unittest.main()
