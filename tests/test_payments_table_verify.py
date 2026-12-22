import datetime
import unittest
from unittest.mock import MagicMock

from src.commerce.models import Payment
from src.commerce.schemas import PaymentResponse, PaymentStatus, PaymentVerifyUpdate
from src.commerce.service import get_payments, set_payment_verify


class TestSetPaymentVerify(unittest.TestCase):
    def test_verify_toggle_works_on_paid_payment_without_ledger_change(self):
        db = MagicMock()
        db_payment = Payment(
            id=42,
            status=PaymentStatus.paid,
            verify=False,
            total=150_000,
        )

        updated = set_payment_verify(
            db=db, db_payment=db_payment, verify=True, admin="boss"
        )

        self.assertTrue(updated.verify)
        self.assertEqual(updated.status, PaymentStatus.paid)
        self.assertEqual(updated.total, 150_000)
        db.commit.assert_called_once()
        db.refresh.assert_called_with(db_payment)
        db.add.assert_not_called()

    def test_unverify_toggle_works_on_pending_payment(self):
        db = MagicMock()
        db_payment = Payment(id=43, status=PaymentStatus.pending, verify=True)

        updated = set_payment_verify(
            db=db, db_payment=db_payment, verify=False, admin="boss"
        )

        self.assertFalse(updated.verify)
        db.commit.assert_called_once()


class TestGetPaymentsFilters(unittest.TestCase):
    def _mock_query_db(self):
        db = MagicMock()
        query = MagicMock()
        query.filter.return_value = query
        query.order_by.return_value = query
        query.count.return_value = 0
        query.all.return_value = []
        db.query.return_value = query
        return db, query

    def test_applies_verify_false_payment_account_and_date_range_filters(self):
        db, query = self._mock_query_db()
        start = datetime.datetime(2026, 5, 1, 0, 0, 0)
        end = datetime.datetime(2026, 5, 31, 23, 59, 59)

        get_payments(
            db=db,
            verify=False,
            payment_account_id=9,
            start_date=start,
            end_date=end,
        )

        # 4 distinct filter calls: payment_account_id, verify, start_date, end_date
        self.assertEqual(query.filter.call_count, 4)

    def test_skips_optional_filters_when_unset(self):
        db, query = self._mock_query_db()

        get_payments(db=db)

        query.filter.assert_not_called()


class TestPaymentSchemas(unittest.TestCase):
    def test_payment_verify_update_schema(self):
        self.assertTrue(PaymentVerifyUpdate(verify=True).verify)
        self.assertFalse(PaymentVerifyUpdate(verify=False).verify)

    def test_payment_response_declares_payment_account_field(self):
        self.assertIn("payment_account", PaymentResponse.__fields__)


if __name__ == "__main__":
    unittest.main()
