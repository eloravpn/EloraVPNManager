"""B-01: a paid order that waits for server capacity tells the customer and the admin once."""

import uuid
import requests
from unittest.mock import MagicMock, patch

from sqlalchemy.orm import sessionmaker

from src.accounts.models import Account
from src.commerce.models import Order, Service, service_host_zone
from src.commerce.schemas import OrderStatus
from src.hosts.models import HostZone
from src.jobs import order_jobs
from src.notification.models import Notification
from src.notification.schemas import NotificationType
from src.users.models import User
from tests.discount_db import DiscountTestCase, make_engine


class _Db:
    """What GetDB() gives the job: the test session, which stays open."""

    def __init__(self, db):
        self.db = db

    def __call__(self):
        return self

    def __enter__(self):
        return self.db

    def __exit__(self, *exc):
        return False


class WaitingForCapacityTest(DiscountTestCase):
    def setUp(self):
        self.engine = make_engine()
        # like production: rows expire on commit
        self.db = sessionmaker(bind=self.engine)()
        self.db.add_all(
            [
                HostZone(id=1, name="full", max_account=1),
                HostZone(id=2, name="other", max_account=0),
                User(id=1, username="user_one", first_name="Ali", balance=5000),
                User(id=2, username="user_two", first_name="Sara", balance=0),
                Service(id=1, name="<Gold>", duration=30, data_limit=0, ip_limit=1),
                Service(id=2, name="Silver", duration=30, data_limit=0, ip_limit=1),
                Service(id=3, name="NoZones", duration=30, data_limit=0, ip_limit=1),
            ]
        )
        self.db.flush()
        for service_id in (1, 2):
            self.db.execute(
                service_host_zone.insert().values(service_id=service_id, host_zone_id=1)
            )
        self.db.commit()
        self._seq = 0
        # one enabled account fills zone 1 (max 1)
        self.filler = self.account(user_id=2, host_zone_id=1)
        self.admin = MagicMock()
        for target, new in (
            (order_jobs, {"GetDB": _Db(self.db)}),
            (order_jobs.utils, {"send_message_to_admin": self.admin}),
            (order_jobs, {"update_account": MagicMock(side_effect=self._update)}),
            (order_jobs, {"reset_traffic": MagicMock()}),
            (order_jobs, {"create_account": MagicMock(side_effect=self._create)}),
        ):
            patcher = patch.multiple(target, **new)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _update(self, db, db_account, modify, db_host_zone):
        db_account.enable = True
        db.commit()
        return db_account

    def _create(self, db, db_user, account, db_host_zone):
        return self.account(user_id=db_user.id, host_zone_id=db_host_zone.id)

    def account(self, enable=True, **fields):
        self._seq += 1
        account = Account(
            uuid=str(uuid.UUID(int=self._seq)),
            email=f"acc{self._seq}",
            enable=enable,
            data_limit=0,
            used_traffic=0,
            **fields,
        )
        self.db.add(account)
        self.db.commit()
        return account

    def paid_order(self, service_id=1, account=None, user_id=1):
        order = Order(
            user_id=user_id,
            service_id=service_id,
            account_id=None if account is None else account.id,
            status=OrderStatus.paid,
            duration=30,
            data_limit=0,
            ip_limit=1,
            total=1000,
        )
        self.db.add(order)
        self.db.commit()
        return order.id

    def run_jobs(self, times=1):
        for _ in range(times):
            order_jobs.process_paid_orders()

    def waiting_notices(self):
        return (
            self.db.query(Notification)
            .filter(Notification.type == NotificationType.order)
            .filter(Notification.details.like("waiting_for_capacity:%"))
            .all()
        )

    def status(self, order_id):
        return self.db.get(Order, order_id).status

    def test_ten_runs_on_a_full_plan_send_one_customer_message_and_one_admin_alert(
        self,
    ):
        order_id = self.paid_order()
        self.run_jobs(10)

        notices = self.waiting_notices()
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0].user_id, 1)
        self.assertTrue(notices[0].approve)
        self.assertIn("&lt;Gold&gt;", notices[0].message)
        self.assertEqual(self.admin.call_count, 1)
        self.assertEqual(self.status(order_id), OrderStatus.paid)
        self.assertEqual(self.db.get(User, 1).balance, 5000)

    def test_the_marker_is_in_the_database_not_in_memory(self):
        self.paid_order()
        self.run_jobs()
        marker = self.waiting_notices()[0].details
        # a restart forgets everything but the table
        self.admin.reset_mock()
        self.run_jobs()
        self.assertEqual(len(self.waiting_notices()), 1)
        self.assertEqual(self.waiting_notices()[0].details, marker)
        self.admin.assert_not_called()

    def test_each_order_is_told_once(self):
        self.paid_order()
        self.paid_order(service_id=2, user_id=2)
        self.run_jobs(3)
        self.assertEqual(len(self.waiting_notices()), 2)
        self.assertEqual(self.admin.call_count, 2)

    def test_freed_capacity_completes_the_order_without_a_second_charge(self):
        order_id = self.paid_order()
        self.run_jobs(3)
        self.db.get(HostZone, 1).max_account = 5
        self.db.commit()

        self.run_jobs(2)

        self.assertEqual(self.status(order_id), OrderStatus.completed)
        self.assertEqual(self.db.get(User, 1).balance, 5000)
        self.assertEqual(len(self.waiting_notices()), 1)

    def test_a_service_with_no_zones_is_treated_the_same(self):
        order_id = self.paid_order(service_id=3)
        self.run_jobs(4)
        self.assertEqual(len(self.waiting_notices()), 1)
        self.assertEqual(self.admin.call_count, 1)
        self.assertEqual(self.status(order_id), OrderStatus.paid)

    def test_a_disabled_account_waits_like_a_new_one(self):
        account = self.account(enable=False, user_id=1, host_zone_id=2)
        self.paid_order(account=account)
        self.run_jobs(3)
        self.assertEqual(len(self.waiting_notices()), 1)
        self.assertEqual(self.admin.call_count, 1)

    def test_a_reserve_on_an_active_account_sends_nothing(self):
        account = self.account(enable=True, user_id=1, host_zone_id=2)
        order_id = self.paid_order(account=account)
        self.run_jobs(3)
        self.assertEqual(self.waiting_notices(), [])
        self.admin.assert_not_called()
        self.assertEqual(self.status(order_id), OrderStatus.paid)

    def test_a_failed_notice_does_not_block_the_next_order(self):
        waiting = self.paid_order(service_id=1)
        # zone 2 has no limit check: Silver uses zone 2, which is free
        self.db.execute(
            service_host_zone.delete().where(service_host_zone.c.service_id == 2)
        )
        self.db.execute(service_host_zone.insert().values(service_id=2, host_zone_id=2))
        self.db.get(HostZone, 2).max_account = 10
        self.db.commit()
        free = self.paid_order(service_id=2, user_id=2)

        with patch.object(
            order_jobs, "create_notification", side_effect=RuntimeError("db down")
        ):
            self.run_jobs()

        self.assertEqual(self.status(waiting), OrderStatus.paid)
        self.assertEqual(self.status(free), OrderStatus.completed)
        # nothing was recorded, so the next run tells the customer
        self.run_jobs()
        self.assertEqual(len(self.waiting_notices()), 1)

    def test_a_failing_order_does_not_stop_the_others(self):
        self.db.get(HostZone, 1).max_account = 10
        self.db.commit()
        first = self.paid_order()
        second = self.paid_order(user_id=2)
        calls = []

        def create(db, db_user, account, db_host_zone):
            calls.append(db_user.id)
            if len(calls) == 1:
                raise RuntimeError("x-ui down")
            return self._create(db, db_user, account, db_host_zone)

        order_jobs.create_account.side_effect = create
        self.run_jobs()

        done = [self.status(i) == OrderStatus.completed for i in (first, second)]
        self.assertEqual(sorted(done), [False, True])

    def test_an_unreachable_admin_leaves_no_marker_and_the_next_run_tells_both(self):
        self.db.execute(service_host_zone.insert().values(service_id=3, host_zone_id=2))
        self.db.get(HostZone, 2).max_account = 10
        self.db.commit()
        waiting = self.paid_order(service_id=1)
        free = self.paid_order(service_id=3, user_id=2)

        self.admin.side_effect = requests.exceptions.ConnectionError("down")
        self.run_jobs()
        self.assertEqual(self.waiting_notices(), [])
        self.assertEqual(self.status(free), OrderStatus.completed)

        self.admin.side_effect = None
        self.admin.reset_mock()
        self.run_jobs(3)
        self.assertEqual(len(self.waiting_notices()), 1)
        self.assertEqual(self.admin.call_count, 1)
        self.assertEqual(self.status(waiting), OrderStatus.paid)

    def test_a_processing_error_with_an_unreachable_admin_does_not_stop_the_next_order(
        self,
    ):
        self.db.get(HostZone, 1).max_account = 10
        self.db.commit()
        first = self.paid_order()
        second = self.paid_order(user_id=2)
        calls = []

        def create(db, db_user, account, db_host_zone):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("x-ui down")
            return self._create(db, db_user, account, db_host_zone)

        order_jobs.create_account.side_effect = create
        self.admin.side_effect = requests.exceptions.ConnectionError("down")
        self.run_jobs()

        done = [self.status(i) == OrderStatus.completed for i in (first, second)]
        self.assertEqual(sorted(done), [False, True])
