"""Engine and builders shared by the automatic message tests."""

import uuid

from sqlalchemy.orm import sessionmaker

from src.auto_message.models import AutoMessageSend
from src.commerce.models import Order
from src.commerce.schemas import OrderStatus
from src.auto_message.schemas import AutoMessageKind
from src.discount.schemas import OfferKind
from src.notification.models import Notification
from src.notification.schemas import NotificationStatus, NotificationType

from src.hosts.models import HostZone
from tests.discount_db import DiscountTestCase, make_engine


class AutoMessageTestCase(DiscountTestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(HostZone(id=1, name="z"))
        self.db.commit()
        self._seq = 0

    def personal_offer(self, **fields):
        return self.make_offer(kind=OfferKind.personal, **fields)

    def log(self, code, user, kind=AutoMessageKind.win_back, occasion="1:1", **fields):
        row = AutoMessageSend(
            kind=kind,
            user_id=None if user is None else user.id,
            occasion=occasion,
            code_id=code.id,
            **fields,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def notification(self, user, status=NotificationStatus.sent):
        row = Notification(
            user_id=user.id,
            type=NotificationType.general,
            level=0,
            status=status,
            message="m",
        )
        self.db.add(row)
        self.db.flush()
        return row

    # ---- builders for the audience tests ---------------------------------

    def make_account(self, user, expired_at, email=None, enable=True, **fields):
        from src.accounts.models import Account

        self._seq += 1
        account = Account(
            user_id=user.id,
            host_zone_id=1,
            uuid=str(uuid.UUID(int=self._seq)),
            email=email or f"acc{self._seq}",
            enable=enable,
            expired_at=expired_at,
            service_title=fields.pop("service_title", "Gold"),
            **fields,
        )
        self.db.add(account)
        self.db.flush()
        return account

    def buy(
        self,
        user,
        created_at,
        duration=30,
        status=OrderStatus.completed,
        total=500_000,
        account=None,
        service_id=None,
    ):
        """An order at an exact time (make_order pins the date)."""
        order = Order(
            user_id=user.id,
            host_zone_id=1,
            status=status,
            total=total,
            total_discount_amount=0,
            duration=duration,
            created_at=created_at,
            account_id=None if account is None else account.id,
            service_id=service_id,
        )
        self.db.add(order)
        self.db.flush()
        return order

    def setting(self, kind, **fields):
        from src.auto_message.models import AutoMessage
        from src.auto_message.schemas import DEFAULTS

        values = dict(DEFAULTS[kind], enabled=True, offer_id=None)
        values.update(fields)
        return AutoMessage(kind=kind, **values)
