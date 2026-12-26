import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from sqlalchemy import text, update
from telebot.apihelper import ApiTelegramException

import tests.topup_db  # noqa: F401  the log stays away from the .env database
import src.activity.service as activity
from src.accounts.models import Account
from src.activity.models import ActivityLog
from src.commerce.models import Order
from src.commerce.schemas import OrderStatus
from src.hosts.models import HostZone
from src.jobs import account_jobs, ledger_jobs, order_jobs
from src.telegram import utils
from src.users.models import User
from tests.test_phase1_jobs_capacity import _Db
from tests.test_phase3_jobs import _Case


class JobsCase(_Case):
    def setUp(self):
        super().setUp()
        for target, name, new in (
            (order_jobs, "GetDB", _Db(self.db)),
            (account_jobs, "GetDB", _Db(self.db)),
            (ledger_jobs, "GetDB", _Db(self.db)),
            (activity, "GetDB", _Db(self.db)),
            (account_jobs, "clean_up_inbounds", lambda: None),
        ):
            patcher = patch.object(target, name, new)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch("src.telegram.utils.send_message_to_admin")
        self.alert = patcher.start()
        self.addCleanup(patcher.stop)

    def rows(self, job, *actions):
        """The entries in order; every one is from `job` and has no account UUID."""
        self.db.expire_all()
        rows = self.db.query(ActivityLog).order_by(ActivityLog.id).all()
        self.assertEqual([r.action for r in rows], list(actions))
        for row in rows:
            self.assertEqual((row.actor_type, row.actor_name), ("system", job))
            self.assertNotIn("0000-0000", f"{row.summary}{row.details}")
        return rows

    def ban(self, banned):
        self.db.execute(update(User).where(User.id == 1).values(banned=banned))
        self.db.commit()


class AlertTest(unittest.TestCase):
    def test_says_whether_it_was_sent(self):
        refused = ApiTelegramException(
            "sendMessage", None, {"error_code": 429, "description": "Too Many"}
        )
        with patch.object(utils.directory, "recipients", return_value=[1]):
            for bot, sent in (
                (MagicMock(), True),
                (MagicMock(**{"send_message.side_effect": refused}), False),
                (None, False),
            ):
                with patch.object(utils, "bot", bot):
                    self.assertIs(utils.send_message_to_admin("x"), sent)


class OrdersTest(JobsCase):
    def test_a_new_purchase(self):
        order = self.paid_order()
        order_jobs.process_paid_orders()
        created, completed = self.rows("orders", "account.created", "order.completed")
        account = self.db.query(Account).one()
        self.assertEqual((created.user_id, created.account_id), (1, account.id))
        self.assertIn(account.email, created.summary)
        self.assertEqual(completed.order_id, order.id)

    def test_a_renewal(self):
        account = self.account(enable=False, data_limit=5)
        order = self.paid_order(account=account)
        order_jobs.process_paid_orders()
        extended, _ = self.rows("orders", "account.extended", "order.completed")
        self.assertEqual(
            (extended.user_id, extended.account_id, extended.order_id),
            (1, account.id, order.id),
        )
        changed = extended.details["changed"]
        self.assertEqual(changed["enable"], [False, True])
        self.assertEqual(changed["data_limit"], [5, 0])
        self.assertIn("expired_at", changed)

    def run_failing(self, runs=1):
        with patch.object(order_jobs, "create_account", side_effect=KeyError("secret")):
            for _ in range(runs):
                order_jobs.process_paid_orders()

    def test_a_stuck_order_is_reported_once_a_day(self):
        order = self.paid_order()
        self.run_failing(runs=5)
        (row,) = self.rows("orders", "order.failed")
        self.assertEqual(self.alert.call_count, 1)
        self.assertEqual(row.details.pop("alerted"), True)
        self.assertIn(str(order.id), str(self.alert.call_args))
        self.assertEqual(
            (row.order_id, row.user_id, row.result, row.details),
            (order.id, 1, "failed", {"reason": "KeyError"}),
        )
        row.created_at -= timedelta(hours=25)
        self.db.commit()
        self.run_failing(runs=2)
        self.rows("orders", "order.failed", "order.failed")
        self.assertEqual(self.alert.call_count, 2)

    def test_two_stuck_orders_are_reported_apart(self):
        ids = {self.paid_order().id, self.paid_order().id}
        self.run_failing(runs=2)
        rows = self.rows("orders", "order.failed", "order.failed")
        self.assertEqual({r.order_id for r in rows}, ids)
        self.assertEqual(self.alert.call_count, 2)

    def test_an_alert_that_was_not_sent_is_tried_again(self):
        self.paid_order()
        self.alert.side_effect = OSError
        self.run_failing(runs=2)
        (row,) = self.rows("orders", "order.failed")  # in the log all the same
        self.assertEqual(row.details["alerted"], False)
        self.alert.side_effect = None
        self.run_failing(runs=2)
        self.rows("orders", "order.failed", "order.failed")
        self.assertEqual(self.alert.call_count, 3)

    def test_an_alert_that_telegram_refused_is_logged_once_and_tried_again(self):
        self.paid_order()
        self.alert.return_value = False
        self.run_failing(runs=3)
        self.rows("orders", "order.failed")
        self.assertEqual(self.alert.call_count, 3)
        self.alert.return_value = True
        self.run_failing(runs=3)
        self.rows("orders", "order.failed", "order.failed")
        self.assertEqual(self.alert.call_count, 4)

    def test_the_alert_is_sent_without_a_working_log(self):
        order = self.paid_order()
        with patch.object(activity, "_add", side_effect=RuntimeError):  # no writing
            self.run_failing()
        self.assertEqual(self.alert.call_count, 1)
        self.db.execute(text("DROP TABLE activity_log"))  # no reading either
        self.db.commit()
        self.run_failing()
        self.assertEqual(self.alert.call_count, 2)
        self.db.expire_all()
        self.assertEqual(self.db.get(Order, order.id).status, OrderStatus.paid)

    def test_waiting_for_capacity_once(self):
        order = self.paid_order()
        self.db.get(HostZone, 1).max_account = 0
        self.db.commit()
        for _ in range(3):
            order_jobs.process_paid_orders()
        (row,) = self.rows("orders", "order.waiting_capacity")
        self.assertEqual((row.order_id, row.user_id), (order.id, 1))


class AccountsTest(JobsCase):
    def test_ended_by_time_and_by_traffic(self):
        by_time = self.account(expired_at=datetime.utcnow() - timedelta(days=2))
        by_traffic = self.account(data_limit=10, used_traffic=10)
        self.account()
        for _ in range(2):
            account_jobs.run_review_account_jobs()
        rows = self.rows("account review", "account.expired", "account.expired")
        self.assertEqual(
            {(r.account_id, r.user_id, r.details["reason"]) for r in rows},
            {(by_time.id, 1, "time"), (by_traffic.id, 1, "traffic")},
        )

    def test_ban_and_lift(self):
        account = self.account()
        self.ban(True)
        account_jobs.run_review_account_jobs()
        self.ban(False)
        account_jobs.run_review_account_jobs()
        rows = self.rows("account review", "account.disabled", "account.enabled")
        self.assertEqual(
            [(r.account_id, r.details["reason"]) for r in rows],
            [(account.id, "customer banned"), (account.id, "ban lifted")],
        )

    def test_removal(self):
        old = datetime.utcnow() - timedelta(days=900)
        account = self.account(email="test_a", enable=False, modified_at=old)
        account_id = account.id
        account_jobs.run_remove_disabled_accounts_jobs()
        (row,) = self.rows("account removal", "account.deleted")
        self.assertEqual((row.account_id, row.user_id), (account_id, 1))
        self.assertIn("test_a", row.summary)


class LedgerTest(JobsCase):
    def test_a_mismatch(self):
        order = self.paid_order()
        order.service_id = None
        self.db.commit()
        ledger_jobs.check_ledger()  # the balance of 250,000 has no transactions
        self.alert.assert_called_once()
        (row,) = self.rows("ledger check", "ledger.mismatch")
        self.assertEqual(
            (row.result, row.details), ("failed", {"balances": 1, "orders": 1})
        )

    def test_a_mismatch_is_logged_when_telegram_is_down(self):
        self.alert.side_effect = OSError
        ledger_jobs.check_ledger()
        self.rows("ledger check", "ledger.mismatch")

    def test_clean_books(self):
        self.db.get(User, 1).balance = 0
        self.db.commit()
        ledger_jobs.check_ledger()
        self.alert.assert_not_called()
        self.rows("ledger check")
