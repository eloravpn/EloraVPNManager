import unittest
from sqlalchemy.exc import IntegrityError

import src.users.service as user_service
from src.auto_message.models import AutoMessage, AutoMessageSend
from src.auto_message.schemas import DEFAULTS, AutoMessageKind
from src.discount import service as discount_service
from src.discount.exc import DiscountChangeNotAllowed
from src.discount.schemas import OfferKind
from src.notification.models import Notification
from src.notification.schemas import NotificationStatus, NotificationType
from tests.auto_message_db import AutoMessageTestCase


class TestLog(AutoMessageTestCase):
    def setUp(self):
        super().setUp()
        # PostgreSQL enforces foreign keys; SQLite only when asked
        with self.engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")

    def test_one_row_per_kind_user_occasion(self):
        offer = self.personal_offer()
        user = self.make_user()
        self.log(self.make_code(offer, user=user), user)
        with self.assertRaises(IntegrityError):
            self.log(self.make_code(offer, user=user), user)

    def test_other_occasion_or_kind_is_fine(self):
        offer = self.personal_offer()
        user = self.make_user()
        self.log(self.make_code(offer, user=user), user, occasion="1:1")
        self.log(self.make_code(offer, user=user), user, occasion="1:2")
        self.log(
            self.make_code(offer, user=user),
            user,
            kind=AutoMessageKind.test_to_paid,
            occasion="1:1",
        )

    def test_deleting_a_user_keeps_the_row(self):
        offer = self.personal_offer()
        user = self.make_user()
        row = self.log(self.make_code(offer, user=user), user)
        self.db.commit()
        user_service.remove_user(self.db, user_service.get_user(self.db, user.id))
        self.db.expire_all()
        self.assertIsNone(self.db.get(AutoMessageSend, row.id).user_id)

    def test_deleting_the_notification_keeps_the_row(self):
        offer = self.personal_offer()
        user = self.make_user()
        note = self.notification(user)
        row = self.log(self.make_code(offer, user=user), user, notification_id=note.id)
        self.db.commit()
        self.db.delete(note)
        self.db.commit()
        self.db.expire_all()
        self.assertIsNone(self.db.get(AutoMessageSend, row.id).notification_id)


class TestDeleteOffer(AutoMessageTestCase):
    def test_refused_when_chosen(self):
        offer = self.personal_offer()
        self.db.add(
            AutoMessage(
                kind=AutoMessageKind.win_back,
                enabled=False,
                offer_id=offer.id,
                **{k: v for k, v in DEFAULTS[AutoMessageKind.win_back].items()},
            )
        )
        self.db.commit()
        with self.assertRaises(DiscountChangeNotAllowed) as caught:
            discount_service.delete_offer(self.db, offer)
        self.assertIn("used by an automatic message", str(caught.exception))

    def test_refused_when_sent(self):
        offer = self.personal_offer()
        user = self.make_user()
        self.log(self.make_code(offer, user=user), user)
        self.db.commit()
        with self.assertRaises(DiscountChangeNotAllowed) as caught:
            discount_service.delete_offer(self.db, offer)
        self.assertIn("automatic message", str(caught.exception))

    def test_allowed_otherwise(self):
        offer = self.personal_offer()
        self.db.commit()
        discount_service.delete_offer(self.db, offer)
        self.assertIsNone(self.db.get(type(offer), offer.id))


class TestResults(AutoMessageTestCase):
    def test_no_automatic_sends_is_as_before(self):
        offer = self.personal_offer()
        user = self.make_user()
        self.make_code(offer, user=user)
        result = discount_service.offer_results(self.db, offer)
        self.assertEqual(result["codes_sent"], 0)
        self.assertEqual(result["codes_used_percent"], 0)

    def test_counts_an_automatic_send_and_its_use(self):
        offer = self.personal_offer()
        a, b = self.make_user(), self.make_user()
        code_a, code_b = self.make_code(offer, user=a), self.make_code(offer, user=b)
        self.log(code_a, a, notification_id=self.notification(a).id)
        self.log(
            code_b,
            b,
            occasion="2:1",
            notification_id=self.notification(b, NotificationStatus.failed).id,
        )
        self.make_use(offer, code_a, a)
        result = discount_service.offer_results(self.db, offer)
        self.assertEqual(result["codes_sent"], 1)
        self.assertEqual(result["codes_used_percent"], 100.0)

    def test_pending_send_is_not_counted(self):
        offer = self.personal_offer()
        user = self.make_user()
        note = self.notification(user, NotificationStatus.pending)
        self.log(self.make_code(offer, user=user), user, notification_id=note.id)
        self.assertEqual(
            discount_service.offer_results(self.db, offer)["codes_sent"], 0
        )

    def test_campaign_send_still_counts_once(self):
        from src.campaign.models import Campaign
        from src.campaign.schemas import CampaignSegment, CampaignStatus

        offer = self.personal_offer()
        user = self.make_user()
        campaign = Campaign(
            name="c",
            segment=CampaignSegment.all,
            message="m",
            status=CampaignStatus.completed,
            total_recipients=1,
            created_by="a",
        )
        self.db.add(campaign)
        self.db.flush()
        code = self.make_code(offer, user=user, campaign_id=campaign.id)
        self.db.add(
            Notification(
                user_id=user.id,
                campaign_id=campaign.id,
                type=NotificationType.general,
                level=0,
                status=NotificationStatus.sent,
                message="m",
            )
        )
        # the same code also has a log row: still one code
        self.log(code, user, notification_id=self.notification(user).id)
        self.assertEqual(
            discount_service.offer_results(self.db, offer)["codes_sent"], 1
        )


class TestIssueCodes(AutoMessageTestCase):
    def test_campaign_is_optional(self):
        offer = self.personal_offer()
        user = self.make_user()
        issued = discount_service.issue_codes(self.db, offer, [user.id])
        self.assertEqual(len(issued[user.id]), 8)


class TestDefaults(unittest.TestCase):
    def test_every_kind_has_defaults(self):
        for kind in AutoMessageKind:
            values = DEFAULTS[kind]
            self.assertIn("{discount_code}", values["message"])
            self.assertEqual(
                {"days", "repeat_days", "daily_limit", "message"}, set(values)
            )
        self.assertEqual(DEFAULTS[AutoMessageKind.renew_early]["days"], 3)
        self.assertEqual(DEFAULTS[AutoMessageKind.test_to_paid]["days"], 1)
        self.assertEqual(DEFAULTS[AutoMessageKind.win_back]["repeat_days"], 90)
        self.assertIsNone(DEFAULTS[AutoMessageKind.renew_early]["repeat_days"])

    def test_migration_copy_matches_the_defaults(self):
        import importlib.util
        from pathlib import Path

        path = (
            Path(__file__).parent.parent
            / "src/migration/alembic/versions/e7a3c9b1d4f6_add_auto_messages.py"
        )
        spec = importlib.util.spec_from_file_location("auto_message_migration", path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        self.assertEqual(
            {row[0]: row[1:] for row in migration.ROWS},
            {
                kind.value: tuple(
                    v[k] for k in ("days", "repeat_days", "daily_limit", "message")
                )
                for kind, v in DEFAULTS.items()
            },
        )


if __name__ == "__main__":
    unittest.main()
