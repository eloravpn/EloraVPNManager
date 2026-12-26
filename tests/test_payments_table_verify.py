import datetime
import unittest
from unittest.mock import MagicMock, patch

from sqlalchemy.orm import Session

from src.commerce import router
from src.commerce.models import Payment
from src.commerce.schemas import (
    OrderPay,
    PaymentModify,
    PaymentResponse,
    PaymentStatus,
    PaymentVerifyUpdate,
    PaymentWithOrderCreate,
)
from src.commerce.service import get_payments, set_payment_verify
from src.users.models import User
from tests.topup_db import make_engine


@patch("src.commerce.service.record", MagicMock())  # the session is a mock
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


class TestPaidAtIsStoredAsUtc(unittest.TestCase):
    def test_a_zoned_time_from_the_panel_becomes_naive_utc(self):
        # an aware value would be shifted by the time zone of the database session
        utc = datetime.datetime(2026, 5, 1, 20, 30)
        for schema, extra in (
            (PaymentModify, {"total": 1}),
            (OrderPay, {"price": 1}),
            (PaymentWithOrderCreate, {"user_id": 1}),
        ):
            for sent in ("2026-05-02T00:00:00+03:30", "2026-05-01T20:30:00"):
                with self.subTest(schema=schema.__name__, sent=sent):
                    self.assertEqual(schema(paid_at=sent, **extra).paid_at, utc)

    def test_the_date_filter_of_the_list_uses_the_same_time(self):
        start = datetime.datetime.fromisoformat("2026-05-02T00:00:00+03:30")
        with patch.object(
            router.commerce_service, "get_payments", return_value=([], 0)
        ) as get:
            router.get_payments(
                offset=0,
                limit=10,
                start_date=start,
                end_date=start,
                db=None,
                admin=None,
            )
        utc = datetime.datetime(2026, 5, 1, 20, 30)
        self.assertEqual(get.call_args.kwargs["start_date"], utc)
        self.assertEqual(get.call_args.kwargs["end_date"], utc)


class TestSubmittedAmount(unittest.TestCase):
    def test_it_can_be_read_but_not_written(self):
        self.assertIn("submitted_amount", PaymentResponse.__fields__)
        self.assertNotIn("submitted_amount", PaymentModify.__fields__)


class TestGetPaymentsFilters(unittest.TestCase):
    def _mock_query_db(self):
        db = MagicMock()
        query = MagicMock()
        query.options.return_value = query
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


class TestVerifiedFilter(unittest.TestCase):
    def test_a_topup_nobody_confirmed_is_unverified(self):
        db = Session(make_engine())
        self.addCleanup(db.close)
        db.add(User(id=1, username="buyer"))
        pending, paid, canceled = (
            PaymentStatus.pending,
            PaymentStatus.paid,
            PaymentStatus.canceled,
        )
        for id_, status, verify, name in (
            (1, pending, True, None),
            (2, canceled, True, None),
            (3, paid, True, None),
            (4, pending, True, "boss"),
            (5, paid, False, None),
        ):
            db.add(
                Payment(
                    id=id_, user_id=1, status=status, verify=verify, verified_by=name
                )
            )
        db.commit()

        def ids(verify):
            return sorted(p.id for p in get_payments(db=db, verify=verify)[0])

        self.assertEqual(ids(True), [3, 4])
        self.assertEqual(ids(False), [1, 2, 5])


class TestPaymentSchemas(unittest.TestCase):
    def test_payment_verify_update_schema(self):
        self.assertTrue(PaymentVerifyUpdate(verify=True).verify)
        self.assertFalse(PaymentVerifyUpdate(verify=False).verify)

    def test_payment_response_declares_payment_account_field(self):
        self.assertIn("payment_account", PaymentResponse.__fields__)


if __name__ == "__main__":
    unittest.main()
