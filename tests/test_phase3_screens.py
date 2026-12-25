"""Phase 3A: customer screens (journey review S-03, S-04, S-06, S-07, B-08).

Real updates through a real TeleBot dispatcher, like the phase 1 tests: only the
network calls are replaced.
"""

import io
import os
import unittest
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.accounts.schemas import AccountResponse

from telebot import types

from src import config
from src.accounts.models import Account, AccountUsedTraffic
from src.commerce.models import Order, Service
from src.commerce.schemas import OrderStatus
from src.database import Base
from src.discount.models import DiscountUse
from src.telegram import utils
from src.telegram.user import captions, discount_messages, messages, purchase
from src.topup import flow
from tests.test_phase1_bot_conversation import CHAT, BotCase, api_error

OTHER = 222


class ScreensCase(BotCase):
    def setUp(self):
        super().setUp()
        Base.metadata.create_all(
            self.engine,
            tables=[
                Account.__table__,
                AccountUsedTraffic.__table__,
                Order.__table__,
                Service.__table__,
                DiscountUse.__table__,  # canceling a reserve looks for its code
            ],
        )
        from src.users.models import User

        self.db.add(User(id=2, telegram_chat_id=OTHER, username="two", balance=0))
        self.db.commit()
        patcher = patch.object(utils, "add_or_get_user", self._user)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _user(self, **kw):
        rows = self.db.query(Account).filter(Account.user_id == 1).all()
        # what add_or_get_user really returns: schema copies, not rows
        accounts = [AccountResponse.from_orm(a) for a in rows]
        return SimpleNamespace(
            id=1,
            accounts=accounts,
            force_join_channel=True,
            balance_readable=0,
            banned=False,
        )

    def account(self, user_id=1, **fields):
        fields.setdefault("email", f"e{next(self.ids)}@x")
        fields.setdefault("enable", True)
        fields.setdefault("used_traffic", 0)
        fields.setdefault("data_limit", 0)
        row = Account(
            user_id=user_id,
            host_zone_id=1,
            uuid=str(uuid.uuid4()),
            **fields,
        )
        self.db.add(row)
        self.db.commit()
        return row

    def press_as(self, chat_id, data):
        self._dispatch(
            {
                "callback_query": {
                    "id": "cb",
                    "chat_instance": "x",
                    "data": data,
                    "from": {"id": chat_id, "is_bot": False, "first_name": "Ali"},
                    "message": self._message(chat_id),
                }
            }
        )

    def title(self, account):
        self.db.expire_all()
        return self.db.get(Account, account.id).user_title

    def toasts(self):
        return [c.kwargs.get("text") for c in self.bot.answer_callback_query.mock_calls]


class RenameTest(ScreensCase):
    """S-03"""

    def start_rename(self, account):
        self.press(f"change_service_name:{account.id}")
        self.assertEqual(self.step(), "RENAME_SERVICE")

    def test_a_typed_name_works_with_nothing_in_memory(self):
        account = self.account()
        self.start_rename(account)  # the step lives in the database only
        self.send("Home VPN")
        self.assertEqual(self.title(account), "Home VPN")
        self.assertIsNone(self.step())
        self.assertEqual(self.texts()[-1], messages.CHANGE_SERVICE_NAME_SUCCESS)

    def test_a_reply_works_too(self):
        account = self.account()
        self.start_rename(account)
        self.send("Reply name", reply_to_message={**self._message(), "message_id": 50})
        self.assertEqual(self.title(account), "Reply name")

    def test_a_reply_to_any_bot_message_is_not_swallowed_without_a_step(self):
        account = self.account()
        self.send("hello", reply_to_message={**self._message(), "message_id": 50})
        self.assertIn(messages.FALLBACK_MESSAGE.strip().split("\n")[0], self.texts()[0])
        self.assertIsNone(self.title(account))

    def test_bad_names_are_refused_and_the_step_stays_open(self):
        account = self.account()
        self.start_rename(account)
        for bad in ("x" * 41, "two\nlines", "   ", "bell\x07", "tab\there"):
            with self.subTest(bad=bad):
                self.bot.send_message.reset_mock()
                self.send(bad)
                self.assertEqual(self.texts(), [messages.RENAME_BAD_NAME])
                self.assertEqual(self.step(), "RENAME_SERVICE")
                self.assertIsNone(self.title(account))
        self.send("x" * 40)  # the limit itself is fine
        self.assertEqual(self.title(account), "x" * 40)

    def test_the_name_is_trimmed_and_keeps_a_half_space(self):
        account = self.account()
        self.start_rename(account)
        self.send("  سرویس‌ من  ")
        self.assertEqual(self.title(account), "سرویس‌ من")

    def test_someone_elses_service_cannot_be_renamed(self):
        theirs = self.account(user_id=2)
        self.press(f"change_service_name:{theirs.id}")
        self.assertIsNone(self.step())
        self.send("mine now")
        self.assertIsNone(self.title(theirs))
        self.assertIn(messages.FALLBACK_MESSAGE.strip().split("\n")[0], self.texts()[0])

    def test_forged_button_data_never_raises(self):
        for data in (
            "change_service_name:",
            "change_service_name:abc",
            "change_service_name:" + "9" * 40,
            "change_service_name:-1",
        ):
            with self.subTest(data=data):
                self.press(data)
                self.assertIsNone(self.step())

    def test_the_owner_is_checked_again_when_saving(self):
        mine = self.account()
        theirs = self.account(user_id=2)
        self.start_step("RENAME_SERVICE", {"account_id": theirs.id})
        self.send("stolen")
        self.assertIsNone(self.title(theirs))
        self.assertIsNone(self.step())
        self.assertEqual(self.texts(), [messages.RENAME_ACCOUNT_GONE])
        self.start_step("RENAME_SERVICE", {"account_id": mine.id})
        self.db.query(Account).filter(Account.id == mine.id).delete()  # gone meanwhile
        self.db.commit()
        self.send("late")
        self.assertEqual(self.texts()[-1], messages.RENAME_ACCOUNT_GONE)
        self.assertIsNone(self.step())

    def test_menu_buttons_and_commands_end_the_rename(self):
        account = self.account()
        for text in (captions.HELP, captions.SUPPORT, "/start", "/help"):
            with self.subTest(text=text):
                self.bot.send_message.reset_mock()
                self.start_rename(account)
                self.send(text)
                self.assertTrue(self.texts())
                self.assertNotIn(messages.CHANGE_SERVICE_NAME_SUCCESS, self.texts())
                self.assertIsNone(self.step())
                self.send("later text")  # no longer a name
                self.assertIsNone(self.title(account))

    def test_the_topup_button_ends_the_rename_too(self):
        account = self.account()
        self.start_rename(account)
        self.send(captions.PAYMENT)
        self.assertNotEqual(self.step(), "RENAME_SERVICE")
        self.assertIsNone(self.title(account))

    def test_cancel_gets_its_own_answer_and_ends_the_rename(self):
        account = self.account()
        for word in ("انصراف", "/cancel"):
            with self.subTest(word=word):
                self.start_rename(account)
                self.bot.send_message.reset_mock()
                self.send(word)
                self.assertEqual(self.texts(), [messages.RENAME_CANCELLED])
                self.assertIsNone(self.step())
                self.send("later text")
                self.assertIsNone(self.title(account))

    def test_a_name_containing_a_menu_word_is_a_name(self):
        account = self.account()
        for name in (
            captions.HELP + " من",
            "راهنما من",
            captions.PAYMENT + " ۲",
            "x " + captions.SUPPORT,
        ):
            with self.subTest(name=name):
                self.start_rename(account)
                self.send(name)
                self.assertEqual(self.title(account), name[:40])
                self.assertIsNone(self.step())

    def test_text_without_a_step_is_not_a_name(self):
        account = self.account()
        self.send("Just text")
        self.assertIsNone(self.title(account))
        self.assertIn(messages.FALLBACK_MESSAGE.strip().split("\n")[0], self.texts()[0])

    def test_a_photo_during_the_rename_keeps_the_step(self):
        account = self.account()
        self.start_rename(account)
        self.send_photo()
        self.assertEqual(self.step(), "RENAME_SERVICE")

    def test_discount_code_and_topup_amount_still_work(self):
        self.start_step(purchase.STEP, {"service_id": 7, "account_id": 0})
        with patch.object(purchase, "try_save", return_value=(False, "bad code")):
            self.send("SAVE20")
        self.assertEqual(self.texts(), ["bad code"])
        self.bot.send_message.reset_mock()
        self.start_step("ENTER_AMOUNT")
        self.send("12345")  # not a name: no rename step is open
        self.assertNotIn(messages.CHANGE_SERVICE_NAME_SUCCESS, self.texts())

    def test_starting_a_rename_clears_a_discount_step(self):
        account = self.account()
        self.start_step(purchase.STEP, {"service_id": 7, "account_id": 0})
        self.start_rename(account)

    def test_the_old_in_memory_dict_is_gone(self):
        self.assertFalse(hasattr(self.user, "change_account_name_message_ids"))


class DetailTest(ScreensCase):
    """S-04"""

    def detail(self, account):
        self.bot.edit_message_text.reset_mock()
        self.press(f"account_detail:{account.id}")
        return self.bot.edit_message_text.call_args.kwargs["text"]

    def test_limited_service_shows_days_volume_and_devices(self):
        account = self.account(
            data_limit=10 * 2**30,
            used_traffic=3 * 2**30,
            ip_limit=2,
            expired_at=datetime.now() + timedelta(days=5, hours=3),
        )
        text = self.detail(account)
        self.assertIn(messages.DAYS_LEFT.format(days=5), text)
        self.assertIn(utils.get_readable_size_fa(7 * 2**30), text)
        self.assertIn("2", text.split(messages.DEVICES_LABEL)[1].split("\n")[0])

    def test_unlimited_service(self):
        account = self.account(data_limit=0, ip_limit=0, expired_at=None)
        text = self.detail(account)
        line = text.split(messages.REMAINING_VOLUME_LABEL)[1].split("\n")[0]
        self.assertIn(captions.UNLIMITED, line)
        line = text.split(messages.DEVICES_LABEL)[1].split("\n")[0]
        self.assertIn(captions.UNLIMITED, line)

    def test_none_limits_and_usage_do_not_break_the_screen(self):
        account = self.account(data_limit=None, ip_limit=None, expired_at=None)
        account.used_traffic = None
        self.db.commit()
        text = self.detail(account)
        self.assertIn(captions.UNLIMITED, text)
        self.assertEqual(self.toasts(), [None])

    def test_remaining_volume_is_never_negative(self):
        account = self.account(data_limit=2**30, used_traffic=3 * 2**30)
        text = self.detail(account)
        self.assertIn(messages.VOLUME_FINISHED, text)
        self.assertNotIn("-", text.split(messages.REMAINING_VOLUME_LABEL)[1][:20])

    def test_less_than_a_day(self):
        account = self.account(expired_at=datetime.now() + timedelta(hours=5))
        self.assertIn(messages.LESS_THAN_DAY, self.detail(account))

    def test_an_expired_service_has_no_time_left(self):
        account = self.account(expired_at=datetime.now() - timedelta(days=3))
        line = self.detail(account).split(messages.REMAINING_TIME_LABEL)[1]
        line = line.split("\n")[0]
        self.assertIn(messages.TIME_ENDED, line)
        self.assertNotIn("-", line)
        self.assertNotIn("3", line)

    def test_a_disabled_service_does_not_read_as_if_time_were_left(self):
        account = self.account(
            enable=False, expired_at=datetime.now() + timedelta(days=20)
        )
        line = self.detail(account).split(messages.REMAINING_TIME_LABEL)[1]
        line = line.split("\n")[0]
        self.assertIn(messages.TIME_DISABLED, line)
        self.assertNotIn("20", line)

    def test_shows_when_it_was_shown_and_how_often_usage_updates(self):
        account = self.account()
        with patch.object(config, "SYNC_ACCOUNTS_TRAFFIC_INTERVAL", 900):
            text = self.detail(account)
        self.assertIn("15", text.split(messages.UPDATE_EVERY_LABEL)[1])
        self.assertIn(utils.get_jalali_datetime(datetime.now().timestamp()), text)

    def test_unchanged_refresh_answers_with_a_toast(self):
        account = self.account()
        self.bot.edit_message_text.side_effect = api_error(
            "Bad Request: message is not modified: specified new message content"
        )
        self.press(f"account_detail:{account.id}")
        self.assertEqual(self.toasts(), [messages.REFRESH_NOT_CHANGED])

    def test_any_other_failure_still_answers_the_tap(self):
        account = self.account()
        for error in (api_error("message to edit not found"), RuntimeError("down")):
            with self.subTest(error=error):
                self.bot.answer_callback_query.reset_mock()
                self.bot.edit_message_text.side_effect = error
                self.press(f"account_detail:{account.id}")
                self.assertEqual(self.toasts(), [messages.REFRESH_FAILED])

    def test_repeated_refresh_answers_every_time(self):
        account = self.account()
        for _ in range(3):
            self.press(f"account_detail:{account.id}")
        self.assertEqual(self.bot.answer_callback_query.call_count, 3)

    def test_someone_elses_service_is_still_answered(self):
        theirs = self.account(user_id=2)
        self.press(f"account_detail:{theirs.id}")
        self.bot.edit_message_text.assert_not_called()
        self.bot.answer_callback_query.assert_called_once()


class QrTest(ScreensCase):
    """S-06"""

    def folder(self):
        return sorted(os.listdir("pyqrcode")) if os.path.isdir("pyqrcode") else []

    def test_the_qr_is_sent_from_memory_and_nothing_is_written(self):
        account = self.account(data_limit=2**30)
        before = self.folder()
        self.press(f"qrcode:{account.id}")
        self.assertEqual(self.folder(), before)
        photo = self.bot.send_photo.call_args.kwargs["photo"]
        self.assertIsInstance(photo, io.BytesIO)
        self.assertTrue(photo.getvalue().startswith(b"\x89PNG"))
        self.bot.answer_callback_query.assert_called_once()

    def test_a_failure_is_answered_told_and_never_logs_the_link(self):
        account = self.account()
        link = f"{config.SUBSCRIPTION_BASE_URL}/{account.uuid}"
        self.bot.send_photo.side_effect = RuntimeError(f"cannot send {link}")
        with self.assertLogs(level="DEBUG") as logs:
            from src.logger import logger

            logger.error("marker")
            self.press(f"qrcode:{account.id}")
        self.assertEqual(self.texts()[-1], messages.QR_FAILED)
        self.bot.answer_callback_query.assert_called_once()
        self.assertNotIn(account.uuid, "\n".join(logs.output))

    def test_someone_elses_service_is_answered_and_nothing_is_sent(self):
        theirs = self.account(user_id=2)
        self.press(f"qrcode:{theirs.id}")
        self.bot.send_photo.assert_not_called()
        self.bot.answer_callback_query.assert_called_once()

    def test_none_data_limit_does_not_break_the_caption(self):
        account = self.account(data_limit=None)
        self.press(f"qrcode:{account.id}")
        self.bot.send_photo.assert_called_once()


class PointsTest(ScreensCase):
    """S-07"""

    def test_points_show_their_toman_value(self):
        with (
            patch.object(
                self.user,
                "profile_reward_info",
                return_value=(30, 20, "join", "purchase"),
            ),
            patch.object(self.user, "bot_user_name", return_value="bot"),
            patch.object(config, "CLUB_SCORE_PRICE", 1500),
        ):
            self.send(captions.MY_PROFILE)
        text = self.bot.send_message.call_args  # reply_to sends through send_message
        shown = text.kwargs.get("text") or text.args[1]
        self.assertIn("20 امتیاز (30,000 تومان)", shown)
        self.assertIn("30 امتیاز (45,000 تومان)", shown)

    def test_the_profile_has_the_history_button(self):
        with (
            patch.object(
                self.user,
                "profile_reward_info",
                return_value=(0, 0, "join", "purchase"),
            ),
            patch.object(self.user, "bot_user_name", return_value="bot"),
        ):
            self.send(captions.MY_PROFILE)
        markup = self.bot.send_message.call_args.kwargs["reply_markup"]
        data = [b.callback_data for row in markup.keyboard for b in row]
        self.assertEqual(data, ["history:tx"])


class RenewListTest(ScreensCase):
    """B-08 and the free plan"""

    def service(self, id_, **fields):
        fields.setdefault("enable", True)
        fields.setdefault("price", 1000)
        row = Service(id=id_, name=f"plan{id_}", duration=30, **fields)
        self.db.add(row)
        self.db.commit()
        return row

    def reserve(self, account):
        self.db.add(
            Order(user_id=1, account_id=account.id, status=OrderStatus.paid, total=1)
        )
        self.db.commit()

    def buttons(self):
        markup = self.bot.send_message.call_args.kwargs["reply_markup"]
        return [b.callback_data for row in markup.keyboard for b in row]

    def renew_list(self):
        self.bot.send_message.reset_mock()
        self.bot.reply_to = MagicMock()
        self.press("recharge_service")
        call = self.bot.send_message.call_args
        return call

    def test_eligible_services_only_are_listed(self):
        free = self.account(email=f"{config.TEST_ACCOUNT_EMAIL_PREFIX}1@x")
        reserved = self.account()
        self.reserve(reserved)
        paid = self.account()
        self.press("recharge_service")
        data = self.buttons()
        self.assertIn(f"recharge_service_1:{paid.id}", data)
        self.assertNotIn(f"recharge_service_1:{free.id}", data)
        self.assertNotIn(f"recharge_service_1:{reserved.id}", data)

    def test_every_service_has_a_reserve(self):
        for _ in range(2):
            self.reserve(self.account())
        self.press("recharge_service")
        self.assertEqual(self.texts()[-1], messages.RENEW_ALL_RESERVED)
        self.assertEqual(
            sorted(self.buttons()), sorted(["buy_service:", "buy_or_recharge_service:"])
        )
        self.bot.answer_callback_query.assert_called_once()

    def test_only_free_services_or_none_at_all_means_nothing_to_renew(self):
        self.press("recharge_service")
        self.assertEqual(self.texts()[-1], messages.NO_ACCOUNT_MESSAGE)
        self.account(email=f"{config.TEST_ACCOUNT_EMAIL_PREFIX}2@x")
        self.press("recharge_service")
        self.assertEqual(self.texts()[-1], messages.RENEW_NOTHING)
        self.assertIn("buy_service:", self.buttons())

    def test_a_free_service_cannot_be_renewed(self):
        free = self.account(email=f"{config.TEST_ACCOUNT_EMAIL_PREFIX}3@x")
        self.service(7)
        self.press(f"recharge_service_1:{free.id}")
        self.assertEqual(self.texts()[-1], messages.RENEW_TEST_REFUSED)
        self.assertIn("buy_service:", self.buttons())
        self.bot.answer_callback_query.assert_called_once()

    def test_the_free_plan_is_not_in_the_lists(self):
        self.service(7)
        self.service(8)
        with patch.object(config, "TEST_SERVICE_ID", 8):
            self.assertEqual([s.id for s in utils.get_available_service()], [7])
        with patch.object(config, "TEST_SERVICE_ID", 0):
            self.assertEqual(
                sorted(s.id for s in utils.get_available_service()), [7, 8]
            )

    def test_a_forged_renewal_with_the_free_plan_is_refused(self):
        paid = self.account()
        self.service(8, price=0)
        order = MagicMock()
        with (
            patch.object(config, "TEST_SERVICE_ID", 8),
            patch.object(utils, "place_paid_order_once", order),
        ):
            self.press(f"buy_service_step_2:8:{paid.id}")
        order.assert_not_called()
        self.assertEqual(self.texts()[-1], messages.TEST_PLAN_NOT_RENEWABLE)
        self.bot.answer_callback_query.assert_called_once()

    def test_every_way_into_a_free_renewal_is_closed(self):
        paid = self.account()
        self.service(8, price=0)
        with patch.object(config, "TEST_SERVICE_ID", 8):
            with self.assertRaises(utils.FreeServiceRenewalError):
                utils.place_paid_order(CHAT, paid.id, 8)
            text, _ = purchase.confirmation(CHAT, self.db.get(Service, 8), paid.id)
        self.assertEqual(text, discount_messages.ACCOUNT_REFUSED)

    def test_the_free_plan_button_itself_still_works(self):
        self.service(8, price=0)
        order = MagicMock(return_value=SimpleNamespace(id=5))
        with (
            patch.object(config, "TEST_SERVICE_ID", 8),
            patch.object(utils, "place_paid_order_once", order),
            patch.object(utils, "allow_to_get_new_test_service", return_value=True),
        ):
            self.press("buy_service_step_2:8:0")
        order.assert_called_once()


class FreeServiceRenewalTest(ScreensCase):
    """A free service is never renewed with a paid plan, whatever button is stale."""

    def setUp(self):
        super().setUp()
        self.free = self.account(email=f"{config.TEST_ACCOUNT_EMAIL_PREFIX}9@x")
        self.plan = Service(id=7, name="plan7", duration=30, price=1000, enable=True)
        self.db.add(self.plan)
        self.db.commit()
        from src.users.models import User

        self.db.get(User, 1).balance = 50_000
        self.db.commit()

    def balance(self):
        from src.users.models import User

        self.db.expire_all()
        return self.db.get(User, 1).balance

    def orders(self):
        self.db.expire_all()
        return self.db.query(Order).count()

    def test_stale_step_1_and_2_buttons_refuse_before_any_money_moves(self):
        for data in (
            f"buy_service_step_1:7:{self.free.id}",
            f"buy_service_step_2:7:{self.free.id}:1000",
        ):
            with self.subTest(data=data):
                self.bot.answer_callback_query.reset_mock()
                self.press(data)
                self.assertEqual(self.orders(), 0)
                self.assertEqual(self.balance(), 50_000)
                self.bot.answer_callback_query.assert_called_once()
                shown = [
                    c.kwargs.get("text") for c in self.bot.edit_message_text.mock_calls
                ] + self.texts()
                self.assertIn(messages.RENEW_TEST_REFUSED, shown)

    def test_a_resumed_topup_confirmation_refuses(self):
        text, _ = purchase.confirmation(CHAT, self.plan, self.free.id)
        self.assertEqual(text, messages.RENEW_TEST_REFUSED)

    def test_another_customers_free_service_looks_like_any_foreign_id(self):
        theirs = self.account(user_id=2, email=f"{config.TEST_ACCOUNT_EMAIL_PREFIX}8@x")
        text, _ = purchase.confirmation(CHAT, self.plan, theirs.id)
        self.assertEqual(text, discount_messages.ACCOUNT_REFUSED)
        with self.assertRaises(Exception) as caught:
            utils.place_paid_order(CHAT, theirs.id, 7)
        self.assertNotIsInstance(caught.exception, utils.FreeServiceRenewalError)

    def test_a_normal_paid_renewal_and_a_new_service_still_work(self):
        paid = self.account()
        look = SimpleNamespace(
            base=1000, balance=0, code=None, offer=None, quote=None, refused=None
        )
        with patch.object(purchase, "_look", return_value=look):  # no discount tables
            for account_id in (paid.id, 0):
                text, _ = purchase.confirmation(CHAT, self.plan, account_id)
                self.assertNotEqual(text, messages.RENEW_TEST_REFUSED)
                self.assertNotEqual(text, discount_messages.ACCOUNT_REFUSED)


if __name__ == "__main__":
    unittest.main()
