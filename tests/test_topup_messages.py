import unittest

from src.topup import messages


class NoDestinationMessageTest(unittest.TestCase):
    def test_links_to_admin_direct_message(self):
        text = messages.no_destination("@elora_admin")
        self.assertIn(messages.NO_DESTINATION, text)
        self.assertIn('<a href="https://t.me/elora_admin">', text)
        self.assertIn(messages.SUPPORT_LINK, text)

    def test_without_admin_username_has_no_link(self):
        text = messages.no_destination("")
        self.assertEqual(text, messages.NO_DESTINATION)
        self.assertNotIn("<a ", text)


if __name__ == "__main__":
    unittest.main()
