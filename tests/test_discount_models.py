import unittest

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import src.commerce.service as commerce_service
import src.users.service as user_service
from src.commerce.models import Order, Service
from src.discount.models import (
    DiscountCode,
    DiscountOffer,
    DiscountOfferService,
    DiscountSavedCode,
    DiscountUse,
)
from src.discount.schemas import DiscountType, OfferKind
from src.hosts.models import HostZone
from src.users.models import User
from tests.discount_db import make_engine


class TestDiscountDeletions(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(HostZone(id=1, name="z"))
        self.db.add_all(
            [User(id=i, username=f"user{i}", hashed_password="x") for i in (1, 2)]
        )
        self.db.add(Service(id=1, name="s", price=500_000))
        self.db.commit()
        self.db.add(Order(id=1, user_id=2, service_id=1, total=0))
        offer = DiscountOffer(
            id=1,
            name="o",
            kind=OfferKind.personal,
            discount_type=DiscountType.percent,
            discount_value=20,
            all_services=False,
        )
        self.db.add(offer)
        self.db.commit()
        self.db.add(DiscountOfferService(offer_id=1, service_id=1))
        self.db.add(DiscountCode(id=1, offer_id=1, code="AAAA2222", user_id=1))
        self.db.commit()
        self.db.add(
            DiscountUse(
                id=1,
                offer_id=1,
                code_id=1,
                user_id=1,
                order_id=1,
                gross=500_000,
                service_discount=0,
                code_discount=100_000,
                paid=400_000,
                first_purchase=True,
            )
        )
        self.db.add(DiscountSavedCode(user_id=1, code_id=1))
        self.db.commit()
        # PostgreSQL enforces foreign keys; SQLite only when asked
        with self.engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_deleting_an_order_keeps_the_use(self):
        # the panel cannot delete orders any more; the key still protects the use
        self.db.delete(self.db.get(Order, 1))
        self.db.commit()
        use = self.db.get(DiscountUse, 1)
        self.assertIsNotNone(use)
        self.assertIsNone(use.order_id)

    def test_deleting_a_customer_keeps_totals(self):
        user_service.remove_user(self.db, user_service.get_user(self.db, 1))
        self.assertEqual(self.db.query(DiscountSavedCode).count(), 0)
        self.assertIsNone(self.db.get(DiscountUse, 1).user_id)
        self.assertIsNone(self.db.get(DiscountCode, 1).user_id)

    def test_deleting_a_service_keeps_the_offer_limited(self):
        self.db.get(Order, 1).service_id = None
        self.db.commit()
        commerce_service.remove_service(self.db, self.db.get(Service, 1))
        self.assertEqual(self.db.query(DiscountOfferService).count(), 0)
        self.assertIs(self.db.get(DiscountOffer, 1).all_services, False)

    def test_code_text_is_unique(self):
        self.db.add(DiscountCode(offer_id=1, code="AAAA2222"))
        with self.assertRaises(IntegrityError):
            self.db.commit()


if __name__ == "__main__":
    unittest.main()
