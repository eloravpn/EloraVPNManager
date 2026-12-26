"""What the customer bot leaves in the activity log: every message and tap, with its result."""

import ast
import contextlib
import glob
import os
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import src.activity.bot as activity_bot
import src.activity.service as activity
import src.telegram
from src.activity.actor import SYSTEM, current
from src.activity.bot import BUTTONS, BotActivity, describe
from src.activity.models import ActivityLog
from src.accounts.models import Account
from src.commerce.exc import NoEnoughBalanceError
from src.telegram import utils
from src.telegram.user import captions, purchase
from src.users.models import User
from tests.test_phase1_bot_conversation import ADMIN, CHAT, BotCase

REAL_ADD_OR_GET_USER = utils.add_or_get_user  # BotCase replaces it
MENU = purchase.MENU_CAPTIONS


def tap(data):
    return SimpleNamespace(data=data)


def message(text=None, content_type="text"):
    return SimpleNamespace(text=text, content_type=content_type)


class DescribeTest(unittest.TestCase):
    def button(self, data):
        action, summary, fields = describe(tap(data), MENU)
        self.assertEqual(action, "bot.button")
        return summary, fields

    def test_numbers_of_a_button(self):
        summary, fields = self.button("replace_link_ok:5:12345678")
        self.assertEqual(fields["account_id"], 5)
        self.assertNotIn("12345678", f"{summary}{fields}")

        summary, fields = self.button("buy_service_step_2:4:0:200000")
        self.assertEqual(fields["details"]["service_id"], 4)
        self.assertNotIn("account_id", fields)
        self.assertNotIn("200000", f"{summary}{fields}")

        _, fields = self.button("cancel_reserve_ok:5:9")
        self.assertEqual((fields["account_id"], fields["order_id"]), (5, 9))
        _, fields = self.button("tu:cx:7")
        self.assertEqual(fields["payment_id"], 7)
        _, fields = self.button("tu:dest:3")
        self.assertEqual(fields["details"]["payment_account_id"], 3)
        _, fields = self.button("approve_notification:8")
        self.assertEqual(fields["details"]["notification_id"], 8)

    def test_a_code_is_never_kept(self):
        for data in ("dc:use:SECRET", "dc:renew:5:SECRET"):
            summary, fields = self.button(data)
            self.assertNotIn("SECRET", f"{summary}{fields}")
        self.assertEqual(fields["account_id"], 5)

    def test_forged_data(self):
        for data in ("x:1", "", None, ":", "dc:SECRET:1"):
            summary, fields = self.button(data)
            self.assertEqual(fields, {"details": {"button": "unknown"}})
        for data in (
            "qrcode:abc",
            "qrcode:",
            "qrcode",
            "qrcode:" + "9" * 30,
            "qrcode:۵",
            "qrcode:-1",
            "qrcode:0",
        ):
            _, fields = self.button(data)
            self.assertEqual(fields, {"details": {"button": "qrcode"}}, data)

    def test_messages(self):
        def said(*args):
            return describe(message(*args), MENU)

        self.assertEqual(said("/start")[0], "bot.start")
        self.assertEqual(said("/start")[2].get("details") or {}, {})
        self.assertEqual(said("/start 12")[2]["details"], {"inviter_id": 12})
        action, summary, fields = said("/start c_SECRET")
        self.assertEqual(fields["details"], {"discount_code": True})
        self.assertNotIn("SECRET", f"{summary}{fields}")

        action, summary, fields = said("/help")
        self.assertEqual(
            (action, fields["details"]), ("bot.command", {"command": "help"})
        )
        action, summary, fields = said("/my secret")
        self.assertEqual(
            (action, fields["details"]), ("bot.command", {"command": "unknown"})
        )
        self.assertNotIn("my", f"{summary}{fields}")

        action, summary, fields = said(captions.MY_SERVICES)
        self.assertEqual(action, "bot.menu")
        self.assertIn(captions.MY_SERVICES, summary)

        action, summary, fields = said("my private words")
        self.assertEqual(action, "bot.text")
        self.assertNotIn("private", f"{summary}{fields}")

        action, summary, fields = said(None, "photo")
        self.assertEqual((action, fields["details"]), ("bot.file", {"type": "photo"}))

    def test_every_button_of_the_bot_is_listed(self):
        """A new button must be added to BUTTONS, with what its numbers mean."""
        found = set()
        for path in glob.glob("src/telegram/**/*.py", recursive=True):
            with open(path, encoding="utf-8") as source:
                tree = ast.parse(source.read())
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and getattr(node.func, "attr", "") == "callback_query_handler"
                    and getattr(node.func.value, "id", "") == "bot"
                ):
                    func = next(k.value for k in node.keywords if k.arg == "func")
                    found |= {
                        part.value.rstrip(":")
                        for part in ast.walk(func)
                        if isinstance(part, ast.Constant)
                        and isinstance(part.value, str)
                        and part.value.strip(":")
                    }
        self.assertGreater(len(found), 25)
        self.assertLessEqual(found, set(BUTTONS))
        self.assertLessEqual({"tu:start", "tu:buy"}, set(BUTTONS))


class ActivityCase(BotCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(utils._used_purchase_buttons.clear)
        self.bot.use_class_middlewares = True
        self.bot.middlewares = []
        self.bot.setup_middleware(BotActivity(MENU, {ADMIN: "boss"}.get))
        scope = lambda: contextlib.nullcontext(self.db)  # noqa: E731
        for module in (activity, activity_bot):
            patcher = patch.object(module, "GetDB", scope)
            patcher.start()
            self.addCleanup(patcher.stop)

    def rows(self):
        self.assertEqual(current(), SYSTEM)  # nobody is left acting on this thread
        return self.db.query(ActivityLog).order_by(ActivityLog.id).all()

    def row(self):
        rows = [r for r in self.rows() if r.kind == "bot"]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def own_account(self):
        account = SimpleNamespace(
            id=5,
            uuid="12345678-aaaa",
            enable=True,
            is_test=False,
            service_title="s",
            user_title="t",
            email="e",
        )
        patcher = patch.object(utils, "get_own_account", return_value=account)
        patcher.start()
        self.addCleanup(patcher.stop)


class ResultTest(ActivityCase):
    def test_a_message(self):
        before = datetime.utcnow()
        self.send("/help")
        row = self.row()
        self.assertEqual((row.action, row.result), ("bot.command", "ok"))
        self.assertEqual((row.user_id, row.telegram_id), (1, CHAT))
        self.assertEqual((row.actor_type, row.actor_name), ("customer", str(CHAT)))
        self.assertLess(row.created_at - before, timedelta(seconds=30))

    def test_the_admin(self):
        self.send("/help", chat_id=ADMIN)
        row = self.row()
        self.assertEqual((row.actor_type, row.actor_name), ("admin", "boss"))

    def test_the_text_is_not_kept(self):
        self.send("my private words")
        row = self.row()
        self.assertEqual(row.action, "bot.text")
        self.assertNotIn("private", f"{row.summary}{row.details}{row.search_text}")

    def test_a_new_customer(self):
        Account.__table__.create(self.engine)
        with patch.object(utils, "add_or_get_user", REAL_ADD_OR_GET_USER):
            self.send("/start", chat_id=4444)
        registered, started = self.rows()
        self.assertEqual(
            (registered.action, started.action), ("customer.registered", "bot.start")
        )
        new = self.db.query(User).filter(User.telegram_chat_id == 4444).one()
        self.assertEqual({registered.user_id, started.user_id}, {new.id})
        self.assertEqual(registered.actor_type, "customer")

    def test_banned(self):
        with patch.object(
            utils, "add_or_get_user", lambda **kw: SimpleNamespace(id=1, banned=True)
        ):
            self.send("/help")
        row = self.row()
        self.assertEqual((row.result, row.details["reason"]), ("refused", "banned"))

    def test_not_in_the_channel(self):
        self.bot.get_chat_member.return_value = SimpleNamespace(status="left")
        with patch.object(self.user.config, "TELEGRAM_CHANNEL", "ours"):
            self.send("/help")
        row = self.row()
        self.assertEqual(
            (row.result, row.details["reason"]), ("refused", "not in channel")
        )

    def test_broken_channel_check(self):
        self.bot.get_chat_member.side_effect = RuntimeError("private")
        with patch.object(self.user.config, "TELEGRAM_CHANNEL", "ours"):
            self.send("/help")
            self.send("/help")
        rows = self.rows()
        # as the alert to the admin: not again for ten minutes
        self.assertEqual(
            sorted(row.action for row in rows),
            ["bot.check_failed", "bot.command", "bot.command"],
        )
        for row in rows:
            self.assertEqual(row.result, "failed")
            self.assertIn("RuntimeError", str(row.details))
            self.assertNotIn("private", f"{row.summary}{row.details}")

    def buy(self, error):
        service = SimpleNamespace(id=4, enable=True, price=100, name="s")
        with (
            patch.object(utils, "get_service", return_value=service),
            patch.object(utils, "_place_paid_order", side_effect=error),
            patch.object(purchase, "shortfall_text", return_value="short"),
        ):
            self.press("buy_service_step_2:4:0:100")
        return self.row()

    def test_refused_purchase(self):
        row = self.buy(NoEnoughBalanceError("x"))
        self.assertEqual(
            (row.result, row.details["reason"]), ("refused", "NoEnoughBalanceError")
        )

    def test_crashed_purchase(self):
        row = self.buy(KeyError("private"))
        self.assertEqual((row.result, row.details["reason"]), ("failed", "KeyError"))
        self.assertNotIn("private", f"{row.summary}{row.details}")

    def turned_down(self, reason, press, **service):
        service = SimpleNamespace(**{"id": 4, "enable": True, "name": "s", **service})
        with (
            patch.object(utils, "get_service", return_value=service),
            patch.object(utils, "place_paid_order") as bought,
            patch.object(utils, "place_paid_order_once", bought),
        ):
            press()
        bought.assert_not_called()
        event, tap = self.rows()
        self.assertEqual((event.action, event.kind), ("order.refused", "event"))
        self.assertEqual((event.telegram_id, event.user_id), (CHAT, 1))
        for row in (event, tap):
            self.assertEqual((row.result, row.details["reason"]), ("refused", reason))

    def test_a_disabled_service(self):
        for step in ("1:4:0", "2:4:0:100"):
            with self.subTest(step):
                self.db.query(ActivityLog).delete()
                self.turned_down(
                    "service disabled",
                    lambda: self.press(f"buy_service_step_{step}"),
                    enable=False,
                )

    def test_a_free_plan_is_not_renewed(self):
        with patch.object(utils, "is_free_plan", return_value=True):
            self.turned_down(
                "free service renewal", lambda: self.press("buy_service_step_2:4:5:0")
            )

    def test_the_free_service_again_too_soon(self):
        presses = (
            lambda: self.press("buy_service_step_2:4:0:0"),
            lambda: self.send(captions.GET_TEST_SERVICE),
        )
        for press in presses:
            self.db.query(ActivityLog).delete()
            with (
                patch.object(self.user.config, "TEST_SERVICE_ID", 4),
                patch.object(
                    utils, "allow_to_get_new_test_service", return_value=False
                ),
            ):
                self.turned_down("free service limit", press)

    def test_no_free_service(self):
        with patch.object(self.user.config, "TEST_SERVICE_ID", 0):
            self.turned_down(
                "no free service", lambda: self.send(captions.GET_TEST_SERVICE)
            )

    def test_banned_during_a_topup(self):
        scope = lambda: contextlib.nullcontext(self.db)  # noqa: E731
        with (
            patch.object(self.topup, "GetDB", scope),
            patch.object(self.topup, "refused") as refused,
        ):
            self.topup._refuse_banned(CHAT)
        refused.assert_called_once_with("banned")

    def test_a_code_that_could_not_be_saved(self):
        with (
            patch.object(purchase, "failed") as failed,
            patch.object(purchase.utils, "GetDB", side_effect=KeyError("private")),
        ):
            self.assertFalse(purchase.try_save(CHAT, "CODE")[0])
        self.assertIsInstance(failed.call_args.args[0], KeyError)

    def test_the_new_link_was_not_sent(self):
        self.own_account()
        with (
            patch.object(utils, "replace_account_uuid", return_value=True),
            patch.object(self.user, "_send_qr", side_effect=OSError("private")),
        ):
            self.press("replace_link_ok:5:12345678")
        row = self.row()
        self.assertEqual((row.result, row.details["reason"]), ("failed", "OSError"))

    def test_crashed_qr_code(self):
        self.own_account()
        with patch.object(self.user, "_send_qr", side_effect=OSError("private")):
            self.press("qrcode:5")
        row = self.row()
        self.assertEqual((row.result, row.account_id), ("failed", 5))
        self.assertEqual(row.details["reason"], "OSError")

    def test_crashed_link_replacement(self):
        self.own_account()
        with patch.object(utils, "replace_account_uuid", side_effect=OSError("x")):
            self.press("replace_link_ok:5:12345678")
        row = self.row()
        self.assertEqual((row.result, row.details["reason"]), ("failed", "OSError"))
        self.assertNotIn("12345678", f"{row.summary}{row.details}{row.search_text}")

    def test_an_error_no_handler_caught(self):
        with patch.object(
            self.user.BotUserKeyboard, "main_menu", side_effect=KeyError("private")
        ):
            self.send("/help")
        row = self.row()
        self.assertEqual((row.result, row.details["reason"]), ("failed", "KeyError"))

    def test_the_step_afterwards(self):
        account = SimpleNamespace(id=5)
        with (
            patch.object(
                utils, "get_available_payment_accounts", lambda user_id: [account]
            ),
            patch.object(self.topup, "GetDB", lambda: contextlib.nullcontext(self.db)),
        ):
            self.press("tu:dest:5")
        self.assertEqual(self.step(), "ENTER_AMOUNT")
        self.assertEqual(self.row().details["step"], "ENTER_AMOUNT")


class BestEffortTest(ActivityCase):
    def answered(self):
        self.assertEqual(len(self.sent()), 1)
        self.assertEqual(current(), SYSTEM)

    def test_the_log_is_down(self):
        with patch.object(activity, "GetDB", side_effect=RuntimeError):
            self.send("/help")
        self.answered()

    def test_describe_fails(self):
        with patch.object(activity_bot, "describe", side_effect=RuntimeError):
            self.send("/help")
        self.answered()

    def test_the_step_fails(self):
        with patch.object(activity_bot, "get_step", side_effect=RuntimeError):
            self.send("/help")
        self.answered()
        self.assertEqual(self.row().result, "ok")

    def test_the_start_fails(self):
        with patch.object(activity_bot, "set_actor", side_effect=RuntimeError):
            self.send("/help")
        self.answered()

    def test_the_next_update_starts_clean(self):
        self.bot.get_chat_member.side_effect = RuntimeError
        with patch.object(self.user.config, "TELEGRAM_CHANNEL", "ours"):
            self.send("/help", chat_id=ADMIN)
        self.send("/help")
        last = self.rows()[-1]
        self.assertEqual((last.result, last.actor_type), ("ok", "customer"))
        self.assertNotIn("reason", last.details)

    def test_reporting_outside_an_update_does_nothing(self):
        activity_bot.refused("x")
        activity_bot.failed(KeyError())
        self.assertEqual(self.rows(), [])


class ConnectedTest(unittest.TestCase):
    def test_the_customer_bot_uses_it(self):
        with open(src.telegram.__file__, encoding="utf-8") as source:
            text = source.read()
        self.assertIn("TeleBot(TELEGRAM_API_TOKEN, use_class_middlewares=True)", text)
        self.assertIn("bot.setup_middleware(BotActivity(", text)
        self.assertIn("TeleBot(TELEGRAM_PAYMENT_API_TOKEN)", text)


if __name__ == "__main__":
    unittest.main()
