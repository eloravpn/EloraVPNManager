"""Phase 2: completion message with link and buttons (B-04), reminder buttons (N-02)."""

import io
import json
import uuid
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from sqlalchemy.orm import sessionmaker

from src.admins.directory import AlertKind
from src import config
from src.accounts.models import Account
from src.commerce import service as commerce_service
from src.commerce.models import Order, Service, service_host_zone
from src.commerce.schemas import OrderStatus
from src.hosts.models import HostZone
from src.jobs import account_jobs, notification_jobs, order_jobs
from src.notification.models import Notification
from src.notification.schemas import NotificationType
from src.telegram import utils as telegram_utils
from src.users.models import User
from tests.discount_db import DiscountTestCase, make_engine
from tests.test_phase1_jobs_capacity import _Db

BASE = "https://sub.example.com/api/sub"
DONE = "انجام شد"


class CompletionNoticeTest(DiscountTestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()  # rows expire on commit, like prod
        self.db.add_all(
            [
                HostZone(id=1, name="zone", max_account=50),
                User(id=1, username="user_one", first_name="Ali", telegram_chat_id=11),
                Service(id=1, name="Gold", duration=30, data_limit=0, ip_limit=1),
            ]
        )
        self.db.flush()
        self.db.execute(service_host_zone.insert().values(service_id=1, host_zone_id=1))
        self.db.commit()
        self._seq = 0
        patchers = [
            patch.object(config, "SUBSCRIPTION_BASE_URL", BASE),
            patch.object(order_jobs, "GetDB", _Db(self.db)),
            patch.object(order_jobs.utils, "send_message_to_admin"),
            patch.object(order_jobs, "update_account", side_effect=self._update),
            patch.object(order_jobs, "reset_traffic"),
            patch.object(order_jobs, "create_account", side_effect=self._create),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def _update(self, db, db_account, modify, db_host_zone):
        db_account.enable = True
        db.commit()
        return db_account

    def _create(self, db, db_user, account, db_host_zone):
        return self.account(user_id=db_user.id, expired_at=account.expired_at)

    def account(self, enable=True, **fields):
        self._seq += 1
        defaults = dict(
            host_zone_id=1,
            uuid=str(uuid.UUID(int=self._seq)),
            email=f"acc{self._seq}",
            enable=enable,
            data_limit=0,
            used_traffic=0,
            user_id=1,
        )
        defaults.update(fields)
        account = Account(**defaults)
        self.db.add(account)
        self.db.commit()
        return account

    def order(self, account=None, status=OrderStatus.paid, total=1000):
        order = Order(
            user_id=1,
            service_id=1,
            account_id=None if account is None else account.id,
            status=status,
            duration=30,
            data_limit=0,
            ip_limit=1,
            total=total,
            total_discount_amount=0,
        )
        self.db.add(order)
        self.db.commit()
        return order.id

    def completion(self):
        return [
            n
            for n in self.db.query(Notification)
            .filter(Notification.type == NotificationType.order)
            .all()
            if DONE in n.message
        ]

    def assert_full_notice(self, account):
        (notice,) = self.completion()
        self.assertIn(f"<code>{BASE}/{account.uuid}</code>", notice.message)
        self.assertEqual(
            [b["callback_data"] for row in notice.keyboard for b in row],
            [f"qrcode:{account.id}", "help_links", f"account_detail:{account.id}"],
        )
        return notice

    # ---- the real process_paid_orders path -------------------------------

    def test_new_service_gets_the_new_accounts_link_date_and_buttons(self):
        self.account(
            uuid="ffffffff-ffff-ffff-ffff-ffffffffffff"
        )  # an unrelated account must not leak in
        order_id = self.order()
        order_jobs.process_paid_orders()
        self.assertEqual(self.db.get(Order, order_id).status, OrderStatus.completed)
        new = self.db.get(Account, self.db.get(Order, order_id).account_id)
        notice = self.assert_full_notice(new)
        self.assertNotIn("ffffffff-ffff-ffff-ffff-ffffffffffff", notice.message)
        self.assertIn("📅 تاریخ پایان:", notice.message)

    def test_renewal_and_activated_reserve_use_the_existing_accounts_link(self):
        expired = self.account(
            enable=False, expired_at=datetime.utcnow() + timedelta(days=30)
        )
        self.order(account=expired)
        order_jobs.process_paid_orders()
        notice = self.assert_full_notice(expired)
        jalali = telegram_utils.get_jalali_date(expired.expired_at.timestamp())
        self.assertIn(jalali, notice.message)

    def test_unlimited_account_says_unlimited(self):
        account = self.account(enable=False, expired_at=None)
        self.order(account=account)
        order_jobs.process_paid_orders()
        self.assertIn("نامحدود", self.assert_full_notice(account).message)

    # ---- an admin completing it in the panel -----------------------------

    def panel_complete(self, account_id, order_id=None):
        order = self.db.get(Order, order_id or self.order(account=None))
        commerce_service.complete_order(
            self.db, order, self.db.get(Account, account_id) if account_id else None
        )

    def test_panel_completion_with_an_account_has_the_link(self):
        account = self.account()
        self.panel_complete(account.id)
        self.assert_full_notice(account)

    def test_free_order_completed_with_an_account_has_the_link(self):
        account = self.account()
        order_id = self.order(total=0)
        self.panel_complete(account.id, order_id)
        self.assert_full_notice(account)

    def test_no_account_keeps_todays_text(self):
        self.panel_complete(None)
        (notice,) = self.completion()
        self.assertNotIn("<code>https", notice.message)
        self.assertIsNone(notice.keyboard)

    def test_no_base_url_keeps_todays_text(self):
        account = self.account()
        with patch.object(config, "SUBSCRIPTION_BASE_URL", ""):
            self.panel_complete(account.id)
        (notice,) = self.completion()
        self.assertNotIn(account.uuid, notice.message)
        self.assertIsNone(notice.keyboard)

    def test_someone_elses_account_is_never_linked(self):
        self.db.add(User(id=2, username="other"))
        self.db.commit()
        account = self.account(user_id=2)
        self.panel_complete(account.id)
        (notice,) = self.completion()
        self.assertNotIn(account.uuid, notice.message)

    def test_a_failure_building_the_notice_falls_back_and_completes_once(self):
        account = self.account(
            enable=False, expired_at=datetime.utcnow() + timedelta(days=5)
        )
        order_id = self.order(account=account)
        with patch.object(
            telegram_utils, "get_jalali_date", side_effect=RuntimeError("boom")
        ):
            order_jobs.process_paid_orders()
        self.assertEqual(self.db.get(Order, order_id).status, OrderStatus.completed)
        (notice,) = self.completion()
        self.assertNotIn(account.uuid, notice.message)
        self.assertIsNone(notice.keyboard)
        # a later run must not repeat it
        order_jobs.process_paid_orders()
        self.assertEqual(len(self.completion()), 1)

    # ---- privacy: the admin copy -----------------------------------------

    def test_admin_copy_has_no_link_but_the_customer_message_does(self):
        account = self.account(enable=False)
        self.order(account=account)
        order_jobs.process_paid_orders()
        sent = []
        with (
            patch.object(notification_jobs, "GetDB", _Db(self.db)),
            patch.object(
                notification_jobs.utils,
                "send_message_to_user",
                side_effect=lambda **kw: sent.append(kw)
                or notification_jobs.utils.SEND_OK,
            ),
            patch.object(notification_jobs.utils, "send_message_to_admin") as admin,
        ):
            notification_jobs.process_pending_notifications()
        customer = [k for k in sent if DONE in k["message"]]
        self.assertEqual(len(customer), 1)
        self.assertIn(account.uuid, customer[0]["message"])
        self.assertIsNotNone(customer[0]["keyboard"])
        admin_texts = [c.kwargs["message"] for c in admin.call_args_list]
        self.assertTrue(any(DONE in t for t in admin_texts))
        self.assertFalse(any(account.uuid in t or BASE in t for t in admin_texts))
        self.assertEqual(
            {c.kwargs["kind"] for c in admin.call_args_list}, {AlertKind.messages}
        )

    def test_admin_copy_hides_the_link_after_the_base_url_changed(self):
        account = self.account(enable=False)
        self.order(account=account)
        order_jobs.process_paid_orders()
        (notice,) = self.completion()
        with patch.object(config, "SUBSCRIPTION_BASE_URL", "https://new.example.org/s"):
            hidden = notification_jobs._without_subscription_link(notice.message)
        self.assertNotIn(account.uuid, hidden)
        self.assertIn("<code>1</code>", hidden)  # the order id stays

    def test_failed_insert_leaves_the_link_out_of_output_and_log(self):
        account = self.account()
        secret = f"{BASE}/{account.uuid}"
        err = io.StringIO()
        with (
            patch.object(
                commerce_service, "create_notification", side_effect=ValueError(secret)
            ),
            patch("sys.stderr", err),
            patch.object(commerce_service, "logger") as log,
        ):
            commerce_service._send_notification(
                db=self.db,
                db_user=self.db.get(User, 1),
                message=secret,
                type_=NotificationType.order,
            )
        logged = str(log.mock_calls)
        self.assertTrue(log.error.called)
        self.assertNotIn(account.uuid, err.getvalue() + logged)


class ReminderButtonsTest(DiscountTestCase):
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

    def account(self, **fields):
        self._seq += 1
        defaults = dict(
            user_id=1,
            host_zone_id=1,
            uuid=str(uuid.UUID(int=self._seq)),
            email=f"acc{self._seq}",
            enable=True,
            service_title="Gold",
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
        self.db.add(
            Order(
                user_id=1,
                service_id=1,
                account_id=account.id,
                status=OrderStatus.paid,
                duration=30,
                total=1000,
            )
        )
        self.db.commit()

    def keyboards(self, kind=None):
        query = self.db.query(Notification)
        if kind:
            query = query.filter(Notification.type == kind)
        return [n.keyboard for n in query.all()]

    def renew(self, account):
        return [
            [
                {
                    "text": "🛍 تمدید یا رزرو بسته",
                    "callback_data": f"recharge_service_1:{account.id}",
                }
            ]
        ]

    def test_three_day_reminder_has_the_renew_button(self):
        account = self.account(expired_at=datetime.now() + timedelta(days=2))
        notification_jobs.days_to_expire_notification_job(0, 3)
        self.assertEqual(self.keyboards(), [self.renew(account)])

    def test_eighty_and_ninety_five_percent_have_the_renew_button(self):
        a = self.account(data_limit=100, used_traffic=85)
        b = self.account(data_limit=100, used_traffic=97)
        notification_jobs.percent_used_traffic_notification_job(80, 95)
        notification_jobs.percent_used_traffic_notification_job(95, 100)
        self.assertCountEqual(self.keyboards(), [self.renew(a), self.renew(b)])

    def test_service_disabled_notice_has_the_renew_button(self):
        a = self.account(expired_at=datetime.utcnow() - timedelta(hours=1))
        b = self.account(data_limit=100, used_traffic=100)
        account_jobs.review_accounts()
        self.assertCountEqual(self.keyboards(), [self.renew(a), self.renew(b)])

    def test_test_accounts_get_no_button(self):
        # their reminders are no longer sent at all (S-08); the ended notice stays, without a button
        self.account(
            email="test_abc", expired_at=datetime.utcnow() - timedelta(hours=1)
        )
        self.account(email="test_def", data_limit=100, used_traffic=85)
        self.account(email="test_ghi", expired_at=datetime.now() + timedelta(days=2))
        account_jobs.review_accounts()
        notification_jobs.days_to_expire_notification_job(0, 3)
        notification_jobs.percent_used_traffic_notification_job(80, 95)
        self.assertEqual(self.keyboards(), [None])

    def test_reserve_starting_notice_has_no_renew_button(self):
        account = self.account(expired_at=datetime.utcnow() - timedelta(hours=1))
        self.reserve(account)
        account_jobs.review_accounts()
        notices = self.db.query(Notification).all()
        self.assertEqual(len(notices), 1)
        self.assertIn("رزرو شما در حال فعال‌سازی", notices[0].message)
        self.assertIsNone(notices[0].keyboard)

    def test_reminders_still_once_per_level(self):
        self.account(expired_at=datetime.now() + timedelta(days=2))
        for _ in range(3):
            notification_jobs.days_to_expire_notification_job(0, 3)
        self.assertEqual(len(self.keyboards()), 1)
