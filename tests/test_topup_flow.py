# tests/test_topup_flow.py
import unittest

from sqlalchemy import inspect
from sqlalchemy.orm import sessionmaker

from tests.topup_db import make_engine
from src.commerce.models import Payment, PaymentAccount  # noqa: F401 (registers tables)
from src.topup.flow import FlowState  # noqa: F401
from src.topup.audit import BonusAuditLog  # noqa: F401


class TestSchema(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()

    def test_payment_has_topup_columns(self):
        cols = {c["name"] for c in inspect(self.engine).get_columns("payment")}
        for name in [
            "source", "submitted_amount", "receipt_file_id", "receipt_fingerprint",
            "bonus_amount", "bonus_threshold_applied", "bonus_percent_applied",
            "reviewed_by_admin_id", "reviewed_at", "reject_reason",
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
        self.assertTrue({"admin_id", "entity", "entity_id", "action", "old_value", "new_value", "created_at"} <= cols)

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


if __name__ == "__main__":
    unittest.main()
