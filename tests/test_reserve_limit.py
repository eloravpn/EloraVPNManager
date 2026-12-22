"""An account can hold only one reserve (a paid order) at a time."""

import unittest
from unittest import mock

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import src.commerce.models as commerce_models
import src.commerce.service as service
import src.users.models as user_models
from src.accounts.models import Account
from src.commerce.exc import ReserveAlreadyExistsError
from src.commerce.schemas import OrderCreate, OrderModify, OrderStatus
from src.database import Base

User = user_models.User
Order = commerce_models.Order

TABLES = [
    User.__table__,
    Account.__table__,
    Order.__table__,
    commerce_models.Payment.__table__,
    commerce_models.Service.__table__,
]


class ReserveLimitTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine, tables=TABLES)
        self.db = sessionmaker(bind=engine)()
        for uid in (1, 2):
            self.db.add(User(id=uid, username=f"user{uid}", first_name=f"U{uid}"))
            self.db.add(
                Account(
                    id=uid * 10,
                    user_id=uid,
                    host_zone_id=1,
                    uuid=f"00000000-0000-4000-8000-{uid:012d}",
                    email=f"acc{uid}@x",
                )
            )
        self.db.add(
            Account(
                id=11,
                user_id=1,
                host_zone_id=1,
                uuid="00000000-0000-4000-8000-000000000011",
                email="acc11@x",
            )
        )
        self.db.add(commerce_models.Service(id=1, name="free", price=0, duration=30))
        self.db.commit()
        self.user = self.db.get(User, 1)

    def tearDown(self):
        self.db.close()

    def paid_order(self, account=None):
        return service.create_order(
            db=self.db,
            db_user=self.user,
            db_account=account,
            db_service=self.db.get(commerce_models.Service, 1),
            order=OrderCreate(
                user_id=1,
                total=0,
                total_discount_amount=0,
                duration=30,
                status=OrderStatus.paid,
            ),
        )

    def test_database_refuses_two_paid_orders_on_one_account(self):
        self.paid_order(self.db.get(Account, 10))
        self.db.add(Order(user_id=1, account_id=10, status=OrderStatus.paid))
        with self.assertRaises(IntegrityError):
            self.db.commit()
        self.db.rollback()

    def test_database_allows_many_paid_orders_without_account(self):
        self.db.add(Order(user_id=1, account_id=None, status=OrderStatus.paid))
        self.db.add(Order(user_id=1, account_id=None, status=OrderStatus.paid))
        self.db.commit()

    def test_race_past_the_check_is_still_refused(self):
        # two requests both passed the check: the index is the last guard
        self.paid_order(self.db.get(Account, 10))
        with mock.patch.object(service, "get_reserved_order", return_value=None):
            with self.assertRaises(ReserveAlreadyExistsError):
                self.paid_order(self.db.get(Account, 10))
        self.assertEqual(self.db.query(Order).count(), 1)

    def test_second_paid_order_on_same_account_is_refused(self):
        first = self.paid_order(self.db.get(Account, 10))
        with self.assertRaises(ReserveAlreadyExistsError) as ctx:
            self.paid_order(self.db.get(Account, 10))
        self.assertEqual(ctx.exception.order_id, first.id)
        self.assertEqual(self.db.query(Order).count(), 1)

    def test_order_without_account_is_never_limited(self):
        self.paid_order(None)
        self.paid_order(None)
        self.assertEqual(self.db.query(Order).count(), 2)

    def test_completed_order_does_not_block(self):
        first = self.paid_order(self.db.get(Account, 10))
        first.status = OrderStatus.completed
        self.db.commit()
        self.paid_order(self.db.get(Account, 10))
        self.assertEqual(self.db.query(Order).count(), 2)

    def test_other_account_is_not_blocked(self):
        self.paid_order(self.db.get(Account, 10))
        self.paid_order(self.db.get(Account, 11))
        self.assertEqual(self.db.query(Order).count(), 2)

    def test_completing_the_reserve_is_allowed(self):
        db_order = self.paid_order(self.db.get(Account, 10))
        service.update_order(
            db=self.db,
            db_order=db_order,
            modify=OrderModify(
                account_id=10,
                duration=30,
                total=0,
                total_discount_amount=0,
                status=OrderStatus.completed,
            ),
        )
        self.db.refresh(db_order)
        self.assertEqual(db_order.status, OrderStatus.completed)

    def test_get_reserved_order_finds_only_the_paid_one(self):
        done = Order(user_id=1, account_id=10, status=OrderStatus.completed)
        reserve = self.paid_order(self.db.get(Account, 10))
        self.db.add(done)
        self.db.commit()

        self.assertEqual(service.get_reserved_order(self.db, 10).id, reserve.id)
        self.assertIsNone(
            service.get_reserved_order(self.db, 10, exclude_order_id=reserve.id)
        )
        self.assertIsNone(service.get_reserved_order(self.db, 0))


if __name__ == "__main__":
    unittest.main()
