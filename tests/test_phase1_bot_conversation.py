"""Phase 1A: the customer bot always answers (journey review T-01/04/05/06, S-01/02, X-02/03/04, B-02).

Routing is tested with real updates through a real TeleBot dispatcher: only the
network calls are replaced. Calling a handler directly would not show which one matches.
"""

import contextlib
import importlib
import sys
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import requests
from sqlalchemy.orm import sessionmaker
from telebot import TeleBot, types
from telebot.apihelper import ApiTelegramException

import src.telegram
from src.commerce.exc import AccountOwnershipError
from src.commerce.models import Payment, PaymentAccount
from src.telegram import utils
from src.telegram.user import (
    captions,
    discount_messages,
    messages as user_messages,
    purchase,
)
from src.topup import flow, messages as topup_messages
from src.users.models import User
from tests.topup_db import make_engine

HANDLERS = [
    "src.telegram.topup.handlers",
    "src.telegram.user.discount_handlers",
    "src.telegram.user.history_handlers",
    "src.telegram.user.rename_handlers",
    "src.telegram.user.user_handlers",
]
CHAT = 111
ADMIN = 999


def api_error(description="message can't be deleted"):
    return ApiTelegramException(
        "deleteMessage", MagicMock(), {"error_code": 400, "description": description}
    )


class BotCase(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(User(id=1, telegram_chat_id=CHAT, username="user_one", balance=0))
        self.db.add(PaymentAccount(id=5, bonus_threshold=500_000, bonus_percent=15))
        self.db.commit()

        self.bot = TeleBot("1:test", threaded=False)
        for name in (
            "send_message",
            "send_photo",
            "send_chat_action",
            "edit_message_text",
            "delete_message",
            "answer_callback_query",
            "get_chat_member",
            "get_file",
            "download_file",
        ):
            setattr(self.bot, name, MagicMock(name=name))
        self.bot.send_message.return_value = SimpleNamespace(
            message_id=50, chat=SimpleNamespace(id=CHAT)
        )
        self.bot.download_file.return_value = b"receipt-bytes"

        with patch.object(src.telegram, "bot", self.bot):
            mods = []
            for name in HANDLERS:
                sys.modules.pop(name, None)
                mods.append(importlib.import_module(name))
                sys.modules.pop(name)
        self.topup, self.discount, self.history, self.rename, self.user = mods

        scope = lambda: contextlib.nullcontext(self.db)  # noqa: E731
        for target, attr, value in (
            (utils, "GetDB", scope),
            (self.topup, "GetDB", scope),
            (self.user, "GetDB", scope),
            (utils, "bot", self.bot),
            (self.topup.directory, "recipients", lambda kind: [ADMIN]),
            (utils, "TELEGRAM_ADMIN_ID", ADMIN),
            (self.user.config, "TELEGRAM_CHANNEL", ""),
            (self.user.config, "TELEGRAM_ADMIN_USER_NAME", "support_admin"),
            (self.topup.config, "TELEGRAM_ADMIN_USER_NAME", "support_admin"),
            (
                utils,
                "add_or_get_user",
                lambda **kw: SimpleNamespace(
                    id=1,
                    accounts=[],
                    force_join_channel=True,
                    balance_readable=0,
                    banned=False,
                ),
            ),
            (utils, "get_available_payment_accounts", lambda user_id: []),
        ):
            patcher = patch.object(target, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.user._last_channel_alert = None
        self.ids = iter(range(1000, 10_000))

    # -- building updates
    def _message(self, chat_id=CHAT, chat_type="private", **fields):
        data = {
            "message_id": next(self.ids),
            "date": 1,
            "chat": {"id": chat_id, "type": chat_type},
            "from": {"id": chat_id, "is_bot": False, "first_name": "Ali"},
        }
        data.update(fields)
        return data

    def send(self, text=None, **fields):
        chat_id = fields.pop("chat_id", CHAT)
        chat_type = fields.pop("chat_type", "private")
        if text is not None:
            fields["text"] = text
        self._dispatch({"message": self._message(chat_id, chat_type, **fields)})

    def send_photo(self, **kw):
        self.send(
            photo=[{"file_id": "f1", "file_unique_id": "u1", "width": 9, "height": 9}],
            **kw,
        )

    def press(self, data):
        self._dispatch(
            {
                "callback_query": {
                    "id": "cb",
                    "chat_instance": "x",
                    "data": data,
                    "from": {"id": CHAT, "is_bot": False, "first_name": "Ali"},
                    "message": self._message(),
                }
            }
        )

    def _dispatch(self, update):
        update["update_id"] = next(self.ids)
        self.bot.process_new_updates([types.Update.de_json(update)])

    # -- reading what the bot did
    def sent(self, chat_id=CHAT):
        out = []
        for call in self.bot.send_message.call_args_list:
            chat = call.kwargs.get("chat_id", call.args[0] if call.args else None)
            text = call.kwargs.get("text", call.args[1] if len(call.args) > 1 else None)
            if chat == chat_id:
                out.append((text, call.kwargs))
        return out

    def texts(self, chat_id=CHAT):
        return [text for text, _ in self.sent(chat_id)]

    def step(self):
        self.db.expire_all()
        row = flow.get_step(self.db, CHAT, "customer")
        return row.step if row else None

    def start_step(self, step, payload=None):
        flow.set_step(
            self.db,
            CHAT,
            "customer",
            step,
            payload or {"account_id": 5, "amount": 600_000},
        )

    def payments(self):
        return self.db.query(Payment).all()


class ReceiptTest(BotCase):
    """T-01, T-05, T-06"""

    def test_receipt_step_lives_24_hours_and_the_others_15_minutes(self):
        self.start_step("UPLOAD_RECEIPT")
        flow.set_step(self.db, CHAT, "customer", "ENTER_AMOUNT")
        flow.set_step(self.db, 7, "admin", "UPLOAD_RECEIPT")
        limit = {
            r.step + r.role: r.expires_at - datetime.utcnow()
            for r in self.db.query(flow.FlowState)
        }
        self.assertLess(limit["ENTER_AMOUNTcustomer"], timedelta(minutes=16))
        self.assertLess(limit["UPLOAD_RECEIPTadmin"], timedelta(minutes=16))
        flow.set_step(self.db, CHAT, "customer", "UPLOAD_RECEIPT")
        row = flow.get_step(self.db, CHAT, "customer")
        self.assertGreater(row.expires_at - datetime.utcnow(), timedelta(hours=23))

    def test_receipt_sent_after_20_minutes_creates_the_payment(self):
        self.start_step("UPLOAD_RECEIPT")
        late = datetime.utcnow() + timedelta(minutes=20)
        with patch.object(flow, "datetime", MagicMock(utcnow=lambda: late)):
            self.send_photo()
        self.assertEqual(len(self.payments()), 1)
        self.assertIn(topup_messages.SUBMITTED.split("\n")[0], self.texts()[-1])

    def test_receipt_with_no_open_topup_gets_a_reply_with_the_way_to_start_one(self):
        self.send_photo()
        self.assertEqual(len(self.texts()), 1)
        text, kwargs = self.sent()[0]
        self.assertIn(captions.PAYMENT, text)
        self.assertIn("t.me/support_admin", text)
        self.assertEqual(
            self.payments(), []
        )  # never a payment without account and amount

    def test_document_with_no_open_topup_gets_the_same_reply(self):
        self.send(
            document={"file_id": "d", "file_unique_id": "d", "mime_type": "image/png"}
        )
        self.assertIn(captions.PAYMENT, self.texts()[0])

    def test_failed_receipt_download_asks_again_and_keeps_the_step(self):
        self.start_step("UPLOAD_RECEIPT")
        self.bot.download_file.side_effect = RuntimeError("telegram down")
        self.send_photo()
        self.assertEqual(self.texts(), [topup_messages.RECEIPT_DOWNLOAD_FAILED])
        self.assertEqual(self.step(), "UPLOAD_RECEIPT")
        self.assertEqual(self.payments(), [])
        self.bot.download_file.side_effect = None
        self.send_photo()  # the retry works
        self.assertEqual(len(self.payments()), 1)

    def test_card_not_posted_alerts_the_main_admin_and_customer_still_gets_submitted(
        self,
    ):
        self.start_step("UPLOAD_RECEIPT")
        self.send_photo()  # no payment bot in tests: admin is None
        self.assertIn("ثبت شد", self.texts()[0])
        alert = self.texts(ADMIN)
        self.assertEqual(len(alert), 1)
        self.assertIn(f"#{self.payments()[0].id}", alert[0])

    def test_card_that_raises_alerts_the_main_admin(self):
        self.topup.admin = MagicMock(
            post_card=MagicMock(side_effect=RuntimeError("bot blocked"))
        )
        self.start_step("UPLOAD_RECEIPT")
        self.send_photo()
        self.assertEqual(len(self.texts(ADMIN)), 1)
        self.assertIn("ثبت شد", self.texts()[0])

    def test_a_failing_alert_does_not_break_the_handler(self):
        self.start_step("UPLOAD_RECEIPT")
        with patch.object(
            utils, "send_message_to_admin", side_effect=RuntimeError("no")
        ):
            self.send_photo()
        self.assertEqual(len(self.payments()), 1)
        self.assertIn("ثبت شد", self.texts()[0])


class MenuTrapTest(BotCase):
    """T-04, S-01"""

    LEAVERS = [
        captions.HELP,
        captions.SUPPORT,
        captions.PRICE_LIST,
        captions.PAYMENT,
        "/help",
        "/start",
    ]

    def test_menu_buttons_and_commands_clear_the_amount_step(self):
        for text in self.LEAVERS:
            with self.subTest(text=text):
                self.bot.send_message.reset_mock()
                self.start_step("ENTER_AMOUNT")
                self.send(text)
                shown = self.texts()
                self.assertTrue(shown)
                self.assertNotIn(topup_messages.BAD_AMOUNT, shown)
                self.assertNotEqual(self.step(), "ENTER_AMOUNT")
                self.send("500000")  # cleared: not an amount any more
                self.assertNotEqual(self.step(), "UPLOAD_RECEIPT")

    def test_menu_buttons_and_commands_keep_the_receipt_step_open(self):
        for text in [t for t in self.LEAVERS if t != captions.PAYMENT]:
            with self.subTest(text=text):
                self.bot.send_message.reset_mock()
                for payment in self.payments():
                    self.db.delete(payment)
                self.db.commit()
                self.start_step("UPLOAD_RECEIPT")
                self.send(text)
                shown = self.texts()
                self.assertTrue(shown)
                self.assertNotIn(topup_messages.BAD_RECEIPT, shown)
                self.assertEqual(self.step(), "UPLOAD_RECEIPT")
                self.send_photo()
                (payment,) = self.payments()
                self.assertEqual(
                    (payment.payment_account_id, payment.submitted_amount), (5, 600_000)
                )

    def test_topup_button_restarts_the_flow_from_the_receipt_step(self):
        self.start_step("UPLOAD_RECEIPT")
        self.send(captions.PAYMENT)
        self.assertNotEqual(self.step(), "UPLOAD_RECEIPT")

    def test_help_button_from_the_amount_step_shows_help(self):
        self.start_step("ENTER_AMOUNT")
        self.send(captions.HELP)
        self.assertEqual(self.texts(), [user_messages.USAGE_HELP_MESSAGE])

    def test_cancel_and_amount_still_work(self):
        self.start_step("ENTER_AMOUNT")
        with patch.object(
            utils,
            "get_available_payment_accounts",
            lambda user_id: [self.db.get(PaymentAccount, 5)],
        ):  # the amount step re-reads the account
            self.send("500000")
        self.assertEqual(self.step(), "UPLOAD_RECEIPT")
        self.send("انصراف")
        self.assertEqual(self.texts()[-1], topup_messages.CANCELLED)
        self.assertIsNone(self.step())

    def test_rename_closes_an_open_topup_step_so_digits_are_a_name(self):
        for step in ("CHOOSE_DEST", "ENTER_AMOUNT"):
            with self.subTest(step=step):
                self.bot.send_message.reset_mock()
                self.start_step(step)
                with (
                    patch.object(
                        utils, "get_own_account", return_value=SimpleNamespace(id=3)
                    ),
                    patch.object(utils, "update_account_user_title") as rename,
                ):
                    self.press("change_service_name:3")
                    self.assertEqual(self.step(), "RENAME_SERVICE")
                    self.send("12345")
                rename.assert_called_once_with(account_id=3, title="12345")
                self.assertIsNone(self.step())
                self.assertEqual(self.payments(), [])
                self.assertNotIn(
                    topup_messages.AMOUNT_ACCEPTED.split("{")[0], "".join(self.texts())
                )
                self.assertNotIn(
                    user_messages.FALLBACK_MESSAGE.split("{")[0].strip(),
                    "".join(self.texts()),
                )


class NoSilentTapTest(BotCase):
    """X-03, X-04, B-02, S-02"""

    def test_refused_delete_does_not_stop_the_new_message(self):
        self.bot.delete_message.side_effect = api_error()
        with (
            patch.object(utils, "get_available_service", return_value=[]),
            patch.object(purchase, "saved_offer_text", return_value=None),
        ):
            for data, expected in (
                ("my_services:", user_messages.NO_ACCOUNT_MESSAGE),
                ("buy_or_recharge_service:", user_messages.NO_SERVICE_FOR_SALE),
                ("main_menu:", None),
            ):
                with self.subTest(data=data):
                    self.bot.send_message.reset_mock()
                    self.bot.answer_callback_query.reset_mock()
                    self.press(data)
                    self.assertEqual(len(self.sent()), 1)
                    if expected:
                        self.assertEqual(self.texts()[0], expected)
                    self.bot.answer_callback_query.assert_called_once()

    def test_a_delete_that_fails_for_another_reason_still_raises(self):
        self.bot.delete_message.side_effect = RuntimeError("bug")
        with self.assertRaises(RuntimeError):
            self.press("my_services:")

    def _break_channel_check(self):
        self.user.config.TELEGRAM_CHANNEL = "chan"
        self.bot.get_chat_member.side_effect = RuntimeError("chat not found")

    def test_failing_membership_check_answers_once_denies_and_alerts_the_admin(self):
        self._break_channel_check()
        self.send("/start")
        self.assertEqual(
            self.texts(), [user_messages.TRY_AGAIN_LATER]
        )  # no welcome, no fallback
        self.assertEqual(len(self.texts(ADMIN)), 1)
        self.assertIn("RuntimeError", self.texts(ADMIN)[0])
        self.assertNotIn("chat not found", self.texts(ADMIN)[0])

    def test_connection_error_text_never_reaches_the_admin_or_the_log(self):
        token = "123456:FAKE-TOKEN-abcdef"
        self._break_channel_check()
        self.bot.get_chat_member.side_effect = requests.exceptions.ConnectionError(
            f"HTTPSConnectionPool: /bot{token}/getChatMember failed"
        )
        with self.assertLogs(level="ERROR") as logs:
            self.send("/start")
        self.assertEqual(self.texts(), [user_messages.TRY_AGAIN_LATER])
        (alert,) = self.texts(ADMIN)
        self.assertIn("ConnectionError", alert)
        self.assertNotIn(token, alert)
        self.assertNotIn(token, "\n".join(logs.output))

    def test_telegram_api_error_shows_its_description_in_the_alert(self):
        self._break_channel_check()
        self.bot.get_chat_member.side_effect = api_error(
            "Bad Request: <chat> not found"
        )
        self.send("/start")
        (alert,) = self.texts(ADMIN)
        self.assertIn("Bad Request: &lt;chat&gt; not found", alert)

    def test_failing_check_does_not_flood_the_admin(self):
        self._break_channel_check()
        for _ in range(3):
            self.send("hello")
        self.assertEqual(self.texts(), [user_messages.TRY_AGAIN_LATER] * 3)
        self.assertEqual(len(self.texts(ADMIN)), 1)

    def test_a_failing_admin_alert_still_answers_the_customer(self):
        self._break_channel_check()
        with patch.object(
            utils, "send_message_to_admin", side_effect=RuntimeError("x")
        ):
            self.send(captions.HELP)
        self.assertEqual(self.texts(), [user_messages.TRY_AGAIN_LATER])

    def _buy(self, place, service_enabled=True):
        service = SimpleNamespace(id=7, enable=service_enabled)
        patches = [
            patch.object(utils, "get_service", return_value=service),
            patch.object(utils, "place_paid_order_once", place),
            patch.object(utils, "allow_to_get_new_test_service", return_value=True),
        ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            self.press("buy_service_step_2:7:0")

    def test_unexpected_purchase_error_answers_and_tells_them_to_check_first(self):
        self._buy(MagicMock(side_effect=RuntimeError("boom")))
        edited = self.bot.edit_message_text.call_args.kwargs["text"]
        self.assertIn("سرویس‌های من", edited)
        self.assertIn("موجودی", edited)
        self.bot.answer_callback_query.assert_called_once()

    def test_ownership_error_is_no_longer_silent(self):
        self._buy(MagicMock(side_effect=AccountOwnershipError))
        self.assertIn(
            "سرویس‌های من", self.bot.edit_message_text.call_args.kwargs["text"]
        )
        self.bot.answer_callback_query.assert_called_once()

    def test_error_reply_falls_back_to_a_new_message_when_the_edit_fails(self):
        self.bot.edit_message_text.side_effect = api_error("message to edit not found")
        self._buy(MagicMock(side_effect=RuntimeError("boom")))
        self.assertIn("سرویس‌های من", self.texts()[0])
        self.bot.answer_callback_query.assert_called_once()

    def test_second_tap_on_a_used_confirmation_is_told_so(self):
        self._buy(MagicMock(return_value=None))
        kwargs = self.bot.answer_callback_query.call_args.kwargs
        self.assertEqual(kwargs["text"], user_messages.PURCHASE_ALREADY_HANDLED)

    def test_disabled_service_shows_an_explanation_with_a_way_back(self):
        for service in (SimpleNamespace(id=7, enable=False), None):
            for data in ("buy_service_step_1:7:0", "buy_service_step_2:7:0"):
                with (
                    self.subTest(data=data, service=service),
                    patch.object(utils, "get_service", return_value=service),
                ):
                    self.bot.send_message.reset_mock()
                    self.bot.answer_callback_query.reset_mock()
                    self.press(data)
                    text, kwargs = self.sent()[0]
                    self.assertEqual(text, user_messages.SERVICE_DISABLED)
                    buttons = [
                        b.callback_data
                        for row in kwargs["reply_markup"].keyboard
                        for b in row
                    ]
                    self.assertEqual(buttons, ["buy_or_recharge_service:"])
                    self.bot.answer_callback_query.assert_called_once()


class FallbackTest(BotCase):
    """X-02 and its traps"""

    def setUp(self):
        super().setUp()
        self.user.config.TELEGRAM_CHANNEL = ""

    def assertFallback(self):
        self.assertEqual(len(self.sent()), 1)
        text, kwargs = self.sent()[0]
        self.assertIn("t.me/support_admin", text)
        self.assertEqual(kwargs["parse_mode"], "html")
        keys = [b["text"] for row in kwargs["reply_markup"].keyboard for b in row]
        self.assertIn(captions.MY_SERVICES, keys)

    def test_plain_text_gets_the_menu_and_support(self):
        self.send("hello, I paid")
        self.assertFallback()

    def test_unknown_command_and_other_content_get_it_too(self):
        for fields in (
            {"text": "/whatever"},
            {
                "sticker": {
                    "file_id": "s",
                    "file_unique_id": "s",
                    "type": "regular",
                    "width": 1,
                    "height": 1,
                    "is_animated": False,
                    "is_video": False,
                }
            },
        ):
            with self.subTest(fields=fields):
                self.bot.send_message.reset_mock()
                self.send(**fields)
                self.assertFallback()

    def test_known_menu_button_is_not_answered_by_the_fallback(self):
        self.send(captions.SUPPORT)
        self.assertEqual(len(self.sent()), 1)
        self.assertNotIn(
            user_messages.FALLBACK_MESSAGE.strip().split("\n")[0], self.texts()[0]
        )

    def test_groups_and_channels_get_nothing(self):
        for chat_type in ("group", "supergroup", "channel"):
            self.send("hello", chat_type=chat_type, chat_id=-100)
        self.assertEqual(self.bot.send_message.call_args_list, [])

    def test_service_messages_get_nothing(self):
        self.send(new_chat_members=[{"id": 5, "is_bot": False, "first_name": "B"}])
        self.send(pinned_message=self._message())
        self.assertEqual(self.bot.send_message.call_args_list, [])

    def test_discount_code_input_is_not_swallowed(self):
        self.start_step(purchase.STEP, {"service_id": 7, "account_id": 0})
        with patch.object(purchase, "try_save", return_value=(False, "bad code")):
            self.send("SAVE20")
        self.assertEqual(self.texts(), ["bad code"])

    def test_non_member_gets_the_join_message_only(self):
        self.user.config.TELEGRAM_CHANNEL = "chan"
        self.bot.get_chat_member.return_value = SimpleNamespace(status="left")
        for text in (
            "hello",
            captions.SUPPORT,
        ):  # fallback path and a menu handler's path
            self.bot.send_message.reset_mock()
            self.send(text)
            self.assertEqual(len(self.sent()), 1)
            self.assertIn("عضو", self.texts()[0])

    def test_non_member_receipt_gets_one_reply_only(self):
        self.user.config.TELEGRAM_CHANNEL = "chan"
        self.bot.get_chat_member.return_value = SimpleNamespace(status="left")
        self.send_photo()
        self.assertEqual(len(self.sent()), 1)

    def test_fallback_is_registered_last_on_the_customer_bot(self):
        last = self.bot.message_handlers[-1]["function"]
        self.assertEqual(last.__name__, "fallback")


if __name__ == "__main__":
    unittest.main()
