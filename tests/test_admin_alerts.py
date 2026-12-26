"""Alerts reach every admin who wants them, and one bad recipient stops nobody."""

import contextlib
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import requests
from telebot.apihelper import ApiTelegramException

from src.admins.directory import AlertKind
from src.admins.schemas import Admin
from src.campaign import router as campaign_router
from src.campaign.schemas import CampaignContent
from src.campaign.service import NO_TELEGRAM_LINK, deliver_to_admin
from src.jobs import ledger_jobs, topup_jobs
from src.telegram import utils

BLOCKED = ApiTelegramException(
    "sendMessage", None, {"error_code": 403, "description": "bot was blocked"}
)
OFFLINE = requests.exceptions.ConnectionError("https://api/bot123456:SECRET/send")


class AlertCase(unittest.TestCase):
    recipients = [1, 2, 3]

    def setUp(self):
        self.bot = MagicMock()
        self.kinds = []

        def recipients(kind):
            self.kinds.append(kind)
            return list(self.recipients)

        for target, name, value in (
            (utils, "bot", self.bot),
            (utils.directory, "recipients", recipients),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fail_for(self, errors, send=None):
        def answer(chat_id, *args, **kwargs):
            if chat_id in errors:
                raise errors[chat_id]

        (send or self.bot.send_message).side_effect = answer

    def reached(self):
        return [c.args[0] for c in self.bot.send_message.call_args_list]


class SendToAdminsTest(AlertCase):
    def test_a_blocked_admin_does_not_stop_the_others(self):
        self.fail_for({1: BLOCKED})
        utils.send_message_to_admin("hello")
        self.assertEqual(self.reached(), [1, 2, 3])

    def test_no_connection_at_all_is_raised_so_the_caller_can_retry(self):
        self.fail_for({1: OFFLINE, 2: BLOCKED, 3: OFFLINE})
        with self.assertRaises(requests.exceptions.ConnectionError):
            utils.send_message_to_admin("hello")
        self.assertEqual(self.reached(), [1, 2, 3])

    def test_one_who_got_it_is_enough(self):
        self.fail_for({1: OFFLINE, 3: OFFLINE})
        utils.send_message_to_admin("hello")

    def test_errors_are_logged_without_the_address(self):
        self.fail_for({1: OFFLINE})
        with self.assertLogs(utils.logger, "ERROR") as logs:
            utils.send_message_to_admin("hello")
        self.assertNotIn("SECRET", str([r.getMessage() for r in logs.records]))

    def test_nobody_linked_or_no_bot_is_quiet(self):
        self.recipients = []
        utils.send_message_to_admin("hello")
        with patch.object(utils, "bot", None):
            utils.send_message_to_admin("hello")
        self.bot.send_message.assert_not_called()

    def test_the_kind_is_system_unless_said_otherwise(self):
        utils.send_message_to_admin("hello")
        utils.send_message_to_admin("hello", kind=AlertKind.messages)
        self.assertEqual(self.kinds, [AlertKind.system, AlertKind.messages])

    def test_customers_get_messages_while_no_admin_is_linked(self):
        self.recipients = []
        self.assertEqual(utils.send_message_to_user("m", chat_id=5), utils.SEND_OK)
        self.assertEqual(
            utils.send_photo_to_user("c", "https://x", chat_id=5), utils.SEND_OK
        )


class TestMessageTest(AlertCase):
    def press(self, telegram_id):
        admin = Admin(id=1, username="sara", role="admin", telegram_id=telegram_id)
        return campaign_router.test_send(
            CampaignContent(message="hi"), db=None, admin=admin
        )

    def test_goes_only_to_the_admin_who_pressed_the_button(self):
        self.assertEqual(self.press(2), {"ok": True, "error": None})
        self.assertEqual(self.reached(), [2])

    def test_without_a_link_it_says_what_to_do(self):
        self.assertEqual(self.press(None), {"ok": False, "error": NO_TELEGRAM_LINK})
        self.assertEqual(NO_TELEGRAM_LINK, "Link your Telegram in My profile first")
        self.assertEqual(deliver_to_admin(None, "x", None), NO_TELEGRAM_LINK)
        self.bot.send_message.assert_not_called()

    def test_an_auto_message_test_passes_the_admin_on(self):
        from src.auto_message import router

        admin = Admin(id=1, username="sara", role="admin", telegram_id=2)
        data = SimpleNamespace(message="m", offer_id=None)
        with patch.object(router.service, "send_test", return_value=None) as send:
            router.test_message("kind", data, db=None, admin=admin)
        self.assertEqual(send.call_args.kwargs, {"chat_id": 2})


class StaleReminderTest(AlertCase):
    def test_the_second_admin_hears_of_it_when_the_first_fails(self):
        import src.telegram

        self.fail_for({1: BLOCKED})
        with patch.object(src.telegram, "payment_bot", self.bot):
            topup_jobs._send_to_admin("waiting")
        self.assertEqual(self.reached(), [1, 2, 3])
        self.assertEqual(self.kinds, [AlertKind.receipts])


class KindTest(AlertCase):
    """The kind each caller asks for."""

    def kind_of(self, target, action):
        with patch.object(target, "send_message_to_admin") as send:
            action()
        send.assert_called_once()
        return send.call_args.kwargs.get("kind", AlertKind.system)

    def test_ledger_report(self):
        db = lambda: contextlib.nullcontext(None)  # noqa: E731
        with (
            patch.object(ledger_jobs, "GetDB", db),
            patch.object(ledger_jobs, "record_now"),
            patch.object(
                ledger_jobs,
                "ledger_report",
                return_value=("wrong", {"balances": 1, "orders": 0}),
            ),
        ):
            kind = self.kind_of(ledger_jobs.utils, ledger_jobs.check_ledger)
        self.assertEqual(kind, AlertKind.system)

    def test_approval_cards_of_customer_messages(self):
        user = SimpleNamespace(first_name="A", last_name=None, telegram_chat_id=5)
        note = SimpleNamespace(id=1, message="m")
        for action in (
            lambda: utils.send_approval_message(
                SimpleNamespace(user=user, email="e"), note
            ),
            lambda: utils.send_approval_message_to_admin_by_user(user, note),
        ):
            self.assertEqual(self.kind_of(utils, action), AlertKind.messages)


if __name__ == "__main__":
    unittest.main()
