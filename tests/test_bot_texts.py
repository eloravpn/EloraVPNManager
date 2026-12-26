"""What Telegram needs from the bot's texts: valid HTML, short alerts, a menu that works."""

import re
import unittest
from datetime import datetime
from html.parser import HTMLParser
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.admins.directory import AlertKind
from src import config
from src import messages as shared_messages
from src.jobs import account_jobs, notification_jobs
from src.telegram import utils
from src.telegram.user import captions, discount_messages, messages
from tests.test_discount_bot import load_handlers


def texts(module):
    return {
        name: value
        for name, value in vars(module).items()
        if name.isupper() and isinstance(value, str)
    }


class TagChecker(HTMLParser):
    def __init__(self):
        super().__init__()
        self.open = []

    def handle_starttag(self, tag, attrs):
        self.open.append(tag)

    def handle_endtag(self, tag):
        assert self.open and self.open.pop() == tag, f"unexpected </{tag}>"


class BotTextsTest(unittest.TestCase):
    def test_tags_are_balanced(self):
        for module in (messages, discount_messages, shared_messages):
            for name, text in texts(module).items():
                with self.subTest(name):
                    checker = TagChecker()
                    checker.feed(text)
                    self.assertEqual(checker.open, [])

    def test_alerts_fit_telegram_limit(self):
        for text in (
            messages.RESERVE_ALREADY_EXISTS,
            messages.ONLINE_PAYMENT_IS_DISABLED,
        ):
            self.assertLessEqual(len(text), 200)

    def test_every_menu_button_mentioned_in_a_text_exists(self):
        known = {value.strip() for value in texts(captions).values()}
        known -= {v for k, v in texts(captions).items() if k.startswith("OLD_")}
        for name, text in texts(messages).items():
            for label in re.findall(r"<b>([🛍💎💰❔][^<]*)</b>", text):
                if "{" not in label:
                    self.assertIn(label, known, name)

    def test_old_menu_buttons_still_have_a_handler(self):
        _, filters, _ = load_handlers()
        for handler, texts_sent in {
            "my_services": (captions.MY_SERVICES, captions.OLD_MY_SERVICES),
            "price_list": (captions.PRICE_LIST, captions.OLD_PRICE_LIST),
            "support": (captions.SUPPORT, captions.OLD_SUPPORT),
        }.items():
            for text in texts_sent:
                self.assertTrue(re.search(filters[handler]["regexp"], text), text)


class FreeServiceTest(unittest.TestCase):
    def press(self, service_id, allowed=True, error=None):
        bot, _, (_, _, handlers) = load_handlers()
        message = SimpleNamespace(from_user=SimpleNamespace(id=5, full_name="Ali"))
        user = SimpleNamespace(id=1, telegram_chat_id=5)
        with (
            patch.object(config, "TEST_SERVICE_ID", service_id),
            patch.multiple(
                utils,
                add_or_get_user=MagicMock(return_value=user),
                allow_to_get_new_test_service=MagicMock(return_value=allowed),
                place_paid_order=MagicMock(side_effect=error),
                send_message_to_admin=MagicMock(),
            ),
        ):
            self.admin = utils.send_message_to_admin
            handlers.get_test_service(message)
            self.alerts = [
                c.kwargs.get("kind", AlertKind.system)
                for c in utils.send_message_to_admin.call_args_list
            ]
        bot.reply_to.assert_called_once()
        return bot.reply_to.call_args.args[1]

    def test_each_outcome_has_its_own_reply(self):
        self.assertEqual(self.press(0), messages.GET_TEST_SERVICE_UNAVAILABLE)
        self.assertEqual(self.press(3), messages.GET_TEST_SERVICE_SUCCESS)
        self.assertEqual(self.alerts, [])
        self.assertEqual(
            self.press(3, error=RuntimeError("x")), messages.GET_TEST_SERVICE_FAILED
        )
        self.assertEqual(self.alerts, [AlertKind.system])
        self.assertIn("سرویس رایگان گرفته‌اید", self.press(3, allowed=False))

    def test_the_admin_hears_only_of_a_failed_one(self):
        self.press(3)
        self.admin.assert_not_called()
        self.press(3, error=RuntimeError("x"))
        self.admin.assert_called_once()


class NothingForSaleTest(unittest.TestCase):
    def test_every_purchase_entry_says_so_once(self):
        bot, _, (_, _, handlers) = load_handlers()
        call = SimpleNamespace(
            id="c",
            data="recharge_service_1:7",
            from_user=SimpleNamespace(id=5),
            message=SimpleNamespace(chat=SimpleNamespace(id=5)),
        )
        account = SimpleNamespace(
            id=7,
            expired_at=None,
            data_limit=0,
            enable=True,
            user_title=None,
            is_test=False,
        )
        with patch.multiple(
            utils,
            get_available_service=MagicMock(return_value=[]),
            get_own_account=MagicMock(return_value=account),
            get_reserved_order=MagicMock(return_value=None),
        ):
            for press in (
                lambda: handlers.recharge_service_1(call),
                lambda: handlers.buy_service(call),
                lambda: handlers._buy_or_recharge_service(call=call),
                lambda: handlers._buy_or_recharge_service(message=call.message),
            ):
                bot.reset_mock()
                press()
                sent = bot.send_message.mock_calls + bot.reply_to.mock_calls
                self.assertEqual(len(sent), 1)
                self.assertIn(messages.NO_SERVICE_FOR_SALE, str_args(sent[0]))


def str_args(call):
    return list(call.args) + list(call.kwargs.values())


class NoticeTitleTest(unittest.TestCase):
    """A plan name is escaped and a missing one is not "None"."""

    def account(self, title):
        return SimpleNamespace(
            id=1,
            uuid="u",
            email="e",
            enable=True,
            is_test=False,
            service_title=title,
            data_limit=10,
            used_traffic=10,
            used_traffic_percent=85,
            expired_at=datetime(2020, 1, 1),
            disabled_by_ban=False,
            user_id=1,
            user=SimpleNamespace(id=1, full_name="x", banned=False),
        )

    @staticmethod
    def db_returning(account):
        db = MagicMock()
        db.query.return_value.populate_existing.return_value.filter.return_value.first.return_value = (
            account
        )
        return MagicMock(
            return_value=MagicMock(__enter__=lambda s: db, __exit__=lambda *a: False)
        )

    def texts_for(self, title):
        account = self.account(title)
        sent = []
        with (
            patch.multiple(
                notification_jobs,
                GetDB=MagicMock(),
                get_accounts=MagicMock(return_value=[account]),
                get_notifications=MagicMock(return_value=([], 0)),
                get_reserved_order=MagicMock(return_value=None),
                create_notification=MagicMock(
                    side_effect=lambda **kw: sent.append(kw["notification"].message)
                ),
            ),
            patch.object(
                notification_jobs.auto_service, "covered_accounts", return_value=set()
            ),
        ):
            notification_jobs.percent_used_traffic_notification_job(80, 95)
            # a clock before the end date: an ended service gets no reminder now
            notification_jobs.days_to_expire_notification_job(
                0, 3, now=datetime(2019, 12, 30)
            )
        with patch.multiple(
            account_jobs,
            record=MagicMock(),
            GetDB=self.db_returning(account),
            update_account_status=MagicMock(),
            get_reserved_order=MagicMock(return_value=None),
            _send_notification=MagicMock(
                side_effect=lambda **kw: sent.append(kw["message"])
            ),
            get_accounts=MagicMock(
                side_effect=lambda **kw: [
                    account,
                    SimpleNamespace(**{**vars(account), "expired_at": None}),
                ]
            ),
        ):
            account_jobs.review_accounts()
        self.assertEqual(len(sent), 4)
        return sent

    def test_titles(self):
        for text in self.texts_for("<plan>"):
            self.assertIn("&lt;plan&gt;", text)
            self.assertNotIn("<plan>", text)
        for text in self.texts_for(None):
            self.assertIn(captions.NO_NAME, text)
            self.assertNotIn("None", text)


if __name__ == "__main__":
    unittest.main()
