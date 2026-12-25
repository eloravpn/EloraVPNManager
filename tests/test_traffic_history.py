"""Traffic history is a log: resets, renewals and deletions must not erase it."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from src.accounts import service
from src.accounts.models import Account, AccountUsedTraffic
from src.accounts.schemas import AccountUedTrafficTrunc
from src.hosts.models import HostZone
from src.jobs import order_jobs
from src.notification.models import Notification
from src.notification.schemas import NotificationType
from src.users.models import User
from src.users.service import remove_user
from tests.test_phase1_jobs_capacity import _Db
from tests.test_phase3_jobs import _Case


class TrafficHistoryTest(_Case):
    def setUp(self):
        super().setUp()
        self.acc = self.account(used_traffic=30)
        service.create_account_used_traffic(self.db, self.acc, download=20, upload=10)

    def history(self):
        self.db.expire_all()
        return self.db.query(AccountUsedTraffic).all()

    def test_reset_keeps_history_and_clears_counter_and_warnings(self):
        self.db.add(
            Notification(
                user_id=1,
                account_id=self.acc.id,
                message="80%",
                type=NotificationType.used_traffic,
            )
        )
        self.db.commit()

        service.reset_traffic(self.db, self.acc)

        self.assertEqual([(r.download, r.upload) for r in self.history()], [(20, 10)])
        self.assertEqual(self.acc.used_traffic, 0)
        self.assertEqual(self.notifications(account_id=self.acc.id), [])

    def test_renewal_keeps_history(self):
        self.acc.enable = False
        self.paid_order(self.acc)

        with (
            patch.object(order_jobs, "GetDB", _Db(self.db)),
            patch.object(order_jobs, "utils", MagicMock()),
        ):
            order_jobs.process_paid_orders()

        self.assertEqual(len(self.history()), 1)
        self.assertTrue(self.acc.enable)
        self.assertEqual(self.acc.used_traffic, 0)

    def test_account_deletion_keeps_history(self):
        account_id = self.acc.id

        service.remove_account(self.db, self.acc)

        self.assertIsNone(self.db.get(Account, account_id))
        self.assertEqual([r.account_id for r in self.history()], [account_id])

    def test_user_deletion_keeps_history(self):
        account_id = self.acc.id

        remove_user(self.db, self.db.get(User, 1))

        self.assertIsNone(self.db.get(Account, account_id))
        self.assertEqual([r.account_id for r in self.history()], [account_id])

    def test_row_keeps_the_zone_it_was_used_in(self):
        self.db.add(HostZone(id=2, name="other", max_account=100))
        self.acc.host_zone_id = 2
        self.db.commit()
        service.create_account_used_traffic(self.db, self.acc, download=1, upload=1)

        self.assertEqual([r.host_zone_id for r in self.history()], [1, 2])

    def test_account_total_respects_the_day_range(self):
        self.db.add(
            AccountUsedTraffic(
                account_id=self.acc.id,
                download=100,
                upload=100,
                created_at=datetime.utcnow() - timedelta(days=5),
            )
        )
        self.db.commit()

        recent = service.get_account_used_traffic(self.db, self.acc, delta=3)
        everything = service.get_account_used_traffic(self.db, self.acc, delta=0)

        self.assertEqual((recent.download, recent.upload), (20, 10))
        self.assertEqual((everything.download, everything.upload), (120, 110))

    def test_account_without_traffic_totals_zero(self):
        total = service.get_account_used_traffic(self.db, self.account(), delta=3)
        self.assertEqual((total.download, total.upload), (0, 0))

    def test_report_days_are_tehran_days_and_hours_stay_utc(self):
        # SQLite has neither function; these do what PostgreSQL does here
        raw = self.db.connection().connection.driver_connection
        raw.create_function(
            "timezone",
            2,
            lambda zone, value: (
                value
                if zone == "UTC"
                else str(datetime.fromisoformat(value) + timedelta(hours=3, minutes=30))
            ),
        )
        raw.create_function(
            "date_trunc",
            2,
            lambda unit, value: (
                value[:10] + " 00:00:00" if unit == "day" else value[:13] + ":00:00"
            ),
        )
        account = self.account()
        for hour, minute in ((20, 15), (20, 45)):  # 23:45 and 00:15 in Tehran
            self.db.add(
                AccountUsedTraffic(
                    account_id=account.id,
                    download=1,
                    upload=0,
                    created_at=datetime(2026, 12, 5, hour, minute),
                )
            )
        self.db.commit()

        def dates(trunc, **period):
            rows = service.get_account_used_traffic_report(
                self.db, account.id, trunc=trunc, **period
            )
            return [row.date for row in rows]

        day = AccountUedTrafficTrunc.DAY
        self.assertEqual(dates(day), [datetime(2026, 12, 6), datetime(2026, 12, 5)])
        self.assertEqual(
            dates(day, start_date=datetime(2026, 12, 5, 20, 30)),
            [datetime(2026, 12, 6)],
        )
        self.assertEqual(
            dates(AccountUedTrafficTrunc.HOUR), [datetime(2026, 12, 5, 20)]
        )


if __name__ == "__main__":
    unittest.main()
