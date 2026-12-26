"""Admin approve/decline buttons on a notification card."""

import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from sqlalchemy.orm import sessionmaker

import src.accounts.models as account_models
from src.notification.models import Notification
from src.notification.schemas import NotificationStatus, NotificationType
from src.users.models import User
from tests.campaign_db import make_engine

# admin_handlers registers its handlers on the bot at import time; no token in tests,
# so import against a stub whose decorators return the function unchanged
_stub_bot = MagicMock()
_stub_bot.callback_query_handler.side_effect = lambda **kw: (lambda f: f)
_stub_bot.message_handler.side_effect = lambda **kw: (lambda f: f)
with patch("src.telegram.bot", _stub_bot):
    from src.telegram.admin import admin_handlers


class _FakeGetDB:
    def __init__(self, session):
        self.session = session

    def __enter__(self):
        return self.session

    def __exit__(self, *exc):
        return False


def _call(notification_id, action):
    return SimpleNamespace(
        data=f"{action}:{notification_id}",
        from_user=SimpleNamespace(id=1),
        message=SimpleNamespace(chat=SimpleNamespace(id=1), message_id=7),
    )


class AdminNotificationHandlersTest(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine, expire_on_commit=False)()

        # name with "<" : must reach the HTML card escaped
        self.user = User(
            username="user_one",
            first_name="Ali<script>",
            last_name="Rez",
            telegram_chat_id=500,
            enable=True,
            banned=False,
        )
        self.db.add(self.user)
        self.db.flush()

        self.account = account_models.Account(
            user_id=self.user.id,
            host_zone_id=1,
            uuid=str(uuid.uuid4()),
            email="acc1@example.com",
        )
        self.db.add(self.account)
        self.db.commit()

        self.patches = [
            patch.object(admin_handlers, "GetDB", lambda: _FakeGetDB(self.db)),
            patch.object(admin_handlers, "bot"),
        ]
        self.mocks = [p.start() for p in self.patches]
        self.bot = self.mocks[1]

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.db.close()
        self.engine.dispose()

    def _notification(self, approve=False, **owner):
        n = Notification(
            level=0,
            message="hello",
            type=NotificationType.general,
            status=NotificationStatus.pending,
            approve=approve,
            **owner,
        )
        self.db.add(n)
        self.db.commit()
        return n

    def test_decline_user_only_notification_updates_card(self):
        # approval-by-user notifications carry user_id and no account_id
        n = self._notification(user_id=self.user.id)

        admin_handlers.decline_notification(_call(n.id, "decline_notification"))

        self.db.refresh(n)
        self.assertEqual(n.status, NotificationStatus.canceled)
        self.bot.edit_message_text.assert_called_once()
        text = self.bot.edit_message_text.call_args.kwargs["text"]
        self.assertIn("Declined", text)
        self.assertIn("Ali&lt;script&gt; Rez", text)

    def test_decline_account_notification_resolves_user(self):
        n = self._notification(account_id=self.account.id)

        admin_handlers.decline_notification(_call(n.id, "decline_notification"))

        text = self.bot.edit_message_text.call_args.kwargs["text"]
        self.assertIn("Ali&lt;script&gt; Rez", text)

    def test_approve_escapes_name_for_html(self):
        n = self._notification(user_id=self.user.id)

        admin_handlers.approve_notification(_call(n.id, "approve_notification"))

        self.db.refresh(n)
        self.assertEqual(n.status, NotificationStatus.sent)
        self.bot.send_message.assert_called_once()
        text = self.bot.edit_message_text.call_args.kwargs["text"]
        self.assertIn("Approved and Sent to Ali&lt;script&gt; Rez", text)
        self.assertEqual(
            self.bot.edit_message_text.call_args.kwargs["parse_mode"], "html"
        )

    def press(self, action, n):
        getattr(admin_handlers, action)(_call(n.id, action))
        self.db.refresh(n)
        return self.bot.edit_message_text.call_args.kwargs["text"]

    def test_two_admins_approve(self):
        n = self._notification(user_id=self.user.id)
        self.press("approve_notification", n)
        self.assertEqual(self.press("approve_notification", n), "Already handled")
        self.bot.send_message.assert_called_once()
        self.assertEqual((n.status, n.approve), (NotificationStatus.sent, True))

    def test_the_first_decision_stands(self):
        n = self._notification(user_id=self.user.id)
        self.press("approve_notification", n)
        self.assertEqual(self.press("decline_notification", n), "Already handled")
        self.assertEqual(n.status, NotificationStatus.sent)

        n = self._notification(user_id=self.user.id)
        self.press("decline_notification", n)
        self.assertEqual(self.press("approve_notification", n), "Already handled")
        self.assertEqual((n.status, n.approve), (NotificationStatus.canceled, False))
        self.bot.send_message.assert_called_once()

    def test_the_job_never_sees_it_as_its_own(self):
        # while the message is on its way the row must not be pending and approved
        n = self._notification(user_id=self.user.id)
        seen = []

        def send(**kwargs):
            self.db.refresh(n)
            seen.append(n.status)

        self.bot.send_message.side_effect = send
        self.press("approve_notification", n)
        self.assertEqual(seen, [NotificationStatus.sent])

        # and one that the job is about to send is not sent from here too
        n = self._notification(user_id=self.user.id, approve=True)
        self.assertEqual(self.press("approve_notification", n), "Already handled")
        self.assertEqual(n.status, NotificationStatus.pending)

    def test_a_failed_send_leaves_failed(self):
        n = self._notification(user_id=self.user.id)
        self.bot.send_message.side_effect = RuntimeError("blocked")
        admin_handlers.approve_notification(_call(n.id, "approve_notification"))
        self.db.refresh(n)
        self.assertEqual(n.status, NotificationStatus.failed)

    def test_a_card_that_cannot_change_does_not_undo_the_send(self):
        n = self._notification(user_id=self.user.id)
        self.bot.edit_message_text.side_effect = RuntimeError("too old")
        admin_handlers.approve_notification(_call(n.id, "approve_notification"))
        self.db.refresh(n)
        self.assertEqual(n.status, NotificationStatus.sent)


if __name__ == "__main__":
    unittest.main()
