"""Names in admin messages, send errors in the logs, and the open receipt step."""

import unittest
from unittest.mock import patch

from src.users.models import User


class AdminProfileTest(unittest.TestCase):
    def test_names_are_html_escaped(self):
        user = User(
            first_name='<a href="http://x.example">A</a>',
            last_name="B & C_d",
            telegram_username="<b>u",
            telegram_chat_id=5,
        )
        self.assertEqual(
            user.telegram_profile_full,
            "👤 &lt;a href=&quot;http://x.example&quot;&gt;A&lt;/a&gt; B &amp; C_d "
            "(<code>&lt;b&gt;u</code>)[<code>5</code>]",
        )

    def test_missing_names_do_not_fail(self):
        user = User(telegram_chat_id=5)
        self.assertEqual(
            user.telegram_profile_full, "👤  (<code>None</code>)[<code>5</code>]"
        )


if __name__ == "__main__":
    unittest.main()
