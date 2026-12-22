"""An admin can cancel a paid reserve and the customer gets the money back."""

import unittest
from types import SimpleNamespace

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from src.accounts.models import Account
from src.commerce import service as commerce_service
from src.commerce.exc import OrderStatusConflictError, ReserveAlreadyExistsError
from src.commerce.models import Order, Payment, PaymentAccount, Service, Transaction
from src.commerce.schemas import OrderCreate, OrderStatus
from src.users.models import User
from tests.referral_db import make_engine


class CancelReserveTest(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine(
            extra_tables=[Payment.__table__, PaymentAccount.__table__]
        )
        self.addCleanup(self.engine.dispose)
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
                discount=20000,
            )
        )
        self.db.add(
            Account(
                id=10,
                user_id=1,
                host_zone_id=1,
                uuid="00000000-0000-4000-8000-000000000010",
                email="acc10@x",
            )
        )
        self.db.commit()
        self.user = self.db.get(User, 1)

    def balance(self):
        with self.Session() as db:
            return db.get(User, 1).balance

    def buy(self, status=OrderStatus.paid):
        return commerce_service.create_order(
            db=self.db,
            db_user=self.user,
            db_account=self.db.get(Account, 10),
            db_service=self.db.get(Service, 1),
            order=OrderCreate(user_id=1, status=status),
        )

    def test_cancel_refunds_what_was_paid_and_frees_the_account(self):
        order = self.buy()
        self.assertEqual(self.balance(), 20000)  # 100000 - (100000 - 20000)

        commerce_service.cancel_order(self.db, order)

        self.assertEqual(self.balance(), 100000)
        self.assertEqual(order.status, OrderStatus.canceled)
        refund = self.db.query(Transaction).filter_by(order_id=order.id, amount=80000)
        self.assertEqual(refund.count(), 1)
        self.buy()  # the account can hold a new reserve again

    def test_nothing_is_refunded_when_the_charge_was_removed(self):
        order = self.buy()
        charge = self.db.query(Transaction).filter_by(order_id=order.id).one()
        self.db.delete(charge)  # older versions could delete it
        self.db.commit()
        before = self.balance()

        commerce_service.cancel_order(self.db, order)

        self.assertEqual(self.balance(), before)
        self.assertEqual(order.status, OrderStatus.canceled)

    def test_cancel_twice_refunds_once(self):
        order = self.buy()
        commerce_service.cancel_order(self.db, order)
        with self.assertRaises(OrderStatusConflictError):
            commerce_service.cancel_order(self.db, order)
        self.assertEqual(self.balance(), 100000)

    def test_a_delivered_order_cannot_be_cancelled(self):
        order = self.buy()
        commerce_service.update_order_status(self.db, order, OrderStatus.completed)
        with self.assertRaises(OrderStatusConflictError):
            commerce_service.cancel_order(self.db, order)
        self.assertEqual(self.balance(), 20000)
        self.assertEqual(self.db.get(Order, order.id).status, OrderStatus.completed)


class _Driver(Exception):
    """A driver error whose text hides the constraint, like some drivers do."""

    def __init__(self, constraint):
        super().__init__("duplicate key value violates a unique constraint")
        self.diag = SimpleNamespace(constraint_name=constraint)


class ReserveConflictMatchTest(unittest.TestCase):
    def test_postgres_constraint_name_is_recognised(self):
        error = IntegrityError("INSERT", {}, _Driver("uq_order_account_paid"))
        with self.assertRaises(ReserveAlreadyExistsError):
            commerce_service._raise_reserve_conflict(error)

    def test_any_other_integrity_error_is_not_hidden(self):
        error = IntegrityError("INSERT", {}, _Driver("user_username_key"))
        with self.assertRaises(IntegrityError):
            commerce_service._raise_reserve_conflict(error)


if __name__ == "__main__":
    unittest.main()
