import unittest
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError

from src import app, config
from src.admins import first_owner, service
from src.admins.models import AdminAccount, AdminAuditLog
from src.admins.passwords import check_password, hash_password
from tests.admin_db import make_admin, make_session


class FirstOwnerTest(unittest.TestCase):
    def setUp(self):
        self.db = make_session()
        self.addCleanup(self.db.close)

    def ensure(self, sudoers=None, telegram_id=0):
        sudoers = {"boss": "s3cret"} if sudoers is None else sudoers
        with (
            patch.object(config, "SUDOERS", sudoers),
            patch.object(config, "TELEGRAM_ADMIN_ID", telegram_id),
        ):
            first_owner.ensure(self.db)

    def test_created_from_the_env_login(self):
        self.ensure(telegram_id=77)
        row = self.db.query(AdminAccount).one()
        self.assertEqual(
            (row.username, row.role, row.telegram_id, row.must_change_password),
            ("boss", "owner", 77, False),
        )
        self.assertTrue(check_password("s3cret", row.hashed_password))
        log = self.db.query(AdminAuditLog).one()
        self.assertEqual((log.action, log.actor_id), ("first_owner_created", None))

    def test_telegram_id_zero_is_not_copied(self):
        self.ensure(telegram_id=0)
        self.assertIsNone(self.db.query(AdminAccount).one().telegram_id)

    def test_old_username_is_kept_as_it_is(self):
        self.ensure({"the boss": "s3cret"})
        self.assertEqual(self.db.query(AdminAccount).one().username, "the boss")

    def test_not_created_next_to_other_admins(self):
        make_admin(self.db, "sara", enable=False)
        with self.assertLogs(level="INFO") as logs:
            self.ensure()
        self.assertEqual(self.db.query(AdminAccount).count(), 1)
        self.assertIn("SUDO_PASSWORD", logs.output[0])

    def test_no_owner_without_a_usable_password(self):
        for sudoers in ({}, {"boss": "ر" * 37}):
            with self.assertLogs(level="WARNING"):
                self.ensure(sudoers)
            self.assertEqual(self.db.query(AdminAccount).count(), 0)

    def test_again_changes_nothing(self):
        self.ensure()
        row = self.db.query(AdminAccount).one()
        row.hashed_password = hash_password("another password")
        self.db.commit()
        self.ensure()
        row = self.db.query(AdminAccount).one()
        self.assertFalse(check_password("s3cret", row.hashed_password))

    def test_two_starts_at_once(self):
        self.ensure()
        with patch.object(first_owner, "_any_admin", return_value=False):
            self.ensure()  # the other start was faster
        self.assertEqual(self.db.query(AdminAccount).count(), 1)

    def test_comes_before_the_bots(self):
        names = [f.__name__ for f in app.router.on_startup]
        self.assertEqual(names[0], "create_first_owner")


if __name__ == "__main__":
    unittest.main()
