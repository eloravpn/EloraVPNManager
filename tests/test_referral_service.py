import unittest
from datetime import datetime
from unittest import mock

from sqlalchemy.orm import sessionmaker

from tests.referral_db import make_engine
from src.club.campaigns import OrderCampaign, ReferralCampaign
from src.club.models import ClubScore
from src.commerce.models import Order, Transaction
from src.commerce.schemas import OrderStatus
from src.referral.models import Referral
from src.referral.schemas import ReferralStatus
from src.referral.service import (
    FRIEND_KEY,
    INVITER_KEY,
    invited_count,
    pay_pending_referrals,
    points_for,
    profile_reward_info,
    register_referral,
    rewarded_count,
)
from src.referral.settings import (
    DEFAULT_BUTTON_LABEL,
    DEFAULT_INVITE_MESSAGE,
    DEFAULT_SHARE_TEXT,
    ReferralLevel,
    ReferralSettings,
    default_settings,
    load_settings,
    save_settings,
)
from src.config_setting.service import set_setting
from src.users.models import User

NOW = datetime(2026, 12, 12, 10, 0)
DEFAULT_LEVELS = [
    ReferralLevel(from_count=0, points=5),
    ReferralLevel(from_count=31, points=15),
    ReferralLevel(from_count=81, points=25),
]


class TestRegisterReferral(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add_all(
            [
                User(id=1, username="inviter", hashed_password="x", enable=True),
                User(id=2, username="friend", hashed_password="x", enable=True),
                User(id=3, username="other", hashed_password="x", enable=True),
            ]
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_register_creates_pending_row(self):
        row = register_referral(self.db, inviter_id=1, friend_id=2)

        self.assertIsNotNone(row)
        stored = self.db.query(Referral).one()
        self.assertEqual(stored.inviter_id, 1)
        self.assertEqual(stored.friend_id, 2)
        self.assertEqual(stored.status, ReferralStatus.pending.value)
        self.assertIsNone(stored.rewarded_at)

    def test_register_refuses_self_invite(self):
        self.assertIsNone(register_referral(self.db, inviter_id=1, friend_id=1))
        self.assertEqual(self.db.query(Referral).count(), 0)

    def test_register_is_idempotent_per_friend(self):
        register_referral(self.db, inviter_id=1, friend_id=2)

        self.assertIsNone(register_referral(self.db, inviter_id=3, friend_id=2))
        rows = self.db.query(Referral).all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].inviter_id, 1)


class TestPayPendingReferrals(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("src.config.CLUB_SCORE_PRICE", 1000)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)

        self.db.add_all([self._user(1, "inviter"), self._user(2, "friend")])
        self.db.commit()
        self._add_order(2)
        self._store_settings()

    def _user(self, user_id, name):
        return User(
            id=user_id,
            username=name,
            first_name=name.title(),
            hashed_password="x",
            enable=True,
            balance=0,
        )

    def _add_order(
        self, user_id, status=OrderStatus.completed, total=100000, discount=0
    ):
        order = Order(
            user_id=user_id,
            status=status,
            total=total,
            total_discount_amount=discount,
            host_zone_id=1,
        )
        self.db.add(order)
        self.db.commit()

    def _store_settings(self, **overrides):
        values = dict(
            levels=DEFAULT_LEVELS,
            friend_bonus=5,
            order_percent=5,
            monthly_cap=50,
            invite_message=DEFAULT_INVITE_MESSAGE,
            share_text=DEFAULT_SHARE_TEXT,
            button_label=DEFAULT_BUTTON_LABEL,
        )
        values.update(overrides)
        save_settings(self.db, ReferralSettings(**values))

    def _balance(self, user_id):
        self.db.expire_all()
        return self.db.query(User).filter(User.id == user_id).one().balance

    def _statuses(self):
        return [row.status for row in self.db.query(Referral).order_by(Referral.id)]

    def test_first_purchase_pays_both(self):
        register_referral(self.db, inviter_id=1, friend_id=2)

        self.assertEqual(pay_pending_referrals(self.db, now=NOW), 1)

        self.assertEqual(self._balance(1), 5000)
        self.assertEqual(self._balance(2), 5000)
        row = self.db.query(Referral).one()
        self.assertEqual(row.status, ReferralStatus.rewarded.value)
        self.assertEqual(row.rewarded_at, NOW)

    def test_no_payout_without_completed_net_positive_order(self):
        cases = [
            (3, OrderStatus.pending, 100000, 0),
            (4, OrderStatus.canceled, 100000, 0),
            (5, OrderStatus.completed, 100000, 100000),
        ]
        for friend_id, status, total, discount in cases:
            self.db.add(self._user(friend_id, f"friend{friend_id}"))
            self.db.commit()
            self._add_order(friend_id, status=status, total=total, discount=discount)
            register_referral(self.db, inviter_id=1, friend_id=friend_id)

        self.assertEqual(pay_pending_referrals(self.db, now=NOW), 0)

        self.assertEqual(self._statuses(), ["pending"] * 3)
        self.assertEqual(self._balance(1), 0)

    def test_second_run_pays_nothing_more(self):
        register_referral(self.db, inviter_id=1, friend_id=2)
        pay_pending_referrals(self.db, now=NOW)

        self.assertEqual(pay_pending_referrals(self.db, now=NOW), 0)

        self.assertEqual(self._balance(1), 5000)
        self.assertEqual(self._balance(2), 5000)
        self.assertEqual(self.db.query(ClubScore).count(), 2)

    def test_retry_after_partial_failure(self):
        register_referral(self.db, inviter_id=1, friend_id=2)
        referral = self.db.query(Referral).one()
        # the inviter credit landed, then the run died before the friend credit
        self.db.add(
            ClubScore(
                user_id=1,
                unique_id=str(referral.id),
                campaign_key=INVITER_KEY,
                score=5,
                description="earlier attempt",
            )
        )
        self.db.commit()

        self.assertEqual(pay_pending_referrals(self.db, now=NOW), 1)

        inviter_scores = (
            self.db.query(ClubScore)
            .filter(ClubScore.campaign_key == INVITER_KEY)
            .count()
        )
        self.assertEqual(inviter_scores, 1)
        self.assertEqual(self._balance(1), 0)
        self.assertEqual(self._balance(2), 5000)
        self.assertEqual(self._statuses(), ["rewarded"])

    def test_names_are_html_escaped_in_descriptions(self):
        self.db.query(User).filter(User.id == 2).update({"first_name": "<b>&"})
        self.db.commit()
        register_referral(self.db, inviter_id=1, friend_id=2)

        pay_pending_referrals(self.db, now=NOW)

        inviter_score = (
            self.db.query(ClubScore).filter(ClubScore.campaign_key == INVITER_KEY).one()
        )
        self.assertIn("&lt;b&gt;&amp;", inviter_score.description)
        self.assertNotIn("<b", inviter_score.description)

    def test_levels_boundaries(self):
        cases = [(0, 5), (30, 5), (31, 15), (80, 15), (81, 25), (100, 25), (500, 25)]
        for rewarded, expected in cases:
            with self.subTest(rewarded=rewarded):
                self.assertEqual(points_for(DEFAULT_LEVELS, rewarded), expected)

    def test_level_counts_only_rewarded_rows(self):
        for friend_id in range(100, 131):
            self.db.add(self._user(friend_id, f"legacy{friend_id}"))
        self.db.commit()
        self.db.add_all(
            [
                Referral(inviter_id=1, friend_id=friend_id, status="legacy")
                for friend_id in range(100, 131)
            ]
        )
        self.db.commit()
        register_referral(self.db, inviter_id=1, friend_id=2)

        pay_pending_referrals(self.db, now=NOW)

        self.assertEqual(self._balance(1), 5000)

    def test_monthly_cap_skips_inviter_not_friend(self):
        self._store_settings(monthly_cap=2)
        self._add_rewarded(1, 100, NOW)
        self._add_rewarded(1, 101, NOW)
        register_referral(self.db, inviter_id=1, friend_id=2)

        pay_pending_referrals(self.db, now=NOW)

        self.assertEqual(self._balance(1), 0)
        self.assertEqual(self._balance(2), 5000)
        self.assertEqual(self._statuses()[-1], "pending")

    def test_capped_referral_pays_inviter_next_month_and_friend_once(self):
        self._store_settings(monthly_cap=2)
        self._add_rewarded(1, 100, NOW)
        self._add_rewarded(1, 101, NOW)
        register_referral(self.db, inviter_id=1, friend_id=2)
        pay_pending_referrals(self.db, now=NOW)

        paid = pay_pending_referrals(self.db, now=datetime(2027, 1, 1, 0, 1))

        self.assertEqual(paid, 1)
        self.assertEqual(self._statuses()[-1], "rewarded")
        self.assertEqual(self._balance(1), 5000)
        self.assertEqual(self._balance(2), 5000)

    def test_monthly_cap_zero_is_unlimited(self):
        self._store_settings(monthly_cap=0)
        self._add_rewarded(1, 100, NOW)
        self._add_rewarded(1, 101, NOW)
        register_referral(self.db, inviter_id=1, friend_id=2)

        pay_pending_referrals(self.db, now=NOW)

        self.assertEqual(self._balance(1), 5000)

    def test_monthly_cap_ignores_last_month_and_null_rewarded_at(self):
        self._store_settings(monthly_cap=1)
        self._add_rewarded(1, 100, datetime(2026, 11, 30, 23, 59))
        self._add_rewarded(1, 101, None)
        register_referral(self.db, inviter_id=1, friend_id=2)

        pay_pending_referrals(self.db, now=datetime(2026, 12, 1, 0, 1))

        self.assertEqual(self._balance(1), 5000)

    def test_friend_bonus_zero_and_points_zero_create_no_score(self):
        self._store_settings(
            friend_bonus=0, levels=[ReferralLevel(from_count=0, points=0)]
        )
        register_referral(self.db, inviter_id=1, friend_id=2)

        self.assertEqual(pay_pending_referrals(self.db, now=NOW), 1)

        self.assertEqual(self.db.query(ClubScore).count(), 0)
        self.assertEqual(self.db.query(Transaction).count(), 0)
        self.assertEqual(self._statuses(), ["rewarded"])

    def _add_rewarded(self, inviter_id, friend_id, rewarded_at):
        self.db.add(self._user(friend_id, f"r{friend_id}"))
        self.db.commit()
        self.db.add(
            Referral(
                inviter_id=inviter_id,
                friend_id=friend_id,
                status="rewarded",
                rewarded_at=rewarded_at,
            )
        )
        self.db.commit()


class TestPayOnJoin(unittest.TestCase):
    setUp = TestPayPendingReferrals.setUp
    _user = TestPayPendingReferrals._user
    _add_order = TestPayPendingReferrals._add_order
    _store_settings = TestPayPendingReferrals._store_settings
    _balance = TestPayPendingReferrals._balance
    _statuses = TestPayPendingReferrals._statuses

    def _invite(self, inviter="purchase", friend="purchase", **overrides):
        """Friend 3 has bought nothing."""
        self._store_settings(
            levels=[ReferralLevel(from_count=0, points=5, pay_on=inviter)],
            friend_pay_on=friend,
            **overrides,
        )
        self.db.add(self._user(3, "newcomer"))
        self.db.commit()
        register_referral(self.db, inviter_id=1, friend_id=3)

    def _run(self, joined=True):
        return pay_pending_referrals(self.db, now=NOW, is_joined=lambda user: joined)

    def test_both_on_join_pay_without_a_purchase(self):
        self._invite("join", "join")

        self.assertEqual(self._run(), 1)
        self.assertEqual(self._run(), 0)

        self.assertEqual((self._balance(1), self._balance(3)), (5000, 5000))
        self.assertEqual(self._statuses(), ["rewarded"])

    def test_on_join_waits_until_the_friend_has_joined(self):
        self._invite("join", "join")

        self.assertEqual(self._run(joined=False), 0)

        self.assertEqual((self._balance(1), self._balance(3)), (0, 0))
        self.assertEqual(self._statuses(), ["pending"])

    def test_without_a_join_check_nothing_is_paid_on_join(self):
        self._invite("join", "join")

        self.assertEqual(pay_pending_referrals(self.db, now=NOW), 0)

        self.assertEqual(self.db.query(ClubScore).count(), 0)

    def test_a_purchase_also_proves_the_friend_joined(self):
        self._invite("join", "join")
        self._add_order(3)

        self.assertEqual(self._run(joined=False), 1)

    def test_friend_on_join_inviter_after_purchase(self):
        self._invite(inviter="purchase", friend="join")

        self.assertEqual(self._run(), 0)
        self.assertEqual((self._balance(1), self._balance(3)), (0, 5000))

        self._add_order(3)
        self.assertEqual(self._run(), 1)
        self.assertEqual((self._balance(1), self._balance(3)), (5000, 5000))
        self.assertEqual(self._statuses(), ["rewarded"])

    def test_inviter_on_join_friend_after_purchase(self):
        self._invite(inviter="join", friend="purchase")

        self.assertEqual(self._run(), 1)
        self.assertEqual(self._run(), 0)
        self.assertEqual((self._balance(1), self._balance(3)), (5000, 0))
        self.assertEqual(self._statuses(), ["pending"])
        self.assertEqual(rewarded_count(self.db, 1), 1)

        self._add_order(3)
        self.assertEqual(self._run(), 0)
        self.assertEqual((self._balance(1), self._balance(3)), (5000, 5000))
        self.assertEqual(self._statuses(), ["rewarded"])

    def test_inviter_paid_on_a_half_settled_row_counts_toward_the_cap(self):
        self._invite(inviter="join", friend="purchase", monthly_cap=1)
        self._run()
        self.db.add(self._user(4, "second"))
        self.db.commit()
        register_referral(self.db, inviter_id=1, friend_id=4)

        self.assertEqual(self._run(), 0)

        self.assertEqual(self._balance(1), 5000)

    def test_older_rewarded_and_legacy_rows_are_never_back_paid(self):
        self._store_settings(friend_pay_on="join")
        self.db.add_all([self._user(3, "old"), self._user(4, "older")])
        self.db.add_all(
            [
                Referral(inviter_id=1, friend_id=3, status="rewarded"),
                Referral(inviter_id=1, friend_id=4, status="legacy"),
            ]
        )
        self.db.commit()

        self.assertEqual(self._run(), 0)

        self.assertEqual(self.db.query(ClubScore).count(), 0)

    def test_levels_stored_without_pay_on_wait_for_a_purchase(self):
        set_setting(self.db, "REFERRAL_LEVELS", [{"from_count": 0, "points": 9}])

        self.assertEqual(load_settings(self.db).levels[0].pay_on, "purchase")
        self.assertEqual(load_settings(self.db).levels[0].points, 9)


class TestClubCampaignWiring(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("src.config.CLUB_SCORE_PRICE", 1000)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)

        inviter = User(
            id=1,
            username="inviter",
            first_name="Inviter",
            hashed_password="x",
            enable=True,
            balance=0,
        )
        friend = User(
            id=2,
            username="friend",
            first_name="Friend",
            hashed_password="x",
            enable=True,
            balance=0,
            referral_user_id=1,
        )
        self.db.add_all([inviter, friend])
        self.db.commit()
        self.db.add(
            Order(
                user_id=2,
                status=OrderStatus.completed,
                total=100000,
                total_discount_amount=0,
                host_zone_id=1,
            )
        )
        self.db.commit()

    def _balance(self, user_id):
        self.db.expire_all()
        return self.db.query(User).filter(User.id == user_id).one().balance

    def test_order_campaign_uses_stored_order_percent(self):
        set_setting(self.db, "REFERRAL_ORDER_SCORE_PERCENT", 10)

        OrderCampaign().run_campaign(self.db)

        score = (
            self.db.query(ClubScore)
            .filter(ClubScore.campaign_key == "OrderCampaign")
            .one()
        )
        self.assertEqual(score.score, 10)
        self.assertEqual(score.user_id, 1)
        self.assertEqual(self._balance(1), 10000)

    def test_orders_seen_at_zero_percent_are_never_paid_later(self):
        set_setting(self.db, "REFERRAL_ORDER_SCORE_PERCENT", 0)
        OrderCampaign().run_campaign(self.db)

        set_setting(self.db, "REFERRAL_ORDER_SCORE_PERCENT", 5)
        OrderCampaign().run_campaign(self.db)

        score = (
            self.db.query(ClubScore)
            .filter(ClubScore.campaign_key == "OrderCampaign")
            .one()
        )
        self.assertEqual(score.score, 0)
        self.assertFalse(self._balance(1))

    def test_referral_campaign_pays_both_sides(self):
        register_referral(self.db, inviter_id=1, friend_id=2)

        ReferralCampaign().run_campaign(self.db)

        keys = sorted(
            row.campaign_key
            for row in self.db.query(ClubScore)
            .filter(ClubScore.campaign_key.in_([INVITER_KEY, FRIEND_KEY]))
            .all()
        )
        self.assertEqual(keys, sorted([INVITER_KEY, FRIEND_KEY]))
        self.assertEqual(self.db.query(Referral).one().status, "rewarded")
        self.assertEqual(self._balance(1), 5000)
        self.assertEqual(self._balance(2), 5000)

    def _join_campaign(self, member_status):
        self.db.query(Order).delete()
        self.db.query(User).filter(User.id == 2).update({"telegram_chat_id": 222})
        self.db.commit()
        save_settings(
            self.db,
            default_settings().copy(
                update={
                    "levels": [ReferralLevel(from_count=0, points=5, pay_on="join")],
                    "friend_pay_on": "join",
                }
            ),
        )
        register_referral(self.db, inviter_id=1, friend_id=2)
        with (
            mock.patch("src.config.TELEGRAM_CHANNEL", "elora"),
            mock.patch("src.club.campaigns.bot") as bot,
        ):
            bot.get_chat_member.return_value.status = member_status
            ReferralCampaign().run_campaign(self.db)
        bot.get_chat_member.assert_called_once_with(chat_id="@elora", user_id=222)

    def test_referral_campaign_pays_a_channel_member_on_join(self):
        self._join_campaign("member")

        self.assertEqual((self._balance(1), self._balance(2)), (5000, 5000))

    def test_referral_campaign_ignores_a_non_member(self):
        self._join_campaign("left")

        self.assertFalse(self._balance(1))
        self.assertFalse(self._balance(2))


class TestReferralCounts(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add_all(
            [
                User(id=1, username="inviter", hashed_password="x", enable=True),
                User(id=2, username="friend1", hashed_password="x", enable=True),
                User(id=3, username="friend2", hashed_password="x", enable=True),
                User(id=4, username="friend3", hashed_password="x", enable=True),
                User(id=5, username="friend4", hashed_password="x", enable=True),
            ]
        )
        self.db.add_all(
            [
                Referral(inviter_id=1, friend_id=2, status="pending"),
                Referral(inviter_id=1, friend_id=3, status="rewarded", rewarded_at=NOW),
                Referral(inviter_id=1, friend_id=4, status="rewarded", rewarded_at=NOW),
                Referral(inviter_id=1, friend_id=5, status="legacy"),
            ]
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_invited_and_rewarded_counts(self):
        self.assertEqual(invited_count(self.db, 1), 4)
        self.assertEqual(rewarded_count(self.db, 1), 2)

    def test_profile_reward_info_returns_bonus_and_current_level_points(self):
        save_settings(self.db, default_settings().copy(update={"friend_bonus": 7}))

        self.assertEqual(
            profile_reward_info(self.db, 1), (7, 5, "purchase", "purchase")
        )

        self.db.query(Referral).filter(Referral.friend_id == 2).update(
            {"status": "rewarded", "rewarded_at": NOW}
        )
        self.db.commit()
        self.assertEqual(
            profile_reward_info(self.db, 1), (7, 5, "purchase", "purchase")
        )


if __name__ == "__main__":
    unittest.main()
