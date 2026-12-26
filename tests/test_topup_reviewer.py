"""Who may decide on a top-up in the bot, and whose name stays on it."""

import contextlib
import unittest
from datetime import datetime
from unittest import mock

from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from src.commerce import service as commerce_service
from src.commerce.models import Payment, PaymentAccount, Transaction
from src.commerce.reports import get_statement
from src.commerce.schemas import (
    PaymentMethod,
    PaymentModify,
    PaymentResponse,
    PaymentStatus,
)
from src.topup import accounts, flow, messages, service
from src.topup import admin as topup_admin
from src.topup.audit import BonusAuditLog
from src.users.models import User
from tests.admin_db import fixed_access
from tests.test_topup_handlers import FakeMessenger
from tests.topup_db import make_engine

OWNER, HELPER = 999, 888


class ReviewerCase(unittest.TestCase):
    def setUp(self):
        engine = make_engine()
        self.addCleanup(engine.dispose)
        self.db = sessionmaker(bind=engine)()
        self.addCleanup(self.db.close)
        self.db.add_all(
            [
                User(id=1, telegram_chat_id=111, username="user_one", balance=0),
                PaymentAccount(
                    id=5,
                    bank_name="Bank",
                    bonus_threshold=500_000,
                    bonus_percent=10,
                    enable=True,
                ),
            ]
        )
        self.db.commit()
        self.admins, self.owners = [OWNER, HELPER], [OWNER]
        self.access = fixed_access(
            self.admins, self.owners, {OWNER: "boss", HELPER: "sara"}
        )
        self.customer, self.msg = FakeMessenger(), FakeMessenger()
        self.msg.edit_text = lambda *args: None
        scope = lambda: contextlib.nullcontext(self.db)  # noqa: E731
        self.admin = topup_admin.TopupAdmin(scope, self.access, self.customer, self.msg)
        self.accounts = accounts.AccountAdmin(scope, self.access, self.msg)

    def submit(self, amount=600_000):
        flow.set_step(self.db, 111, "customer", "UPLOAD_RECEIPT", {})
        return service.submit_topup(
            self.db,
            chat_id=111,
            user_id=1,
            account_id=5,
            submitted_amount=amount,
            receipt_file_id="f",
            receipt_fingerprint="h",
        )

    def tap(self, action, payment, user_id=HELPER):
        return self.admin.handle_callback(
            user_id=user_id, chat_id=user_id, data=f"tu:{action}:{payment.id}"
        )

    def reviewer(self, payment):
        self.db.expire_all()
        row = self.db.get(Payment, payment.id)
        return row.status, row.reviewed_by, row.reviewed_by_admin_id

    def created_by(self):
        return {row.created_by for row in self.db.query(Transaction)}


class BotDecisionTest(ReviewerCase):
    def test_approve(self):
        payment = self.submit()
        self.tap("a", payment)
        self.assertEqual(self.reviewer(payment), (PaymentStatus.paid, "sara", HELPER))
        self.assertEqual(self.created_by(), {"sara"})
        self.assertEqual(self.db.query(Transaction).count(), 2)  # with the bonus

    def test_adjust(self):
        payment = self.submit()
        self.tap("adj", payment)
        self.admin.handle_adjust_input(HELPER, "520000", HELPER)
        self.tap("ok", payment)
        self.assertEqual(self.reviewer(payment), (PaymentStatus.paid, "sara", HELPER))
        self.assertEqual(self.created_by(), {"sara"})

    def test_reject(self):
        payment = self.submit()
        self.tap("rn", payment)
        self.assertEqual(
            self.reviewer(payment), (PaymentStatus.canceled, "sara", HELPER)
        )

    def test_a_customers_cancel_has_no_reviewer(self):
        payment = self.submit()
        service.cancel_topup(self.db, payment_id=payment.id, user_id=1)
        self.assertEqual(self.reviewer(payment), (PaymentStatus.canceled, None, None))

    def test_an_old_approval_still_shows_the_telegram_id(self):
        payment = self.submit()
        service.approve_topup(self.db, payment_id=payment.id, admin_id=HELPER)
        rows = get_statement(self.db, self.db.get(User, 1))["rows"]
        self.assertEqual({r["created_by"] for r in rows}, {f"Telegram {HELPER}"})

    def test_an_admin_removed_before_the_typed_answer_changes_nothing(self):
        for action, answer in (
            ("adj", lambda: self.admin.handle_adjust_input(HELPER, "520000", HELPER)),
            ("rw", lambda: self.admin.handle_reject_input(HELPER, HELPER, "blurry")),
        ):
            with self.subTest(action):
                payment = self.submit()
                self.tap(action, payment)
                self.admins.remove(HELPER)
                answer()
                self.assertEqual(self.msg.sent[-1][1], messages.NOT_ADMIN)
                self.assertEqual(
                    self.reviewer(payment), (PaymentStatus.pending, None, None)
                )
                self.assertNotEqual(
                    flow.get_step(self.db, HELPER, "admin").step, "PREVIEW"
                )
                self.admins.append(HELPER)
                service.cancel_topup(self.db, payment_id=payment.id, user_id=1)

    def test_an_admin_removed_before_the_last_tap_changes_nothing(self):
        payment = self.submit()
        self.tap("adj", payment)
        self.admin.handle_adjust_input(HELPER, "520000", HELPER)
        self.admins.remove(HELPER)
        self.assertEqual(self.tap("ok", payment), messages.NOT_ADMIN)
        self.assertEqual(self.reviewer(payment)[0], PaymentStatus.pending)

    def test_one_admin_without_the_bot_does_not_stop_the_card(self):
        payment = self.submit()
        send = self.msg.send_text

        def blocked_by(*blocked):
            def send_text(chat_id, *args):
                if chat_id in blocked:
                    raise RuntimeError("blocked")
                send(chat_id, *args)

            return send_text

        self.msg.send_text = blocked_by(OWNER)
        self.admin.post_card(payment.id)
        self.assertEqual([m[0] for m in self.msg.sent], [HELPER])
        self.msg.send_text = blocked_by(OWNER, HELPER)
        with self.assertRaises(RuntimeError):
            self.admin.post_card(payment.id)

    def test_a_card_for_nobody_is_a_failure(self):
        payment = self.submit()
        self.admins.clear()
        with self.assertRaises(RuntimeError):
            self.admin.post_card(payment.id)


class PanelDecisionTest(ReviewerCase):
    def decide(self, payment, status):
        modify = PaymentModify(
            user_id=1,
            method=PaymentMethod.money_order,
            total=600_000,
            status=status,
            payment_account_id=5,
            paid_at=datetime(2026, 1, 1),
        )
        with mock.patch.object(commerce_service, "create_notification"):
            commerce_service.update_payment(self.db, payment, modify, admin="sara")

    def test_approve_and_reject(self):
        for status in (PaymentStatus.paid, PaymentStatus.canceled):
            with self.subTest(status):
                payment = self.submit()
                self.decide(payment, status)
                self.assertEqual(self.reviewer(payment), (status, "sara", None))

    def test_the_panel_is_told_the_reviewer(self):
        self.assertIn("reviewed_by", PaymentResponse.__fields__)
        self.assertIn("reversed", PaymentResponse.__fields__)

    def reverse(self, payment):
        with mock.patch.object(commerce_service, "create_notification"):
            commerce_service.reverse_payment(
                self.db, payment, admin="boss", reason="fake"
            )

    def test_a_reversed_payment_is_not_a_rejected_one(self):
        rejected = self.submit()
        service.reject_topup(
            self.db, payment_id=rejected.id, admin_id=HELPER, reason="blurry"
        )
        approved = self.submit()
        self.tap("a", approved)
        undone = self.submit()
        self.tap("a", undone)
        self.reverse(undone)

        # the reports count by who approved it
        self.assertEqual(
            self.reviewer(undone), (PaymentStatus.canceled, "sara", HELPER)
        )
        rows, _ = commerce_service.get_payments(self.db)
        self.assertEqual(
            {row.id: row.reversed for row in rows},
            {rejected.id: False, approved.id: False, undone.id: True},
        )

    def test_the_list_does_not_query_once_per_payment(self):
        for _ in range(3):
            payment = self.submit()
            self.tap("a", payment)
            self.reverse(payment)
        self.db.expunge_all()
        statements = []
        event.listen(
            self.db.get_bind(),
            "before_cursor_execute",
            lambda conn, cursor, statement, *args: statements.append(statement),
        )
        rows, _ = commerce_service.get_payments(self.db)
        self.assertEqual([row.reversed for row in rows], [True] * 3)
        self.assertEqual(len(statements), 3)  # count, payments, their transactions


class AccountScreensTest(ReviewerCase):
    def account(self):
        self.db.expire_all()
        row = self.db.get(PaymentAccount, 5)
        return row.enable, row.bonus_threshold, row.bonus_percent

    def press(self, user_id, data):
        self.accounts.handle_callback(user_id=user_id, chat_id=user_id, data=data)

    def tokens(self):
        return [b.token for row in self.msg.sent[-1][2] for b in row]

    def test_an_admin_sees_the_account_without_edit_buttons(self):
        self.press(HELPER, "ta:acc:5")
        self.assertEqual(self.tokens(), ["ta:accts"])
        self.press(OWNER, "ta:acc:5")
        self.assertIn("ta:thr:5", self.tokens())

    def test_an_admin_cannot_edit_with_a_forged_button(self):
        before = self.account()
        for action in ("thr", "pct", "del", "st"):
            with self.subTest(action):
                self.press(HELPER, f"ta:{action}:5")
                self.assertEqual(self.msg.sent[-1][1], messages.NOT_OWNER)
                self.assertIsNone(flow.get_step(self.db, HELPER, "admin"))
        self.assertEqual(self.account(), before)
        self.assertEqual(self.access.record.recorded, [])

    def test_an_owner_removed_or_demoted_before_the_answer_changes_nothing(self):
        before = self.account()
        for people in ([self.admins, self.owners], [self.owners]):
            with self.subTest(len(people)):
                self.press(OWNER, "ta:pct:5")
                for group in people:
                    group.remove(OWNER)
                self.accounts.handle_edit_input(OWNER, OWNER, "50")
                self.assertEqual(self.msg.sent[-1][1], messages.NOT_OWNER)
                self.assertIsNone(flow.get_step(self.db, OWNER, "admin"))
                self.assertEqual(self.account(), before)
                for group in people:
                    group.append(OWNER)

    def test_a_switch_is_recorded(self):
        self.press(OWNER, "ta:st:5")
        self.assertFalse(self.account()[0])
        self.assertEqual(
            self.access.record.recorded,
            [
                (
                    OWNER,
                    "payment_account_edited",
                    {"payment_account_id": 5, "enable": {"old": True, "new": False}},
                )
            ],
        )

    def test_the_bonus_record_names_the_owner(self):
        self.press(OWNER, "ta:pct:5")
        self.accounts.handle_edit_input(OWNER, OWNER, "50")
        self.press(OWNER, "ta:del:5")
        rows = self.db.query(BonusAuditLog).all()
        self.assertEqual(
            [(r.admin_id, r.admin_username) for r in rows], [(OWNER, "boss")] * 2
        )


if __name__ == "__main__":
    unittest.main()
