# tests/test_topup_service.py
import unittest

from sqlalchemy.orm import sessionmaker

from src.commerce.models import Payment, PaymentAccount, Transaction
from src.commerce.schemas import PaymentStatus, TransactionType
from src.topup import flow, service
from src.users.models import User
from tests.topup_db import make_engine


class TestTopupService(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(User(id=1, telegram_chat_id=111, username="user_one", balance=0))
        self.db.add(
            PaymentAccount(
                id=5, user_id=None, bonus_threshold=500_000, bonus_percent=15
            )
        )
        self.db.commit()

    def _submit(self, amount=600_000, chat_id=111):
        flow.set_step(
            self.db,
            chat_id,
            "customer",
            "UPLOAD_RECEIPT",
            {"account_id": 5, "amount": amount},
        )
        return service.submit_topup(
            self.db,
            chat_id=chat_id,
            user_id=1,
            account_id=5,
            submitted_amount=amount,
            receipt_file_id="f1",
            receipt_fingerprint="h1",
        )

    def test_approve_as_submitted_credits_amount_plus_bonus(self):
        p = self._submit(600_000)
        service.approve_topup(self.db, payment_id=p.id, admin_id=999)
        self.assertEqual(self.db.get(User, 1).balance, 690_000)
        self.assertEqual(self.db.get(Payment, p.id).status, PaymentStatus.paid)
        types = sorted(t.type.value for t in self.db.query(Transaction).all())
        self.assertEqual(types, ["BONUS", "PAYMENT"])

    def test_adjust_recomputes_bonus_on_final_amount(self):
        p = self._submit(450_000)  # below threshold as submitted
        service.adjust_and_approve(
            self.db, payment_id=p.id, admin_id=999, new_amount=520_000
        )
        self.assertEqual(self.db.get(User, 1).balance, 598_000)
        self.assertEqual(self.db.get(Payment, p.id).bonus_amount, 78_000)

    def test_adjust_down_across_threshold_removes_bonus(self):
        p = self._submit(520_000)
        service.adjust_and_approve(
            self.db, payment_id=p.id, admin_id=999, new_amount=500_000
        )
        self.assertEqual(self.db.get(User, 1).balance, 500_000)
        self.assertEqual(self.db.get(Payment, p.id).bonus_amount, 0)

    def test_double_approve_credits_once(self):
        p = self._submit(600_000)
        service.approve_topup(self.db, payment_id=p.id, admin_id=999)
        with self.assertRaises(service.AlreadyProcessed) as ctx:
            service.approve_topup(self.db, payment_id=p.id, admin_id=998)
        self.assertEqual(ctx.exception.status, "PAID")
        self.assertEqual(self.db.get(User, 1).balance, 690_000)

    def test_reject_after_approve_is_refused(self):
        p = self._submit(600_000)
        service.approve_topup(self.db, payment_id=p.id, admin_id=999)
        with self.assertRaises(service.AlreadyProcessed):
            service.reject_topup(self.db, payment_id=p.id, admin_id=999, reason="late")
        self.assertEqual(self.db.get(Payment, p.id).status, PaymentStatus.paid)

    def test_approve_after_reject_is_refused_and_credits_nothing(self):
        p = self._submit(600_000)
        service.reject_topup(self.db, payment_id=p.id, admin_id=999, reason="blurry")
        with self.assertRaises(service.AlreadyProcessed) as ctx:
            service.approve_topup(self.db, payment_id=p.id, admin_id=999)
        self.assertEqual(ctx.exception.status, "CANCELED")
        self.assertEqual(self.db.get(User, 1).balance, 0)

    def test_adjust_to_zero_or_negative_is_invalid(self):
        p = self._submit(600_000)
        for bad in (0, -1):
            with self.assertRaises(service.InvalidAmount):
                service.adjust_and_approve(
                    self.db, payment_id=p.id, admin_id=999, new_amount=bad
                )
        self.assertEqual(self.db.get(Payment, p.id).status, PaymentStatus.pending)

    def test_duplicate_submit_from_same_step_is_stale(self):
        self._submit(600_000)
        # Second submit arrives after the step was consumed.
        with self.assertRaises(service.StaleStep):
            service.submit_topup(
                self.db,
                chat_id=111,
                user_id=1,
                account_id=5,
                submitted_amount=600_000,
                receipt_file_id="f2",
                receipt_fingerprint="h2",
            )

    def test_second_open_topup_for_same_user_is_refused(self):
        self._submit(600_000)
        flow.set_step(
            self.db,
            111,
            "customer",
            "UPLOAD_RECEIPT",
            {"account_id": 5, "amount": 700_000},
        )
        with self.assertRaises(service.OpenTopupExists):
            service.submit_topup(
                self.db,
                chat_id=111,
                user_id=1,
                account_id=5,
                submitted_amount=700_000,
                receipt_file_id="f3",
                receipt_fingerprint="h3",
            )
        # The draft survives the failed submit, so the customer can retry later.
        self.assertIsNotNone(flow.get_step(self.db, 111, "customer"))

    def test_preview_is_read_only(self):
        p = self._submit(600_000)
        preview = service.preview_approval(self.db, payment_id=p.id, amount=520_000)
        self.assertEqual(
            preview, {"amount": 520_000, "bonus": 78_000, "credited": 598_000}
        )
        self.assertEqual(self.db.get(Payment, p.id).status, PaymentStatus.pending)
        self.assertEqual(self.db.get(User, 1).balance, 0)


if __name__ == "__main__":
    unittest.main()
