"""Rules the database keeps by itself for admin accounts."""

import unittest
from datetime import datetime

from sqlalchemy.exc import IntegrityError

from src.admins.models import AdminLinkCode
from tests.admin_db import make_admin, make_session


class AdminModelsTest(unittest.TestCase):
    def setUp(self):
        self.db = make_session()

    def tearDown(self):
        self.db.close()

    def refused(self, *args, **columns):
        with self.assertRaises(IntegrityError):
            make_admin(self.db, *args, **columns)
        self.db.rollback()

    def test_username_is_unique_without_regard_to_case(self):
        make_admin(self.db, "Sara")
        self.refused("sara")

    def test_email_is_unique_without_regard_to_case(self):
        make_admin(self.db, "a", email_address="Me@example.com")
        self.refused("b", email_address="me@example.com")

    def test_several_admins_may_have_no_email_and_no_telegram(self):
        make_admin(self.db, "a")
        make_admin(self.db, "b")

    def test_telegram_id_must_be_positive_and_unique(self):
        self.refused("zero", telegram_id=0)
        self.refused("group", telegram_id=-5)
        make_admin(self.db, "one", telegram_id=7)
        self.refused("two", telegram_id=7)

    def test_only_known_choices(self):
        self.refused("a", role="root")
        self.refused("a", date_format="lunar")
        self.refused("a", language="de")

    def test_defaults(self):
        row = make_admin(self.db)
        self.assertEqual(
            (
                row.time_zone,
                row.date_format,
                row.language,
                row.start_page,
                row.rows_per_page,
            ),
            ("Asia/Tehran", "jalali", "fa", "dashboard", 10),
        )
        self.assertEqual(
            (row.enable, row.must_change_password, row.session_version),
            (True, False, 1),
        )
        self.assertTrue(row.alert_receipts and row.alert_messages and row.alert_system)

    def test_a_link_code_is_stored_once(self):
        admin = make_admin(self.db)
        for _ in range(2):
            self.db.add(
                AdminLinkCode(
                    admin_id=admin.id, code_hash="x" * 64, expires_at=datetime.utcnow()
                )
            )
        with self.assertRaises(IntegrityError):
            self.db.commit()


if __name__ == "__main__":
    unittest.main()
