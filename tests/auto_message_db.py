"""Engine and builders shared by the automatic message tests."""

from sqlalchemy.orm import sessionmaker

from src.auto_message.models import AutoMessageSend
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
