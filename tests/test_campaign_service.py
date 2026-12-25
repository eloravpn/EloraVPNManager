import unittest
from datetime import datetime
from sqlalchemy.orm import sessionmaker

from tests.campaign_db import make_engine
from src.campaign.models import Campaign
from src.campaign.schemas import CampaignSegment
from src.notification.models import Notification
from src.notification.schemas import NotificationType


class TestCampaignTables(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_notification_links_to_campaign(self):
        c = Campaign(
            name="x",
            segment=CampaignSegment.all,
            message="m",
            total_recipients=1,
            created_by="admin",
        )
        self.db.add(c)
        self.db.commit()
        n = Notification(
            user_id=1,
            campaign_id=c.id,
            type=NotificationType.general,
            level=0,
            keyboard=[[{"text": "a", "url": "https://a"}]],
        )
        self.db.add(n)
        self.db.commit()
        self.db.expire_all()
        n = self.db.query(Notification).one()
        self.assertEqual(n.campaign_id, c.id)
        self.assertEqual(n.keyboard, [[{"text": "a", "url": "https://a"}]])


if __name__ == "__main__":
    unittest.main()


from pydantic import ValidationError  # noqa: E402

from src.campaign.schemas import (  # noqa: E402
    CampaignContent,
    CampaignCreate,
)
from src.campaign.service import render_message, visible_length  # noqa: E402


class TestRenderAndLength(unittest.TestCase):
    def test_render_escapes_and_truncates(self):
        import html

        self.assertEqual(
            render_message("Hi {first_name}!", "<Ali&Co>"), "Hi &lt;Ali&amp;Co&gt;!"
        )
        name = "x" * 200
        self.assertEqual(render_message("{first_name}", name), html.escape(name[:32]))
        self.assertEqual(render_message("{first_name} {first_name}", None), " ")
        self.assertEqual(render_message("a {b} {first_name}", "X"), "a {b} X")

    def test_visible_length_counts_utf16(self):
        self.assertEqual(visible_length("<b>سلام</b> 😀"), 7)
        self.assertEqual(visible_length("a &lt; b"), 5)
        # unescape must run after tag stripping: &lt;b&gt; is text, not a tag
        self.assertEqual(visible_length("&lt;b&gt;"), 3)


class TestCampaignContent(unittest.TestCase):
    def test_content_rejects_both_url_and_callback(self):
        with self.assertRaises(ValidationError):
            CampaignContent(
                message="m",
                keyboard=[
                    [{"text": "a", "url": "https://a", "callback_data": "main_menu:"}]
                ],
            )

    def test_content_rejects_nine_buttons_in_row(self):
        row = [{"text": "a", "callback_data": "main_menu:"}] * 9
        with self.assertRaises(ValidationError):
            CampaignContent(message="m", keyboard=[row])

    def test_content_rejects_javascript_url(self):
        with self.assertRaises(ValidationError):
            CampaignContent(
                message="m", keyboard=[[{"text": "a", "url": "javascript:alert(1)"}]]
            )

    def test_caption_limit_with_photo(self):
        photo = "https://x.test/p.jpg"
        with self.assertRaises(ValidationError):
            CampaignContent(message="a" * 1025, photo_url=photo)
        CampaignContent(message="a" * 1025)

    def test_raw_length_counts_escape_growth_per_placeholder(self):
        # ten placeholders can each grow to 6 * 32 characters once escaped
        with self.assertRaises(ValidationError):
            CampaignContent(message="a" * 3500 + "{first_name}" * 10)
        CampaignContent(message="a" * 3500 + "{first_name}")

    def test_visible_headroom_per_placeholder_with_photo(self):
        photo = "https://x.test/p.jpg"
        # a 32-character name, non-BMP, is 64 UTF-16 units: 64 per placeholder
        CampaignContent(message="a" * 948 + "{first_name}", photo_url=photo)
        with self.assertRaises(ValidationError):
            CampaignContent(message="a" * 949 + "{first_name}", photo_url=photo)

    def test_button_url_needs_a_host(self):
        with self.assertRaises(ValidationError):
            CampaignContent(message="m", keyboard=[[{"text": "a", "url": "http:"}]])
        with self.assertRaises(ValidationError):
            CampaignContent(message="m", photo_url="https:")

    def test_url_longer_than_2048_is_rejected(self):
        long_url = "https://x.test/" + "a" * 2040
        with self.assertRaises(ValidationError):
            CampaignContent(message="m", keyboard=[[{"text": "a", "url": long_url}]])
        with self.assertRaises(ValidationError):
            CampaignContent(message="m", photo_url=long_url)


class TestCampaignCreateDays(unittest.TestCase):
    def test_create_requires_days_for_expired_recently(self):
        from src.campaign.schemas import CampaignSegment

        with self.assertRaises(ValidationError):
            CampaignCreate(
                name="n",
                segment=CampaignSegment.expired_recently,
                segment_days=None,
                message="m",
            )

    def test_days_dropped_for_all(self):
        from src.campaign.schemas import CampaignSegment

        data = CampaignCreate(
            name="n", segment=CampaignSegment.all, segment_days=5, message="m"
        )
        self.assertIsNone(data.segment_days)


from unittest.mock import MagicMock, patch  # noqa: E402

from sqlalchemy import event  # noqa: E402
from telebot.apihelper import ApiTelegramException  # noqa: E402

import src.campaign.service as campaign_service  # noqa: E402
from src.campaign.schemas import CampaignStatus  # noqa: E402
from src.campaign.service import (  # noqa: E402
    EmptySegmentError,
    cancel_campaign,
    campaign_counts,
    create_campaign,
    list_campaigns,
    send_test,
    to_response,
)
from src.notification.schemas import NotificationStatus  # noqa: E402
from src.notification.service import get_notifications  # noqa: E402
from src.users.models import User  # noqa: E402
from src.campaign.segments import count_recipients  # noqa: E402


class TestCampaignService(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine, expire_on_commit=False)()
        self.users = []
        for i, name in enumerate(["Ali", "Sara", None]):
            user = User(
                username=f"user{i}",
                first_name=name,
                telegram_chat_id=500 + i,
                enable=True,
                banned=False,
            )
            self.db.add(user)
            self.db.flush()
            self.users.append(user)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def _data(self, **overrides):
        values = dict(
            name="promo",
            segment=CampaignSegment.all,
            message="Hi {first_name}",
            keyboard=[[{"text": "Buy", "callback_data": "buy_service"}]],
        )
        values.update(overrides)
        return CampaignCreate(**values)

    def _campaign(self, statuses, name="c"):
        # distinct text, so the duplicate-submit guard doesn't fire between helpers
        message = f"Hi {{first_name}} {name} {self.db.query(Campaign).count()}"
        campaign = create_campaign(
            self.db, self._data(name=name, message=message), "admin"
        )
        pending_ids = [
            n.id
            for n in self.db.query(Notification).filter(
                Notification.campaign_id == campaign.id,
            )
        ][: len(statuses)]
        for notification_id, status in zip(pending_ids, statuses):
            self.db.query(Notification).filter(
                Notification.id == notification_id
            ).update({"status": status}, synchronize_session=False)
        self.db.commit()
        return campaign

    def test_create_writes_one_row_per_recipient(self):
        campaign = create_campaign(self.db, self._data(), "admin")

        rows = self.db.query(Notification).filter(
            Notification.campaign_id == campaign.id
        )
        self.assertEqual(
            rows.count(), count_recipients(self.db, CampaignSegment.all, None)
        )
        self.assertEqual(campaign.total_recipients, rows.count())
        for n in rows:
            self.assertTrue(n.approve)
            self.assertFalse(n.send_to_admin)
            self.assertEqual(n.status, NotificationStatus.pending)
        ali = rows.filter(Notification.user_id == self.users[0].id).one()
        self.assertEqual(ali.message, "Hi Ali")
        anon = rows.filter(Notification.user_id == self.users[2].id).one()
        self.assertEqual(anon.message, "Hi ")
        self.assertEqual(
            ali.keyboard, [[{"text": "Buy", "callback_data": "buy_service"}]]
        )

    def test_duplicate_submit_is_rejected_while_sending(self):
        from src.campaign.service import DuplicateCampaignError

        create_campaign(self.db, self._data(), "admin")
        with self.assertRaises(DuplicateCampaignError):
            create_campaign(self.db, self._data(), "admin")
        self.assertEqual(self.db.query(Campaign).count(), 1)

    def test_duplicate_check_ignores_finished_or_old_campaigns(self):
        from datetime import timedelta

        first = create_campaign(self.db, self._data(), "admin")
        self.db.query(Notification).filter(Notification.campaign_id == first.id).update(
            {"status": NotificationStatus.sent}, synchronize_session=False
        )
        self.db.commit()
        create_campaign(self.db, self._data(), "admin")  # all sent: allowed

        old = create_campaign(self.db, self._data(message="other"), "admin")
        old.created_at = datetime.utcnow() - timedelta(minutes=11)
        self.db.commit()
        create_campaign(
            self.db, self._data(message="other"), "admin"
        )  # too old: allowed
        self.assertEqual(self.db.query(Campaign).count(), 4)

    def test_create_empty_segment_raises_and_writes_nothing(self):
        with self.assertRaises(EmptySegmentError):
            create_campaign(
                self.db,
                self._data(segment=CampaignSegment.has_balance),
                "admin",
            )
        self.assertEqual(self.db.query(Campaign).count(), 0)
        self.assertEqual(self.db.query(Notification).count(), 0)

    def test_counts_and_completed_status(self):
        busy = self._campaign(
            [NotificationStatus.sent, NotificationStatus.failed], name="busy"
        )
        done = create_campaign(self.db, self._data(name="done"), "admin")
        self.db.query(Notification).filter(Notification.campaign_id == done.id).update(
            {"status": NotificationStatus.sent}, synchronize_session=False
        )
        self.db.commit()

        counts = campaign_counts(self.db, [busy.id, done.id])
        self.assertEqual(counts[busy.id]["sent"], 1)
        self.assertEqual(counts[busy.id]["failed"], 1)
        self.assertGreater(counts[busy.id]["pending"], 0)
        self.assertEqual(
            to_response(busy, counts[busy.id]).status, CampaignStatus.sending
        )

        self.assertEqual(counts[done.id]["pending"], 0)
        self.assertEqual(
            to_response(done, counts[done.id]).status, CampaignStatus.completed
        )

    def test_cancel_only_touches_pending(self):
        campaign = self._campaign([NotificationStatus.sent, NotificationStatus.failed])
        pending_before = (
            self.db.query(Notification)
            .filter(
                Notification.campaign_id == campaign.id,
                Notification.status == NotificationStatus.pending,
            )
            .count()
        )

        changed = cancel_campaign(self.db, campaign)

        self.assertEqual(changed, pending_before)
        counts = campaign_counts(self.db, [campaign.id])[campaign.id]
        self.assertEqual(counts["sent"], 1)
        self.assertEqual(counts["failed"], 1)
        self.assertEqual(counts["canceled"], pending_before)
        self.assertEqual(counts["pending"], 0)
        self.assertEqual(campaign.status, CampaignStatus.canceled)
        self.assertEqual(cancel_campaign(self.db, campaign), 0)

    def test_cancel_on_finished_campaign_keeps_completed(self):
        campaign = create_campaign(self.db, self._data(name="finished"), "admin")
        self.db.query(Notification).filter(
            Notification.campaign_id == campaign.id
        ).update({"status": NotificationStatus.sent}, synchronize_session=False)
        self.db.commit()

        changed = cancel_campaign(self.db, campaign)

        self.assertEqual(changed, 0)
        self.assertEqual(campaign.status, CampaignStatus.sending)
        counts = campaign_counts(self.db, [campaign.id])[campaign.id]
        self.assertEqual(to_response(campaign, counts).status, CampaignStatus.completed)

    def test_send_test_reports_network_errors(self):
        import requests

        with (
            patch.object(campaign_service.utils, "bot") as bot,
            patch.object(campaign_service, "TELEGRAM_ADMIN_ID", 1),
        ):
            bot.send_message.side_effect = requests.exceptions.ConnectionError()
            result = send_test(self._data())
            bot.send_message.side_effect = requests.exceptions.Timeout()
            timeout_result = send_test(self._data())

        self.assertEqual(result, "Could not reach Telegram, try again")
        self.assertEqual(timeout_result, "Could not reach Telegram, try again")

    def test_notifications_filter_by_campaign(self):
        first = create_campaign(self.db, self._data(name="first"), "admin")
        create_campaign(
            self.db, self._data(name="second", message="Other {first_name}"), "admin"
        )

        rows, count = get_notifications(self.db, campaign_id=first.id)

        self.assertEqual(count, first.total_recipients)
        self.assertTrue(all(n.campaign_id == first.id for n in rows))

    def test_send_test_returns_telegram_error(self):
        error = ApiTelegramException(
            "sendMessage",
            None,
            {"error_code": 400, "description": "Bad Request: can't parse entities"},
        )
        with (
            patch.object(campaign_service.utils, "bot") as bot,
            patch.object(campaign_service, "TELEGRAM_ADMIN_ID", 1),
        ):
            bot.send_message.side_effect = error
            result = send_test(self._data())

        self.assertEqual(result, "Bad Request: can't parse entities")

    def test_list_counts_two_campaigns_one_query(self):
        a = self._campaign([NotificationStatus.sent, NotificationStatus.sent], name="a")
        b = self._campaign([NotificationStatus.failed], name="b")

        statements = []

        def record(conn, cursor, statement, *args):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        campaigns, total = list_campaigns(self.db, 0, 20)

        event.listen(self.engine, "before_cursor_execute", record)
        try:
            counts = campaign_counts(self.db, [c.id for c in campaigns])
        finally:
            event.remove(self.engine, "before_cursor_execute", record)

        self.assertEqual(total, 2)
        self.assertEqual(counts[a.id]["sent"], 2)
        self.assertEqual(counts[b.id]["failed"], 1)
        self.assertEqual(counts[b.id]["sent"], 0)
        self.assertEqual(counts[b.id]["canceled"], 0)
        self.assertEqual(len(statements), 1)
