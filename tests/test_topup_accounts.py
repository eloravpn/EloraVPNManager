# tests/test_topup_accounts.py
import contextlib
import unittest

from sqlalchemy.orm import sessionmaker

from src.commerce.models import PaymentAccount
from src.topup import flow
from src.topup import messages as topup_messages
from src.topup.audit import BonusAuditLog
from src.users.models import User
from tests.admin_db import fixed_access
from tests.topup_db import make_engine
from tests.test_topup_handlers import FakeMessenger


class TestAccountAdmin(unittest.TestCase):
    def setUp(self):
        from src.topup import accounts

        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(User(id=1, telegram_chat_id=111, username="user_one", balance=0))
        self.db.add(
            PaymentAccount(
                id=5,
                bank_name="بانک ملی",
                account_number="1234567890123456",
                bonus_threshold=500_000,
                bonus_percent=15,
                enable=True,
            )
        )
        self.db.add(
            PaymentAccount(
                id=6,
                bank_name="بانک ملت",
                account_number="9999888877776666",
                bonus_threshold=None,
                bonus_percent=None,
                enable=True,
            )
        )
        self.db.commit()
        self.msg = FakeMessenger()
        self.accounts = accounts.AccountAdmin(
            lambda: contextlib.nullcontext(self.db), fixed_access([999]), self.msg
        )

    def tearDown(self):
        self.db.close()

    def last_text(self):
        return self.msg.sent[-1][1]

    def last_buttons(self):
        return self.msg.sent[-1][2]

    def test_menu_shows_pending_count_and_account_entry(self):
        self.accounts.menu(999, 999)
        chat_id, text, buttons = self.msg.sent[-1]
        tokens = [b.token for row in buttons for b in row]
        self.assertIn("ta:accts", tokens)
        self.assertIn("ta:pend", tokens)

    def test_start_welcomes_admin_then_shows_menu(self):
        self.accounts.start(999, 999)
        self.assertEqual(self.msg.sent[-2][1], topup_messages.START_WELCOME)
        self.assertEqual(self.msg.sent[-1][1], topup_messages.MENU_TITLE)

    def test_start_refuses_non_admin(self):
        self.accounts.start(777, 777)
        self.assertEqual(len(self.msg.sent), 1)
        self.assertEqual(self.last_text(), topup_messages.NOT_ADMIN)

    def test_help_lists_admin_commands_for_admin(self):
        self.accounts.help(999, 999)
        for name, _ in topup_messages.ADMIN_COMMANDS:
            self.assertIn(f"/{name}", self.last_text())

    def test_help_hides_admin_commands_from_others(self):
        self.accounts.help(777, 777)
        self.assertIn("/start", self.last_text())
        self.assertNotIn("/pending", self.last_text())

    def test_menu_help_button_shows_help(self):
        self.accounts.handle_callback(user_id=999, chat_id=999, data="ta:help")
        self.assertIn("/pending", self.last_text())

    def test_menu_refuses_non_admin(self):
        self.accounts.menu(777, 777)
        self.assertEqual(self.last_text(), topup_messages.NOT_ADMIN)

    def test_account_list_marks_bonus_and_no_bonus(self):
        self.accounts.list_accounts(999, 999)
        text = self.last_text()
        self.assertIn("✅ بانک ملی", text)
        self.assertIn("⛔ بانک ملت", text)
        tokens = [b.token for row in self.last_buttons() for b in row]
        self.assertIn("ta:acc:5", tokens)
        self.assertIn("ta:acc:6", tokens)

    def test_account_detail_shows_settings_and_actions(self):
        self.accounts.show_account(999, 999, 5)
        text = self.last_text()
        self.assertIn("500,000", text)
        self.assertIn("15٪", text)
        self.assertIn("...3456", text)
        tokens = [b.token for row in self.last_buttons() for b in row]
        for t in ("ta:thr:5", "ta:pct:5", "ta:del:5", "ta:st:5"):
            self.assertIn(t, tokens)

    def test_unknown_account_is_not_found(self):
        self.accounts.show_account(999, 999, 404)
        self.assertEqual(self.last_text(), "حساب پیدا نشد.")

    def test_in_a_group_only_the_one_who_was_asked_can_answer(self):
        self.accounts.start_edit(999, -100, 5, "pct")
        self.accounts.handle_edit_input(777, -100, "100")
        self.db.expire_all()
        self.assertEqual(self.db.get(PaymentAccount, 5).bonus_percent, 15)
        self.accounts.handle_edit_input(999, -100, "20")
        self.db.expire_all()
        self.assertEqual(self.db.get(PaymentAccount, 5).bonus_percent, 20)

    def test_edit_threshold_saves_and_audits(self):
        self.accounts.start_edit(999, 999, 5, "thr")
        self.accounts.handle_edit_input(999, 999, "۶۰۰٬۰۰۰")
        self.db.expire_all()
        account = self.db.get(PaymentAccount, 5)
        self.assertEqual(account.bonus_threshold, 600_000)
        self.assertEqual(account.bonus_percent, 15)
        audits = self.db.query(BonusAuditLog).all()
        self.assertEqual(len(audits), 1)
        self.assertEqual(audits[0].admin_id, 999)
        self.assertIsNone(flow.get_step(self.db, 999, "admin"))

    def test_threshold_dash_removes_threshold(self):
        self.accounts.start_edit(999, 999, 5, "thr")
        self.accounts.handle_edit_input(999, 999, "-")
        self.db.expire_all()
        self.assertIsNone(self.db.get(PaymentAccount, 5).bonus_threshold)

    def test_threshold_zero_is_allowed(self):
        self.accounts.start_edit(999, 999, 5, "thr")
        self.accounts.handle_edit_input(999, 999, "0")
        self.db.expire_all()
        self.assertEqual(self.db.get(PaymentAccount, 5).bonus_threshold, 0)

    def test_invalid_threshold_reprompts_and_keeps_step(self):
        self.accounts.start_edit(999, 999, 5, "thr")
        self.accounts.handle_edit_input(999, 999, "abc")
        self.db.expire_all()
        self.assertEqual(self.db.get(PaymentAccount, 5).bonus_threshold, 500_000)
        self.assertEqual(flow.get_step(self.db, 999, "admin").step, "EDIT_THRESHOLD")

    def test_edit_percent_accepts_persian_digits(self):
        self.accounts.start_edit(999, 999, 5, "pct")
        self.accounts.handle_edit_input(999, 999, "۲۰")
        self.db.expire_all()
        self.assertEqual(self.db.get(PaymentAccount, 5).bonus_percent, 20)

    def test_percent_over_100_is_rejected(self):
        self.accounts.start_edit(999, 999, 5, "pct")
        self.accounts.handle_edit_input(999, 999, "101")
        self.db.expire_all()
        self.assertEqual(self.db.get(PaymentAccount, 5).bonus_percent, 15)
        self.assertEqual(flow.get_step(self.db, 999, "admin").step, "EDIT_PERCENT")

    def test_remove_bonus_clears_both_fields_and_audits(self):
        self.accounts.remove_bonus(999, 999, 5)
        self.db.expire_all()
        account = self.db.get(PaymentAccount, 5)
        self.assertIsNone(account.bonus_threshold)
        self.assertIsNone(account.bonus_percent)
        self.assertEqual(self.db.query(BonusAuditLog).count(), 1)

    def test_toggle_status_flips_enable(self):
        self.accounts.toggle_status(999, 999, 5)
        self.db.expire_all()
        self.assertFalse(self.db.get(PaymentAccount, 5).enable)

    def test_non_admin_cannot_start_edit(self):
        self.accounts.start_edit(777, 777, 5, "thr")
        self.assertEqual(self.last_text(), topup_messages.NOT_OWNER)
        self.assertIsNone(flow.get_step(self.db, 777, "admin"))

    def test_cancel_clears_edit_step(self):
        self.accounts.start_edit(999, 999, 5, "thr")
        self.accounts.cancel(999)
        self.assertIsNone(flow.get_step(self.db, 999, "admin"))

    def test_callback_routes_edit_tokens(self):
        self.accounts.handle_callback(user_id=999, chat_id=999, data="ta:thr:5")
        self.assertEqual(flow.get_step(self.db, 999, "admin").step, "EDIT_THRESHOLD")


if __name__ == "__main__":
    unittest.main()
