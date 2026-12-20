"""Names in admin messages, send errors in the logs, and the open receipt step."""

import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import requests

from src.jobs import notification_jobs
from src.notification.schemas import NotificationStatus
from src.telegram import utils
from src.telegram.user import messages
from src.users.models import User
from tests import test_notification_sending
from tests.test_phase1_bot_conversation import CHAT, BotCase, api_error

TOKEN = "123456:FAKE-TOKEN-abcdef"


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


def connection_error():
    return requests.exceptions.ConnectionError(
        f"HTTPSConnectionPool: /bot{TOKEN}/sendMessage failed"
    )


class SendErrorLogTest(BotCase):
    def logged(self, action, *args, **kwargs):
        with self.assertLogs(level="WARNING") as logs:
            result = action(*args, **kwargs)
        text = "\n".join(logs.output)  # holds the tracebacks too
        self.assertIn("ConnectionError", text)
        self.assertNotIn(TOKEN, text)
        self.log_text = text
        return result

    def test_failed_sends_to_a_customer(self):
        self.bot.send_message.side_effect = connection_error()
        self.bot.send_photo.side_effect = connection_error()
        self.assertEqual(
            self.logged(utils.send_message_to_user, "hi", chat_id=CHAT),
            utils.SEND_RETRY,
        )
        self.assertEqual(
            self.logged(utils.send_photo_to_user, "hi", "url", chat_id=CHAT),
            utils.SEND_RETRY,
        )

    def test_telegram_description_is_still_logged(self):
        with self.assertLogs(level="ERROR") as logs:
            result = utils._send_result(api_error("Bad Request: chat not found"))
        self.assertEqual(result, utils.SEND_FAILED)
        self.assertIn("chat not found", "\n".join(logs.output))

    def test_failed_discount_channel_check(self):
        self.bot.get_chat_member.side_effect = connection_error()
        self.assertIsNone(self.logged(utils.check_channel, "chan", CHAT))

    def test_failed_membership_check_answer_and_admin_alert(self):
        self.bot.get_chat_member.side_effect = connection_error()
        self.bot.send_message.side_effect = connection_error()
        with patch.object(self.user.config, "TELEGRAM_CHANNEL", "chan"):
            self.logged(self.send, "/start")

    def test_failed_purchase(self):
        service = SimpleNamespace(id=8, enable=True)
        self.bot.edit_message_text.side_effect = connection_error()
        with patch.object(utils, "get_service", return_value=service), patch.object(
            utils, "place_paid_order_once", side_effect=connection_error()
        ):
            self.logged(self.press, "buy_service_step_2:8:0")
        self.assertIn("in buy_service_step_2", self.log_text)  # where it failed
        self.assertEqual(self.texts(), [messages.PURCHASE_UNKNOWN_ERROR])


class JobErrorLogTest(unittest.TestCase):
    # borrowed, not inherited: a subclass would run that class's tests again
    setUp = test_notification_sending.TestNotificationSending.setUp
    tearDown = test_notification_sending.TestNotificationSending.tearDown
    _notification = test_notification_sending.TestNotificationSending._notification
    _status = test_notification_sending.TestNotificationSending._status

    def run_job(self, expected):
        row = self._notification(self.users[0], datetime(2026, 1, 1), None, True)
        with self.assertLogs(level="ERROR") as logs:
            notification_jobs.process_pending_notifications()
        self.assertIn("ConnectionError", "\n".join(logs.output))
        self.assertNotIn(TOKEN, "\n".join(logs.output))
        self.assertEqual(self._status(row), expected)

    def test_failed_admin_copy(self):
        self.send_admin.side_effect = connection_error()
        self.run_job(NotificationStatus.sent)

    def test_failed_customer_send(self):
        self.send_text.side_effect = connection_error()
        self.run_job(NotificationStatus.failed)


if __name__ == "__main__":
    unittest.main()
