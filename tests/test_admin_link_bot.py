"""What the bot does with /start link_<code>."""

import importlib
import logging
import sys
import unittest
from unittest.mock import MagicMock, patch

from telebot import TeleBot, types

import src.telegram
from src.admins import link
from src.admins.models import AdminLinkCode
from src.telegram import utils
from src.telegram.topup import command_menu
from tests.test_admin_link import LinkCase, _OpenDb


class LinkBotTest(LinkCase):
    def setUp(self):
        super().setUp()
        self.bot = TeleBot("1:test", threaded=False)
        for name in ("send_message", "reply_to", "get_chat_member"):
            setattr(self.bot, name, MagicMock(name=name))
        self.customer = MagicMock(side_effect=RuntimeError("no customer here"))
        with patch.object(src.telegram, "bot", self.bot):
            # the order of the real start: admin/ before user/
            for name in (
                "src.telegram.admin.link_handlers",
                "src.telegram.user.user_handlers",
            ):
                sys.modules.pop(name, None)
                module = importlib.import_module(name)
                sys.modules.pop(name)
                if name.endswith("link_handlers"):
                    self.handlers = module
        for target, name, value in (
            (self.handlers, "GetDB", _OpenDb(self.db)),
            (utils, "bot", self.bot),
            (src.telegram, "bot", self.bot),
            (utils, "add_or_get_user", self.customer),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def send(self, text, telegram_id=20, chat_type="private"):
        chat_id = telegram_id if chat_type == "private" else -500
        self.bot.send_message.reset_mock()
        update = {
            "update_id": 1,
            "message": {
                "message_id": 1,
                "date": 1,
                "text": text,
                "chat": {"id": chat_id, "type": chat_type},
                "from": {
                    "id": telegram_id,
                    "is_bot": False,
                    "first_name": "Reza",
                    "username": "reza_tg",
                },
                "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
            },
        }
        self.bot.process_new_updates([types.Update.de_json(update)])
        self.db.expire_all()
        return self.answers(chat_id)

    def answers(self, chat_id):
        return [
            c.kwargs.get("text", c.args[1] if len(c.args) > 1 else None)
            for c in self.bot.send_message.call_args_list
            if c.args and c.args[0] == chat_id
        ]

    def test_the_account_is_linked_before_any_customer_check(self):
        command_menu.refresh_all()
        code = link.create_code(self.db, self.reza.id)
        answers = self.send(f"/start link_{code}")
        self.assertEqual(self.reza.telegram_id, 20)
        self.assertEqual(self.reza.telegram_username, "reza_tg")
        self.assertIn("reza", answers[0])
        self.assertIn("https://t.me/elora_pay_bot", answers[0])
        self.customer.assert_not_called()
        self.bot.get_chat_member.assert_not_called()
        self.assertEqual(len(self.answers(10)), 1)  # the owner hears of it
        scopes = [
            getattr(c.kwargs["scope"], "chat_id", None)
            for c in self.payment_bot.set_my_commands.call_args_list
        ]
        self.assertIn(20, scopes)

    def test_bad_codes_all_get_one_answer(self):
        used = link.create_code(self.db, self.reza.id)
        link.redeem(self.db, used, 20, None)
        expired = link.create_code(self.db, self.reza.id)
        self.db.query(AdminLinkCode).update({"expires_at": self.reza.created_at})
        self.db.commit()
        answers = [
            self.send(f"/start link_{code}", telegram_id=30)
            for code in (used, expired, "invented")
        ]
        self.assertEqual(len(answers[0]), 1)
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(answers[0], answers[2])

    def test_an_account_of_another_admin_is_told_so(self):
        code = link.create_code(self.db, self.reza.id)
        (answer,) = self.send(f"/start link_{code}", telegram_id=10)
        self.assertEqual(answer, self.handlers.ALREADY_LINKED)
        self.assertIsNone(self.reza.telegram_id)

    def test_no_code_in_a_log_and_none_redeemed_in_a_group(self):
        code = link.create_code(self.db, self.reza.id)
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.getLogger().info("at least one record")
            self.send(f"/start link_{code}", chat_type="group")
            self.send(f"/start@elora_bot link_{code}", chat_type="supergroup")
            self.assertIsNone(self.reza.telegram_id)
            self.send(f"/start link_{code}$")  # not a code: the customer's handler
            with patch.object(link, "redeem", side_effect=RuntimeError(code)):
                (answer,) = self.send(f"/start link_{code}")
            self.assertEqual(answer, self.handlers.TRY_AGAIN)
            self.send(f"/start link_{code}")
        self.assertEqual(self.reza.telegram_id, 20)
        for record in logs.records:
            self.assertNotIn(code, logging.Formatter().format(record))


if __name__ == "__main__":
    unittest.main()
