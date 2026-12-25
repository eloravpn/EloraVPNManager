"""The one-time code that links a Telegram account to an admin."""

import hashlib
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import src.telegram
from src import app
from src.admins import directory, link, service
from src.admins.models import AdminAccount, AdminAuditLog, AdminLinkCode
from src.admins.throttle import Throttle
from src.config_setting.models import ConfigSetting
from src.database import get_db
from src.telegram import utils
from src.telegram.admin import link_notice
from src.telegram.topup import command_menu
from src.topup import messages as topup_messages
from src.utils.jwt import create_admin_token
from tests.admin_db import PASSWORD, call, make_admin, make_session


class _OpenDb:
    """GetDB, with the one test database that must stay open."""

    def __init__(self, db):
        self.db = db

    def __call__(self):
        return self

    def __enter__(self):
        return self.db

    def __exit__(self, *args):
        pass


class LinkCase(unittest.TestCase):
    def setUp(self):
        self.db = make_session(ConfigSetting.__table__)
        self.addCleanup(self.db.close)
        self.boss = make_admin(self.db, "boss", telegram_id=10)
        self.reza = make_admin(self.db, "reza", role="admin")
        self.bot, self.payment_bot = MagicMock(), MagicMock()
        self.payment_bot.get_me.return_value.username = "elora_pay_bot"
        for target, name, value in (
            (service, "throttle", Throttle()),
            (directory, "GetDB", _OpenDb(self.db)),
            (utils, "bot", self.bot),
            (src.telegram, "bot", self.bot),
            (src.telegram, "payment_bot", self.payment_bot),
            (command_menu, "_payment_bot_name", None),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def log(self, action):
        return self.db.query(AdminAuditLog).filter_by(action=action).all()


class CodeTest(LinkCase):
    def refused(self, code, telegram_id=20, error=link.BadCode):
        with self.assertRaises(error):
            link.redeem(self.db, code, telegram_id, "someone")
        self.db.expire_all()

    def test_a_code_works_once(self):
        code = link.create_code(self.db, self.reza.id)
        change = link.redeem(self.db, code, 20, "reza_tg")
        self.assertEqual(change, (self.reza.id, "reza", None, 20))
        self.assertEqual(
            (self.reza.telegram_id, self.reza.telegram_username), (20, "reza_tg")
        )
        (row,) = self.log("telegram_linked")
        self.assertEqual((row.actor_id, row.target_id), (self.reza.id, self.reza.id))
        self.assertEqual(row.details, {"old": None, "new": 20})
        self.refused(code, 30)
        self.assertEqual(self.reza.telegram_id, 20)

    def test_a_new_account_replaces_the_old_one(self):
        code = link.create_code(self.db, self.boss.id)
        change = link.redeem(self.db, code, 11, None)
        self.assertEqual((change.old_id, change.new_id), (10, 11))
        self.assertEqual(self.boss.telegram_id, 11)

    def test_only_the_hash_is_kept(self):
        code = link.create_code(self.db, self.reza.id)
        (row,) = self.db.query(AdminLinkCode).all()
        self.assertEqual(row.code_hash, hashlib.sha256(code.encode()).hexdigest())
        self.assertGreaterEqual(len(code), 22)
        left = row.expires_at - datetime.utcnow()
        self.assertTrue(timedelta(minutes=9) < left <= timedelta(minutes=10))

    def test_an_expired_code(self):
        code = link.create_code(self.db, self.reza.id)
        self.db.query(AdminLinkCode).update({"expires_at": datetime.utcnow()})
        self.db.commit()
        self.refused(code)

    def test_a_newer_code_cancels_the_older_one(self):
        old = link.create_code(self.db, self.reza.id)
        new = link.create_code(self.db, self.reza.id)
        other = link.create_code(self.db, self.boss.id)
        self.refused(old)
        link.redeem(self.db, new, 20, None)
        link.redeem(self.db, other, 30, None)

    def test_a_password_change_or_reset_cancels_the_code(self):
        code = link.create_code(self.db, self.reza.id)
        service.change_password(
            self.db, self.reza.id, PASSWORD, "another good password", ip="1.1.1.1"
        )
        self.refused(code)
        code = link.create_code(self.db, self.reza.id)
        service.reset_password(
            self.db, self.reza.id, actor_id=self.boss.id, ip="1.1.1.1"
        )
        self.refused(code)

    def test_a_password_reset_unlinks(self):
        self.reza.telegram_id, self.reza.telegram_username = 20, "someone"
        self.db.commit()
        for _ in range(2):  # the second one has nothing to unlink
            service.reset_password(
                self.db, self.reza.id, actor_id=self.boss.id, ip="1.1.1.1"
            )
            self.assertIsNone(self.reza.telegram_id)
            self.assertIsNone(self.reza.telegram_username)
        (row,) = self.log("telegram_unlinked")
        self.assertEqual((row.actor_id, row.target_id), (self.boss.id, self.reza.id))
        self.assertEqual(row.details, {"old": 20, "new": None})

    def test_a_disabled_admin(self):
        code = link.create_code(self.db, self.reza.id)
        self.reza.enable = False
        self.db.commit()
        self.refused(code)
        self.assertIsNone(self.reza.telegram_id)

    def test_an_account_of_another_admin(self):
        code = link.create_code(self.db, self.reza.id)
        self.refused(code, 10, link.AlreadyLinked)
        self.assertEqual((self.boss.telegram_id, self.reza.telegram_id), (10, None))
        self.assertEqual(self.log("telegram_linked"), [])
        link.redeem(self.db, code, 20, None)
        self.assertEqual(self.reza.telegram_id, 20)

    def test_two_redeem_the_same_code(self):
        # the second one read the code while it was still unused
        code = link.create_code(self.db, self.reza.id)
        self.db.query(AdminLinkCode).one()
        link.redeem(self.db, code, 20, None)
        self.refused(code, 30)
        self.assertEqual(len(self.log("telegram_linked")), 1)

    def test_unlink(self):
        code = link.create_code(self.db, self.boss.id)
        change = link.unlink(self.db, self.boss.id, actor_id=self.boss.id, ip="1.1.1.1")
        self.assertEqual((change.old_id, change.new_id), (10, None))
        self.assertIsNone(self.boss.telegram_id)
        self.refused(code)
        # nothing left to remove: no second row
        link.unlink(self.db, self.boss.id, actor_id=self.boss.id, ip="1.1.1.1")
        self.assertEqual(len(self.log("telegram_unlinked")), 1)


class RouteTest(LinkCase):
    def setUp(self):
        super().setUp()
        app.dependency_overrides[get_db] = lambda: self.db
        self.addCleanup(app.dependency_overrides.clear)
        self.db.add(ConfigSetting(key="BOT_USER_NAME", value="@elora_bot"))
        self.db.commit()

    def call(self, method, path, body=None, by=None):
        by = by or self.boss
        token = create_admin_token(by.id, by.session_version)
        answer = call(method, "/api" + path, body=body, token=token)
        self.db.expire_all()
        return answer

    def told(self):
        return [c.args[0] for c in self.bot.send_message.call_args_list]

    def test_create_ones_own_link(self):
        path, body = "/admin/me/telegram-link", {"current_password": PASSWORD}
        wrong = self.call("POST", path, {"current_password": "no"}, by=self.reza)
        self.assertEqual(wrong.status, 400)
        self.assertEqual(self.db.query(AdminLinkCode).count(), 0)
        answer = self.call("POST", path, body, by=self.reza)
        self.assertEqual(answer.status, 200, answer.text)
        url = answer.json()["url"]
        self.assertRegex(
            url, r"^https://t\.me/elora_bot\?start=link_[A-Za-z0-9_-]{22,58}$"
        )
        self.assertIn("expires_at", answer.json())
        change = link.redeem(self.db, url.split("link_", 1)[1], 20, None)
        self.assertEqual(change.username, "reza")

    def test_an_owner_makes_a_link_for_an_admin(self):
        path = f"/admins/{self.reza.id}/telegram-link"
        body = {"current_password": PASSWORD}
        url = self.call("POST", path, body).json()["url"]
        change = link.redeem(self.db, url.split("link_", 1)[1], 20, None)
        self.assertEqual(change.username, "reza")
        self.reza.enable = False
        self.db.commit()
        self.assertEqual(self.call("POST", path, body).status, 409)
        self.assertEqual(
            self.call("POST", "/admins/99/telegram-link", body).status, 404
        )

    def test_without_a_bot_there_is_no_code(self):
        def check():
            answer = self.call(
                "POST", "/admin/me/telegram-link", {"current_password": PASSWORD}
            )
            self.assertEqual(answer.status, 409)
            self.assertEqual(answer.json()["detail"], "The Telegram bot is not set up")
            self.assertFalse(self.call("GET", "/admin/me").json()["telegram_available"])
            self.assertEqual(self.db.query(AdminLinkCode).count(), 0)

        self.assertTrue(self.call("GET", "/admin/me").json()["telegram_available"])
        with patch.object(src.telegram, "bot", None):
            check()
        self.db.query(ConfigSetting).delete()
        self.db.commit()
        with patch("src.config.BOT_USER_NAME", ""):
            check()

    def test_me_shows_the_payment_bot_without_asking_telegram(self):
        self.assertIsNone(self.call("GET", "/admin/me").json()["payment_bot_url"])
        self.payment_bot.get_me.assert_not_called()
        command_menu.refresh_all()
        url = "https://t.me/elora_pay_bot"
        for method, body in (("GET", None), ("PUT", {"language": "en"})):
            me = self.call(method, "/admin/me", body).json()
            self.assertEqual(me["payment_bot_url"], url)
        self.payment_bot.get_me.assert_called_once()

    def test_an_owner_unlinks_an_admin(self):
        self.reza.telegram_id = 20
        self.db.commit()
        answer = self.call("DELETE", f"/admins/{self.reza.id}/telegram-link")
        self.assertEqual(answer.status, 200, answer.text)
        self.assertIsNone(self.reza.telegram_id)
        (row,) = self.log("telegram_unlinked")
        self.assertEqual((row.actor_id, row.target_id), (self.boss.id, self.reza.id))
        self.assertEqual(row.details, {"old": 20, "new": None})
        self.assertEqual(sorted(self.told()), [10, 20])
        scope = self.payment_bot.delete_my_commands.call_args.args[0]
        self.assertEqual(scope.chat_id, 20)

    def test_a_password_reset_tells_the_old_account(self):
        self.reza.telegram_id = 20
        self.db.commit()
        path = f"/admins/{self.reza.id}/reset-password"
        answer = self.call("POST", path, {"current_password": PASSWORD})
        self.assertEqual(answer.status, 200, answer.text)
        self.assertIsNone(answer.json()["admin"]["telegram_id"])
        self.assertEqual(sorted(self.told()), [10, 20])
        scope = self.payment_bot.delete_my_commands.call_args.args[0]
        self.assertEqual(scope.chat_id, 20)
        self.bot.reset_mock()
        self.call("POST", path, {"current_password": PASSWORD})
        self.assertEqual(self.told(), [])

    def test_no_link_when_something_changed_after_the_password_was_checked(self):
        confirm = service.confirm_password
        ended = {"session_version": AdminAccount.session_version + 1}
        for path, by, changed, values, status in (
            ("/admin/me", self.reza, self.reza, ended, 401),
            (f"/admins/{self.reza.id}", self.boss, self.boss, ended, 401),
            (f"/admins/{self.reza.id}", self.boss, self.reza, {"enable": False}, 409),
        ):

            def confirm_then_change(*args, **kwargs):
                row = confirm(*args, **kwargs)
                self.db.query(AdminAccount).filter_by(id=changed.id).update(
                    values, synchronize_session=False
                )
                return row

            with patch.object(service, "confirm_password", confirm_then_change):
                body = {"current_password": PASSWORD}
                answer = self.call("POST", path + "/telegram-link", body, by=by)
            self.assertEqual(answer.status, status, answer.text)
            self.assertEqual(self.db.query(AdminLinkCode).count(), 0)

    def test_unlink_oneself(self):
        self.reza.telegram_id = 20
        self.db.commit()
        answer = self.call("DELETE", "/admin/me/telegram-link", by=self.reza)
        self.assertEqual(answer.status, 200, answer.text)
        self.assertIsNone(answer.json()["telegram_id"])
        self.assertIsNone(self.reza.telegram_id)

    def test_disable_and_enable_change_the_menu(self):
        self.reza.telegram_id = 20
        self.db.commit()
        path = f"/admins/{self.reza.id}"
        self.assertEqual(self.call("PUT", path, {"enable": False}).status, 200)
        scope = self.payment_bot.delete_my_commands.call_args.args[0]
        self.assertEqual(scope.chat_id, 20)
        self.payment_bot.set_my_commands.assert_not_called()
        self.assertEqual(self.call("PUT", path, {"enable": True}).status, 200)
        scope = self.payment_bot.set_my_commands.call_args.kwargs["scope"]
        self.assertEqual(scope.chat_id, 20)
        self.payment_bot.reset_mock()
        self.call("PUT", path, {"full_name": "Reza"})
        self.payment_bot.set_my_commands.assert_not_called()

    def test_a_telegram_failure_undoes_nothing(self):
        for bot in (self.bot, self.payment_bot):
            for name in (
                "send_message",
                "set_my_commands",
                "delete_my_commands",
                "get_me",
            ):
                getattr(bot, name).side_effect = RuntimeError("down")
        self.reza.telegram_id = 20
        self.db.commit()
        path = f"/admins/{self.reza.id}"
        self.assertEqual(self.call("PUT", path, {"enable": False}).status, 200)
        self.assertFalse(self.reza.enable)
        self.assertEqual(self.call("DELETE", path + "/telegram-link").status, 200)
        self.assertIsNone(self.reza.telegram_id)
        command_menu.refresh_all()


class NoticeTest(LinkCase):
    def told(self):
        return [c.args[0] for c in self.bot.send_message.call_args_list]

    def test_both_accounts_and_every_owner_hear_of_it_once(self):
        quiet = {
            "alert_receipts": False,
            "alert_messages": False,
            "alert_system": False,
        }
        make_admin(self.db, "second", telegram_id=11, **quiet)
        make_admin(self.db, "gone", telegram_id=12, enable=False)
        make_admin(self.db, "other", role="admin", telegram_id=13)
        self.reza.telegram_id = 21
        self.db.commit()
        change = link.LinkChange(self.reza.id, "reza", 20, 21)
        link_notice.link_changed(change)
        self.assertEqual(sorted(self.told()), [10, 11, 20, 21])
        for sent in self.bot.send_message.call_args_list:
            self.assertIn("reza", sent.kwargs["text"])

        self.bot.reset_mock()
        link_notice.link_changed(link.LinkChange(self.boss.id, "boss", None, 10))
        self.assertEqual(sorted(self.told()), [10, 11])

    def test_one_failure_stops_nobody(self):
        self.bot.send_message.side_effect = RuntimeError("blocked")
        link_notice.link_changed(link.LinkChange(self.reza.id, "reza", 20, 21))
        self.assertEqual(sorted(self.told()), [10, 20, 21])

    def test_a_name_cannot_carry_html(self):
        link_notice.link_changed(link.LinkChange(1, "<b>x", None, 20))
        self.assertIn("&lt;b&gt;x", self.bot.send_message.call_args.kwargs["text"])


class CommandMenuTest(LinkCase):
    def test_every_linked_admin_gets_the_full_menu(self):
        self.reza.telegram_id = 20
        self.db.commit()

        def set_commands(commands, scope):
            if getattr(scope, "chat_id", None) == 10:
                raise RuntimeError("chat not found")

        self.payment_bot.set_my_commands.side_effect = set_commands
        command_menu.refresh_all()
        calls = {
            getattr(c.kwargs["scope"], "chat_id", None): [x.command for x in c.args[0]]
            for c in self.payment_bot.set_my_commands.call_args_list
        }
        full = [name for name, _ in topup_messages.ADMIN_COMMANDS]
        self.assertEqual(calls, {None: ["start", "help"], 10: full, 20: full})

    def test_without_a_payment_bot_nothing_happens(self):
        with patch.object(src.telegram, "payment_bot", None):
            command_menu.refresh_all()
            command_menu.refresh_one(10)
            self.assertIsNone(command_menu.payment_bot_url())
        command_menu.refresh_one(None)
        self.assertEqual(self.payment_bot.method_calls, [])


if __name__ == "__main__":
    unittest.main()
