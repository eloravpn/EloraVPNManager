import importlib
import sys
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from sqlalchemy.orm import sessionmaker

import src.activity.service as activity
import src.telegram
from src.activity.actor import acting, current
from src.activity.models import ActivityLog
from src.commerce.models import PaymentAccount
from src.jobs import topup_jobs
from src.topup import config as topup_config
from src.topup import flow, service
from src.topup.accounts import AccountAdmin
from src.topup.admin import TopupAdmin
from src.users.models import User
from tests.admin_db import fixed_access
from tests.topup_db import make_engine

ADMIN = 999


def load_handlers():
    """The module needs a bot when it is imported; other tests load their own copy."""
    name = "src.telegram.topup.handlers"
    with patch.object(src.telegram, "bot", MagicMock()):
        before = sys.modules.pop(name, None)
        module = importlib.import_module(name)
        sys.modules.pop(name)
        if before is not None:
            sys.modules[name] = before
    return module


handlers = load_handlers()


class TopupCase(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.addCleanup(self.engine.dispose)
        self.Session = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )
        self.db = self.Session()
        self.addCleanup(self.db.close)
        self.db.add(User(id=1, username="user_one", telegram_chat_id=111, balance=0))
        self.db.add(
            PaymentAccount(
                id=5,
                bank_name="Melli",
                enable=True,
                bonus_threshold=500_000,
                bonus_percent=10,
            )
        )
        self.db.commit()
        patcher = patch.object(activity, "GetDB", self.Session)
        patcher.start()
        self.addCleanup(patcher.stop)

    def submit(self, amount=600_000):
        flow.set_step(self.db, 111, "customer", "UPLOAD_RECEIPT", {})
        return service.submit_topup(
            self.db,
            chat_id=111,
            user_id=1,
            account_id=5,
            submitted_amount=amount,
            receipt_file_id="secret-file-id",
            receipt_fingerprint="secret-print",
        )

    def rows(self, *actions):
        with self.Session() as db:
            rows = db.query(ActivityLog).order_by(ActivityLog.id).all()
        for row in rows:
            self.assertNotIn("secret", f"{row.summary}{row.details}{row.search_text}")
        return [r for r in rows if r.action in actions] if actions else rows


class ServiceTest(TopupCase):
    def test_submitted(self):
        payment = self.submit()
        (row,) = self.rows()
        self.assertEqual(
            (row.action, row.user_id, row.payment_id, row.amount, row.details),
            ("topup.submitted", 1, payment.id, None, {"submitted": 600_000}),
        )

    def test_a_second_open_topup_still_says_so(self):
        self.submit()
        with self.assertRaises(service.OpenTopupExists):
            self.submit()
        self.assertEqual(len(self.rows()), 1)
        # and the receipt step is back, as before
        self.assertEqual(flow.get_step(self.db, 111, "customer").step, "UPLOAD_RECEIPT")

    def test_approved_once(self):
        payment = self.submit()
        service.approve_topup(self.db, payment_id=payment.id, admin_id=ADMIN)
        with self.assertRaises(service.AlreadyProcessed):
            service.approve_topup(self.db, payment_id=payment.id, admin_id=ADMIN)
        (row,) = self.rows("topup.approved")
        self.assertEqual((row.amount, row.user_id), (660_000, 1))
        self.assertEqual(
            row.details, {"submitted": 600_000, "final": 600_000, "bonus": 60_000}
        )

    def test_adjusted_by_a_panel_user(self):
        payment = self.submit()
        with acting("admin", "boss"):
            service.approve_topup(
                self.db,
                payment_id=payment.id,
                admin_id=None,
                final_amount=100,
                created_by="boss",
            )
        (row,) = self.rows("topup.approved")
        self.assertEqual((row.amount, row.actor_name), (100, "boss"))
        self.assertEqual(row.details["submitted"], 600_000)
        self.assertEqual(self.db.query(User.balance).scalar(), 100)

    def test_rejected_and_canceled(self):
        payment = self.submit()
        service.reject_topup(
            self.db, payment_id=payment.id, admin_id=ADMIN, reason="blurry"
        )
        (row,) = self.rows("topup.rejected")
        self.assertEqual(
            (row.user_id, row.amount, row.details), (1, None, {"reason": "blurry"})
        )
        payment = self.submit()
        service.cancel_topup(self.db, payment_id=payment.id, user_id=1)
        (row,) = self.rows("topup.canceled")
        self.assertEqual((row.user_id, row.payment_id), (1, payment.id))
        self.assertEqual(len(self.rows("topup.rejected")), 1)

    def test_bonus_rule(self):
        for _ in range(2):
            topup_config.set_bonus_rule(
                self.db, account_id=5, threshold=500_000, percent=15, admin_id=ADMIN
            )
        (row,) = self.rows()
        self.assertEqual(row.action, "payment_account.edited")
        self.assertEqual(row.details["changed"], {"bonus_percent": [10, 15]})
        self.assertIn("Melli", row.summary)


class PaymentBotTest(TopupCase):
    def setUp(self):
        super().setUp()
        self.card = MagicMock()
        access = fixed_access([ADMIN])
        names = patch.object(handlers.directory, "log_name", {ADMIN: "boss"}.get)
        names.start()
        self.addCleanup(names.stop)
        for name, value in (
            ("payment_bot", MagicMock()),
            ("accounts", AccountAdmin(self.Session, access, self.card)),
            ("admin", TopupAdmin(self.Session, access, self.card, self.card)),
        ):
            patcher = patch.object(handlers, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def update(self, user_id=ADMIN, **fields):
        return SimpleNamespace(
            id="1",
            from_user=SimpleNamespace(id=user_id),
            chat=SimpleNamespace(id=user_id),
            message=SimpleNamespace(chat=SimpleNamespace(id=user_id), message_id=3),
            **fields,
        )

    def test_status_switch(self):
        handlers.topup_account_callback(self.update(data="ta:st:5"))
        (row,) = self.rows()
        self.assertEqual((row.actor_type, row.actor_name), ("admin", "boss"))
        self.assertEqual(row.details["changed"], {"enable": [True, False]})

    def test_buttons_carry_the_admin(self):
        payment = self.submit()
        handlers.topup_admin_callback(self.update(data=f"tu:a:{payment.id}"))
        (row,) = self.rows("topup.approved")
        self.assertEqual((row.actor_type, row.actor_name), ("admin", "boss"))
        self.assertEqual(current().type, "system")  # not left behind on the thread

    def test_typed_answers_carry_the_admin(self):
        seen = []

        def note(*args):
            seen.append(current().name)

        with (
            patch.object(handlers, "accounts") as accounts,
            patch.object(handlers, "admin") as admin,
        ):
            accounts.handle_edit_input.side_effect = note
            admin.handle_adjust_input.side_effect = note
            admin.handle_reject_input.side_effect = note
            for handler in (
                handlers.topup_account_text,
                handlers.topup_admin_adjust_text,
                handlers.topup_admin_reject_text,
            ):
                handler(self.update(text="5"))
        self.assertEqual(seen, ["boss"] * 3)

    def test_a_stranger_leaves_nothing(self):
        payment = self.submit()
        for data in (f"tu:a:{payment.id}", f"tu:rn:{payment.id}"):
            handlers.topup_admin_callback(self.update(user_id=5, data=data))
        handlers.topup_account_callback(self.update(user_id=5, data="ta:st:5"))
        self.assertEqual([r.action for r in self.rows()], ["topup.submitted"])

    def test_card_failed(self):
        payment = self.submit()
        with (
            patch.object(handlers, "admin", None),
            patch.object(
                handlers.utils,
                "send_message_to_admin",
                side_effect=RuntimeError("secret"),
            ) as alert,
            self.assertLogs(handlers.logger, "ERROR"),
        ):
            handlers.post_admin_card(payment)
        alert.assert_called_once()
        (row,) = self.rows("topup.card_failed")
        self.assertEqual(
            (row.result, row.user_id, row.payment_id), ("failed", 1, payment.id)
        )
        self.assertEqual(row.details, {"reason": "RuntimeError"})


class ReminderTest(TopupCase):
    def test_waiting(self):
        payment = self.submit()
        payment.paid_at = datetime.utcnow() - timedelta(hours=4)
        self.db.commit()
        with patch.object(topup_jobs, "GetDB", self.Session):
            with patch.object(topup_jobs, "_send_to_admin", side_effect=OSError):
                with self.assertLogs(topup_jobs.logger, "ERROR"):
                    topup_jobs.run_stale_topup_reminder()
            self.assertEqual(self.rows("topup.waiting"), [])
            with patch.object(topup_jobs, "_send_to_admin"):
                topup_jobs.run_stale_topup_reminder()
        (row,) = self.rows("topup.waiting")
        self.assertEqual(
            (row.actor_name, row.payment_id, row.details),
            ("top-up reminder", payment.id, {"count": 1}),
        )


if __name__ == "__main__":
    unittest.main()
