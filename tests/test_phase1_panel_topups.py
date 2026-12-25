"""Web-panel decisions on bot top-ups (journey review T-02, T-03)."""

import json
import unittest
from datetime import datetime
from unittest import mock

from sqlalchemy.orm import sessionmaker

from src.commerce import service as commerce_service
from src.commerce.exc import PaymentPaidStatusError
from src.commerce.models import Payment, PaymentAccount, Transaction
from src.commerce.schemas import PaymentMethod, PaymentModify, PaymentStatus
from src.topup import flow, resume, service
from src.users.models import User
from tests.admin_db import fixed_access
from tests.topup_db import make_engine


def _modify(status, total, account_id=None, verify=True):
    return PaymentModify(
        user_id=1,
        method=PaymentMethod.money_order,
        total=total,
        status=status,
        payment_account_id=account_id,
        verify=verify,
        paid_at=datetime(2026, 1, 1),
    )


class TestPanelTopups(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.addCleanup(self.engine.dispose)
        self.Session = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )
        self.db = self.Session()
        self.addCleanup(self.db.close)
        for i in (1, 2):  # same rule on two users: bot path vs panel path
            self.db.add(
                User(id=i, telegram_chat_id=100 + i, username=f"user_{i}", balance=0)
            )
        self.db.add(PaymentAccount(id=5, bonus_threshold=500_000, bonus_percent=10))
        self.db.add(PaymentAccount(id=6, bonus_threshold=0, bonus_percent=0))
        self.db.commit()
        patcher = mock.patch.object(commerce_service, "create_notification")
        self.notify = patcher.start()
        self.addCleanup(patcher.stop)

    def _submit(self, user_id=1, amount=200_000, account_id=5):
        chat = 100 + user_id
        flow.set_step(self.db, chat, "customer", "UPLOAD_RECEIPT", {})
        return service.submit_topup(
            self.db,
            chat_id=chat,
            user_id=user_id,
            account_id=account_id,
            submitted_amount=amount,
            receipt_file_id="f",
            receipt_fingerprint=f"h{user_id}",
        )

    def _panel(self, payment, status, total, **kw):
        return commerce_service.update_payment(
            self.db, payment, _modify(status, total, **kw)
        )

    def _balance(self, user_id=1):
        self.db.expire_all()  # raw UPDATEs do not touch rows already loaded
        return self.db.get(User, user_id).balance

    def _tx(self, user_id=1):
        self.db.expire_all()
        return sorted(
            (t.type.value, t.amount)
            for t in self.db.query(Transaction).filter_by(user_id=user_id)
        )

    def _messages(self):
        return [c.kwargs["notification"].message for c in self.notify.call_args_list]

    def test_same_amount_same_credit_from_bot_and_panel(self):
        bot = self._submit(user_id=1, amount=600_000)
        panel = self._submit(user_id=2, amount=600_000)
        service.approve_topup(self.db, payment_id=bot.id, admin_id=999)
        self._panel(panel, PaymentStatus.paid, 600_000)
        self.assertEqual(self._balance(2), self._balance(1))
        self.assertEqual(self._balance(2), 660_000)
        self.assertEqual(self._tx(2), self._tx(1))
        self.assertEqual(self.db.get(Payment, panel.id).bonus_amount, 60_000)

    def test_adjusted_amount_recomputes_bonus(self):
        p = self._submit(amount=200_000)  # below the threshold as submitted
        self._panel(p, PaymentStatus.paid, 520_000)
        self.assertEqual(self._balance(), 572_000)
        self.assertEqual(self.db.get(Payment, p.id).bonus_amount, 52_000)

    def test_account_changed_in_same_request_decides_the_bonus(self):
        p = self._submit(amount=600_000, account_id=5)
        self._panel(
            p, PaymentStatus.paid, 600_000, account_id=6
        )  # account 6 has no bonus
        row = self.db.get(Payment, p.id)
        self.assertEqual(row.payment_account_id, 6)
        self.assertEqual(row.bonus_amount, 0)
        self.assertEqual(self._balance(), 600_000)
        self.assertTrue(
            all(t.payment_account_id == 6 for t in self.db.query(Transaction))
        )

    def test_lost_claim_leaves_account_and_balance_untouched(self):
        p = self._submit(amount=600_000, account_id=5)
        with self.Session() as stale:
            stale_payment = stale.get(Payment, p.id)
            service.approve_topup(self.db, payment_id=p.id, admin_id=999)
            with self.assertRaises(PaymentPaidStatusError):
                commerce_service.update_payment(
                    stale, stale_payment, _modify(PaymentStatus.paid, 100, account_id=6)
                )
        row = self.db.get(Payment, p.id)
        self.assertEqual((row.payment_account_id, row.total), (5, 600_000))
        self.assertEqual(self._balance(), 660_000)

    def test_approval_sends_exactly_one_message_with_bonus(self):
        p = self._submit(amount=600_000)
        self._panel(p, PaymentStatus.paid, 600_000)
        sent = self._messages()
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0], service.approved_text(self.db.get(Payment, p.id)))
        self.assertIn("660,000", sent[0])

    def test_changed_amount_uses_adjusted_wording(self):
        p = self._submit(amount=600_000)
        self._panel(p, PaymentStatus.paid, 520_000)
        self.assertEqual(len(self._messages()), 1)
        self.assertIn("600,000", self._messages()[0])  # the submitted amount is named

    def test_cancel_sends_one_message_and_changes_no_balance(self):
        p = self._submit(amount=600_000)
        self._panel(p, PaymentStatus.canceled, 600_000)
        row = self.db.get(Payment, p.id)
        self.assertEqual(row.status, PaymentStatus.canceled)
        self.assertEqual(self._balance(), 0)
        self.assertEqual(self._tx(), [])
        self.assertEqual(self._messages(), [service.rejected_text(row)])

    def test_bot_decision_then_panel_credits_once(self):
        p = self._submit(amount=600_000)
        with self.Session() as stale:
            stale_payment = stale.get(Payment, p.id)
            service.approve_topup(self.db, payment_id=p.id, admin_id=999)
            with self.assertRaises(PaymentPaidStatusError):
                commerce_service.update_payment(
                    stale, stale_payment, _modify(PaymentStatus.paid, 600_000)
                )
        self.assertEqual(self._balance(), 660_000)
        self.assertEqual(len(self._tx()), 2)
        self.assertEqual(self._messages(), [])

    def test_panel_then_bot_credits_once(self):
        p = self._submit(amount=600_000)
        self._panel(p, PaymentStatus.paid, 600_000)
        with self.assertRaises(service.AlreadyProcessed):
            service.approve_topup(self.db, payment_id=p.id, admin_id=999)
        self.assertEqual(self._balance(), 660_000)
        self.assertEqual(len(self._tx()), 2)

    def test_zero_total_is_refused_and_payment_stays_pending(self):
        p = self._submit(amount=600_000)
        with self.assertRaises(commerce_service.PaymentDecisionError):
            self._panel(p, PaymentStatus.paid, 0)
        self.assertEqual(self.db.get(Payment, p.id).status, PaymentStatus.pending)
        self.assertEqual(self._balance(), 0)
        self.assertEqual(self._messages(), [])

    def test_panel_decision_leaves_reviewer_null(self):
        p = self._submit()
        self._panel(p, PaymentStatus.paid, 200_000)
        self.assertIsNone(self.db.get(Payment, p.id).reviewed_by_admin_id)

    def test_non_bot_payment_keeps_the_old_path(self):
        pay = Payment(
            user_id=1,
            payment_account_id=5,
            method=PaymentMethod.money_order,
            source="ADMIN",
            status=PaymentStatus.pending,
            total=0,
            paid_at=datetime(2026, 1, 1),
        )
        self.db.add(pay)
        self.db.commit()
        self._panel(pay, PaymentStatus.paid, 600_000)
        self.assertEqual(self._balance(), 600_000)  # no bonus, as before
        self.assertEqual(self._tx(), [("PAYMENT", 600_000)])
        self.assertEqual(len(self._messages()), 1)  # the transaction notification

    def test_failing_notification_does_not_undo_or_hide_the_credit(self):
        p = self._submit(amount=600_000)
        self.notify.side_effect = RuntimeError("telegram down")
        result = self._panel(p, PaymentStatus.paid, 600_000)
        self.assertEqual(result.status, PaymentStatus.paid)
        self.assertEqual(self._balance(), 660_000)

    def test_paid_payment_still_refuses_edits(self):
        p = self._submit()
        self._panel(p, PaymentStatus.paid, 200_000)
        with self.assertRaises(PaymentPaidStatusError):
            self._panel(p, PaymentStatus.canceled, 200_000)

    def _orphan(self):
        p = self._submit(amount=600_000, account_id=5)
        self.db.query(Payment).filter_by(id=p.id).update({"payment_account_id": None})
        self.db.commit()
        self.db.expire_all()
        return p

    def test_missing_account_is_refused_and_nothing_changes(self):
        p = self._orphan()
        with self.assertRaises(commerce_service.PaymentDecisionError):
            self._panel(p, PaymentStatus.paid, 600_000)
        self.assertEqual(self.db.get(Payment, p.id).status, PaymentStatus.pending)
        self.assertEqual((self._balance(), self._tx(), self._messages()), (0, [], []))

    def test_missing_account_with_account_in_request_is_credited(self):
        p = self._orphan()
        self._panel(p, PaymentStatus.paid, 600_000, account_id=5)
        self.assertEqual(self._balance(), 660_000)
        self.assertEqual(self.db.get(Payment, p.id).payment_account_id, 5)

    def test_payment_bot_answers_when_account_is_missing(self):
        from src.topup import messages
        from src.topup.admin import TopupAdmin
        from contextlib import contextmanager

        p = self._orphan()

        @contextmanager
        def session():
            yield self.db

        sent = mock.Mock()
        admin = TopupAdmin(session, fixed_access([999]), sent, sent)
        self.assertEqual(admin.approve(999, p.id), messages.NOT_FOUND)
        flow.set_step(self.db, 7, "admin", "ADJUST_AMOUNT", {"payment_id": p.id})
        admin.handle_adjust_input(7, "500000")
        self.assertEqual(sent.send_text.call_args[0][1], messages.NOT_FOUND)
        flow.set_step(
            self.db, 7, "admin", "PREVIEW", {"payment_id": p.id, "amount": 500_000}
        )
        self.assertEqual(admin.confirm_adjust(999, 7, p.id), messages.NOT_FOUND)
        with self.assertRaises(service.NotFound):
            service.preview_approval(self.db, payment_id=p.id, amount=500_000)
        self.assertEqual(self._balance(), 0)


if __name__ == "__main__":
    unittest.main()


class TestPanelTopupContinueButton(TestPanelTopups):
    """B-03: an approval offers the remembered plan back; nothing else does."""

    def _keyboard(self):
        raw = self.notify.call_args.kwargs["notification"].keyboard
        return None if raw is None else json.loads(raw)

    def test_approval_with_a_remembered_plan_carries_the_button(self):
        resume.remember(self.db, 101, service_id=3, account_id=7)
        p = self._submit(amount=600_000)
        self._panel(p, PaymentStatus.paid, 600_000)
        self.assertEqual(
            self._keyboard(),
            [[{"text": resume.CONTINUE_PURCHASE, "callback_data": "tu:buy:3:7"}]],
        )

    def test_approval_without_a_plan_has_no_button(self):
        p = self._submit(amount=600_000)
        self._panel(p, PaymentStatus.paid, 600_000)
        self.assertIsNone(self._keyboard())
        self.assertEqual(len(self._messages()), 1)

    def test_rejection_never_has_the_button(self):
        resume.remember(self.db, 101, service_id=3)
        p = self._submit(amount=600_000)
        self._panel(p, PaymentStatus.canceled, 600_000)
        self.assertIsNone(self._keyboard())

    def test_failed_lookup_still_sends_and_keeps_the_approval(self):
        p = self._submit(amount=600_000)
        with mock.patch.object(resume, "keyboard", side_effect=RuntimeError("db")):
            self._panel(p, PaymentStatus.paid, 600_000)
        self.assertIsNone(self._keyboard())
        self.assertEqual(len(self._messages()), 1)
        self.assertEqual(self._balance(), 660_000)
        self.db.execute(User.__table__.select())  # the session is still usable

    def test_customer_without_a_chat_id_gets_the_text_only(self):
        self.db.get(User, 1).telegram_chat_id = None
        self.db.commit()
        p = self._submit(amount=600_000)
        self._panel(p, PaymentStatus.paid, 600_000)
        self.assertIsNone(self._keyboard())
