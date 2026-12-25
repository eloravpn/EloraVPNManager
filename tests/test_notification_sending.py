import unittest
from datetime import datetime
from unittest.mock import patch

import requests
from sqlalchemy.orm import sessionmaker
from telebot.apihelper import ApiHTTPException, ApiTelegramException

from src.campaign.models import Campaign
from src.campaign.schemas import CampaignSegment
from src.jobs import notification_jobs
from src.notification.models import Notification
from src.notification.schemas import (
    NotificationStatus,
    NotificationType,
)
from src.telegram import utils
from src.telegram.utils import SEND_FAILED, SEND_OK, SEND_RETRY

# captured before setUp patches the same module attribute
real_send_message_to_user = utils.send_message_to_user
real_send_photo_to_user = utils.send_photo_to_user
from src.users.models import User
from tests.campaign_db import make_engine


class _FakeGetDB:
    def __init__(self, session):
        self.session = session

    def __enter__(self):
        return self.session

    def __exit__(self, *exc):
        return False


class TestNotificationSending(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        # expire_on_commit=False matches the app session, so refresh() matters
        self.db = sessionmaker(bind=self.engine, expire_on_commit=False)()
        self.users = []
        for i in range(3):
            user = User(
                username=f"user{i}",
                first_name=f"Ali{i}",
                telegram_chat_id=100 + i,
                enable=True,
                banned=False,
            )
            self.db.add(user)
            self.db.flush()
            self.users.append(user)
        self.db.commit()

        self.patches = [
            patch.object(notification_jobs, "GetDB", lambda: _FakeGetDB(self.db)),
            patch.object(notification_jobs.utils, "send_message_to_user"),
            patch.object(notification_jobs.utils, "send_photo_to_user"),
            patch.object(notification_jobs.utils, "send_message_to_admin"),
        ]
        self.mocks = [p.start() for p in self.patches]
        self.send_text = self.mocks[1]
        self.send_text.return_value = SEND_OK
        self.send_admin = self.mocks[3]

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.db.close()
        self.engine.dispose()

    def _notification(self, user, modified, campaign_id=None, send_to_admin=False):
        n = Notification(
            user_id=user.id,
            campaign_id=campaign_id,
            message="hello",
            level=0,
            type=NotificationType.general,
            status=NotificationStatus.pending,
            approve=True,
            send_to_admin=send_to_admin,
            modified_at=modified,
        )
        self.db.add(n)
        self.db.commit()
        return n

    def _status(self, n):
        self.db.refresh(n)
        return n.status

    def test_failed_send_marks_failed(self):
        self.send_text.return_value = SEND_FAILED
        n = self._notification(self.users[0], datetime(2026, 1, 1))

        notification_jobs.process_pending_notifications()

        self.assertEqual(self._status(n), NotificationStatus.failed)

    def test_ok_send_marks_sent(self):
        n = self._notification(self.users[0], datetime(2026, 1, 1), send_to_admin=True)

        notification_jobs.process_pending_notifications()

        self.assertEqual(self._status(n), NotificationStatus.sent)
        # not even for a notice stored before the copies ended
        self.send_admin.assert_not_called()

    def test_rate_limit_leaves_pending_and_stops(self):
        self.send_text.return_value = SEND_RETRY
        rows = [
            self._notification(u, datetime(2026, 1, 1 + i))
            for i, u in enumerate(self.users)
        ]

        notification_jobs.process_pending_notifications()

        for n in rows:
            self.assertEqual(self._status(n), NotificationStatus.pending)
        self.assertEqual(self.send_text.call_count, 1)

    def test_row_canceled_after_load_is_skipped(self):
        first = self._notification(self.users[0], datetime(2026, 1, 1))
        second = self._notification(self.users[1], datetime(2026, 1, 2))
        second_id = second.id

        def cancel_second_then_ok(**kwargs):
            # another request cancels the campaign while the job is mid-batch
            other = sessionmaker(bind=self.engine)()
            row = other.get(Notification, second_id)
            row.status = NotificationStatus.canceled
            other.commit()
            other.close()
            return SEND_OK

        self.send_text.side_effect = cancel_second_then_ok

        notification_jobs.process_pending_notifications()

        self.assertEqual(self._status(first), NotificationStatus.sent)
        self.assertEqual(self._status(second), NotificationStatus.canceled)
        self.assertEqual(self.send_text.call_count, 1)

    def test_system_notifications_first(self):
        campaign = Campaign(
            name="c",
            segment=CampaignSegment.all,
            message="m",
            total_recipients=1,
            created_by="admin",
        )
        self.db.add(campaign)
        self.db.commit()
        # campaign row was modified earlier, but system rows still go first
        self._notification(self.users[0], datetime(2026, 1, 1), campaign_id=campaign.id)
        self._notification(self.users[1], datetime(2026, 1, 5))

        notification_jobs.process_pending_notifications()

        chat_ids = [c.kwargs["chat_id"] for c in self.send_text.call_args_list]
        self.assertEqual(
            chat_ids,
            [self.users[1].telegram_chat_id, self.users[0].telegram_chat_id],
        )

    def test_helper_maps_errors(self):
        def api_error(code):
            return ApiTelegramException(
                "sendMessage", None, {"error_code": code, "description": "x"}
            )

        def gateway_page(status):
            response = requests.Response()
            response.status_code = status
            response._content = b"<html>"
            return ApiHTTPException("sendMessage", response)

        cases = [
            (api_error(429), SEND_RETRY),
            (api_error(403), SEND_FAILED),
            (api_error(500), SEND_FAILED),  # may be this one message: don't block
            (api_error(502), SEND_RETRY),
            (gateway_page(502), SEND_RETRY),
            (gateway_page(503), SEND_RETRY),
            (gateway_page(404), SEND_FAILED),
            (requests.exceptions.ConnectionError(), SEND_RETRY),
            (requests.exceptions.Timeout(), SEND_RETRY),
            (requests.exceptions.ConnectTimeout(), SEND_RETRY),
            # the message may already be delivered: never resend on a read timeout
            (requests.exceptions.ReadTimeout(), SEND_FAILED),
            (ValueError("boom"), SEND_FAILED),
        ]
        with (
            patch.object(utils, "bot") as bot,
            patch.object(utils, "TELEGRAM_ADMIN_ID", 1),
        ):
            for error, expected in cases:
                with self.subTest(error=repr(error)):
                    bot.send_message.side_effect = error
                    result = real_send_message_to_user(message="m", chat_id=5)
                    self.assertEqual(result, expected)

        # a missing bot config is temporary: retry later instead of failing the campaign
        with patch.object(utils, "bot", None):
            self.assertEqual(
                real_send_message_to_user(message="m", chat_id=5), SEND_RETRY
            )
            self.assertEqual(
                real_send_photo_to_user(caption="c", photo_url="https://x", chat_id=5),
                SEND_RETRY,
            )

    def test_unexpected_error_rolls_back_before_marking_failed(self):
        self.send_text.side_effect = RuntimeError("boom")
        n = self._notification(self.users[0], datetime(2026, 1, 1))
        order = []
        real_rollback = self.db.rollback
        self.db.rollback = lambda: (order.append("rollback"), real_rollback())

        def record_status(**kwargs):
            order.append("update_status")

        with patch.object(
            notification_jobs, "update_status", side_effect=record_status
        ):
            notification_jobs.process_pending_notifications()

        self.assertEqual(order, ["rollback", "update_status"])


if __name__ == "__main__":
    unittest.main()
