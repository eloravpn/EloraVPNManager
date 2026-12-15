from datetime import timedelta
from unittest import mock

from sqlalchemy import event

from src import config
from src.accounts.models import Account
from src.auto_message.audience import Match, matches
from src.auto_message.models import AutoMessageSend
from src.auto_message.schemas import AutoMessageKind as K
from src.commerce.schemas import OrderStatus
from src.notification.models import Notification
from src.notification.schemas import NotificationStatus, NotificationType
from tests.auto_message_db import AutoMessageTestCase
from tests.discount_db import NOW

D = timedelta(days=1)
TEST_SERVICE = 77


class Base(AutoMessageTestCase):
    def found(self, kind, now=NOW, **fields):
        return matches(self.db, self.setting(kind, **fields), now)

    def ids(self, kind, now=NOW, **fields):
        return [m.user_id for m in self.found(kind, now, **fields)]

    def sent(self, kind, user, occasion, created_at=NOW):
        offer = self.personal_offer()
        self.db.add(
            AutoMessageSend(
                kind=kind,
                user_id=user.id,
                occasion=occasion,
                code_id=self.make_code(offer, user=user).id,
                created_at=created_at,
            )
        )
        self.db.flush()


class UnreachableCustomers:
    """Banned, disabled and chat-less customers never match."""

    def check(self, kind, prepare):
        for field, value in (
            ("banned", True),
            ("enable", False),
            ("telegram_chat_id", None),
        ):
            with self.subTest(kind=kind, field=field):
                user = self.make_user()
                prepare(user)
                self.assertIn(user.id, self.ids(kind))
                setattr(user, field, value)
                self.db.flush()
                self.assertNotIn(user.id, self.ids(kind))


# ---- renew_early ----------------------------------------------------------


class TestRenewEarly(Base):
    def one(self, ends_in=2 * D, **account):
        user = self.make_user()
        return user, self.make_account(user, NOW + ends_in, **account)

    def test_exactly_at_days_is_in_and_one_second_later_is_out(self):
        edge, _ = self.one(3 * D)
        late, _ = self.one(3 * D + timedelta(seconds=1))
        self.assertEqual(self.ids(K.renew_early), [edge.id])
        self.assertNotIn(late.id, self.ids(K.renew_early))

    def test_expired_or_expiring_this_second_is_out(self):
        gone, _ = self.one(-timedelta(seconds=1))
        now, _ = self.one(timedelta(0))
        self.assertEqual(self.ids(K.renew_early), [])

    def test_a_paid_order_for_that_service_means_renewed(self):
        user, account = self.one()
        self.buy(user, NOW, status=OrderStatus.paid, account=account)
        self.assertEqual(self.ids(K.renew_early), [])

    def test_a_paid_order_for_another_service_does_not_count(self):
        user, account = self.one()
        other = self.make_account(user, NOW + 2 * D)
        self.buy(user, NOW, status=OrderStatus.paid, account=other)
        self.assertEqual(
            [m.account_id for m in self.found(K.renew_early)], [account.id]
        )

    def test_a_completed_order_does_not_count(self):
        user, account = self.one()
        self.buy(user, NOW - 20 * D, account=account)
        self.assertEqual(self.ids(K.renew_early), [user.id])

    def test_test_account_is_out(self):
        self.one(email=config.TEST_ACCOUNT_EMAIL_PREFIX + "abc")
        self.assertEqual(self.ids(K.renew_early), [])

    def test_prefix_is_not_a_pattern(self):
        user, _ = self.one(email="testXabc")
        self.assertEqual(self.ids(K.renew_early), [user.id])

    def test_two_services_two_matches_soonest_first(self):
        user = self.make_user()
        later = self.make_account(user, NOW + 2 * D)
        sooner = self.make_account(user, NOW + 1 * D)
        found = self.found(K.renew_early)
        self.assertEqual([m.account_id for m in found], [sooner.id, later.id])
        self.assertEqual(len({m.occasion for m in found}), 2)

    def reminder(self, account, age):
        self.db.add(
            Notification(
                user_id=account.user_id,
                account_id=account.id,
                type=NotificationType.expire_time,
                level=3,
                status=NotificationStatus.sent,
                message="m",
                created_at=NOW - age,
            )
        )
        self.db.flush()

    def test_plain_reminder_13_days_ago_is_out_and_15_days_ago_is_in(self):
        recent, account = self.one()
        self.reminder(account, 13 * D)
        old, account = self.one()
        self.reminder(account, 15 * D)
        self.assertEqual(self.ids(K.renew_early), [old.id])

    def test_other_notifications_do_not_block(self):
        user, account = self.one()
        self.db.add(
            Notification(
                user_id=user.id,
                account_id=account.id,
                type=NotificationType.used_traffic,
                level=80,
                status=NotificationStatus.sent,
                message="m",
                created_at=NOW - D,
            )
        )
        self.db.flush()
        self.assertEqual(self.ids(K.renew_early), [user.id])

    def test_same_end_date_is_never_sent_twice(self):
        user, account = self.one()
        match = self.found(K.renew_early)[0]
        self.sent(K.renew_early, user, match.occasion, created_at=NOW - 10 * D)
        self.assertEqual(self.ids(K.renew_early), [])

    def test_sent_6_days_ago_for_an_older_end_date_is_out_and_8_days_ago_is_in(self):
        recent, account = self.one()
        self.sent(K.renew_early, recent, f"{account.id}:20260101000000", NOW - 6 * D)
        old, account = self.one()
        self.sent(K.renew_early, old, f"{account.id}:20260101000000", NOW - 8 * D)
        self.assertEqual(self.ids(K.renew_early), [old.id])

    def test_account_1_is_not_blocked_by_a_send_for_account_11(self):
        user = self.make_user()
        self.make_account(user, NOW + 2 * D, id=1)
        self.make_account(user, NOW + 2 * D, id=11)
        self.sent(K.renew_early, user, "11:20260101000000", NOW - D)
        self.assertEqual([m.account_id for m in self.found(K.renew_early)], [1])

    def test_a_send_of_another_kind_does_not_block(self):
        user, account = self.one()
        self.sent(K.win_back, user, f"{account.id}:20260101000000", NOW - D)
        self.assertEqual(self.ids(K.renew_early), [user.id])

    def test_manual_extension_gets_the_next_term(self):
        user, account = self.one()
        first = self.found(K.renew_early)[0]
        self.sent(K.renew_early, user, first.occasion, NOW - 8 * D)
        account.expired_at = NOW + 2 * D + timedelta(hours=5)
        self.db.flush()
        second = self.found(K.renew_early)
        self.assertEqual(len(second), 1)
        self.assertNotEqual(second[0].occasion, first.occasion)

    def test_match_fields(self):
        user, account = self.one(timedelta(days=2, hours=1), service_title="Gold")
        match = self.found(K.renew_early)[0]
        self.assertEqual(
            match,
            Match(
                user_id=user.id,
                occasion=f"{account.id}:{account.expired_at:%Y%m%d%H%M%S}",
                account_id=account.id,
                service_name="Gold",
                days_left=3,
            ),
        )

    def test_a_service_without_a_title_is_named_by_its_email(self):
        for title in (None, ""):
            with self.subTest(title=title):
                self.db.query(Account).delete()
                self.one(email="abc123", service_title=title)
                self.assertEqual(self.found(K.renew_early)[0].service_name, "abc123")

    def test_days_left_rounds_up_to_at_least_one(self):
        self.one(timedelta(seconds=1))
        self.assertEqual(self.found(K.renew_early)[0].days_left, 1)

    def test_an_account_that_is_off_is_out(self):
        self.one(enable=False)
        self.assertEqual(self.ids(K.renew_early), [])

    def test_unreachable_customers(self):
        UnreachableCustomers.check(
            self, K.renew_early, lambda user: self.make_account(user, NOW + D)
        )


# ---- test_to_paid ---------------------------------------------------------


class TestTestToPaid(Base):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(config, "TEST_SERVICE_ID", TEST_SERVICE)
        patch.start()
        self.addCleanup(patch.stop)

    def took_test(self, ended_ago, duration=3, user=None):
        user = user or self.make_user()
        self.buy(
            user,
            NOW - ended_ago - duration * D,
            duration=duration,
            total=0,
            service_id=TEST_SERVICE,
        )
        return user

    def test_days_reached_is_in_and_one_second_short_is_out(self):
        edge = self.took_test(D)
        short = self.took_test(D - timedelta(seconds=1))
        self.assertEqual(self.ids(K.test_to_paid), [edge.id])
        self.assertNotIn(short.id, self.ids(K.test_to_paid))

    def test_30_day_edge(self):
        edge = self.took_test(30 * D)
        old = self.took_test(30 * D + timedelta(seconds=1))
        self.assertEqual(self.ids(K.test_to_paid), [edge.id])
        self.assertNotIn(old.id, self.ids(K.test_to_paid))

    def test_zero_days_matches_as_soon_as_the_test_ends(self):
        user = self.took_test(timedelta(0))
        self.assertEqual(self.ids(K.test_to_paid, days=0), [user.id])

    def test_a_test_still_running_is_out(self):
        user = self.make_user()
        self.buy(user, NOW - D, duration=3, total=0, service_id=TEST_SERVICE)
        self.assertEqual(self.ids(K.test_to_paid, days=0), [])

    def test_bought_before_is_out(self):
        user = self.took_test(2 * D)
        self.buy(user, NOW - 40 * D)
        self.assertEqual(self.ids(K.test_to_paid), [])

    def test_bought_with_a_100_percent_code_is_out(self):
        user = self.took_test(2 * D)
        order = self.buy(user, NOW - 40 * D, total=500_000)
        order.total_discount_amount = 500_000
        offer = self.personal_offer()
        self.make_use(offer, self.make_code(offer, user=user), user, order, paid=0)
        self.assertEqual(self.ids(K.test_to_paid), [])

    def test_an_active_account_is_out(self):
        user = self.took_test(2 * D)
        self.make_account(user, NOW + 5 * D)
        self.assertEqual(self.ids(K.test_to_paid), [])

    def test_latest_of_two_tests_counts(self):
        user = self.took_test(20 * D)
        self.took_test(timedelta(hours=1), user=user)
        self.assertEqual(self.ids(K.test_to_paid), [])
        other = self.took_test(20 * D)
        self.took_test(5 * D, user=other)
        self.assertEqual(self.ids(K.test_to_paid), [other.id])

    def test_a_long_test_is_measured_by_its_duration(self):
        user = self.make_user()
        self.buy(user, NOW - 9 * D, duration=9, total=0, service_id=TEST_SERVICE)
        self.assertEqual(self.ids(K.test_to_paid, days=1), [])
        self.assertEqual(self.ids(K.test_to_paid, days=0), [user.id])

    def test_once_ever(self):
        user = self.took_test(2 * D)
        self.assertEqual(self.ids(K.test_to_paid), [user.id])
        self.sent(K.test_to_paid, user, "test", NOW - 200 * D)
        self.assertEqual(self.ids(K.test_to_paid), [])
        # a new test later does not bring it back
        self.took_test(2 * D, user=user)
        self.assertEqual(self.ids(K.test_to_paid), [])

    def test_a_win_back_send_does_not_count_as_sent(self):
        user = self.took_test(2 * D)
        self.sent(K.win_back, user, "test")
        self.assertEqual(self.ids(K.test_to_paid), [user.id])

    def test_a_deleted_account_does_not_matter(self):
        user = self.took_test(2 * D)
        account = self.make_account(user, NOW - 2 * D)
        self.db.query(Account).filter_by(id=account.id).delete()
        self.db.flush()
        self.assertEqual(self.ids(K.test_to_paid), [user.id])

    def test_no_test_service_gives_nobody(self):
        self.took_test(2 * D)
        with mock.patch.object(config, "TEST_SERVICE_ID", 0):
            self.assertEqual(self.ids(K.test_to_paid), [])

    def test_other_services_are_not_tests(self):
        user = self.make_user()
        self.buy(user, NOW - 10 * D, total=0, service_id=5)
        self.assertEqual(self.ids(K.test_to_paid), [])

    def test_canceled_test_order_is_out(self):
        user = self.make_user()
        self.buy(
            user,
            NOW - 10 * D,
            total=0,
            service_id=TEST_SERVICE,
            status=OrderStatus.canceled,
        )
        self.assertEqual(self.ids(K.test_to_paid), [])

    def test_latest_test_end_first_and_fields(self):
        older = self.took_test(10 * D)
        newer = self.took_test(2 * D)
        found = self.found(K.test_to_paid)
        self.assertEqual([m.user_id for m in found], [newer.id, older.id])
        self.assertEqual(found[0], Match(user_id=newer.id, occasion="test"))

    def test_unreachable_customers(self):
        UnreachableCustomers.check(
            self, K.test_to_paid, lambda user: self.took_test(2 * D, user=user)
        )


# ---- win_back -------------------------------------------------------------


class TestWinBack(Base):
    def lapsed(self, ended_ago=31 * D, duration=30, **order):
        """A customer whose only purchase ended `ended_ago` ago."""
        user = self.make_user()
        order = self.buy(
            user, NOW - ended_ago - duration * D, duration=duration, **order
        )
        return user, order

    def test_day_edge(self):
        edge, _ = self.lapsed(30 * D)
        short, _ = self.lapsed(30 * D - timedelta(seconds=1))
        self.assertEqual(self.ids(K.win_back), [edge.id])
        self.assertNotIn(short.id, self.ids(K.win_back))

    def test_account_deleted_still_matches(self):
        user, order = self.lapsed()
        account = self.make_account(user, NOW - 31 * D)
        order.account_id = account.id
        self.db.flush()
        self.db.query(Account).filter_by(id=account.id).delete()
        self.db.flush()
        self.assertEqual(self.ids(K.win_back), [user.id])

    def test_a_later_account_end_wins(self):
        user, order = self.lapsed()
        self.make_account(user, NOW - 10 * D)
        self.assertEqual(self.ids(K.win_back), [])
        # and counts from that later end once it is far enough back
        user2, _ = self.lapsed()
        self.make_account(user2, NOW - 30 * D)
        self.assertEqual(self.ids(K.win_back), [user2.id])

    def test_an_active_account_is_out(self):
        user, _ = self.lapsed()
        self.make_account(user, NOW + 5 * D)
        self.assertEqual(self.ids(K.win_back), [])

    def test_a_paid_order_waiting_is_out(self):
        user, _ = self.lapsed()
        self.buy(user, NOW - D, status=OrderStatus.paid)
        self.assertEqual(self.ids(K.win_back), [])

    def test_only_a_free_test_is_out(self):
        user = self.make_user()
        self.buy(user, NOW - 60 * D, duration=3, total=0, service_id=TEST_SERVICE)
        self.assertEqual(self.ids(K.win_back), [])

    def test_a_100_percent_code_purchase_counts_as_a_purchase(self):
        user = self.make_user()
        order = self.buy(user, NOW - 61 * D, total=500_000)
        order.total_discount_amount = 500_000
        offer = self.personal_offer()
        self.make_use(offer, self.make_code(offer, user=user), user, order, paid=0)
        self.assertEqual(self.ids(K.win_back), [user.id])

    def test_most_recently_ended_first_and_fields(self):
        old, _ = self.lapsed(100 * D)
        recent, order = self.lapsed(31 * D)
        found = self.found(K.win_back)
        self.assertEqual([m.user_id for m in found], [recent.id, old.id])
        self.assertEqual(found[0], Match(user_id=recent.id, occasion=f"{order.id}:1"))

    def test_the_last_purchase_names_the_occasion(self):
        user, first = self.lapsed(200 * D)
        second = self.buy(user, NOW - 61 * D, duration=30)
        self.assertEqual(self.found(K.win_back)[0].occasion, f"{second.id}:1")

    def test_repeat_edge(self):
        user, order = self.lapsed()
        self.sent(
            K.win_back, user, f"{order.id}:1", NOW - 90 * D + timedelta(seconds=1)
        )
        self.assertEqual(self.ids(K.win_back), [])
        self.db.query(AutoMessageSend).delete()
        self.sent(K.win_back, user, f"{order.id}:1", NOW - 90 * D)
        found = self.found(K.win_back)
        self.assertEqual([m.occasion for m in found], [f"{order.id}:2"])

    def test_repeat_days_is_the_setting(self):
        user, order = self.lapsed()
        self.sent(K.win_back, user, f"{order.id}:1", NOW - 40 * D)
        self.assertEqual(self.ids(K.win_back, repeat_days=90), [])
        self.assertEqual(self.ids(K.win_back, repeat_days=30), [user.id])

    def test_stops_after_three(self):
        user, order = self.lapsed()
        for n, age in ((1, 300), (2, 200), (3, 100)):
            self.sent(K.win_back, user, f"{order.id}:{n}", NOW - age * D)
        self.assertEqual(self.ids(K.win_back), [])

    def test_starts_again_after_a_new_purchase(self):
        user, order = self.lapsed(400 * D)
        for n, age in ((1, 300), (2, 200), (3, 100)):
            self.sent(K.win_back, user, f"{order.id}:{n}", NOW - age * D)
        newer = self.buy(user, NOW - 61 * D, duration=30)
        self.assertEqual(
            [m.occasion for m in self.found(K.win_back)], [f"{newer.id}:1"]
        )

    def test_unreachable_customers(self):
        UnreachableCustomers.check(self, K.win_back, lambda user: self.buy_lapsed(user))

    def buy_lapsed(self, user):
        self.buy(user, NOW - 61 * D, duration=30)


# ---- the number of queries ------------------------------------------------


class TestQueryCount(Base):
    def count_queries(self, kind):
        queries = []

        def record(conn, cursor, statement, *rest):
            queries.append(statement)

        event.listen(self.engine, "before_cursor_execute", record)
        try:
            self.found(kind)
        finally:
            event.remove(self.engine, "before_cursor_execute", record)
        return len(queries)

    def populate(self, kind, count):
        for _ in range(count):
            user = self.make_user()
            if kind == K.renew_early:
                self.make_account(user, NOW + 2 * D)
            elif kind == K.test_to_paid:
                self.buy(
                    user, NOW - 5 * D, duration=3, total=0, service_id=TEST_SERVICE
                )
            else:
                self.buy(user, NOW - 61 * D, duration=30)
                other = self.make_user()
                self.sent(K.win_back, other, "1:1")
        self.db.flush()

    def test_same_number_of_queries_for_2_and_20_customers(self):
        with mock.patch.object(config, "TEST_SERVICE_ID", TEST_SERVICE):
            for kind in K:
                with self.subTest(kind=kind):
                    self.populate(kind, 2)
                    small = self.count_queries(kind)
                    self.assertEqual(len(self.found(kind)), 2)
                    self.populate(kind, 18)
                    self.assertEqual(len(self.found(kind)), 20)
                    self.assertEqual(self.count_queries(kind), small)


if __name__ == "__main__":
    import unittest

    unittest.main()
