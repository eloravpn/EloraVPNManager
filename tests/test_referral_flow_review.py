"""Invite-a-friend end to end: bot registration, purchase, payout, notification.

TestRegressions covers bugs found by reviewing that flow.
"""

import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

from sqlalchemy.orm import sessionmaker

from tests.referral_db import make_engine
from src.club import service as club_service
from src.club.campaigns import OrderCampaign, ReferralCampaign
from src.club.models import ClubScore
from src.commerce import service as commerce_service
from src.commerce.models import Order
from src.commerce.schemas import OrderStatus
from src.jobs import notification_jobs
from src.notification.models import Notification
from src.notification.schemas import NotificationStatus, NotificationType
from src.referral.models import Referral
from src.referral.service import pay_pending_referrals, register_referral
from src.referral.settings import ReferralLevel, default_settings, save_settings
from src.telegram import utils
from src.users import service as user_service
from src.users.models import User

INVITER_CHAT, FRIEND_CHAT = 111, 222


class _SameSession:
    def __init__(self, session):
        self.session = session

    def __enter__(self):
        return self.session

    def __exit__(self, *exc):
        return False


class _FlowCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("src.config.CLUB_SCORE_PRICE", 1000)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.engine = make_engine()
        self.addCleanup(self.engine.dispose)
        # same session flags as src.database.SessionLocal
        self.Session = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )
        self.db = self.Session()
        self.addCleanup(self.db.close)

        self._save()
        self.db.add(
            User(
                id=1,
                username="inviter",
                first_name="Sara",
                telegram_chat_id=INVITER_CHAT,
                hashed_password="x",
                balance=0,
            )
        )
        self.db.commit()

    def _save(self, **overrides):
        values = dict(
            levels=[ReferralLevel(from_count=0, points=5)],
            friend_bonus=3,
            order_percent=5,
            monthly_cap=0,
        )
        values.update(overrides)
        save_settings(self.db, default_settings().copy(update=values))

    def _join(self, first_name="Ali", chat_id=FRIEND_CHAT, inviter_id=1):
        """The bot path: /start <inviter_id> from a new Telegram user."""
        telegram_user = SimpleNamespace(
            id=chat_id, username=f"tg{chat_id}", first_name=first_name, last_name=None
        )
        inviter = user_service.get_user(self.db, inviter_id)
        with mock.patch.object(utils, "GetDB", lambda: _SameSession(self.db)):
            return utils.add_or_get_user(telegram_user, referral_user=inviter)

    def _order(self, user_id, status=OrderStatus.completed, **kw):
        order = Order(
            user_id=user_id,
            status=status,
            total=100000,
            total_discount_amount=0,
            duration=30,
            data_limit=0,
            ip_limit=1,
            **kw,
        )
        self.db.add(order)
        self.db.commit()
        return order

    def _run_campaigns(self):
        OrderCampaign().run_campaign(self.db)
        ReferralCampaign().run_campaign(self.db)

    def _notifications(self, user_id):
        return (
            self.db.query(Notification)
            .filter(Notification.user_id == user_id)
            .order_by(Notification.id)
            .all()
        )

    def _balance(self, user_id):
        with self.Session() as db:
            return db.query(User).filter(User.id == user_id).one().balance


class TestInviteFlow(_FlowCase):
    def test_registration_records_referral_but_notifies_nobody(self):
        friend = self._join()

        row = self.db.query(Referral).one()
        self.assertEqual((row.inviter_id, row.friend_id), (1, friend.id))
        self.assertEqual(row.status, "pending")
        self.assertEqual(self.db.query(Notification).count(), 0)

    def test_existing_user_opening_a_link_is_not_referred(self):
        self._join(inviter_id=None)
        self._join()

        self.assertEqual(self.db.query(Referral).count(), 0)

    def test_purchase_rewards_both_and_notification_reaches_inviter(self):
        friend = self._join()
        order = self._order(friend.id, status=OrderStatus.paid)
        commerce_service.complete_order(self.db, order)

        self._run_campaigns()
        self._run_campaigns()  # a second run must not pay or notify again

        self.assertEqual(self._balance(1), 5000 + 5000)  # level + 5% of 100000
        self.assertEqual(self._balance(friend.id), 3000)
        inviter_rows = self._notifications(1)
        self.assertEqual(len(inviter_rows), 2)
        for row in inviter_rows:
            self.assertEqual(row.type, NotificationType.transaction)
            self.assertEqual(row.status, NotificationStatus.pending)
            self.assertTrue(row.approve)
            self.assertIn("Ali", row.message)

        with (
            mock.patch.object(
                notification_jobs, "GetDB", lambda: _SameSession(self.db)
            ),
            mock.patch.object(
                utils, "send_message_to_user", return_value=utils.SEND_OK
            ) as send,
            mock.patch.object(utils, "send_message_to_admin"),
        ):
            notification_jobs.process_pending_notifications()

        sent_to = [c.kwargs["chat_id"] for c in send.call_args_list]
        self.assertEqual(sent_to.count(INVITER_CHAT), 2)
        self.assertEqual(
            {row.status for row in self._notifications(1)}, {NotificationStatus.sent}
        )

    def test_capped_inviter_hears_nothing_until_next_month(self):
        self._save(monthly_cap=1, order_percent=0)
        first = self._join(chat_id=201)
        second = self._join(chat_id=202)
        self._order(first.id)
        self._order(second.id)
        now = datetime(2026, 12, 10)

        pay_pending_referrals(self.db, now=now)

        self.assertEqual(len(self._notifications(1)), 1)
        self.assertEqual(len(self._notifications(second.id)), 1)

        pay_pending_referrals(self.db, now=datetime(2027, 1, 1, 0, 1))

        self.assertEqual(len(self._notifications(1)), 2)

    def test_zero_points_and_percent_mean_no_inviter_notification(self):
        self._save(levels=[ReferralLevel(from_count=0, points=0)], order_percent=0)
        friend = self._join()
        self._order(friend.id)

        self._run_campaigns()

        self.assertEqual(self.db.query(Referral).one().status, "rewarded")
        self.assertEqual(self._notifications(1), [])


class TestRegressions(_FlowCase):
    def _add_friend_row(self, **kw):
        # first_name is nullable: an API create or edit that omits it stores NULL
        self.db.add(
            User(
                id=2,
                username="panel_user",
                hashed_password="x",
                referral_user_id=1,
                **kw,
            )
        )
        self.db.commit()
        register_referral(self.db, inviter_id=1, friend_id=2)

    def test_friend_without_first_name_still_rewards_inviter(self):
        self._add_friend_row(balance=0)
        self._order(2)

        self._run_campaigns()

        self.assertEqual(self._balance(1), 10000)

    def test_inviter_without_first_name_still_pays_both(self):
        self._add_friend_row(first_name="Ali", balance=0)
        self.db.query(User).filter(User.id == 1).update({"first_name": None})
        self.db.commit()
        self._order(2)

        pay_pending_referrals(self.db)

        self.assertEqual((self._balance(1), self._balance(2)), (5000, 3000))

    def test_link_of_inviter_without_first_name_still_registers(self):
        self.db.query(User).filter(User.id == 1).update({"first_name": None})
        self.db.commit()

        self.assertIsNotNone(self._join())

    def test_one_failed_order_bonus_does_not_block_referral_payout(self):
        friend = self._join()
        order = self._order(friend.id)
        self.db.add(
            ClubScore(
                user_id=1,
                unique_id=str(order.id),
                campaign_key="OrderCampaign",
                score=5,
            )
        )
        self.db.commit()

        # force a DB error mid-run by hiding the existing row so the insert collides
        real = club_service.get_club_score_by_unique_id
        with mock.patch.object(
            club_service,
            "get_club_score_by_unique_id",
            side_effect=lambda **kw: (
                None if kw["campaign_key"] == "OrderCampaign" else real(**kw)
            ),
        ):
            OrderCampaign().run_campaign(self.db)
        ReferralCampaign().run_campaign(self.db)

        self.assertEqual(self._balance(friend.id), 3000)

    def test_bonus_does_not_overwrite_a_purchase_made_during_the_run(self):
        self.db.query(User).filter(User.id == 1).update({"balance": 100000})
        self.db.commit()
        self.db.expire_all()
        friend = self._join()
        now = datetime.utcnow()
        self._order(friend.id, created_at=now - timedelta(days=1))
        # newest first: the inviter's later order is scanned before the friend's and
        # keeps the inviter cached (with the old balance) for the rest of the scan
        self._order(1, created_at=now)

        real = user_service.get_user

        def get_user_after_purchase(db, user_id):
            with self.Session() as other:  # the bot spends 30000 meanwhile
                other.query(User).filter(User.id == 1).update({"balance": 70000})
                other.commit()
            return real(db=db, user_id=user_id)

        with mock.patch.object(user_service, "get_user", get_user_after_purchase):
            OrderCampaign().run_campaign(self.db)

        self.assertEqual(self._balance(1), 75000)

    def test_underscore_in_name_is_not_shown_with_a_backslash(self):
        friend = self._join(first_name="ali_reza")
        self._order(friend.id)

        self._run_campaigns()

        messages = [row.message for row in self._notifications(1)]
        self.assertEqual(len(messages), 2)  # level reward and order percent
        for message in messages:
            self.assertIn("ali_reza", message)


if __name__ == "__main__":
    unittest.main()
