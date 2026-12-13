"""Balance and payment writes when another session changes the same rows.

SQLite ignores row locks, so these cover the re-read and the single commit;
the lock itself needs PostgreSQL.
"""

import unittest
from datetime import datetime
from unittest import mock

from sqlalchemy.orm import sessionmaker

from tests.referral_db import make_engine
from src.commerce import service as commerce_service
from src.commerce.exc import NoEnoughBalanceError, OrderStatusConflictError
from src.commerce.models import Order, Payment, PaymentAccount, Service, Transaction
from src.commerce.schemas import (
    OrderCreate,
    OrderStatus,
    PaymentCreate,
    PaymentMethod,
    PaymentModify,
    PaymentStatus,
    PaymentWithOrderCreate,
    TransactionType,
)
from src.users.models import User


class _MoneyCase(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine(
            extra_tables=[Payment.__table__, PaymentAccount.__table__]
        )
        self.addCleanup(self.engine.dispose)
        # same session flags as src.database.SessionLocal
        self.Session = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )
        self.db = self.Session()
        self.addCleanup(self.db.close)
        self.db.add(User(id=1, username="buyer", first_name="Ali", balance=100000))
        self.db.add(
            Service(
                id=1,
                name="plan",
                duration=30,
                data_limit=0,
                ip_limit=1,
                price=100000,
                discount=0,
            )
        )
        self.db.commit()
        self.user = self.db.get(User, 1)

    def _set_balance_elsewhere(self, value):
        with self.Session() as other:
            other.query(User).filter(User.id == 1).update({"balance": value})
            other.commit()

    def _count(self, model, **where):
        with self.Session() as db:
            return db.query(model).filter_by(**where).count()

    def _balance(self):
        with self.Session() as db:
            return db.get(User, 1).balance

    def _buy(self):
        return commerce_service.create_order(
            db=self.db,
            db_user=self.user,
            db_service=self.db.get(Service, 1),
            order=OrderCreate(user_id=1, status=OrderStatus.paid),
        )


class TestOrderDebit(_MoneyCase):
    def test_balance_spent_elsewhere_is_not_spent_again(self):
        self._set_balance_elsewhere(0)

        with self.assertRaises(NoEnoughBalanceError):
            self._buy()

        self.assertEqual(self._balance(), 0)
        self.assertEqual(self._count(Order), 0)

    def test_order_paid_elsewhere_is_not_debited_twice(self):
        self.db.add(
            Order(
                id=1,
                user_id=1,
                status=OrderStatus.open,
                total=40000,
                total_discount_amount=0,
                duration=30,
                data_limit=0,
                ip_limit=1,
            )
        )
        self.db.commit()
        with self.Session() as stale:
            stale_order = stale.get(Order, 1)
            commerce_service.update_order_status(
                self.db, self.db.get(Order, 1), OrderStatus.paid
            )

            with self.assertRaises(OrderStatusConflictError):
                commerce_service.update_order_status(
                    stale, stale_order, OrderStatus.paid
                )

        self.assertEqual(self._balance(), 60000)
        self.assertEqual(self._count(Transaction), 1)

    def test_failed_debit_leaves_no_paid_order(self):
        with mock.patch.object(
            commerce_service, "create_transaction", side_effect=RuntimeError
        ):
            with self.assertRaises(RuntimeError):
                self._buy()
        self.db.close()

        self.assertEqual(self._count(Order), 0)


class TestBalanceWrites(_MoneyCase):
    def test_payment_with_order_keeps_a_concurrent_credit(self):
        self._set_balance_elsewhere(150000)

        commerce_service.create_payment_with_order(
            db=self.db,
            db_user=self.user,
            db_service=self.db.get(Service, 1),
            payload=PaymentWithOrderCreate(
                user_id=1,
                service_id=1,
                method=PaymentMethod.money_order,
                status=PaymentStatus.paid,
                order_status=OrderStatus.paid,
            ),
        )

        self.assertEqual(self._balance(), 150000)  # +100000 paid, -100000 order

    def test_balance_spent_elsewhere_blocks_payment_with_order(self):
        self._set_balance_elsewhere(0)

        with self.assertRaises(NoEnoughBalanceError):
            commerce_service.create_payment_with_order(
                db=self.db,
                db_user=self.user,
                db_service=self.db.get(Service, 1),
                payload=PaymentWithOrderCreate(
                    user_id=1,
                    service_id=1,
                    method=PaymentMethod.money_order,
                    status=PaymentStatus.pending,
                    order_status=OrderStatus.paid,
                ),
            )

        self.assertEqual(self._balance(), 0)
        self.assertEqual(self._count(Order), 0)

    def _transaction(self):
        self.db.add(
            Transaction(id=1, user_id=1, amount=30000, type=TransactionType.bonus)
        )
        self.db.commit()
        return self.db.get(Transaction, 1)

    def test_removing_a_transaction_keeps_a_concurrent_credit(self):
        transaction = self._transaction()
        self._set_balance_elsewhere(150000)

        commerce_service.remove_transaction(self.db, self.user, transaction)

        self.assertEqual(self._balance(), 120000)

    def test_removing_a_transaction_twice_subtracts_once(self):
        transaction = self._transaction()
        with self.Session() as stale:
            stale_transaction = stale.get(Transaction, 1)
            stale_user = stale.get(User, 1)
            commerce_service.remove_transaction(self.db, self.user, transaction)
            commerce_service.remove_transaction(stale, stale_user, stale_transaction)

        self.assertEqual(self._balance(), 70000)


class TestPaymentCredit(_MoneyCase):
    def _failing_credit(self):
        return mock.patch.object(
            commerce_service, "create_transaction", side_effect=RuntimeError
        )

    def _payment(self, status):
        return PaymentCreate(
            user_id=1,
            method=PaymentMethod.money_order,
            total=50000,
            status=status,
            paid_at=datetime(2026, 1, 1),
        )

    def test_failed_credit_leaves_no_paid_payment(self):
        from src.commerce.exc import PaymentProcessingError

        with self._failing_credit():
            with self.assertRaises(PaymentProcessingError):
                commerce_service.create_payment(
                    self.db, self.user, self._payment(PaymentStatus.paid)
                )

        self.assertEqual(self._count(Payment), 0)
        self.assertEqual(self._balance(), 100000)

    def test_payment_approved_elsewhere_is_not_credited_twice(self):
        from src.commerce.exc import PaymentPaidStatusError

        payment = commerce_service.create_payment(
            self.db, self.user, self._payment(PaymentStatus.pending)
        )
        modify = PaymentModify(
            user_id=1,
            method=PaymentMethod.money_order,
            total=50000,
            status=PaymentStatus.paid,
            paid_at=datetime(2026, 1, 1),
        )
        with self.Session() as stale:
            stale_payment = stale.get(Payment, payment.id)
            commerce_service.update_payment(self.db, payment, modify)

            with self.assertRaises(PaymentPaidStatusError):
                commerce_service.update_payment(stale, stale_payment, modify)

        self.assertEqual(self._balance(), 150000)
        # None, not 0: PostgreSQL rejects an account id that does not exist
        self.assertEqual(self._count(Payment, payment_account_id=None), 1)

    def test_cancelling_a_payment_approved_elsewhere_is_refused(self):
        from src.commerce.exc import PaymentPaidStatusError

        payment = commerce_service.create_payment(
            self.db, self.user, self._payment(PaymentStatus.pending)
        )
        approve, cancel = (
            PaymentModify(
                user_id=1,
                method=PaymentMethod.money_order,
                total=50000,
                status=status,
                paid_at=datetime(2026, 1, 1),
            )
            for status in (PaymentStatus.paid, PaymentStatus.canceled)
        )
        with self.Session() as stale:
            stale_payment = stale.get(Payment, payment.id)
            commerce_service.update_payment(self.db, payment, approve)

            with self.assertRaises(PaymentPaidStatusError):
                commerce_service.update_payment(stale, stale_payment, cancel)

        self.assertEqual(self._count(Payment, status=PaymentStatus.paid), 1)

    def test_error_after_the_credit_is_committed_is_not_reported(self):
        # the money moved, so "it failed" would get the payment entered twice
        with mock.patch.object(self.db, "refresh", side_effect=RuntimeError):
            commerce_service.create_payment(
                self.db, self.user, self._payment(PaymentStatus.paid)
            )

        self.assertEqual(self._balance(), 150000)

    def test_failed_notification_does_not_fail_a_paid_order(self):
        def failed_commit(db, **_):
            db.add(User(id=1, username="duplicate"))
            db.commit()  # leaves the session waiting for a rollback

        with mock.patch.object(
            commerce_service, "create_notification", side_effect=failed_commit
        ):
            commerce_service.create_order(
                db=self.db,
                db_user=self.user,
                db_service=self.db.get(Service, 1),
                order=OrderCreate(user_id=1, status=OrderStatus.paid),
            )

        self.assertEqual(self._balance(), 0)

    def test_edit_without_an_account_keeps_the_one_it_has(self):
        # a bot top-up without its account cannot be approved
        self.db.add(PaymentAccount(id=1))
        self.db.commit()
        payment = commerce_service.create_payment(
            self.db,
            self.user,
            self._payment(PaymentStatus.pending),
            db_payment_account=self.db.get(PaymentAccount, 1),
        )

        commerce_service.update_payment(
            self.db,
            payment,
            PaymentModify(
                user_id=1,
                method=PaymentMethod.money_order,
                total=60000,
                status=PaymentStatus.pending,
                paid_at=datetime(2026, 1, 1),
            ),
        )

        self.assertEqual(self._count(Payment, payment_account_id=1, total=60000), 1)

    def test_failed_credit_on_update_keeps_payment_pending(self):
        from src.commerce.exc import PaymentProcessingError

        payment = commerce_service.create_payment(
            self.db, self.user, self._payment(PaymentStatus.pending)
        )
        modify = PaymentModify(
            user_id=1,
            method=PaymentMethod.money_order,
            total=50000,
            status=PaymentStatus.paid,
            paid_at=datetime(2026, 1, 1),
        )

        with self._failing_credit():
            with self.assertRaises(PaymentProcessingError):
                commerce_service.update_payment(self.db, payment, modify)

        self.assertEqual(self._count(Payment, status=PaymentStatus.pending), 1)
        self.assertEqual(self._balance(), 100000)


if __name__ == "__main__":
    unittest.main()
