import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.commerce.exc import MaxOpenOrderError, NoEnoughBalanceError
from src.commerce.schemas import (
    OrderStatus,
    PaymentCreate,
    PaymentMethod,
    PaymentStatus,
    PaymentWithOrderCreate,
)
from src.commerce.service import (
    calculate_payment_order_totals,
    create_payment,
    create_payment_with_order,
)


class TestCalculatePaymentOrderTotals(unittest.TestCase):
    def test_no_discounts(self):
        result = calculate_payment_order_totals(gross_total=200_000)
        self.assertEqual(result["gross_total"], 200_000)
        self.assertEqual(result["after_fixed"], 200_000)
        self.assertEqual(result["percent_discount_amount"], 0)
        self.assertEqual(result["total_discount_amount"], 0)
        self.assertEqual(result["final_payable"], 200_000)

    def test_fixed_order_discount_only(self):
        result = calculate_payment_order_totals(
            gross_total=200_000, service_discount=20_000, extra_discount=30_000
        )
        self.assertEqual(result["after_fixed"], 150_000)
        self.assertEqual(result["percent_discount_amount"], 0)
        self.assertEqual(result["total_discount_amount"], 50_000)
        self.assertEqual(result["final_payable"], 150_000)

    def test_percentage_payment_discount_only(self):
        result = calculate_payment_order_totals(
            gross_total=200_000, payment_discount_percent=15
        )
        self.assertEqual(result["after_fixed"], 200_000)
        self.assertEqual(result["percent_discount_amount"], 30_000)
        self.assertEqual(result["total_discount_amount"], 30_000)
        self.assertEqual(result["final_payable"], 170_000)

    def test_stacked_fixed_then_percentage(self):
        # 200,000 - 20,000 (service) - 30,000 (extra fixed) = 150,000
        # 10% of 150,000 = 15,000 -> final = 135,000, total_discount = 65,000
        result = calculate_payment_order_totals(
            gross_total=200_000,
            service_discount=20_000,
            extra_discount=30_000,
            payment_discount_percent=10,
        )
        self.assertEqual(result["after_fixed"], 150_000)
        self.assertEqual(result["percent_discount_amount"], 15_000)
        self.assertEqual(result["total_discount_amount"], 65_000)
        self.assertEqual(result["final_payable"], 135_000)

    def test_clamping_boundaries(self):
        # Excessive fixed discount caps final_payable at 0
        res_over = calculate_payment_order_totals(
            gross_total=100_000, extra_discount=250_000, payment_discount_percent=50
        )
        self.assertEqual(res_over["final_payable"], 0)
        self.assertEqual(res_over["total_discount_amount"], 100_000)

        # Negative and >100% inputs are safely clamped
        res_neg = calculate_payment_order_totals(
            gross_total=100_000, extra_discount=-5_000, payment_discount_percent=150
        )
        self.assertEqual(res_neg["final_payable"], 0)
        self.assertEqual(res_neg["percent_discount_amount"], 100_000)


@patch("src.commerce.service.record", MagicMock())  # the session is a mock
class TestCreatePaymentWithOrder(unittest.TestCase):
    def _make_db(self):
        db = MagicMock()
        id_counter = {"order": 100, "payment": 200}

        def fake_flush():
            for call in db.add.call_args_list:
                obj = call.args[0]
                if getattr(obj, "id", None) is None:
                    cls_name = obj.__class__.__name__
                    if cls_name == "Order":
                        id_counter["order"] += 1
                        obj.id = id_counter["order"]
                    elif cls_name == "Payment":
                        id_counter["payment"] += 1
                        obj.id = id_counter["payment"]

        db.flush.side_effect = fake_flush
        db.execute.return_value.rowcount = 1  # the balance update matched the user
        db.query.return_value.filter.return_value.scalar.return_value = (
            False  # not banned
        )
        return db

    @patch("src.commerce.service._send_notification")
    @patch("src.commerce.service._validate_order")
    def test_atomic_success_links_payment_and_order_with_discounts(
        self, mock_validate, mock_notify
    ):
        db = self._make_db()
        db_user = SimpleNamespace(id=7, balance=0, balance_readable="0")
        db_service = SimpleNamespace(
            id=3,
            name="Pro 50GB",
            price=200_000,
            discount=20_000,
            duration=30,
            data_limit=50 * 1024**3,
            ip_limit=2,
        )
        db_payment_account = SimpleNamespace(id=5)
        payload = PaymentWithOrderCreate(
            user_id=7,
            payment_account_id=5,
            service_id=3,
            extra_discount=30_000,
            discount_percent=10,
            method=PaymentMethod.money_order,
            status=PaymentStatus.paid,
            order_status=OrderStatus.paid,
            verify=True,
        )

        db_payment, db_order = create_payment_with_order(
            db=db,
            db_user=db_user,
            payload=payload,
            db_payment_account=db_payment_account,
            db_service=db_service,
        )

        mock_validate.assert_called_once()
        db.commit.assert_called_once()
        db.rollback.assert_not_called()
        self.assertEqual(db_order.total, 200_000)
        self.assertEqual(db_order.total_discount_amount, 65_000)
        self.assertEqual(db_payment.total, 135_000)
        self.assertEqual(db_payment.order_id, db_order.id)
        self.assertEqual(db_payment.payment_account_id, 5)
        # the deposit, and one message for the charge and the paid order
        self.assertEqual(mock_notify.call_count, 2)

    @patch("src.commerce.service._send_notification")
    @patch(
        "src.commerce.service._validate_order",
        side_effect=MaxOpenOrderError(1),
    )
    def test_atomic_rollback_on_order_validation_failure(
        self, mock_validate, mock_notify
    ):
        db = self._make_db()
        db_user = SimpleNamespace(id=7, balance=10_000, balance_readable="10,000")
        payload = PaymentWithOrderCreate(
            user_id=7,
            total=100_000,
            status=PaymentStatus.paid,
            order_status=OrderStatus.open,
        )

        with self.assertRaises(MaxOpenOrderError):
            create_payment_with_order(db=db, db_user=db_user, payload=payload)

        db.commit.assert_not_called()
        db.rollback.assert_called_once()
        mock_notify.assert_not_called()

    @patch("src.commerce.service._send_notification")
    def test_pending_payment_paid_order_insufficient_balance_rolls_back(
        self, mock_notify
    ):
        db = self._make_db()
        db_user = SimpleNamespace(id=7, balance=0, balance_readable="0")
        payload = PaymentWithOrderCreate(
            user_id=7,
            service_id=3,
            status=PaymentStatus.pending,
            order_status=OrderStatus.paid,
            is_debt=False,
        )
        db_service = SimpleNamespace(
            id=3,
            name="Pro",
            price=100_000,
            discount=0,
            duration=30,
            data_limit=0,
            ip_limit=1,
        )

        with self.assertRaises(NoEnoughBalanceError):
            create_payment_with_order(
                db=db, db_user=db_user, payload=payload, db_service=db_service
            )

        db.commit.assert_not_called()
        db.rollback.assert_called_once()
        mock_notify.assert_not_called()


@patch("src.commerce.service.record", MagicMock())  # the session is a mock
class TestCreatePaymentNullAccountGuard(unittest.TestCase):
    def test_create_payment_without_payment_account_does_not_crash(self):
        db = MagicMock()
        db_user = SimpleNamespace(id=7, balance=0)
        payment = PaymentCreate(
            user_id=7,
            total=50_000,
            method=PaymentMethod.online,
            status=PaymentStatus.pending,
        )

        db_payment = create_payment(
            db=db,
            db_user=db_user,
            payment=payment,
            db_order=None,
            db_payment_account=None,
        )

        self.assertIsNone(db_payment.payment_account_id)
        self.assertEqual(db_payment.total, 50_000)
        db.commit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
