"""Phase 3B: S-08 free services marked as tests, N-03 last-day reminder,
N-04 warning before removal, B-07 one message for "charged" and "order paid"."""

import unittest
import uuid
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from sqlalchemy.orm import sessionmaker

from src import config
from src.accounts.models import Account, AccountUsedTraffic
from src.commerce import service as commerce_service
from src.commerce.models import Order, Service, Transaction, service_host_zone
from src.commerce.schemas import (
    OrderCreate,
    OrderStatus,
    PaymentWithOrderCreate,
    TransactionCreate,
    TransactionType,
)
from src.hosts.models import HostZone
from src.jobs import account_jobs, notification_jobs, order_jobs
from src.middleware.x_ui import MHSANAEI
from src.notification.models import Notification
from src.notification.schemas import (
    NotificationExpireTimeLevel,
    NotificationStatus,
    NotificationType,
)
from src.users.models import User
from tests.discount_db import make_engine
from tests.test_phase1_jobs_capacity import _Db

RENEW_LABEL = "تمدید یا رزرو بسته"


class _Case(unittest.TestCase):
    """In-memory database with a user (id 1) and a service (id 1, "<Gold>")."""

    def setUp(self):
        self.engine = make_engine([AccountUsedTraffic.__table__])
        self.addCleanup(self.engine.dispose)
        # like production: rows expire on commit
        self.db = sessionmaker(bind=self.engine)()
        self.addCleanup(self.db.close)
        self.db.add_all(
            [
                HostZone(id=1, name="zone", max_account=100),
                User(id=1, username="user_one", first_name="Ali", balance=250000),
                Service(
                    id=1,
                    name="<Gold>",
                    duration=30,
                    data_limit=0,
                    ip_limit=1,
                    price=100000,
                    discount=0,
                ),
                Service(id=2, name="Free", duration=3, data_limit=0, ip_limit=1),
            ]
        )
        self.db.flush()
        for service_id in (1, 2):
            self.db.execute(
                service_host_zone.insert().values(service_id=service_id, host_zone_id=1)
            )
        self.db.commit()
        self._seq = 0

    def account(self, **fields):
        self._seq += 1
        defaults = dict(
            user_id=1,
            host_zone_id=1,
            uuid=str(uuid.UUID(int=self._seq)),
            email=f"acc{self._seq}",
            enable=True,
            service_title="<Gold>",
            data_limit=0,
            used_traffic=0,
        )
        defaults.update(fields)
        account = Account(**defaults)
        self.db.add(account)
        self.db.commit()
        return account

    def paid_order(self, account=None, service_id=1, status=OrderStatus.paid):
        order = Order(
            user_id=1,
            service_id=service_id,
            account_id=None if account is None else account.id,
            status=status,
            duration=30,
            data_limit=0,
            ip_limit=1,
            total=1000,
        )
        self.db.add(order)
        self.db.commit()
        return order

    def notifications(self, **filters):
        return self.db.query(Notification).filter_by(**filters).all()


# ---- S-08 ---------------------------------------------------------------


class TestAccountEmailTest(_Case):
    def setUp(self):
        super().setUp()
        self.created = []
        self.modified = []

        def create(db, db_user, account, db_host_zone):
            self.created.append(account.email)
            return self.account(email=account.email)

        def update(db, db_account, modify, db_host_zone):
            self.modified.append(modify.email)
            db_account.enable = True
            db.commit()
            return db_account

        for target, new in (
            (order_jobs, {"GetDB": _Db(self.db)}),
            (order_jobs, {"create_account": MagicMock(side_effect=create)}),
            (order_jobs, {"update_account": MagicMock(side_effect=update)}),
            (order_jobs, {"reset_traffic": MagicMock()}),
            (order_jobs.utils, {"send_message_to_admin": MagicMock()}),
        ):
            patcher = patch.multiple(target, **new)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_with_test_service(self, test_service_id, service_id):
        self.paid_order(service_id=service_id)
        with patch.object(config, "TEST_SERVICE_ID", test_service_id):
            order_jobs.process_paid_orders()
        self.assertEqual(len(self.created), 1)
        return self.created[0]

    def test_free_service_gets_the_test_prefix(self):
        email = self.run_with_test_service(2, 2)
        self.assertTrue(email.startswith(config.TEST_ACCOUNT_EMAIL_PREFIX))
        self.assertEqual(len(email), len(config.TEST_ACCOUNT_EMAIL_PREFIX) + 6)
        self.assertTrue(self.db.query(Account).filter_by(email=email).one().is_test)

    def test_paid_service_keeps_the_plain_email(self):
        email = self.run_with_test_service(2, 1)
        self.assertEqual(len(email), 6)
        self.assertFalse(email.startswith(config.TEST_ACCOUNT_EMAIL_PREFIX))

    def test_test_service_id_zero_marks_nothing(self):
        email = self.run_with_test_service(0, 2)
        self.assertEqual(len(email), 6)

    def test_an_existing_account_is_never_renamed(self):
        old = self.account(enable=False, email="plainname")
        self.paid_order(account=old, service_id=2)
        with patch.object(config, "TEST_SERVICE_ID", 2):
            order_jobs.process_paid_orders()
        self.assertEqual(self.modified, ["plainname"])
        self.assertEqual(self.created, [])

    def test_an_order_canceled_at_the_last_moment_is_not_delivered(self):
        self.paid_order(service_id=1)
        self.paid_order(account=self.account(enable=False, email="old"), service_id=1)
        with patch.object(order_jobs, "start_delivery", return_value=False) as start:
            order_jobs.process_paid_orders()
        self.assertEqual(start.call_count, 2)
        self.assertEqual((self.created, self.modified), ([], []))
        order_jobs.reset_traffic.assert_not_called()

    def test_a_failed_delivery_can_be_canceled(self):
        order = self.paid_order(service_id=1)
        order_jobs.create_account.side_effect = RuntimeError
        order_jobs.process_paid_orders()
        self.db.refresh(order)
        self.assertEqual(order.status, OrderStatus.paid)
        self.assertIsNone(order.delivery_started_at)

    def test_the_x_ui_name_round_trips(self):
        email = self.run_with_test_service(2, 2)
        client_name = MHSANAEI.get_account_email_prefix(7, email)
        self.assertEqual(MHSANAEI.get_account_real_email(client_name), email)


# ---- N-03 and S-08 reminders --------------------------------------------

NOW = datetime(2026, 12, 15, 12, 0, 0)


class _ReminderCase(_Case):
    def setUp(self):
        super().setUp()
        patcher = patch.object(notification_jobs, "GetDB", _Db(self.db))
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(
            notification_jobs.auto_service, "covered_accounts", return_value=set()
        )
        self.covered = patcher.start()
        self.addCleanup(patcher.stop)

    def remind(self, now=NOW):
        with patch.object(notification_jobs.auto_service, "run"):
            notification_jobs.expire_time_notification_job(now=now)

    def levels(self):
        return sorted(
            n.level for n in self.notifications(type=NotificationType.expire_time)
        )


class TestExpireReminders(_ReminderCase):
    THREE = NotificationExpireTimeLevel.three_day.value
    ONE = NotificationExpireTimeLevel.one_day.value

    def test_two_and_a_half_days_gets_the_three_day_reminder_only(self):
        self.account(expired_at=NOW + timedelta(days=2, hours=12))
        self.remind()
        self.assertEqual(self.levels(), [self.THREE])

    def test_twenty_hours_gets_the_last_day_reminder_only(self):
        self.account(expired_at=NOW + timedelta(hours=20))
        self.remind()
        self.assertEqual(self.levels(), [self.ONE])
        text = self.notifications()[0].message
        self.assertNotIn("3", text)
        self.assertIn("&lt;Gold&gt;", text)

    def test_the_last_day_text_differs_from_the_three_day_text(self):
        self.account(expired_at=NOW + timedelta(hours=20))
        self.account(expired_at=NOW + timedelta(days=2))
        self.remind()
        by_level = {n.level: n.message for n in self.notifications()}
        self.assertNotEqual(by_level[self.THREE], by_level[self.ONE])

    def test_the_windows_do_not_overlap_at_one_day(self):
        self.account(expired_at=NOW + timedelta(days=1))
        self.remind()
        self.assertEqual(self.levels(), [self.THREE])

    def test_an_expired_or_far_service_gets_nothing(self):
        self.account(expired_at=NOW - timedelta(hours=1))
        self.account(expired_at=NOW + timedelta(days=3))
        self.account(expired_at=None)
        self.remind()
        self.assertEqual(self.levels(), [])

    def test_a_paid_reserve_gets_no_reminder(self):
        account = self.account(expired_at=NOW + timedelta(hours=20))
        self.paid_order(account=account)
        other = self.account(expired_at=NOW + timedelta(days=2))
        self.paid_order(account=other)
        self.remind()
        self.assertEqual(self.levels(), [])

    def test_covered_account_skips_three_day_but_not_last_day(self):
        three = self.account(expired_at=NOW + timedelta(days=2))
        last = self.account(expired_at=NOW + timedelta(hours=20))
        self.covered.return_value = {three.id, last.id}
        self.remind()
        notices = self.notifications()
        self.assertEqual([(n.account_id, n.level) for n in notices], [(last.id, 4)])

    def test_test_accounts_get_no_reminders(self):
        self.account(email="test_abc", expired_at=NOW + timedelta(hours=20))
        self.account(email="test_def", expired_at=NOW + timedelta(days=2))
        self.account(email="test_ghi", data_limit=100, used_traffic=85)
        self.remind()
        notification_jobs.used_traffic_notification_job()
        self.assertEqual(self.notifications(), [])

    def test_an_ordinary_email_starting_with_test_is_not_a_test(self):
        self.account(email="testimony", expired_at=NOW + timedelta(hours=20))
        self.remind()
        self.assertEqual(self.levels(), [self.ONE])

    def test_each_level_goes_out_once_per_account(self):
        account = self.account(expired_at=NOW + timedelta(days=2, hours=1))
        self.remind(NOW)
        self.remind(NOW + timedelta(hours=3))
        self.assertEqual(self.levels(), [self.THREE])
        # a day and a half later the same service is in the last-day window
        self.remind(NOW + timedelta(days=2))
        self.remind(NOW + timedelta(days=2, hours=3))
        self.assertEqual(self.levels(), [self.THREE, self.ONE])
        self.assertEqual({n.account_id for n in self.notifications()}, {account.id})

    def test_both_reminders_keep_the_renew_button(self):
        self.account(expired_at=NOW + timedelta(hours=20))
        self.account(expired_at=NOW + timedelta(days=2))
        self.remind()
        for notice in self.notifications():
            self.assertIn(RENEW_LABEL, notice.keyboard[0][0]["text"])

    def test_a_failure_in_one_reminder_does_not_stop_the_other(self):
        with patch.object(
            notification_jobs,
            "days_to_expire_notification_job",
            side_effect=[RuntimeError("boom"), None],
        ) as job:
            with patch.object(notification_jobs.auto_service, "run"):
                notification_jobs.expire_time_notification_job(now=NOW)
        self.assertEqual(job.call_count, 2)

    def test_the_direct_zero_to_three_call_still_sends_the_three_day_reminder(self):
        self.account(expired_at=NOW + timedelta(days=2))
        notification_jobs.days_to_expire_notification_job(0, 3, now=NOW)
        self.assertEqual(self.levels(), [self.THREE])


class TestServiceEndedNotice(_ReminderCase):
    def test_a_test_account_still_gets_the_service_ended_notice(self):
        patcher = patch.object(account_jobs, "GetDB", _Db(self.db))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.account(
            email="test_abc", expired_at=datetime.utcnow() - timedelta(minutes=5)
        )
        account_jobs.review_accounts()
        notices = self.notifications(type=NotificationType.account)
        self.assertEqual(len(notices), 1)
        self.assertIsNone(notices[0].keyboard)


# ---- N-04 ---------------------------------------------------------------

LAST_DAYS = 7
MARKER = account_jobs.REMOVAL_WARNING_MARKER


class TestRemovalWarning(_Case):
    def setUp(self):
        super().setUp()
        patcher = patch.object(account_jobs, "GetDB", _Db(self.db))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.now = datetime.utcnow()

    def disabled(self, days=10, **fields):
        fields.setdefault("modified_at", self.now - timedelta(days=days))
        return self.account(enable=False, **fields)

    def run_job(self, later=timedelta(0)):
        account_jobs.remove_disabled_accounts(LAST_DAYS, now=self.now + later)

    def warnings(self, account=None):
        query = self.db.query(Notification).filter(Notification.details == MARKER)
        if account is not None:
            query = query.filter(Notification.account_id == account.id)
        return query.all()

    def exists(self, account_id):
        self.db.expire_all()
        return self.db.get(Account, account_id) is not None

    def settle(self, status=NotificationStatus.sent):
        for notice in self.warnings():
            notice.status = status
        self.db.commit()

    def test_first_run_warns_and_keeps_the_account(self):
        account = self.disabled(user_title="mine")
        account_id = account.id
        self.run_job()
        self.assertTrue(self.exists(account_id))
        (warning,) = self.warnings()
        self.assertEqual(warning.account_id, account_id)
        self.assertEqual(warning.type, NotificationType.account)
        self.assertEqual(warning.status, NotificationStatus.pending)
        self.assertTrue(warning.approve)
        self.assertIn("&lt;Gold&gt;", warning.message)
        self.assertIn(account.email, warning.message)
        self.assertIn(RENEW_LABEL, warning.keyboard[0][0]["text"])

    def test_a_later_run_removes_it_and_the_order_stays(self):
        account = self.disabled()
        order = self.paid_order(account=account, status=OrderStatus.completed)
        account_id, order_id = account.id, order.id
        self.run_job()
        self.settle()
        self.run_job(later=timedelta(days=1, minutes=1))
        self.assertFalse(self.exists(account_id))
        self.assertEqual(self.warnings(), [])
        kept = self.db.get(Order, order_id)
        self.assertIsNotNone(kept)
        self.assertIsNone(kept.account_id)

    def test_nothing_is_removed_or_sent_twice_inside_the_day(self):
        account = self.disabled()
        account_id = account.id
        for hours in (0, 1, 12, 23):
            self.run_job(later=timedelta(hours=hours))
            self.settle()
        self.assertTrue(self.exists(account_id))
        self.assertEqual(len(self.warnings()), 1)

    def test_a_pending_warning_blocks_removal(self):
        account = self.disabled()
        account_id = account.id
        self.run_job()
        self.run_job(later=timedelta(days=3))
        self.assertTrue(self.exists(account_id))
        self.assertEqual(len(self.warnings()), 1)

    def test_a_failed_warning_still_counts(self):
        account = self.disabled()
        account_id = account.id
        self.run_job()
        self.settle(NotificationStatus.failed)
        self.run_job(later=timedelta(days=1, minutes=1))
        self.assertFalse(self.exists(account_id))

    def test_an_account_not_disabled_long_enough_is_left_alone(self):
        self.disabled(days=3)
        self.run_job()
        self.assertEqual(self.warnings(), [])

    def test_renewed_and_ended_again_gets_a_new_warning(self):
        account = self.disabled(days=10)
        old = Notification(
            account_id=account.id,
            user_id=1,
            type=NotificationType.account,
            message="old",
            details=MARKER,
            status=NotificationStatus.sent,
            created_at=self.now - timedelta(days=40),
        )
        self.db.add(old)
        self.db.commit()
        account_id = account.id
        self.run_job()
        self.assertTrue(self.exists(account_id))
        self.assertEqual(len(self.warnings()), 2)
        self.settle()
        self.run_job(later=timedelta(days=1, minutes=1))
        self.assertFalse(self.exists(account_id))

    def test_a_reserve_is_neither_warned_nor_removed(self):
        account = self.disabled()
        self.paid_order(account=account)
        test_one = self.disabled(email="test_held")
        self.paid_order(account=test_one)
        ids = (account.id, test_one.id)
        self.run_job()
        self.run_job(later=timedelta(days=5))
        self.assertEqual(self.warnings(), [])
        self.assertTrue(all(self.exists(i) for i in ids))

    def test_a_test_account_keeps_todays_rule_without_a_warning(self):
        account = self.disabled(days=1, email="test_abc")
        account_id = account.id
        self.run_job()
        self.assertFalse(self.exists(account_id))
        self.assertEqual(self.warnings(), [])

    def test_one_failing_delete_does_not_stop_the_next(self):
        first, second = self.disabled(), self.disabled()
        first_id, second_id = first.id, second.id
        self.run_job()
        self.settle()
        # the failure leaves a half-done write behind, as a real one would
        real = account_jobs.remove_account

        def flaky(db, db_account):
            if db_account.id == first_id:
                db.query(Notification).filter(
                    Notification.account_id == first_id
                ).delete()
                raise RuntimeError("secret-uuid-text")
            return real(db=db, db_account=db_account)

        with patch.object(account_jobs, "remove_account", side_effect=flaky):
            with patch.object(account_jobs, "logger") as log:
                self.run_job(later=timedelta(days=1, minutes=1))
        self.assertTrue(self.exists(first_id))
        self.assertFalse(self.exists(second_id))
        # the rolled-back delete left the first warning in place
        self.assertEqual(len(self.warnings(first)), 1)
        logged = " ".join(str(call) for call in log.error.call_args_list)
        self.assertIn(str(first_id), logged)
        self.assertIn("RuntimeError", logged)
        self.assertNotIn("secret-uuid-text", logged)

    def test_an_account_enabled_after_the_list_was_read_is_left_alone(self):
        first, second = self.disabled(), self.disabled()
        first_id, second_id = first.id, second.id
        self.run_job()
        self.settle()
        real = account_jobs.get_reserved_order

        def renewed_meanwhile(db, account_id, *args):
            # another session enables the second account while the loop is on the first
            if account_id == first_id:
                with sessionmaker(bind=self.engine)() as other:
                    other.query(Account).filter(Account.id == second_id).update(
                        {"enable": True}
                    )
                    other.commit()
            return real(db, account_id, *args)

        with patch.object(account_jobs, "get_reserved_order", renewed_meanwhile):
            self.run_job(later=timedelta(days=1, minutes=1))
        self.assertFalse(self.exists(first_id))
        self.assertTrue(self.exists(second_id))

    def test_an_account_deleted_meanwhile_does_not_stop_the_next(self):
        first, second = self.disabled(), self.disabled()
        first_id, second_id = first.id, second.id
        self.run_job()
        self.settle()
        real = account_jobs.get_reserved_order

        def gone_meanwhile(db, account_id, *args):
            if account_id == first_id:
                with sessionmaker(bind=self.engine)() as other:
                    other.query(Notification).filter(
                        Notification.account_id == second_id
                    ).delete()
                    other.query(Account).filter(Account.id == second_id).delete()
                    other.commit()
            return real(db, account_id, *args)

        # a third account after the deleted one must still be handled
        third = self.disabled()
        third_id = third.id
        self.run_job()
        self.settle()
        with patch.object(account_jobs, "get_reserved_order", gone_meanwhile):
            self.run_job(later=timedelta(days=1, minutes=1))
        self.assertFalse(self.exists(first_id))
        self.assertFalse(self.exists(second_id))
        self.assertFalse(self.exists(third_id))

    def test_one_failing_warning_does_not_stop_the_others(self):
        first, second = self.disabled(), self.disabled()
        first_id, second_id = first.id, second.id
        real = account_jobs.create_notification

        def flaky(db, **kwargs):
            if kwargs["db_account"].id == first_id:
                raise RuntimeError("boom")
            return real(db=db, **kwargs)

        with patch.object(account_jobs, "create_notification", side_effect=flaky):
            self.run_job()
        self.assertEqual(len(self.warnings()), 1)
        self.assertEqual(self.warnings()[0].account_id, second_id)
        self.assertTrue(self.exists(first_id) and self.exists(second_id))


# ---- B-07 ---------------------------------------------------------------


class TestPurchaseMessages(_Case):
    def balance(self):
        self.db.expire_all()
        return self.db.get(User, 1).balance

    def texts(self):
        return [n.message for n in self.notifications()]

    def buy(self):
        return commerce_service.create_order(
            db=self.db,
            db_user=self.db.get(User, 1),
            db_service=self.db.get(Service, 1),
            order=OrderCreate(user_id=1, status=OrderStatus.paid),
        )

    def test_a_purchase_sends_two_messages_with_the_right_balance(self):
        order = self.buy()
        paid = self.texts()
        self.assertEqual(len(paid), 1)
        self.assertEqual(self.balance(), 150000)
        for expected in (
            "&lt;Gold&gt;",
            f"<code>{order.id}</code>",
            "100,000",
            "150,000",
        ):
            self.assertIn(expected, paid[0])

        account = self.account()
        commerce_service.update_order_status(
            db=self.db,
            db_order=order,
            db_account=account,
            status=OrderStatus.completed,
        )
        texts = self.texts()
        self.assertEqual(len(texts), 2)
        self.assertIn("انجام شد", texts[1])
        # the money rows are unchanged: one withdrawal of the order total
        rows = self.db.query(Transaction).all()
        self.assertEqual([r.amount for r in rows], [-100000])
        self.assertEqual(self.balance(), 150000)

    def test_the_admin_copy_is_one_message_too(self):
        self.buy()
        self.assertEqual([n.send_to_admin for n in self.notifications()], [True])

    def test_a_free_order_sends_no_paid_message(self):
        commerce_service.create_order(
            db=self.db,
            db_user=self.db.get(User, 1),
            db_service=self.db.get(Service, 2),
            order=OrderCreate(user_id=1, status=OrderStatus.paid),
        )
        self.assertEqual(self.texts(), [])
        self.assertEqual(self.balance(), 250000)

    def test_payment_with_order_sends_deposit_and_one_order_message(self):
        service = self.db.get(Service, 1)
        payload = PaymentWithOrderCreate(
            user_id=1, service_id=1, order_status=OrderStatus.paid
        )
        commerce_service.create_payment_with_order(
            db=self.db,
            db_user=self.db.get(User, 1),
            payload=payload,
            db_service=service,
        )
        texts = self.texts()
        self.assertEqual(len(texts), 2)
        deposit, paid = texts
        self.assertIn("➕", deposit)
        self.assertIn("100,000", deposit)
        self.assertIn("&lt;Gold&gt;", paid)
        self.assertIn("100,000", paid)
        self.assertEqual(self.balance(), 250000)
        # the balance shown is the final one, after both movements
        self.assertIn("250,000", paid)
        self.assertIn("250,000", deposit)

    def test_other_transactions_keep_their_messages(self):
        user = self.db.get(User, 1)
        for kind, amount in (
            (TransactionType.payment, 5000),  # top-up
            (TransactionType.bonus, 700),  # bonus
            (TransactionType.order, -300),  # admin entry
        ):
            commerce_service.create_transaction(
                db=self.db,
                db_user=user,
                transaction=TransactionCreate(
                    user_id=1, description="desc", amount=amount, type=kind
                ),
            )
        texts = self.texts()
        self.assertEqual(len(texts), 3)
        self.assertTrue(texts[0].lstrip().startswith("➕"))
        self.assertIn("5,000", texts[0])
        self.assertIn("700", texts[1])
        self.assertTrue(texts[2].lstrip().startswith("➖"))
        self.assertIn("300", texts[2])
        for text in texts:
            self.assertIn("💰", text)

    def test_a_cancel_sends_one_message_with_the_refund(self):
        order = self.buy()
        before = len(self.texts())
        commerce_service.cancel_order(self.db, order)
        texts = self.texts()
        self.assertEqual(len(texts), before + 1)
        self.assertTrue(texts[-1].lstrip().startswith("❌"))
        self.assertIn("250,000", texts[-1])


if __name__ == "__main__":
    unittest.main()
