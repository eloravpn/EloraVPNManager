import contextlib
import unittest
from unittest.mock import patch

from src import config
from src.admins import directory
from src.admins.directory import AlertKind
from src.admins.models import AdminAuditLog
from tests.admin_db import make_admin, make_session


class DirectoryTest(unittest.TestCase):
    def setUp(self):
        self.db = make_session()
        self.addCleanup(self.db.close)
        for target, name, value in (
            (directory, "GetDB", lambda: contextlib.nullcontext(self.db)),
            (config, "TELEGRAM_ADMIN_ID", 77),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_nobody_matches_zero_or_nothing(self):
        make_admin(self.db, "sara")  # not linked
        for value in (0, None, -1):
            self.assertFalse(directory.is_admin(value))
            self.assertFalse(directory.is_owner(value))
            self.assertIsNone(directory.username_of(value))

    def test_roles_and_names(self):
        make_admin(self.db, "boss", telegram_id=1)
        make_admin(self.db, "sara", role="admin", telegram_id=2)
        self.assertEqual(
            [(directory.is_admin(i), directory.is_owner(i)) for i in (1, 2, 3)],
            [(True, True), (True, False), (False, False)],
        )
        self.assertEqual(directory.username_of(2), "sara")
        self.assertEqual(
            [directory.log_name(i) for i in (2, 3, 0)], ["sara", None, None]
        )

    def test_disabling_and_demoting_count_at_once(self):
        row = make_admin(self.db, "sara", telegram_id=2)
        self.assertTrue(directory.is_owner(2))
        row.role = "admin"
        self.db.commit()
        self.assertFalse(directory.is_owner(2))
        row.enable = False
        self.db.commit()
        self.assertFalse(directory.is_admin(2))
        self.assertEqual(directory.recipients(AlertKind.receipts), [])

    def test_env_admin_counts_only_while_the_table_is_empty(self):
        self.assertTrue(directory.is_admin(77))
        self.assertTrue(directory.is_owner(77))
        self.assertIsNone(directory.username_of(77))
        self.assertEqual(directory.log_name(77), "77")
        for kind in AlertKind:
            self.assertEqual(directory.recipients(kind), [77])
        make_admin(self.db, "off", enable=False)
        self.assertFalse(directory.is_admin(77))
        self.assertIsNone(directory.log_name(77))
        self.assertFalse(directory.is_owner(77))
        self.assertEqual(directory.recipients(AlertKind.receipts), [])

    def test_no_env_admin_is_nobody(self):
        with patch.object(config, "TELEGRAM_ADMIN_ID", 0):
            self.assertFalse(directory.is_admin(0))
            self.assertEqual(directory.recipients(AlertKind.receipts), [])

    def test_alerts_go_to_those_who_want_them(self):
        make_admin(self.db, "boss", telegram_id=1, alert_messages=False)
        make_admin(self.db, "sara", role="admin", telegram_id=2, alert_receipts=False)
        make_admin(self.db, "unlinked")
        self.assertEqual(directory.recipients(AlertKind.receipts), [1])
        self.assertEqual(directory.recipients(AlertKind.messages), [2])
        self.assertEqual(directory.recipients(AlertKind.system), [1, 2])

    def test_owners_get_receipts_and_system_alerts_nobody_wants(self):
        off = dict(alert_receipts=False, alert_messages=False, alert_system=False)
        make_admin(self.db, "boss", telegram_id=1, **off)
        make_admin(self.db, "sara", role="admin", telegram_id=2, **off)
        make_admin(self.db, "gone", telegram_id=3, enable=False)
        self.assertEqual(directory.recipients(AlertKind.receipts), [1])
        self.assertEqual(directory.recipients(AlertKind.system), [1])
        self.assertEqual(directory.recipients(AlertKind.messages), [])

    def test_record_names_the_admin_of_the_telegram_account(self):
        row = make_admin(self.db, "boss", telegram_id=1)
        directory.record_by_telegram(
            self.db, 1, "payment_account_edited", {"payment_account_id": 5}
        )
        directory.record_by_telegram(self.db, 99, "payment_account_edited", {})
        self.db.commit()
        known, unknown = self.db.query(AdminAuditLog).order_by(AdminAuditLog.id)
        self.assertEqual(
            (known.actor_id, known.details), (row.id, {"payment_account_id": 5})
        )
        # the ID is the only trace of who it was
        self.assertEqual(
            (unknown.actor_id, unknown.details), (None, {"telegram_id": 99})
        )


if __name__ == "__main__":
    unittest.main()
