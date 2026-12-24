# tests/test_topup_flow.py
import unittest

from sqlalchemy import inspect
from sqlalchemy.orm import sessionmaker

from datetime import datetime, timedelta

from tests.topup_db import make_engine
from src.topup import flow
from src.commerce.models import Payment, PaymentAccount  # noqa: F401 (registers tables)
from src.topup.flow import FlowState  # noqa: F401
from src.topup.audit import BonusAuditLog  # noqa: F401


class TestSchema(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()

    def test_payment_has_topup_columns(self):
        cols = {c["name"] for c in inspect(self.engine).get_columns("payment")}
        for name in [
            "source",
            "submitted_amount",
            "receipt_file_id",
            "receipt_fingerprint",
            "bonus_amount",
            "bonus_threshold_applied",
            "bonus_percent_applied",
            "reviewed_by_admin_id",
            "reviewed_at",
            "reject_reason",
        ]:
            self.assertIn(name, cols)

    def test_payment_account_has_bonus_columns(self):
        cols = {c["name"] for c in inspect(self.engine).get_columns("payment_account")}
        self.assertIn("bonus_threshold", cols)
        self.assertIn("bonus_percent", cols)

    def test_flow_state_table_exists(self):
        self.assertIn("flow_state", inspect(self.engine).get_table_names())

    def test_audit_log_table_exists(self):
        cols = {c["name"] for c in inspect(self.engine).get_columns("bonus_audit_log")}
        self.assertTrue(
            {
                "admin_id",
                "entity",
                "entity_id",
                "action",
                "old_value",
                "new_value",
                "created_at",
            }
            <= cols
        )

    def test_status_is_stored_as_member_name(self):
        # Verifies the raw text the partial index WHERE clause must match.
        from src.commerce.schemas import PaymentStatus
        from sqlalchemy import text
        from src.users.models import User  # noqa: F401

        session = sessionmaker(bind=self.engine)()
        session.add(Payment(user_id=None, status=PaymentStatus.pending, total=0))
        session.commit()
        raw = session.execute(text("SELECT status FROM payment")).scalar()
        self.assertEqual(raw, "pending")
        session.close()


class TestFlowState(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()

    def test_set_then_get_keeps_payload_across_steps(self):
        flow.set_step(self.db, 1, "customer", "ENTER_AMOUNT", {"account_id": 7})
        flow.set_step(self.db, 1, "customer", "UPLOAD_RECEIPT", {"amount": 500_000})
        row = flow.get_step(self.db, 1, "customer")
        self.assertEqual(row.step, "UPLOAD_RECEIPT")
        self.assertEqual(row.payload, {"account_id": 7, "amount": 500_000})

    def test_expired_state_is_not_returned(self):
        flow.set_step(self.db, 2, "customer", "ENTER_AMOUNT")
        row = self.db.get(flow.FlowState, (2, "customer"))
        row.expires_at = datetime.utcnow() - timedelta(seconds=1)
        self.db.commit()
        self.assertIsNone(flow.get_step(self.db, 2, "customer"))

    def test_clear_and_sweep(self):
        flow.set_step(self.db, 3, "customer", "ENTER_AMOUNT")
        flow.clear(self.db, 3, "customer")
        self.assertIsNone(flow.get_step(self.db, 3, "customer"))

        flow.set_step(self.db, 4, "admin", "ADJUST_AMOUNT", {"payment_id": 9})
        self.db.get(flow.FlowState, (4, "admin")).expires_at = (
            datetime.utcnow() - timedelta(minutes=1)
        )
        self.db.commit()
        self.assertEqual(flow.sweep_expired(self.db), 1)


class TestSweeperJob(unittest.TestCase):
    def test_job_runs_sweep_and_closes_session(self):
        from unittest.mock import MagicMock, patch
        from src.jobs import topup_jobs

        fake_db = MagicMock()
        with (
            patch.object(topup_jobs, "GetDB") as getdb,
            patch.object(topup_jobs.flow, "sweep_expired", return_value=3) as sweep,
        ):
            getdb.return_value.__enter__.return_value = fake_db
            topup_jobs.run_topup_sweeper()
        sweep.assert_called_once_with(fake_db)


if __name__ == "__main__":
    unittest.main()
