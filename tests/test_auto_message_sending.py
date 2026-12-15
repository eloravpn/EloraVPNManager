import unittest
from datetime import datetime, timedelta
from unittest import mock

from src.accounts.models import Account
from src.auto_message import service as auto_service
from src.auto_message.audience import Match
from src.auto_message.models import AutoMessage, AutoMessageSend
from src.auto_message.schemas import AutoMessageKind as K
from src.commerce.schemas import OrderStatus
from src.discount import service as discount_service
from src.discount.models import DiscountCode
from src.jobs import auto_message_jobs, notification_jobs
from src.notification.models import Notification
from src.notification.schemas import (
    NotificationStatus,
    NotificationType,
)
from tests.auto_message_db import AutoMessageTestCase
from tests.discount_db import NOW

D = timedelta(days=1)


class FakeGetDB:
    def __init__(self, session):
        self.session = session

    def __enter__(self):
        return self.session

    def __exit__(self, *exc):
        return False


class Sending(AutoMessageTestCase):
    def setUp(self):
        super().setUp()
        self.offer = self.personal_offer()
        self.configure(K.win_back)
        self.configure(K.renew_early)
        self.db.commit()

    def configure(self, kind, **fields):
        row = self.db.get(AutoMessage, kind)
        if row is None:
            row = self.setting(kind, offer_id=self.offer.id)
            self.db.add(row)
        for key, value in fields.items():
            setattr(row, key, value)
        self.db.flush()
        return row

    def lapsed(self, ended_ago=40 * D, **fields):
        user = self.make_user()
        for key, value in fields.items():
            setattr(user, key, value)
        self.buy(user, NOW - ended_ago - 30 * D, duration=30)
        self.db.commit()
        return user

    def ending(self, in_=2 * D, **fields):
        user = self.make_user()
        for key, value in fields.items():
            setattr(user, key, value)
        account = self.make_account(user, NOW + in_)
        self.db.commit()
        return user, account

    def notes(self):
        return self.db.query(Notification).order_by(Notification.id).all()

    def logs(self, kind=None):
        query = self.db.query(AutoMessageSend)
        if kind:
            query = query.filter(AutoMessageSend.kind == kind)
        return query.all()

    def win_back(self, **kwargs):
        return auto_service.run(self.db, K.win_back, now=kwargs.pop("now", NOW))


class TestWhenItRuns(Sending):
    def test_off_sends_nothing(self):
        self.lapsed()
        self.configure(K.win_back, enabled=False)
        self.assertEqual(self.win_back(), 0)
        self.assertEqual(self.notes(), [])

    def test_no_offer_sends_nothing(self):
        self.lapsed()
        self.configure(K.win_back, offer_id=None)
        self.assertEqual(self.win_back(), 0)

    def test_an_offer_that_is_not_active_sends_nothing(self):
        cases = {
            "paused": dict(active=False),
            "scheduled": dict(starts_at=NOW + D),
            "ended": dict(ends_at=NOW - timedelta(seconds=1)),
            "used_up": dict(max_uses=1, used_count=1),
        }
        self.lapsed()
        for name, fields in cases.items():
            with self.subTest(name):
                offer = self.personal_offer(**fields)
                self.configure(K.win_back, offer_id=offer.id)
                self.assertEqual(self.win_back(), 0)
        self.assertEqual(self.notes(), [])
        self.assertEqual(self.logs(), [])

    def test_a_shared_offer_sends_nothing(self):
        self.lapsed()
        shared = self.make_offer()
        self.configure(K.win_back, offer_id=shared.id)
        self.assertEqual(self.win_back(), 0)

    def test_other_kinds_are_not_affected(self):
        self.lapsed()
        self.configure(K.win_back, enabled=False)
        user, _ = self.ending()
        self.assertEqual(auto_service.run(self.db, K.renew_early, now=NOW), 1)


class TestWhatIsSent(Sending):
    def test_one_customer_one_message(self):
        user = self.lapsed(first_name="Ali")
        self.assertEqual(self.win_back(), 1)
        (note,) = self.notes()
        (log,) = self.logs()
        code = self.db.get(DiscountCode, log.code_id)
        self.assertEqual(code.user_id, user.id)
        self.assertEqual(code.offer_id, self.offer.id)
        self.assertIsNone(code.campaign_id)
        self.assertEqual(note.user_id, user.id)
        self.assertEqual(note.type, NotificationType.general)
        self.assertEqual(note.status, NotificationStatus.pending)
        self.assertTrue(note.approve)
        self.assertFalse(note.send_to_admin)
        self.assertIsNone(note.account_id)
        self.assertIsNone(note.campaign_id)
        self.assertIn(code.code, note.message)
        self.assertIn("Ali", note.message)
        self.assertEqual(log.notification_id, note.id)
        self.assertEqual(log.created_at, NOW)
        self.assertEqual(
            note.keyboard,
            [
                [
                    {
                        "text": auto_service.USE_LABEL,
                        "callback_data": f"dc:use:{code.code}",
                    }
                ]
            ],
        )

    def test_renew_early_fills_the_service_and_days_and_links_the_account(self):
        user, account = self.ending(in_=2 * D + timedelta(hours=1))
        account.service_title = "Gold <b>"
        user.first_name = "Sara"
        self.assertEqual(auto_service.run(self.db, K.renew_early, now=NOW), 1)
        (note,) = self.notes()
        code = self.db.get(DiscountCode, self.logs()[0].code_id).code
        self.assertIn("Gold &lt;b&gt;", note.message)
        self.assertIn("3", note.message)
        self.assertNotIn("{", note.message)
        self.assertEqual(
            note.keyboard[0][0]["callback_data"], f"dc:renew:{account.id}:{code}"
        )
        self.assertLessEqual(len(note.keyboard[0][0]["callback_data"].encode()), 64)

    def test_run_twice_gives_one_message(self):
        self.lapsed()
        self.assertEqual(self.win_back(), 1)
        self.assertEqual(self.win_back(), 0)
        self.assertEqual(len(self.notes()), 1)
        self.assertEqual(self.db.query(DiscountCode).count(), 1)

    def test_a_customer_named_like_a_placeholder_is_only_escaped(self):
        user = self.lapsed(first_name="{discount_code}<b>")
        self.win_back()
        message = self.notes()[0].message
        code = self.db.get(DiscountCode, self.logs()[0].code_id).code
        self.assertIn("{discount_code}&lt;b&gt;", message)
        self.assertNotIn("<b>", message)
        self.assertEqual(message.count(code), 1)

    def test_a_long_name_is_cut(self):
        self.lapsed(first_name="x" * 100)
        self.win_back()
        self.assertNotIn("x" * 33, self.notes()[0].message)

    def test_render_leaves_unknown_braces_alone(self):
        setting = self.setting(K.win_back, message="{first_name} {x} {discount_code}")
        text = auto_service.render(setting, Match(1, "o"), "Ali", "CODE1234")
        self.assertEqual(text, "Ali {x} CODE1234")

    def test_render_fills_the_service_before_the_name(self):
        setting = self.setting(
            K.renew_early,
            message="{first_name}|{service_name}|{days_left}|{discount_code}",
        )
        match = Match(1, "o", 5, "S&{first_name}" + "y" * 100, 2)
        text = auto_service.render(setting, match, "Ali", "CODE1234")
        # the name is last: it fills the placeholder the service text carried
        self.assertTrue(text.startswith("Ali|S&amp;Ali"))
        self.assertTrue(text.endswith("|2|CODE1234"))
        self.assertLessEqual(text.count("y"), 64)


class TestLimit(Sending):
    def test_limit_across_runs_and_after_24_hours(self):
        self.configure(K.win_back, daily_limit=2)
        for _ in range(5):
            self.lapsed()
        self.assertEqual(self.win_back(), 2)
        self.assertEqual(self.win_back(), 0)
        self.assertEqual(self.win_back(now=NOW + timedelta(hours=23)), 0)
        self.assertEqual(self.win_back(now=NOW + D + timedelta(seconds=1)), 2)
        self.assertEqual(len(self.notes()), 4)

    def test_the_limit_is_per_kind(self):
        self.configure(K.win_back, daily_limit=1)
        self.lapsed()
        self.lapsed()
        self.ending()
        self.assertEqual(self.win_back(), 1)
        self.assertEqual(auto_service.run(self.db, K.renew_early, now=NOW), 1)

    def test_a_refused_customer_does_not_use_the_limit(self):
        offer = self.personal_offer(max_purchases=1)
        self.configure(K.win_back, offer_id=offer.id, daily_limit=1)
        busy = self.lapsed(ended_ago=35 * D)  # processed first: ended last
        self.buy(busy, NOW - 150 * D, duration=30)
        plain = self.lapsed(ended_ago=60 * D)
        self.assertEqual(self.win_back(), 1)
        self.assertEqual([log.user_id for log in self.logs()], [plain.id])
        self.assertEqual(self.db.query(DiscountCode).count(), 1)


class TestFailures(Sending):
    def test_a_conflict_on_one_customer_leaves_the_others_sent(self):
        a, b, c = self.lapsed(), self.lapsed(), self.lapsed()
        old = self.make_code(self.offer, user=b)
        self.db.add(
            AutoMessageSend(
                kind=K.win_back, user_id=b.id, occasion="X:1", code_id=old.id
            )
        )
        self.db.commit()
        stale = [Match(u.id, "X:1" if u is b else f"O{u.id}:1") for u in (a, b, c)]
        with mock.patch.object(auto_service, "matches", return_value=stale):
            self.assertEqual(self.win_back(), 2)
        self.assertEqual(len(self.notes()), 2)
        self.assertEqual(self.db.query(DiscountCode).count(), 3)  # b's own, a, c
        self.assertEqual(
            sorted(log.user_id for log in self.logs()), sorted([a.id, b.id, c.id])
        )

    def test_another_error_is_logged_and_the_run_goes_on(self):
        self.lapsed()
        self.lapsed()
        real = discount_service.issue_codes
        calls = []

        def flaky(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("boom")
            return real(*args, **kwargs)

        with mock.patch.object(auto_service, "issue_codes", flaky):
            self.assertEqual(self.win_back(), 1)
        self.assertEqual(len(self.notes()), 1)
        self.assertEqual(len(self.logs()), 1)
        self.assertEqual(self.db.query(DiscountCode).count(), 1)

    def test_the_offer_runs_out_halfway_and_nothing_goes_out_after(self):
        for _ in range(3):
            self.lapsed()
        real = discount_service.issue_codes
        calls = []

        def then_pause(db, offer, user_ids, campaign_id=None):
            result = real(db, offer, user_ids, campaign_id)
            calls.append(1)
            offer.active = False  # committed with this customer
            return result

        with mock.patch.object(auto_service, "issue_codes", then_pause):
            self.assertEqual(self.win_back(), 1)
        self.assertEqual(len(self.notes()), 1)

    def test_the_offer_hits_max_uses_halfway(self):
        offer = self.personal_offer(max_uses=1, used_count=0)
        self.configure(K.win_back, offer_id=offer.id)
        for _ in range(2):
            self.lapsed()
        real = discount_service.issue_codes

        def then_use(db, offer, user_ids, campaign_id=None):
            result = real(db, offer, user_ids, campaign_id)
            offer.used_count = 1
            return result

        with mock.patch.object(auto_service, "issue_codes", then_use):
            self.assertEqual(self.win_back(), 1)

    def test_switching_off_halfway_stops_the_run(self):
        for _ in range(3):
            self.lapsed()
        real = discount_service.issue_codes

        def then_switch_off(db, offer, user_ids, campaign_id=None):
            result = real(db, offer, user_ids, campaign_id)
            db.get(AutoMessage, K.win_back).enabled = False
            return result

        with mock.patch.object(auto_service, "issue_codes", then_switch_off):
            self.assertEqual(self.win_back(), 1)


class TestCovered(Sending):
    def test_a_send_covers_the_account_for_that_end_date_only(self):
        user, account = self.ending()
        other_user, other = self.ending()
        auto_service.run(self.db, K.renew_early, now=NOW)
        self.assertEqual(
            auto_service.covered_accounts(self.db, NOW), {account.id, other.id}
        )
        account.expired_at += timedelta(days=30)  # renewed or extended by hand
        self.db.flush()
        self.assertEqual(auto_service.covered_accounts(self.db, NOW), {other.id})

    def test_a_failed_message_covers_nothing_but_the_others_do(self):
        cases = {
            NotificationStatus.failed: False,
            NotificationStatus.pending: True,
            NotificationStatus.sent: True,
            None: True,  # the notification was deleted: the log row stays
        }
        for status, covered in cases.items():
            with self.subTest(status=status):
                self.db.query(AutoMessageSend).delete()
                self.db.query(Notification).delete()
                self.db.query(DiscountCode).delete()
                self.db.query(Account).delete()
                self.db.commit()
                user, account = self.ending()
                auto_service.run(self.db, K.renew_early, now=NOW)
                note = self.notes()[0]
                if status is None:
                    log = self.logs()[0]
                    log.notification_id = None
                    self.db.delete(note)
                else:
                    note.status = status
                self.db.commit()
                self.assertEqual(
                    auto_service.covered_accounts(self.db, NOW),
                    {account.id} if covered else set(),
                )
                # either way the code is never sent twice for this term
                self.assertEqual(auto_service.run(self.db, K.renew_early, now=NOW), 0)

    def test_nothing_sent_covers_nothing(self):
        self.ending()
        self.assertEqual(auto_service.covered_accounts(self.db, NOW), set())

    def test_win_back_sends_cover_nothing(self):
        self.lapsed()
        self.win_back()
        self.assertEqual(auto_service.covered_accounts(self.db, NOW), set())

    def test_deleting_the_accounts_notifications_changes_nothing(self):
        # a renewal deletes the account's notifications; ours carry no account
        user, account = self.ending()
        auto_service.run(self.db, K.renew_early, now=NOW)
        self.db.query(Notification).filter(
            Notification.account_id == account.id
        ).delete()
        self.db.flush()
        self.assertEqual(auto_service.covered_accounts(self.db, NOW), {account.id})
        self.assertEqual(auto_service.run(self.db, K.renew_early, now=NOW), 0)
        note = self.notes()[0]
        note.status = NotificationStatus.sent
        self.db.flush()
        results = discount_service.offer_results(self.db, self.offer)
        self.assertEqual(results["codes_sent"], 1)


class TestPlainReminder(Sending):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(
            notification_jobs, "GetDB", lambda: FakeGetDB(self.db)
        )
        patch.start()
        self.addCleanup(patch.stop)

    def reminders(self):
        return (
            self.db.query(Notification)
            .filter(Notification.type == NotificationType.expire_time)
            .all()
        )

    def plain(self):
        notification_jobs.days_to_expire_notification_job(0, 3, now=NOW)

    def test_a_covered_service_skips_the_plain_reminder_exactly_once(self):
        user, account = self.ending()
        auto_service.run(self.db, K.renew_early, now=NOW)
        self.plain()
        self.assertEqual(self.reminders(), [])
        # same end date, still covered
        account.expired_at = NOW + 2 * D
        self.plain()
        self.assertEqual(self.reminders(), [])
        # a new term (extended by hand): the plain reminder is back
        account.expired_at = NOW + D
        self.db.flush()
        self.plain()
        self.assertEqual(len(self.reminders()), 1)

    def test_every_other_case_still_gets_the_plain_reminder(self):
        cases = {
            "off": lambda: self.configure(K.renew_early, enabled=False),
            "no offer": lambda: self.configure(K.renew_early, offer_id=None),
            "offer paused": lambda: setattr(self.offer, "active", False),
            "limit reached": lambda: self.configure(K.renew_early, daily_limit=1),
            "offer rules exclude": lambda: setattr(self.offer, "max_purchases", 0),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.db.query(Notification).delete()
                self.db.query(AutoMessageSend).delete()
                self.db.query(DiscountCode).delete()
                self.db.query(Account).delete()
                self.db.flush()
                self.configure(
                    K.renew_early, enabled=True, offer_id=self.offer.id, daily_limit=100
                )
                self.offer.active = True
                self.offer.max_purchases = None
                user, account = self.ending()
                if name == "limit reached":
                    user2, account2 = self.ending(in_=timedelta(hours=5))
                change()
                if name == "offer rules exclude":
                    self.buy(
                        user, NOW - 90 * D
                    )  # has a purchase: max_purchases=0 refuses
                auto_service.run(self.db, K.renew_early, now=NOW)
                self.plain()
                reminded = {n.account_id for n in self.reminders()}
                sent = {log.user_id for log in self.logs(K.renew_early)}
                for acc in self.db.query(Account):
                    # sent a code xor reminded, never both, never neither
                    self.assertEqual(
                        acc.id in reminded, acc.user_id not in sent, (name, acc.id)
                    )
                if name != "limit reached":
                    self.assertIn(account.id, reminded)

    def test_the_offer_runs_out_halfway_and_the_rest_still_get_the_reminder(self):
        users = [self.ending(in_=timedelta(days=2, hours=i)) for i in range(3)]
        real = discount_service.issue_codes

        def then_pause(db, offer, user_ids, campaign_id=None):
            result = real(db, offer, user_ids, campaign_id)
            offer.active = False
            return result

        with mock.patch.object(auto_service, "issue_codes", then_pause):
            auto_service.run(self.db, K.renew_early, now=NOW)
        self.plain()
        covered = {u.id for u, _ in users[:1]}
        self.assertEqual({log.user_id for log in self.logs()}, covered)
        self.assertEqual(
            {n.account_id for n in self.reminders()}, {a.id for _, a in users[1:]}
        )

    def test_a_clock_ahead_of_utc_still_sends_the_code_first(self):
        # server local time is 3h30 ahead of UTC; expired_at is written in local time
        utc = NOW - timedelta(hours=3, minutes=30)
        user, account = self.ending(in_=3 * D - timedelta(minutes=30))
        self.offer.starts_at = utc - timedelta(hours=1)
        self.db.flush()
        self.assertEqual(
            auto_service.run(self.db, K.renew_early, now=NOW, utc_now=utc), 1
        )
        self.plain()
        self.assertEqual(self.reminders(), [])
        self.assertEqual(self.logs()[0].created_at, utc)

    def test_the_expiry_job_runs_renew_early_before_the_plain_reminder(self):
        user, account = self.ending()
        notification_jobs.expire_time_notification_job(now=NOW)
        self.assertEqual(len(self.logs(K.renew_early)), 1)
        self.assertEqual(self.reminders(), [])

    def test_renew_early_raising_still_sends_the_plain_reminder(self):
        user, account = self.ending()
        with mock.patch.object(
            notification_jobs.auto_service, "run", side_effect=RuntimeError("boom")
        ):
            notification_jobs.expire_time_notification_job(now=NOW)
        self.assertEqual(len(self.reminders()), 1)

    def test_covered_failing_still_sends_the_plain_reminder(self):
        user, account = self.ending()
        with mock.patch.object(
            notification_jobs.auto_service,
            "covered_accounts",
            side_effect=RuntimeError("boom"),
        ):
            self.plain()
        self.assertEqual(len(self.reminders()), 1)


class TestHourlyJob(Sending):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(
            auto_message_jobs, "GetDB", lambda: FakeGetDB(self.db)
        )
        patch.start()
        self.addCleanup(patch.stop)

    def at(self, hour, minute):
        # Tehran is UTC+3:30 all year
        local = datetime(2026, 12, 15, hour, minute)
        return local - timedelta(hours=3, minutes=30)

    def test_tehran_hours(self):
        cases = [((9, 59), False), ((10, 0), True), ((21, 59), True), ((22, 0), False)]
        for (hour, minute), runs in cases:
            with self.subTest(hour=hour, minute=minute):
                with mock.patch.object(auto_message_jobs.auto_service, "run") as run:
                    auto_message_jobs.run_auto_messages(now=self.at(hour, minute))
                self.assertEqual(
                    [c.args[1] for c in run.call_args_list],
                    [K.test_to_paid, K.win_back] if runs else [],
                )

    def test_one_kind_failing_does_not_stop_the_other(self):
        with mock.patch.object(
            auto_message_jobs.auto_service,
            "run",
            side_effect=[RuntimeError("boom"), 0],
        ) as run:
            auto_message_jobs.run_auto_messages(now=self.at(12, 0))
        self.assertEqual(run.call_count, 2)

    def test_it_sends_a_win_back_message(self):
        self.lapsed()
        # NOW is 12:00 UTC = 15:30 Tehran
        auto_message_jobs.run_auto_messages(now=NOW)
        self.assertEqual(len(self.logs(K.win_back)), 1)
        self.assertEqual(self.logs(K.renew_early), [])


class TestSource(unittest.TestCase):
    def test_the_package_does_not_import_the_bot_at_module_level(self):
        from pathlib import Path

        folder = Path(__file__).parent.parent / "src" / "auto_message"
        for path in folder.glob("*.py"):
            for line in path.read_text(encoding="utf8").splitlines():
                if line.startswith(("import src.telegram", "from src.telegram")):
                    self.fail(f"{path.name}: {line}")

    def test_discount_does_not_import_the_automatic_message_service(self):
        from pathlib import Path

        for path in (Path(__file__).parent.parent / "src" / "discount").glob("*.py"):
            self.assertNotIn("auto_message.service", path.read_text(encoding="utf8"))


if __name__ == "__main__":
    unittest.main()
