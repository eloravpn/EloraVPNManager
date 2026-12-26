"""An order can only be linked to a VPN account of the order's own user."""

import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.activity.models import ActivityLog
import src.commerce.models as commerce_models
import src.commerce.service as service
import src.users.models as user_models
from src.accounts.models import Account
from src.commerce.exc import AccountOwnershipError
from src.commerce.schemas import (
    OrderCreate,
    OrderModify,
    OrderStatus,
    PaymentStatus,
    PaymentWithOrderCreate,
)
from src.database import Base

User = user_models.User
Order = commerce_models.Order

TABLES = [
    User.__table__,
    Account.__table__,
    ActivityLog.__table__,
    Order.__table__,
    commerce_models.Payment.__table__,
    commerce_models.Service.__table__,
]


class OrderAccountOwnerTest(unittest.TestCase):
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
        self.db.commit()
        self.user = self.db.get(User, 1)

    def tearDown(self):
        self.db.close()

    def order(self, account_id):
        return service.create_order(
            db=self.db,
            db_user=self.user,
            db_account=self.db.get(Account, account_id),
            order=OrderCreate(user_id=1, total=0, total_discount_amount=0, duration=30),
        )

    def modify(self, db_order, account_id):
        return service.update_order(
            db=self.db,
            db_order=db_order,
            modify=OrderModify(
                account_id=account_id,
                duration=30,
                total=0,
                total_discount_amount=0,
                status=OrderStatus.pending,
            ),
        )

    def test_create_with_own_account(self):
        self.assertEqual(self.order(10).account_id, 10)

    def test_create_with_another_users_account_is_refused(self):
        with self.assertRaises(AccountOwnershipError):
            self.order(20)
        self.assertEqual(self.db.query(Order).count(), 0)

    def test_modify_cannot_move_an_order_to_another_users_account(self):
        db_order = self.order(10)
        with self.assertRaises(AccountOwnershipError):
            self.modify(db_order, 20)
        self.db.refresh(db_order)
        self.assertEqual(db_order.account_id, 10)

    def test_existing_link_survives_the_account_changing_owner(self):
        # Admins can reassign accounts; the old order must still be editable.
        db_order = self.order(10)
        self.db.get(Account, 10).user_id = 2
        self.db.commit()
        self.assertEqual(self.modify(db_order, 10).account_id, 10)

    def test_payment_with_order_is_refused_and_nothing_is_written(self):
        payload = PaymentWithOrderCreate(
            user_id=1,
            account_id=20,
            total=1000,
            status=PaymentStatus.paid,
            order_status=OrderStatus.open,
        )
        with self.assertRaises(AccountOwnershipError):
            service.create_payment_with_order(
                db=self.db,
                db_user=self.user,
                payload=payload,
                db_account=self.db.get(Account, 20),
            )
        self.assertEqual(self.db.query(Order).count(), 0)
        self.assertEqual(self.db.query(commerce_models.Payment).count(), 0)
        self.db.refresh(self.user)
        self.assertFalse(self.user.balance)


if __name__ == "__main__":
    unittest.main()
