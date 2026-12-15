"""In-memory SQLite engine for discount tests (explicit tables only)."""

import src.hosts.models as host_models
import src.auto_message.models as auto_message_models
import src.referral.models as referral_models
import src.topup.flow as flow_models
from src.commerce.models import (
    Payment,
    PaymentAccount,
    service_host_zone,
)
from tests.referral_db import make_engine as referral_make_engine


def make_engine(extra_tables=()):
    return referral_make_engine(
        extra_tables=[
            Payment.__table__,
            PaymentAccount.__table__,
            flow_models.FlowState.__table__,
            host_models.HostZone.__table__,
            service_host_zone,
            # delete_offer and offer_results read these
            auto_message_models.AutoMessage.__table__,
            auto_message_models.AutoMessageSend.__table__,
            *extra_tables,
        ]
    )


# ---- builders shared by the discount tests -------------------------------

import unittest
from datetime import datetime, timedelta

from sqlalchemy.orm import sessionmaker

from src.commerce.models import Order, Service
from src.commerce.schemas import OrderStatus
from src.discount.models import (
    DiscountCode,
    DiscountOffer,
    DiscountOfferService,
    DiscountUse,
)
from src.discount.schemas import DiscountType, OfferKind
from src.hosts.models import HostZone
from src.users.models import User

NOW = datetime(2026, 12, 15, 12, 0, 0)


class DiscountTestCase(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(HostZone(id=1, name="z"))
        self.db.commit()
        self._seq = 0

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def make_user(self, balance=0, created_at=NOW - timedelta(days=100)):
        self._seq += 1
        user = User(
            username=f"user{self._seq}",
            hashed_password="x",
            balance=balance,
            created_at=created_at,
            telegram_chat_id=1000 + self._seq,
        )
        self.db.add(user)
        self.db.flush()
        return user

    def make_service(self, price=500_000, discount=0):
        service = Service(name="s", price=price, discount=discount)
        self.db.add(service)
        self.db.flush()
        return service

    def make_offer(self, services=None, **fields):
        values = dict(
            name="offer",
            kind=OfferKind.shared,
            discount_type=DiscountType.percent,
            discount_value=20,
            all_services=services is None,
        )
        values.update(fields)
        offer = DiscountOffer(**values)
        self.db.add(offer)
        self.db.flush()
        for service in services or []:
            self.db.add(DiscountOfferService(offer_id=offer.id, service_id=service.id))
        self.db.flush()
        return offer

    def make_code(self, offer, text=None, user=None, **fields):
        self._seq += 1
        text = text or f"CODE{self._seq:04d}"
        code = DiscountCode(
            offer_id=offer.id,
            code=text,
            user_id=None if user is None else user.id,
            **fields,
        )
        self.db.add(code)
        self.db.flush()
        return code

    def make_order(self, user, status=OrderStatus.completed, total=500_000, discount=0):
        order = Order(
            user_id=user.id,
            host_zone_id=1,
            status=status,
            total=total,
            total_discount_amount=discount,
            created_at=NOW - timedelta(days=5),
        )
        self.db.add(order)
        self.db.flush()
        return order

    def make_use(self, offer, code, user, order=None, paid=400_000):
        use = DiscountUse(
            offer_id=offer.id,
            code_id=code.id,
            user_id=None if user is None else user.id,
            order_id=None if order is None else order.id,
            gross=500_000,
            service_discount=0,
            code_discount=500_000 - paid,
            paid=paid,
            first_purchase=False,
        )
        self.db.add(use)
        self.db.flush()
        return use
