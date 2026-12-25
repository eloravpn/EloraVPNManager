# tests/test_topup_admin_config.py
import unittest

from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker

from src.commerce.models import PaymentAccount
from src.commerce.schemas import PaymentAccountBase
from src.topup import service
from src.topup.audit import BonusAuditLog
from src.topup.config import set_bonus_rule
from tests.topup_db import make_engine


class TestBonusConfig(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(PaymentAccount(id=5, bonus_threshold=None, bonus_percent=None))
        self.db.commit()

    def test_set_rule_saves_values(self):
        set_bonus_rule(
            self.db, account_id=5, threshold=500_000, percent=15, admin_id=999
        )
        acc = self.db.get(PaymentAccount, 5)
        self.assertEqual((acc.bonus_threshold, acc.bonus_percent), (500_000, 15))

    def test_clear_rule_with_none(self):
        set_bonus_rule(
            self.db, account_id=5, threshold=500_000, percent=15, admin_id=999
        )
        set_bonus_rule(
            self.db, account_id=5, threshold=None, percent=None, admin_id=999
        )
        acc = self.db.get(PaymentAccount, 5)
        self.assertIsNone(acc.bonus_threshold)
        self.assertIsNone(acc.bonus_percent)

    def test_out_of_range_values_are_rejected(self):
        for threshold, percent in [(-1, 15), (500_000, 101), (500_000, -1)]:
            with self.assertRaises(service.InvalidBonusRule):
                set_bonus_rule(
                    self.db,
                    account_id=5,
                    threshold=threshold,
                    percent=percent,
                    admin_id=999,
                )

    def test_change_writes_audit_row_with_old_and_new_values(self):
        set_bonus_rule(
            self.db, account_id=5, threshold=500_000, percent=15, admin_id=999
        )
        set_bonus_rule(
            self.db, account_id=5, threshold=600_000, percent=10, admin_id=998
        )
        rows = self.db.query(BonusAuditLog).order_by(BonusAuditLog.id).all()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1].admin_id, 998)
        self.assertEqual(rows[1].old_value, {"threshold": 500_000, "percent": 15})
        self.assertEqual(rows[1].new_value, {"threshold": 600_000, "percent": 10})

    def test_failed_validation_writes_no_audit_row(self):
        with self.assertRaises(service.InvalidBonusRule):
            set_bonus_rule(
                self.db, account_id=5, threshold=-1, percent=15, admin_id=999
            )
        self.assertEqual(self.db.query(BonusAuditLog).count(), 0)

    def test_web_schema_rejects_out_of_range(self):
        base = dict(
            card_number="6037991234567890",
            account_number="1234",
            owner_name="A",
            owner_family="B",
        )
        with self.assertRaises(ValidationError):
            PaymentAccountBase(**base, bonus_threshold=-1, bonus_percent=15)
        with self.assertRaises(ValidationError):
            PaymentAccountBase(**base, bonus_threshold=500_000, bonus_percent=101)


if __name__ == "__main__":
    unittest.main()
