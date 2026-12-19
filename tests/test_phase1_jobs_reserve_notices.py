"""N-01: a customer with a paid reserve is not told to renew."""

import uuid
from datetime import datetime, timedelta
from unittest.mock import patch

from sqlalchemy.orm import sessionmaker

from src.accounts.models import Account
from src.commerce.models import Order, Service
from src.commerce.schemas import OrderStatus
from src.jobs import account_jobs, notification_jobs
from src.notification.models import Notification
from src.notification.schemas import NotificationType
from src.telegram.user import messages
from src.users.models import User
from tests.discount_db import DiscountTestCase, make_engine
from tests.test_phase1_jobs_capacity import _Db

RENEW = "خرید سرویس"  # every "buy to renew" text names this button
RESERVE = "رزرو شما در حال فعال‌سازی"


class ReserveNoticesTest(DiscountTestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add_all(
            [
                User(id=1, username="user_one", first_name="Ali"),
                Service(id=1, name="Gold", duration=30, data_limit=0, ip_limit=1),
            ]
        )
        self.db.commit()
        self._seq = 0
        for module in (account_jobs, notification_jobs):
            patcher = patch.object(module, "GetDB", _Db(self.db))
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(
            notification_jobs.auto_service, "covered_accounts", return_value=set()
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def account(self, title="<Gold>", **fields):
        self._seq += 1
        defaults = dict(
            user_id=1,
            host_zone_id=1,
            uuid=str(uuid.UUID(int=self._seq)),
            email=f"acc{self._seq}",
            enable=True,
            service_title=title,
            data_limit=0,
            used_traffic=0,
            expired_at=datetime.utcnow() + timedelta(days=60),
        )
        defaults.update(fields)
        account = Account(**defaults)
        self.db.add(account)
        self.db.commit()
        return account

    def reserve(self, account):
        order = Order(
            user_id=1,
            service_id=1,
            account_id=account.id,
            status=OrderStatus.paid,
            duration=30,
            total=1000,
        )
        self.db.add(order)
        self.db.commit()
        return order

    def texts(self):
        return [n.message for n in self.db.query(Notification).all()]

    def run_reminders(self, now=None):
        notification_jobs.days_to_expire_notification_job(0, 3, now=now)
        notification_jobs.percent_used_traffic_notification_job(80, 95)
        notification_jobs.percent_used_traffic_notification_job(95, 100)

    # ---- reminders -------------------------------------------------------

    def test_three_day_reminder_skipped_for_a_reserve_holder(self):
        account = self.account(expired_at=datetime.now() + timedelta(days=2))
        self.reserve(account)
        self.run_reminders()
        self.assertEqual(self.texts(), [])

    def test_eighty_and_ninety_five_percent_skipped_for_a_reserve_holder(self):
        for used in (85, 97):
            account = self.account(data_limit=100, used_traffic=used)
            self.reserve(account)
        self.run_reminders()
        self.assertEqual(self.texts(), [])

    def test_without_a_reserve_the_reminders_are_unchanged(self):
        self.account(expired_at=datetime.now() + timedelta(days=2))
        self.account(data_limit=100, used_traffic=85)
        self.account(data_limit=100, used_traffic=97)
        self.run_reminders()
        texts = self.texts()
        self.assertEqual(len(texts), 3)
        self.assertTrue(all("&lt;Gold&gt;" in t and RENEW in t for t in texts))

    def test_a_cancelled_reserve_gets_the_reminders_again(self):
        account = self.account(
            data_limit=100,
            used_traffic=85,
            expired_at=datetime.now() + timedelta(days=2),
        )
        order = self.reserve(account)
        self.run_reminders()
        self.assertEqual(self.texts(), [])

        order.status = OrderStatus.canceled
        self.db.commit()
        self.run_reminders()
        self.assertEqual(len(self.texts()), 2)

    # ---- the end of the term --------------------------------------------

    def review(self):
        account_jobs.review_accounts()
        return self.db.query(Notification).filter(
            Notification.type == NotificationType.account
        )

    def test_time_expiry_tells_a_reserve_holder_the_reserve_is_starting(self):
        account = self.account(expired_at=datetime.utcnow() - timedelta(hours=1))
        self.reserve(account)
        rows = self.review().all()
        self.assertEqual(len(rows), 1)
        self.assertIn(RESERVE, rows[0].message)
        self.assertNotIn(RENEW, rows[0].message)
        self.assertIn("&lt;Gold&gt;", rows[0].message)
        self.assertTrue(rows[0].send_to_admin)
        self.assertFalse(self.db.get(Account, account.id).enable)

    def test_data_expiry_tells_a_reserve_holder_the_reserve_is_starting(self):
        account = self.account(data_limit=100, used_traffic=100)
        self.reserve(account)
        rows = self.review().all()
        self.assertEqual(len(rows), 1)
        self.assertIn(RESERVE, rows[0].message)
        self.assertNotIn(RENEW, rows[0].message)
        self.assertFalse(self.db.get(Account, account.id).enable)

    def test_without_a_reserve_the_end_messages_are_unchanged(self):
        self.account(expired_at=datetime.utcnow() - timedelta(hours=1))
        self.account(data_limit=100, used_traffic=100)
        rows = self.review().all()
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertIn(RENEW, row.message)
            self.assertNotIn(RESERVE, row.message)
            self.assertTrue(row.send_to_admin)
